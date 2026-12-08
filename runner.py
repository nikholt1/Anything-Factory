
import os
import json
import time
import uuid
import logging
import threading
import subprocess
from pathlib import Path
from datetime import datetime, timezone

import requests
from flask import Flask, request, jsonify


# ============================================================
# CONFIGURATION
# ============================================================

RUNNER_HOST = "127.0.0.1"
RUNNER_PORT = 4330

AGENT_API = "http://127.0.0.1:4322"
AGENT_RESPONSES = f"{AGENT_API}/v1/responses"

API_KEY = "local"
MODEL = "local-agent"

COPILOT_PATH = r"C:\nvm4w\nodejs\copilot.cmd"

# Copilot must have this MCP server configured.
RUNNER_MCP_URL = "http://127.0.0.1:4330/mcp"

STATE_FILE = Path(__file__).with_name("runner_state.json")

POLL_INTERVAL = 1
MAX_RUNTIME = 30 * 60

# The runner pushes completed branches, but never creates PRs.
PUSH_BRANCH_ON_DONE = True

# Refuse to start if the repository has uncommitted changes.
ALLOW_DIRTY_REPOSITORY = False

BASE_BRANCH = None  # Set to "main" or "master" if automatic detection fails.


# ============================================================
# LOGGING
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(threadName)s | %(message)s"
)

log = logging.getLogger("anything_factory_runner")

app = Flask(__name__)


# ============================================================
# GLOBAL STATE
# ============================================================

state_lock = threading.RLock()
task_lock = threading.Lock()

tasks = {}
active_task_id = None


def now():
    return datetime.now(timezone.utc).isoformat()


