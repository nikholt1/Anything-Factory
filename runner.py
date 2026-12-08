"""
Anything Factory task runner.

- Accepts tasks over HTTP.
- Creates/switches to a task branch.
- Calls the configured OpenAI-compatible agent connector at /v1/responses.
- Polls Git for a push to the task branch.
- Exposes an MCP server with Ask_Developer.
- Prints detailed, timestamped logs for incoming requests, task lifecycle,
  Git operations, agent requests/responses, and MCP calls.

Install:
    py -m pip install flask requests

Run (PowerShell):
    $env:RUNNER_API_KEY = "local"
    $env:AGENT_BASE_URL = "http://127.0.0.1:4322"
    py runner.py

Submit:
    POST http://127.0.0.1:4330/tasks
    Authorization: Bearer local
    Content-Type: application/json
    {
      "issue_number": 42,
      "task": "Implement the issue ...",
      "repo_path": "D:\\path\\to\\repo"
    }

Status:
    GET http://127.0.0.1:4330/status
    GET http://127.0.0.1:4330/status/<task_id>

NOTE:
This runner exposes Ask_Developer at http://127.0.0.1:4330/mcp.
The agent process calling /v1/responses must itself have access to that MCP
server (or the request must provide compatible function tools). Adding the
MCP server to a separate Copilot CLI installation does not automatically
make it available to an unrelated /v1/responses connector.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import requests
from flask import Flask, jsonify, request, Response


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

HOST = os.getenv("RUNNER_HOST", "0.0.0.0")
PORT = int(os.getenv("RUNNER_PORT", "4330"))

RUNNER_API_KEY = os.getenv("RUNNER_API_KEY", "local")
AGENT_BASE_URL = os.getenv("AGENT_BASE_URL", "http://127.0.0.1:4322").rstrip("/")
AGENT_API_KEY = os.getenv("AGENT_API_KEY", "local")
AGENT_MODEL = os.getenv("AGENT_MODEL", "local-agent")

DEFAULT_REPO = os.getenv("RUNNER_REPO", "").strip()
DEFAULT_BRANCH_PREFIX = os.getenv("RUNNER_BRANCH_PREFIX", "")
AGENT_TIMEOUT_SECONDS = int(os.getenv("AGENT_TIMEOUT_SECONDS", "1800"))
STUCK_AFTER_SECONDS = int(os.getenv("STUCK_AFTER_SECONDS", "1800"))
GIT_POLL_SECONDS = float(os.getenv("GIT_POLL_SECONDS", "2"))
HTTP_TIMEOUT_SECONDS = int(os.getenv("RUNNER_HTTP_TIMEOUT", "60"))

# Optional webhook for agent tools other than Ask_Developer.
N8N_TOOL_WEBHOOK = os.getenv("N8N_TOOL_WEBHOOK", "").strip()

# Set RUNNER_LOG_LEVEL=DEBUG for even more detail.
LOG_LEVEL = os.getenv("RUNNER_LOG_LEVEL", "INFO").upper()


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(threadName)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("anything-factory-runner")


def log_json(label: str, value: Any) -> None:
    """Pretty-print JSON/data to the runner console."""
    try:
        rendered = json.dumps(value, indent=2, ensure_ascii=False, default=str)
    except Exception:
        rendered = repr(value)
    log.info("%s\n%s", label, rendered)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


app = Flask(__name__)

STATE_LOCK = threading.RLock()
TASKS: dict[str, dict[str, Any]] = {}
ACTIVE_TASK_ID: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP request logging and authentication
# ---------------------------------------------------------------------------

@app.before_request
def log_incoming_request():
    # Do not print authorization headers or other credentials.
    log.info("HTTP IN  %s %s from %s", request.method, request.path, request.remote_addr)

    if request.is_json:
        body = request.get_json(silent=True)
        if body is not None:
            log_json("HTTP REQUEST BODY:", body)
    elif request.data:
        log.info("HTTP REQUEST BODY (non-JSON): %s", request.data[:4000].decode("utf-8", "replace"))

    if request.path == "/health":
        return None

    supplied = request.headers.get("Authorization", "")
    if supplied != f"Bearer {RUNNER_API_KEY}":
        log.warning("HTTP AUTH FAILED for %s %s", request.method, request.path)
        return jsonify({"error": "Invalid API key"}), 401


@app.after_request
def log_outgoing_response(response):
    log.info("HTTP OUT %s %s -> %s", request.method, request.path, response.status_code)
    return response


# ---------------------------------------------------------------------------
# State helpers
# ---------------------------------------------------------------------------

def update_task(task_id: str, **values: Any) -> None:
    with STATE_LOCK:
        task = TASKS.get(task_id)
        if task is not None:
            task.update(values)
            task["updated_at"] = utc_now()


def get_task(task_id: str) -> Optional[dict[str, Any]]:
    with STATE_LOCK:
        task = TASKS.get(task_id)
        return dict(task) if task else None


def public_task(task: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "task_id", "idempotency_key", "issue_number", "status", "repo_path",
        "branch", "task", "created_at", "started_at", "updated_at",
        "finished_at", "elapsed_seconds", "pushed", "push_detected_at",
        "question", "question_issue_number", "error", "agent_result",
        "last_checked_at",
    )
    return {key: task.get(key) for key in fields if key in task}


# ---------------------------------------------------------------------------
# Git helpers
# ---------------------------------------------------------------------------

def run_command(
    args: list[str],
    cwd: str | Path,
    timeout: int = 120,
    check: bool = True,
) -> subprocess.CompletedProcess:
    log.info("GIT/CMD: %s  (cwd=%s)", subprocess.list2cmdline(args), cwd)
    result = subprocess.run(
        args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
    )

    if result.stdout.strip():
        log.info("COMMAND STDOUT:\n%s", result.stdout.strip())
    if result.stderr.strip():
        log.info("COMMAND STDERR:\n%s", result.stderr.strip())

    if check and result.returncode != 0:
        raise RuntimeError(
            f"Command failed ({result.returncode}): {' '.join(args)}\n"
            f"{result.stderr.strip() or result.stdout.strip()}"
        )
    return result


def git(repo: str, *args: str, timeout: int = 120, check: bool = True):
    return run_command(["git", *args], repo, timeout=timeout, check=check)


def safe_branch_name(issue_number: Any, requested: Any = None) -> str:
    raw = str(requested).strip() if requested else str(issue_number).strip()
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", raw):
        raise ValueError("Invalid branch name.")
    if raw.startswith("-") or ".." in raw or raw.endswith("/"):
        raise ValueError("Unsafe branch name.")
    return f"{DEFAULT_BRANCH_PREFIX}{raw}"


def remote_branch_sha(repo: str, branch: str) -> Optional[str]:
    git(repo, "fetch", "origin", branch, timeout=60, check=False)
    result = git(
        repo, "ls-remote", "--heads", "origin", branch,
        timeout=30, check=False
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return result.stdout.split()[0]


def local_branch_sha(repo: str, branch: str) -> Optional[str]:
    result = git(repo, "rev-parse", f"refs/heads/{branch}", check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def prepare_branch(repo: str, branch: str) -> None:
    repo_path = Path(repo).expanduser().resolve()
    log.info("PREPARING REPOSITORY: %s", repo_path)

    if not repo_path.is_dir():
        raise ValueError(f"Repository directory does not exist: {repo_path}")

    inside = git(str(repo_path), "rev-parse", "--show-toplevel")
    actual_root = Path(inside.stdout.strip()).resolve()
    if actual_root != repo_path:
        repo_path = actual_root
        log.info("Using Git repository root: %s", repo_path)

    status = git(str(repo_path), "status", "--porcelain")
    if status.stdout.strip():
        raise RuntimeError(
            "Working tree is not clean. Commit, stash, or otherwise clean "
            "the repository before starting a task.\n"
            + status.stdout.strip()
        )

    git(str(repo_path), "fetch", "origin", timeout=120, check=False)

    local = git(
        str(repo_path), "show-ref", "--verify", "--quiet",
        f"refs/heads/{branch}", check=False
    )
    if local.returncode == 0:
        log.info("Switching to existing local branch: %s", branch)
        git(str(repo_path), "switch", branch)
    else:
        remote = git(
            str(repo_path), "show-ref", "--verify", "--quiet",
            f"refs/remotes/origin/{branch}", check=False
        )
        if remote.returncode == 0:
            log.info("Tracking existing remote branch: origin/%s", branch)
            git(str(repo_path), "switch", "--track", "-c", branch, f"origin/{branch}")
        else:
            log.info("Creating new branch: %s", branch)
            git(str(repo_path), "switch", "-c", branch)

    current = git(str(repo_path), "branch", "--show-current").stdout.strip()
    if current != branch:
        raise RuntimeError(f"Expected branch '{branch}', but checked out '{current}'.")

    log.info("BRANCH READY: %s", branch)


# ---------------------------------------------------------------------------
# Agent connector / Responses API
# ---------------------------------------------------------------------------

def agent_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {AGENT_API_KEY}",
        "Content-Type": "application/json",
    }


def make_agent_prompt(task: dict[str, Any]) -> str:
    return f"""You are an autonomous coding agent working on a Git repository.