def save_state():
    with state_lock:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)

        temp_file = STATE_FILE.with_suffix(".tmp")

        temp_file.write_text(
            json.dumps(
                {
                    "updated_at": now(),
                    "tasks": tasks
                },
                indent=2,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

        os.replace(temp_file, STATE_FILE)


def load_state():
    global tasks

    if not STATE_FILE.exists():
        return

    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        tasks = data.get("tasks", {})

        # A runner restart cannot safely resume an old Copilot process.
        for task in tasks.values():
            if task.get("status") in (
                "queued",
                "preparing",
                "building"
            ):
                task["status"] = "stuck"
                task["result"] = (
                    "Runner restarted while the task was active. "
                    "Inspect the branch before retrying."
                )
                task["error"] = "Runner restarted."
                task["finished_at"] = now()

        save_state()

    except Exception:
        log.exception("Could not load runner state.")


def update_task(task_id, **changes):
    with state_lock:
        task = tasks[task_id]
        task.update(changes)
        task["updated_at"] = now()
        save_state()
        return dict(task)


def get_active_task():
    with state_lock:
        if active_task_id is None:
            return None

        task = tasks.get(active_task_id)

        return dict(task) if task else None


def public_task(task):
    result = dict(task)
    result.pop("prompt", None)
    return result


# ============================================================
# COMMAND EXECUTION
# ============================================================

def execute(command, cwd, timeout=120, check=True):
    log.info("COMMAND: %s", subprocess.list2cmdline(command))

    result = subprocess.run(
        command,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False
    )

    if result.stdout.strip():
        log.info("STDOUT:\n%s", result.stdout)

    if result.stderr.strip():
        log.info("STDERR:\n%s", result.stderr)

    if check and result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {subprocess.list2cmdline(command)}\n"
            f"{result.stderr}"
        )

    return result


def git(repo, *args, timeout=120, check=True):
    return execute(
        ["git", *args],
        cwd=repo,
        timeout=timeout,
        check=check
    )


# ============================================================
# GIT BRANCH PREPARATION
# ============================================================

def detect_base_branch(repo):
    if BASE_BRANCH:
        return BASE_BRANCH

    remote_head = git(
        repo,
        "symbolic-ref",
        "--quiet",
        "--short",
        "refs/remotes/origin/HEAD",
        check=False
    )

    if remote_head.returncode == 0:
        value = remote_head.stdout.strip()

        if value.startswith("origin/"):
            return value.replace("origin/", "", 1)

    for branch in ("main", "master"):
        local = git(
            repo,
            "show-ref",
            "--verify",
            f"refs/heads/{branch}",
            check=False
        )

        remote = git(
            repo,
            "show-ref",
            "--verify",
            f"refs/remotes/origin/{branch}",
            check=False
        )

        if local.returncode == 0 or remote.returncode == 0:
            return branch

    current = git(
        repo,
        "branch",
        "--show-current"
    ).stdout.strip()

    if current:
        return current

    raise RuntimeError("Could not determine base branch.")


def prepare_branch(repo_path, issue_number):
    repo = Path(repo_path).expanduser().resolve()

    if not repo.exists():
        raise RuntimeError(f"Repository does not exist: {repo}")

    root_result = git(
        repo,
        "rev-parse",
        "--show-toplevel"
    )

    repo = Path(root_result.stdout.strip()).resolve()

    status = git(
        repo,
        "status",
        "--porcelain"
    )

    if status.stdout.strip() and not ALLOW_DIRTY_REPOSITORY:
        raise RuntimeError(
            "Repository has uncommitted changes. "
            "Commit or clean them before starting the runner. "
            "The runner will not stash or discard user changes."
        )

    branch = f"issue-{issue_number}"

    remotes = git(repo, "remote", check=False)
    has_origin = "origin" in remotes.stdout.split()

    if has_origin:
        git(
            repo,
            "fetch",
            "origin",
            "--prune",
            timeout=180,
            check=False
        )

    local_branch = git(
        repo,
        "show-ref",
        "--verify",
        f"refs/heads/{branch}",
        check=False
    )

    remote_branch = git(
        repo,
        "show-ref",
        "--verify",
        f"refs/remotes/origin/{branch}",
        check=False
    )

    if local_branch.returncode == 0:
        log.info("Reusing existing local branch %s", branch)
        git(repo, "switch", branch)

    elif remote_branch.returncode == 0:
        log.info("Checking out existing remote branch %s", branch)
        git(repo, "switch", "-c", branch, f"origin/{branch}")

    else:
        base = detect_base_branch(repo)

        remote_base = git(
            repo,
            "show-ref",
            "--verify",
            f"refs/remotes/origin/{base}",
            check=False
        )

        if has_origin and remote_base.returncode == 0:
            git(repo, "switch", "-c", branch, f"origin/{base}")
        else:
            git(repo, "switch", "-c", branch, base)

        log.info("Created branch %s from %s", branch, base)

    current = git(
        repo,
        "branch",
        "--show-current"
    ).stdout.strip()

    if current != branch:
        raise RuntimeError(
            f"Expected branch {branch}, but current branch is {current}"
        )

    return str(repo), branch


# ============================================================
# MCP TOOL DEFINITIONS
# ============================================================

MCP_TOOLS = [
    {
        "name": "Done",
        "description": (
            "Report that the assigned task is implemented and relevant "
            "checks have been performed. Provide a summary."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "Summary of the changes and tests."
                }
            },
            "required": ["summary"],
            "additionalProperties": False
        }
    },
    {
        "name": "Ask_Question",
        "description": (
            "Ask the human for clarification instead of guessing. "
            "The agent should stop after calling this tool."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "The question for the human."
                }
            },
            "required": ["question"],
            "additionalProperties": False
        }
    }
]


# ============================================================
# AGENT PROMPT
# ============================================================

def create_agent_prompt(task):
    return f"""
You are the coding agent working for Anything Factory.

ISSUE:
#{task['issue_number']}

REPOSITORY:
{task['repo_path']}

BRANCH:
{task['branch']}

TASK SPECIFICATION:
{task['prompt']}


MANDATORY INSTRUCTIONS:

1. Read the repository instructions before making changes.
   Look for agent/agent.md, AGENTS.md, README files and other relevant
   project instructions.

2. Work only inside the specified repository.

3. Work only on the already checked-out branch:
   {task['branch']}

4. Do not create or switch branches.

5. Implement the requested task.

6. Run relevant tests and checks where practical.

7. Do NOT create a pull request.

8. Do NOT merge anything.

9. Do NOT push anything. The runner handles pushing after completion.

10. Never force-push or delete branches.

11. Never modify another repository.

12. If you need clarification, call the MCP tool:
    Ask_Question

    Ask one clear question and then stop.

13. When the task is implemented and your checks are complete,
    call the MCP tool:
    Done

    Include a concise summary of what you changed and which tests
    you ran.

14. Do not claim completion without actually implementing the task.

15. Use only the Anything Factory Runner MCP tools for reporting
    completion or asking questions.

The runner monitors your execution and will stop you after 30 minutes.
"""


# ============================================================
# START AGENT
# ============================================================

def start_agent(task):
    prompt = create_agent_prompt(task)

    payload = {
        "model": MODEL,

        "input": [
            {
                "type": "message",
                "role": "user",
                "content": prompt
            }
        ],

        # Remote MCP server exposed by this runner.
        # Your Agent bridge must forward this tool configuration to Copilot,
        # or Copilot must already have runnerMCP configured.
        "tools": [
            {
                "type": "mcp",
                "server_label": "anything_factory_runner",
                "server_url": RUNNER_MCP_URL,
                "require_approval": "never"
            }
        ],

        "metadata": {
            "task_id": task["task_id"],
            "issue_number": str(task["issue_number"]),
            "repo_path": task["repo_path"],
            "branch": task["branch"]
        }
    }

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }

    response = requests.post(
        AGENT_RESPONSES,
        headers=headers,
        json=payload,
        timeout=45
    )

    if response.status_code >= 400:
        raise RuntimeError(
            f"Agent API error {response.status_code}: {response.text}"
        )

    data = response.json()

    if not data.get("id"):
        raise RuntimeError(
            f"Agent did not return a response ID: {data}"
        )

    return data


# ============================================================
# AGENT STATUS / CANCELLATION
# ============================================================

def get_agent_status(response_id):
    response = requests.get(
        f"{AGENT_RESPONSES}/{response_id}",
        headers={
            "Authorization": f"Bearer {API_KEY}"
        },
        timeout=20
    )

    if response.status_code >= 400:
        raise RuntimeError(
            f"Agent status error {response.status_code}: {response.text}"
        )

    return response.json()


def cancel_agent(response_id):
    try:
        response = requests.post(
            f"{AGENT_RESPONSES}/{response_id}/cancel",
            headers={
                "Authorization": f"Bearer {API_KEY}",
                "Content-Type": "application/json"
            },
            json={},
            timeout=10
        )

        log.info(
            "Agent cancellation response: HTTP %s",
            response.status_code
        )

    except Exception:
        log.exception("Could not cancel agent.")


def extract_agent_output(data):
    if isinstance(data.get("output_text"), str):
        return data["output_text"]

    output = []

    for item in data.get("output", []) or []:
        if not isinstance(item, dict):
            continue

        if isinstance(item.get("text"), str):
            output.append(item["text"])

        for content in item.get("content", []) or []:
            if isinstance(content, dict):
                if isinstance(content.get("text"), str):
                    output.append(content["text"])

    return "\n".join(output).strip()


# ============================================================
# PUSH COMPLETED BRANCH
# ============================================================

def push_branch(repo_path, branch):
    if not PUSH_BRANCH_ON_DONE:
        return "Branch push disabled."

    repo = Path(repo_path)

    remotes = git(repo, "remote", check=False)

    if "origin" not in remotes.stdout.split():
        return "No origin remote configured. Branch remains local."

    git(
        repo,
        "push",
        "--set-upstream",
        "origin",
        branch,
        timeout=180
    )

    return f"Pushed branch {branch} to origin."