INITIALIZATION – MUST BE COMPLETED FIRST

Before doing anything else:
1. Read the complete contents of "./agent/agent.md" in the repository.
2. Follow all instructions defined in that file.
3. If the file does not exist or cannot be read, stop and report an error.
4. Do not begin implementation until you have read the instructions.

TASK
{task["task"]}

TASK CONTEXT
Issue number: {task.get("issue_number")}
Repository: {task["repo_path"]}
Branch: {task["branch"]}

IMPORTANT:
- Work only in the repository and branch specified above.
- Do not switch to or create another branch.
- Do not force-push.
- If you need clarification, call the Ask_Developer MCP tool and then stop.
- Do not claim completion unless your changes have been pushed to the task branch.
"""


def execute_agent_tool(
    tool_name: str,
    arguments: dict[str, Any],
    task: dict[str, Any],
    call_id: Optional[str],
) -> dict[str, Any]:
    log.info("AGENT TOOL CALL: %s", tool_name)
    log_json("TOOL ARGUMENTS:", arguments)

    if tool_name == "Ask_Developer":
        issue_number = arguments.get("issue_number", task.get("issue_number"))
        question = str(arguments.get("question", "")).strip()
        if not question:
            return {"ok": False, "error": "The question cannot be empty."}

        update_task(
            task["task_id"],
            status="question",
            question=question,
            question_issue_number=issue_number,
            question_created_at=utc_now(),
        )
        log.warning("[QUESTION] Issue %s: %s", issue_number, question)
        return {
            "ok": True,
            "stored": True,
            "message": "Question stored. Stop work and wait for the developer.",
        }

    if not N8N_TOOL_WEBHOOK:
        message = f"No n8n tool webhook configured for '{tool_name}'."
        log.error(message)
        return {"ok": False, "error": message}

    webhook_payload = {
        "tool_name": tool_name,
        "arguments": arguments,
        "task_id": task["task_id"],
        "issue_number": task.get("issue_number"),
        "call_id": call_id,
    }
    log_json("FORWARDING TOOL CALL TO N8N:", webhook_payload)

    response = requests.post(
        N8N_TOOL_WEBHOOK,
        json=webhook_payload,
        headers={"Authorization": f"Bearer {RUNNER_API_KEY}"},
        timeout=HTTP_TIMEOUT_SECONDS,
    )
    log.info("N8N TOOL WEBHOOK RESPONSE: HTTP %s", response.status_code)
    log.info("N8N TOOL WEBHOOK BODY: %s", response.text[:8000])
    response.raise_for_status()

    try:
        return response.json()
    except ValueError:
        return {"result": response.text}


def call_agent(prompt: str, task: dict[str, Any]) -> str:
    url = f"{AGENT_BASE_URL}/v1/responses"
    tools = task.get("tools") or []
    input_items: Any = [{"type": "message", "role": "user", "content": prompt}]
    previous_response_id = None
    deadline = time.monotonic() + AGENT_TIMEOUT_SECONDS
    turn = 0

    log.info("STARTING AGENT")
    log.info("Agent endpoint: %s", url)
    log.info("Model: %s", AGENT_MODEL)
    log.info("Prompt:\n%s", prompt)
    log.info("Tools supplied in task payload: %s", len(tools))

    while time.monotonic() < deadline:
        turn += 1
        payload: dict[str, Any] = {
            "model": AGENT_MODEL,
            "input": input_items,
        }
        if tools:
            payload["tools"] = tools
        if previous_response_id:
            payload["previous_response_id"] = previous_response_id

        log.info("AGENT REQUEST turn %s", turn)
        log_json("AGENT REQUEST PAYLOAD:", payload)

        try:
            response = requests.post(
                url,
                headers=agent_headers(),
                json=payload,
                timeout=HTTP_TIMEOUT_SECONDS,
            )
        except Exception:
            log.exception("AGENT HTTP REQUEST FAILED")
            raise

        log.info("AGENT HTTP RESPONSE: %s", response.status_code)
        log.info("AGENT RAW RESPONSE:\n%s", response.text[:20000])
        response.raise_for_status()

        data = response.json()
        log_json("AGENT RESPONSE JSON:", data)

        output = data.get("output") or []
        function_calls = [
            item for item in output
            if item.get("type") == "function_call"
        ]

        if function_calls:
            call = function_calls[0]
            tool_name = call.get("name")
            call_id = call.get("call_id")
            try:
                arguments = json.loads(call.get("arguments") or "{}")
            except json.JSONDecodeError:
                arguments = {}

            tool_output = execute_agent_tool(
                tool_name, arguments, task, call_id
            )
            log_json("TOOL RESULT SENT BACK TO AGENT:", tool_output)

            input_items = [{
                "type": "function_call_output",
                "call_id": call_id,
                "output": json.dumps(tool_output, ensure_ascii=False),
            }]
            previous_response_id = data.get("id")
            continue

        texts: list[str] = []
        for item in output:
            if item.get("type") == "message":
                for content in item.get("content") or []:
                    if content.get("type") in ("output_text", "text"):
                        texts.append(content.get("text", ""))

        if texts:
            final_text = "\n".join(texts).strip()
            log.info("AGENT FINAL RESPONSE:\n%s", final_text)
            return final_text

        if data.get("error"):
            raise RuntimeError(str(data["error"]))

        result = json.dumps(data, ensure_ascii=False)
        log.warning("Agent returned no message text. Returning raw response.")
        return result

    raise TimeoutError(f"Agent exceeded {AGENT_TIMEOUT_SECONDS} seconds.")


# ---------------------------------------------------------------------------
# Task execution
# ---------------------------------------------------------------------------

def task_worker(task_id: str) -> None:
    global ACTIVE_TASK_ID

    task = get_task(task_id)
    if not task:
        return

    started = time.monotonic()
    log.info("=" * 72)
    log.info("TASK WORKER STARTED: %s", task_id)
    log_json("TASK DETAILS:", public_task(task))

    update_task(
        task_id,
        status="preparing",
        started_at=utc_now(),
        last_checked_at=utc_now(),
    )

    try:
        prepare_branch(task["repo_path"], task["branch"])
        baseline_sha = local_branch_sha(task["repo_path"], task["branch"])
        log.info("BASELINE COMMIT: %s", baseline_sha)

        update_task(
            task_id,
            status="running",
            branch_ready_at=utc_now(),
            baseline_sha=baseline_sha,
        )

        prompt = make_agent_prompt(get_task(task_id) or task)
        agent_thread_result: dict[str, Any] = {}

        def agent_target():
            log.info("AGENT THREAD STARTED for %s", task_id)
            try:
                agent_thread_result["result"] = call_agent(
                    prompt, get_task(task_id) or task
                )
            except Exception as exc:
                agent_thread_result["error"] = str(exc)
                log.exception("AGENT THREAD ERROR for %s", task_id)
            finally:
                log.info("AGENT THREAD EXITED for %s", task_id)

        agent_thread = threading.Thread(
            target=agent_target,
            name=f"agent-{task_id}",
            daemon=True,
        )
        agent_thread.start()

        while agent_thread.is_alive():
            elapsed = int(time.monotonic() - started)
            current = get_task(task_id) or task

            update_task(
                task_id,
                elapsed_seconds=elapsed,
                last_checked_at=utc_now(),
            )

            if current.get("status") == "question":
                log.warning("TASK PAUSED FOR DEVELOPER QUESTION: %s", task_id)
                agent_thread.join(timeout=2)
                update_task(
                    task_id,
                    status="question",
                    elapsed_seconds=int(time.monotonic() - started),
                )
                return

            observed_sha = remote_branch_sha(task["repo_path"], task["branch"])
            if observed_sha and observed_sha != baseline_sha:
                log.info("REMOTE PUSH DETECTED: %s", observed_sha)
                update_task(
                    task_id,
                    pushed=True,
                    push_detected_at=utc_now(),
                    status="done",
                )
                agent_thread.join(timeout=2)
                update_task(
                    task_id,
                    finished_at=utc_now(),
                    elapsed_seconds=int(time.monotonic() - started),
                )
                return

            if elapsed >= STUCK_AFTER_SECONDS:
                log.error("TASK MARKED STUCK after %ss: %s", elapsed, task_id)
                update_task(
                    task_id,
                    status="stuck",
                    elapsed_seconds=elapsed,
                    error=f"Agent has been running for more than {STUCK_AFTER_SECONDS} seconds.",
                )
                return

            time.sleep(GIT_POLL_SECONDS)

        agent_thread.join(timeout=1)
        result = agent_thread_result.get("result")
        error = agent_thread_result.get("error")

        final_remote_sha = remote_branch_sha(task["repo_path"], task["branch"])
        pushed = bool(final_remote_sha and final_remote_sha != baseline_sha)

        if pushed:
            log.info("TASK COMPLETED: push detected on %s", task["branch"])
            update_task(
                task_id,
                status="done",
                pushed=True,
                push_detected_at=utc_now(),
                agent_result=result or "",
                error=None,
            )
        elif (get_task(task_id) or {}).get("status") == "question":
            log.warning("Task remains paused for developer.")
            return
        elif error:
            log.error("TASK FAILED: %s", error)
            update_task(task_id, status="error", error=error, agent_result=result or "")
        else:
            log.warning("AGENT FINISHED WITHOUT PUSH.")
            update_task(
                task_id,
                status="finished_without_push",
                agent_result=result or "",
                error="Agent exited without pushing to the task branch.",
            )

    except Exception as exc:
        log.exception("TASK WORKER FAILED: %s", task_id)
        update_task(task_id, status="error", error=str(exc))
    finally:
        current = get_task(task_id) or {}
        if current.get("status") not in ("running", "preparing"):
            update_task(
                task_id,
                finished_at=utc_now(),
                elapsed_seconds=int(time.monotonic() - started),
            )

        with STATE_LOCK:
            if ACTIVE_TASK_ID == task_id:
                ACTIVE_TASK_ID = None

        log.info("TASK WORKER FINISHED: %s | status=%s",
                 task_id, (get_task(task_id) or {}).get("status"))
        log.info("=" * 72)


def start_task(payload: dict[str, Any]) -> dict[str, Any]:
    global ACTIVE_TASK_ID

    issue_number = payload.get("issue_number")
    assignment = payload.get("task") or payload.get("prompt") or payload.get("issue")
    if not isinstance(assignment, str) or not assignment.strip():
        raise ValueError("Provide a non-empty 'task' (or 'prompt') string.")

    repo = str(payload.get("repo_path") or DEFAULT_REPO).strip()
    if not repo:
        raise ValueError("Provide 'repo_path' or configure RUNNER_REPO.")

    if issue_number is None and not payload.get("branch"):
        raise ValueError("Provide 'issue_number' or an explicit 'branch'.")

    branch = safe_branch_name(
        issue_number if issue_number is not None else "task",
        payload.get("branch"),
    )

    idempotency_key = str(payload.get("idempotency_key") or "").strip()

    with STATE_LOCK:
        # If n8n retries/re-sends the same item, do not launch it repeatedly.
        if idempotency_key:
            for existing in TASKS.values():
                if existing.get("idempotency_key") == idempotency_key:
                    log.warning(
                        "DUPLICATE REQUEST: idempotency_key=%s; returning existing task %s",
                        idempotency_key, existing["task_id"]
                    )
                    return public_task(existing)

        if ACTIVE_TASK_ID:
            active = TASKS.get(ACTIVE_TASK_ID, {})
            if active.get("status") in ("queued", "preparing", "running", "question"):
                raise RuntimeError(
                    f"Another task is active: {ACTIVE_TASK_ID} "
                    f"(status={active.get('status')})"
                )

        task_id = f"task_{uuid.uuid4().hex[:12]}"
        task = {
            "task_id": task_id,
            "idempotency_key": idempotency_key or None,
            "issue_number": issue_number,
            "task": assignment.strip(),
            "repo_path": str(Path(repo).expanduser().resolve()),
            "branch": branch,
            "status": "queued",
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "started_at": None,
            "finished_at": None,
            "elapsed_seconds": 0,
            "pushed": False,
            "push_detected_at": None,
            "question": None,
            "question_issue_number": None,
            "error": None,
            "agent_result": None,
            "tools": payload.get("tools") or [],
        }
        TASKS[task_id] = task
        ACTIVE_TASK_ID = task_id

    log.info("ACCEPTED NEW TASK: %s | issue=%s | branch=%s",
             task_id, issue_number, branch)

    thread = threading.Thread(
        target=task_worker,
        args=(task_id,),
        name=f"worker-{task_id}",
        daemon=True,
    )
    thread.start()
    return public_task(task)


# ---------------------------------------------------------------------------
# HTTP API
# ---------------------------------------------------------------------------

@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "ok": True,
        "service": "anything-factory-runner",
        "time": utc_now(),
    })


@app.route("/tasks", methods=["POST"])
def create_task():
    payload = request.get_json(silent=True) or {}
    try:
        task = start_task(payload)
        return jsonify({"task": task}), 202
    except ValueError as exc:
        log.warning("TASK REJECTED (400): %s", exc)
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        log.warning("TASK REJECTED (409): %s", exc)
        return jsonify({"error": str(exc)}), 409
    except Exception as exc:
        log.exception("UNEXPECTED ERROR CREATING TASK")
        return jsonify({"error": str(exc)}), 500


@app.route("/status", methods=["GET"])
def status_all():
    with STATE_LOCK:
        tasks = [public_task(task) for task in TASKS.values()]
        active = ACTIVE_TASK_ID
    return jsonify({"active_task_id": active, "tasks": tasks})


@app.route("/status/<task_id>", methods=["GET"])
def status_one(task_id: str):
    task = get_task(task_id)
    if not task:
        return jsonify({"error": "Task not found."}), 404
    return jsonify({"task": public_task(task)})


@app.route("/questions", methods=["GET"])
def list_questions():
    with STATE_LOCK:
        questions = [
            public_task(task)
            for task in TASKS.values()
            if task.get("question")
        ]
    return jsonify({"questions": questions})


@app.route("/questions/<task_id>/answer", methods=["POST"])
def answer_question(task_id: str):
    payload = request.get_json(silent=True) or {}
    answer = str(payload.get("answer", "")).strip()
    if not answer:
        return jsonify({"error": "Provide a non-empty 'answer'."}), 400

    task = get_task(task_id)
    if not task:
        return jsonify({"error": "Task not found."}), 404
    if task.get("status") != "question":
        return jsonify({"error": "This task is not waiting for a question answer."}), 409

    update_task(
        task_id,
        status="answered",
        developer_answer=answer,
        question_answered_at=utc_now(),
    )
    log.info("DEVELOPER ANSWER RECORDED for %s: %s", task_id, answer)
    return jsonify({"ok": True, "task": public_task(get_task(task_id) or task)})


# ---------------------------------------------------------------------------
# MCP server: Ask_Developer
# ---------------------------------------------------------------------------

ASK_DEVELOPER_TOOL = {
    "name": "Ask_Developer",
    "description": (
        "Ask the developer for clarification when information is missing or a "
        "decision is needed. This stores the issue number and question in the "
        "runner. After calling it, stop work and wait."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "issue_number": {
                "type": "integer",
                "description": "GitHub issue number being worked on.",
            },
            "question": {
                "type": "string",
                "description": "A concise, specific question for the developer.",
            },
        },
        "required": ["question"],
        "additionalProperties": False,
    },
}


@app.route("/mcp", methods=["POST"])
def mcp():
    data = request.get_json(silent=True) or {}
    method = data.get("method")
    params = data.get("params") or {}
    request_id = data.get("id")

    log.info("MCP IN: method=%s id=%s", method, request_id)
    log_json("MCP REQUEST:", data)

    if method == "notifications/initialized":
        return Response(status=202)

    if method == "initialize":
        result = {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": params.get("protocolVersion", "2025-11-25"),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": "runnerMCP",
                    "version": "1.0.0",
                },
            },
        }
        log.info("MCP initialized.")
        return jsonify(result)

    if method == "ping":
        return jsonify({"jsonrpc": "2.0", "id": request_id, "result": {}})

    if method == "tools/list":
        log.info("MCP tools/list -> Ask_Developer")
        return jsonify({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"tools": [ASK_DEVELOPER_TOOL]},
        })

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        log.info("MCP TOOL INVOCATION: %s", name)
        log_json("MCP TOOL ARGUMENTS:", arguments)

        if name != "Ask_Developer":
            message = f"Unknown tool: {name}"
            log.error(message)
            return jsonify({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": message}],
                    "isError": True,
                },
            })

        question = str(arguments.get("question", "")).strip()
        issue_number = arguments.get("issue_number")

        with STATE_LOCK:
            active_id = ACTIVE_TASK_ID
            task = TASKS.get(active_id) if active_id else None

        if not task:
            message = "There is no active task to attach this question to."
            is_error = True
            log.error("MCP Ask_Developer rejected: no active task.")
        elif not question:
            message = "The question cannot be empty."
            is_error = True
            log.error("MCP Ask_Developer rejected: empty question.")
        else:
            if issue_number is None:
                issue_number = task.get("issue_number")

            update_task(
                task["task_id"],
                status="question",
                question=question,
                question_issue_number=issue_number,
                question_created_at=utc_now(),
            )
            message = "Question stored. Stop work and wait for the developer."
            is_error = False
            log.warning(
                "QUESTION POSTED: task=%s issue=%s question=%s",
                task["task_id"], issue_number, question,
            )

        result = {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "content": [{"type": "text", "text": message}],
                "isError": is_error,
            },
        }
        log_json("MCP RESPONSE:", result)
        return jsonify(result)

    log.warning("Unknown MCP method: %s", method)
    return jsonify({
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {
            "code": -32601,
            "message": f"Method not found: {method}",
        },
    })


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    log.info("=" * 72)
    log.info("ANYTHING FACTORY RUNNER")
    log.info("=" * 72)
    log.info("HTTP API:  http://127.0.0.1:%s", PORT)
    log.info("MCP:       http://127.0.0.1:%s/mcp", PORT)
    log.info("MCP name:  runnerMCP")
    log.info("Agent API: %s/v1/responses", AGENT_BASE_URL)
    log.info("Agent model: %s", AGENT_MODEL)
    log.info("Default repo: %s", DEFAULT_REPO or "(must be supplied in POST /tasks)")
    log.info("Stuck after: %ss", STUCK_AFTER_SECONDS)
    log.info("Log level: %s", LOG_LEVEL)
    log.info("=" * 72)

    # Disable Flask's default access log because our own request logger is clearer.
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    app.run(host=HOST, port=PORT, debug=False, threaded=True)