# ============================================================
# BACKGROUND WORKER
# ============================================================

def task_worker(task_id):
    global active_task_id

    agent_started = None
    response_id = None

    try:
        task = tasks[task_id]

        update_task(
            task_id,
            status="preparing",
            started_at=now()
        )

        # 1. Prepare repository and branch.
        repo_path, branch = prepare_branch(
            task["repo_path"],
            int(task["issue_number"])
        )

        update_task(
            task_id,
            repo_path=repo_path,
            branch=branch,
            status="building",
            branch_prepared_at=now()
        )

        # 2. Start the existing Agent API.
        task = dict(tasks[task_id])

        log.info("Starting agent for issue #%s", task["issue_number"])

        agent_response = start_agent(task)

        response_id = agent_response["id"]
        agent_started = time.monotonic()

        update_task(
            task_id,
            agent_response_id=response_id,
            agent_status=agent_response.get("status", "in_progress"),
            agent_started_at=now()
        )

        # 3. Poll every second.
        while True:
            current = dict(tasks[task_id])

            # MCP tool has already reported an outcome.
            if current["status"] == "waiting_for_you":
                update_task(
                    task_id,
                    agent_status="question_asked",
                    finished_at=now(),
                    runtime_seconds=round(
                        time.monotonic() - agent_started, 2
                    )
                )
                return

            if current["status"] == "stuck":
                return

            elapsed = time.monotonic() - agent_started

            # 4. Enforce the 30-minute limit.
            if elapsed >= MAX_RUNTIME:
                update_task(
                    task_id,
                    status="stuck",
                    result="Agent exceeded the 30-minute execution limit.",
                    error="Execution timed out after 1800 seconds.",
                    finished_at=now(),
                    runtime_seconds=round(elapsed, 2)
                )

                cancel_agent(response_id)
                return

            # 5. Poll the Agent API.
            try:
                data = get_agent_status(response_id)

            except Exception as exc:
                log.warning("Agent polling failed: %s", exc)
                update_task(
                    task_id,
                    last_poll_error=str(exc)
                )
                time.sleep(POLL_INTERVAL)
                continue

            agent_status = str(
                data.get("status", "unknown")
            ).lower()

            agent_output = extract_agent_output(data)

            update_task(
                task_id,
                agent_status=agent_status,
                agent_output=agent_output[-20000:],
                last_poll_at=now()
            )

            current = dict(tasks[task_id])

            # The MCP Done tool records done_requested.
            if current["status"] == "done_requested":
                if agent_status in (
                    "completed",
                    "complete",
                    "succeeded"
                ):
                    push_result = push_branch(
                        repo_path,
                        branch
                    )

                    update_task(
                        task_id,
                        status="done",
                        result=current.get("result"),
                        push_result=push_result,
                        finished_at=now(),
                        runtime_seconds=round(elapsed, 2)
                    )
                    return

                if agent_status in ("failed", "error", "cancelled", "canceled"):
                    update_task(
                        task_id,
                        status="stuck",
                        error="Agent failed after calling Done.",
                        finished_at=now(),
                        runtime_seconds=round(elapsed, 2)
                    )
                    return

            # If the agent stopped without calling either MCP tool,
            # do not trust a textual claim that it finished.
            elif agent_status in (
                "completed",
                "complete",
                "succeeded"
            ):
                update_task(
                    task_id,
                    status="stuck",
                    result=(
                        "Agent exited without calling Done or Ask_Question. "
                        "Human inspection is required."
                    ),
                    agent_output=agent_output[-20000:],
                    finished_at=now(),
                    runtime_seconds=round(elapsed, 2)
                )
                return

            elif agent_status in ("failed", "error"):
                update_task(
                    task_id,
                    status="stuck",
                    result="Agent execution failed.",
                    error=data.get("error") or agent_output or "Agent failed.",
                    finished_at=now(),
                    runtime_seconds=round(elapsed, 2)
                )
                return

            elif agent_status in ("cancelled", "canceled"):
                update_task(
                    task_id,
                    status="stuck",
                    result="Agent execution was cancelled.",
                    error="Agent was cancelled before reporting an outcome.",
                    finished_at=now(),
                    runtime_seconds=round(elapsed, 2)
                )
                return

            time.sleep(POLL_INTERVAL)

    except Exception as exc:
        log.exception("Task %s failed", task_id)

        update_task(
            task_id,
            status="stuck",
            result="Runner failed while preparing or monitoring the task.",
            error=str(exc),
            finished_at=now()
        )

    finally:
        global_task_release(task_id)


def global_task_release(task_id):
    global active_task_id

    with state_lock:
        if active_task_id == task_id:
            active_task_id = None

        save_state()

    if task_lock.locked():
        task_lock.release()


# ============================================================
# HTTP API FOR N8N
# ============================================================

@app.get("/health")
def health():
    return jsonify({
        "ok": True,
        "service": "anything_factory_runner",
        "agent_api": AGENT_API,
        "model": MODEL,
        "active_task_id": active_task_id,
        "mcp_url": RUNNER_MCP_URL
    })


@app.post("/tasks")
def create_task():
    global active_task_id

    body = request.get_json(silent=True) or {}

    issue_number = body.get("issue_number")
    repo_path = body.get("repo_path")

    prompt = (
        body.get("task")
        or body.get("prompt")
        or body.get("specification")
    )

    idempotency_key = body.get("idempotency_key")

    if issue_number is None or not repo_path or not prompt:
        return jsonify({
            "error": (
                "Required fields: issue_number, repo_path, task."
            )
        }), 400

    try:
        issue_number = int(issue_number)

        if issue_number <= 0:
            raise ValueError()

    except (TypeError, ValueError):
        return jsonify({
            "error": "issue_number must be a positive integer."
        }), 400

    prompt = str(prompt).strip()

    if not prompt:
        return jsonify({
            "error": "Task cannot be empty."
        }), 400

    # Prevent duplicate starts if n8n repeats its request.
    with state_lock:
        if idempotency_key:
            for existing in tasks.values():
                if existing.get("idempotency_key") == str(idempotency_key):
                    return jsonify({
                        "accepted": True,
                        "duplicate": True,
                        "task": public_task(existing)
                    }), 200

    # One task at a time.
    if not task_lock.acquire(blocking=False):
        return jsonify({
            "accepted": False,
            "error": "Runner is busy.",
            "active_task_id": active_task_id
        }), 409

    task_id = str(uuid.uuid4())

    task = {
        "task_id": task_id,
        "issue_number": issue_number,
        "repo_path": str(repo_path),
        "branch": f"issue-{issue_number}",
        "prompt": prompt,
        "idempotency_key": (
            str(idempotency_key) if idempotency_key else None
        ),
        "status": "queued",
        "result": None,
        "question": None,
        "error": None,
        "agent_response_id": None,
        "agent_status": None,
        "agent_output": "",
        "created_at": now(),
        "updated_at": now(),
        "started_at": None,
        "finished_at": None
    }

    with state_lock:
        tasks[task_id] = task
        active_task_id = task_id
        save_state()

    thread = threading.Thread(
        target=task_worker,
        args=(task_id,),
        name=f"runner-task-{issue_number}",
        daemon=True
    )

    thread.start()

    return jsonify({
        "accepted": True,
        "task_id": task_id,
        "status": "queued",
        "branch": f"issue-{issue_number}",
        "message": "Task accepted. Runner is starting the agent."
    }), 202


@app.get("/tasks")
def list_tasks():
    with state_lock:
        ordered = sorted(
            tasks.values(),
            key=lambda item: item.get("created_at", ""),
            reverse=True
        )

        return jsonify({
            "tasks": [
                public_task(task)
                for task in ordered
            ]
        })


@app.get("/status")
def status_all():
    return list_tasks()


@app.get("/tasks/<task_id>")
def get_task(task_id):
    with state_lock:
        task = tasks.get(task_id)

        if not task:
            return jsonify({
                "error": "Task not found."
            }), 404

        return jsonify({
            "task": public_task(task)
        })


@app.get("/status/<task_id>")
def get_status(task_id):
    return get_task(task_id)


# ============================================================
# MCP SERVER
# ============================================================

def mcp_text(message, is_error=False):
    return {
        "content": [
            {
                "type": "text",
                "text": message
            }
        ],
        "isError": is_error
    }


def handle_mcp(message):
    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": params.get(
                    "protocolVersion",
                    "2025-03-26"
                ),
                "capabilities": {
                    "tools": {}
                },
                "serverInfo": {
                    "name": "anything_factory_runner",
                    "version": "1.0.0"
                }
            }
        }

    if method == "ping":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {}
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "tools": MCP_TOOLS
            }
        }

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}

        active = get_active_task()

        if not active:
            result = mcp_text(
                "There is no active task.",
                True
            )

        elif name == "Done":
            summary = str(
                arguments.get("summary", "")
            ).strip()

            if not summary:
                result = mcp_text(
                    "The summary argument is required.",
                    True
                )

            else:
                update_task(
                    active["task_id"],
                    status="done_requested",
                    result=summary,
                    completed_by="MCP Done",
                    done_requested_at=now()
                )

                log.info(
                    "Agent called Done for task %s",
                    active["task_id"]
                )

                result = mcp_text(
                    "Done received. The runner has stored your summary. "
                    "Stop working now."
                )

        elif name == "Ask_Question":
            question = str(
                arguments.get("question", "")
            ).strip()

            if not question:
                result = mcp_text(
                    "The question argument is required.",
                    True
                )

            else:
                update_task(
                    active["task_id"],
                    status="waiting_for_you",
                    question=question,
                    result="Agent is waiting for human clarification.",
                    question_at=now()
                )

                log.info(
                    "Agent asked a question for task %s",
                    active["task_id"]
                )

                result = mcp_text(
                    "Question stored. Stop working now. "
                    "The runner will report it to n8n."
                )

        else:
            result = mcp_text(
                f"Unknown tool: {name}",
                True
            )

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": result
        }

    if method and method.startswith("notifications/"):
        return None

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {
            "code": -32601,
            "message": f"Unknown method: {method}"
        }
    }


@app.route("/mcp", methods=["GET", "POST"])
def mcp_endpoint():
    if request.method == "GET":
        return jsonify({
            "name": "anything_factory_runner",
            "tools": [
                "Done",
                "Ask_Question"
            ]
        })

    message = request.get_json(silent=True)

    if not isinstance(message, dict):
        return jsonify({
            "jsonrpc": "2.0",
            "id": None,
            "error": {
                "code": -32700,
                "message": "Invalid JSON-RPC request."
            }
        }), 400

    response = handle_mcp(message)

    if response is None:
        return "", 202

    return jsonify(response)


# ============================================================
# STARTUP
# ============================================================

load_state()


if __name__ == "__main__":
    log.info("Starting Anything Factory Runner")
    log.info("Runner API: http://%s:%s", RUNNER_HOST, RUNNER_PORT)
    log.info("Runner MCP: %s", RUNNER_MCP_URL)
    log.info("Agent API: %s", AGENT_API)
    log.info("Model: %s", MODEL)
    log.info("Copilot: %s", COPILOT_PATH)
    log.info("State file: %s", STATE_FILE)

    app.run(
        host=RUNNER_HOST,
        port=RUNNER_PORT,
        threaded=True,
        use_reloader=False
    )
