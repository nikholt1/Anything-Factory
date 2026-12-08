
from flask import Flask, request, jsonify
from werkzeug.serving import make_server

import uuid
import time
import json
import threading
import subprocess
import asyncio
import logging
import os

from datetime import datetime, timezone

from prompt_toolkit import Application
from prompt_toolkit.layout import Layout
from prompt_toolkit.layout.containers import HSplit, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.widgets import TextArea, Frame
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.styles import Style


app = Flask(__name__)

# ======================================================
# CONFIGURATION
# ======================================================

API_KEY = "local"
MODEL = "local-agent"

COPILOT_PATH = r"C:\nvm4w\nodejs\copilot.cmd"

# The Runner owns the MCP server.
RUNNER_MCP_URL = "http://127.0.0.1:4330/mcp"

# The Runner enforces the actual 30-minute task limit.
# This is only an additional safety timeout.
COPILOT_TIMEOUT = 3600

API_HOST = "0.0.0.0"
API_PORT = 4322

# ======================================================
# TERMINAL UI STATE
# ======================================================

UI_LOOP = None
UI_QUEUE = None
UI_APPLICATION = None

OUTPUT_AREA = None
INPUT_AREA = None

UI_MAX_LINES = 3000

# ======================================================
# SERVER STATE
# ======================================================

SERVER = None
SERVER_THREAD = None

SHUTDOWN_REQUESTED = threading.Event()

# ======================================================
# JOB STATE
# ======================================================

JOBS = {}

JOBS_LOCK = threading.RLock()

# ======================================================
# LOGGING
# ======================================================

def emit(message=""):

    message = str(message)

    if UI_LOOP is not None and UI_QUEUE is not None:

        try:
            UI_LOOP.call_soon_threadsafe(
                UI_QUEUE.put_nowait,
                message
            )
            return

        except Exception:
            pass

    print(message, flush=True)


def log(message=""):
    emit(message)


def log_json(value):

    emit(json.dumps(
        value,
        indent=2,
        ensure_ascii=False
    ))


# ======================================================
# AUTHENTICATION
# ======================================================

@app.before_request
def authenticate():

    key = request.headers.get("Authorization", "")

    if key != f"Bearer {API_KEY}":

        return jsonify({
            "error": "Invalid API key"
        }), 401


# ======================================================
# GENERAL HELPERS
# ======================================================

def utc_now():

    return datetime.now(
        timezone.utc
    ).isoformat()


def normalize_prompt(prompt):

    if not isinstance(prompt, str):
        return ""

    return prompt.strip()


def extract_user_prompt(incoming):

    if isinstance(incoming, str):
        return normalize_prompt(incoming)

    if isinstance(incoming, dict):
        incoming = [incoming]

    if not isinstance(incoming, list):
        return ""

    parts = []

    for item in incoming:

        if not isinstance(item, dict):
            continue

        if item.get("type") == "message":

            content = item.get("content", "")

            if isinstance(content, str):
                parts.append(content)

            elif isinstance(content, list):

                for part in content:

                    if not isinstance(part, dict):
                        continue

                    if part.get("type") in (
                        "input_text",
                        "text"
                    ):

                        text = part.get("text", "")

                        if text:
                            parts.append(text)

        elif item.get("type") == "input_text":

            text = item.get("text", "")

            if text:
                parts.append(text)

    return normalize_prompt("\n".join(parts))


def get_job(job_id):

    with JOBS_LOCK:
        return JOBS.get(job_id)


def update_job(job_id, **updates):

    with JOBS_LOCK:

        job = JOBS.get(job_id)

        if not job:
            return False

        job.update(updates)
        job["updated_at"] = utc_now()

        return True


# ======================================================
# JOB RESPONSE FORMATTING
# ======================================================

def format_job(job):

    return {
        "id": job["id"],
        "object": "response",
        "model": MODEL,

        "status": job["status"],

        "created_at": job["created_at"],
        "updated_at": job["updated_at"],

        "metadata": job["metadata"],

        "output": job.get("output"),
        "error": job.get("error"),

        "exit_code": job.get("exit_code"),

        "started_at": job.get("started_at"),
        "completed_at": job.get("completed_at"),

        "cancel_requested": job.get(
            "cancel_requested",
            False
        )
    }


# ======================================================
# PROCESS TERMINATION
# ======================================================

def terminate_process_tree(process):

    if process is None:
        return

    if process.poll() is not None:
        return

    log(
        f"Terminating process tree. PID: {process.pid}"
    )

    try:

        subprocess.run(
            [
                "taskkill",
                "/PID", str(process.pid),
                "/T",
                "/F"
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=False
        )

    except Exception as exc:

        log(f"Taskkill error: {exc}")

        try:
            process.kill()
        except Exception:
            pass

    try:
        process.wait(timeout=10)

    except subprocess.TimeoutExpired:

        try:
            process.kill()
        except Exception:
            pass


# ======================================================
# BUILD COPILOT PROMPT
# ======================================================

def build_agent_prompt(job):

    original_prompt = job["prompt"]
    metadata = job.get("metadata", {})

    issue_number = metadata.get("issue_number")
    branch = metadata.get("branch")
    repo_path = metadata.get("repo_path")

    prompt = f"""
You are the coding agent for Anything Factory.

You have been assigned a task by the Python Runner.

==================================================
TASK INFORMATION
==================================================

Issue number: {issue_number}
Branch: {branch}
Repository: {repo_path}

==================================================
TASK SPECIFICATION
==================================================

{original_prompt}

==================================================
IMPORTANT EXECUTION RULES
==================================================

1. Work only inside the repository provided to you.

2. Work only on the branch that the Runner has prepared.
   Do not create another branch.
   Do not switch branches.

3. Read the repository instructions before making changes.
   In particular, read agent/agent.md if it exists.

4. Do not make a pull request.
   The Runner and n8n handle the factory workflow.

5. Do not merge anything into main.

6. Do not force-push.

7. Do not modify unrelated files.

8. Inspect the existing code before changing it.

9. Write and run relevant tests where possible.

10. Do not claim that tests passed unless you actually ran them.

==================================================
RUNNER MCP
==================================================

You have access to the Runner MCP server named:

runnerMCP

It provides exactly two tools:

Done
Ask_Question

Use these tools to communicate the outcome of your work.

WHEN YOU HAVE COMPLETED THE TASK:

Call Done.

Provide a concise summary of:
- What you implemented.
- Which important files you changed.
- Which tests you ran.
- Whether the tests passed.
- Any remaining limitations.

Do not call Done before the implementation and relevant checks are finished.

WHEN YOU NEED HUMAN INPUT:

Call Ask_Question.

Explain:
- What is unclear.
- Why you cannot safely proceed without clarification.
- Exactly what the human needs to answer.

Do not guess when an important requirement is ambiguous.

After calling Ask_Question, stop working.

==================================================
IMPORTANT
==================================================

The Runner manages the task state and records your result.

Do not attempt to communicate with n8n directly.

Do not use any old n8n MCP tools.

Do not create a pull request.

Your final action must be either:
- Done
- Ask_Question

Start by inspecting the repository and its instructions.
"""

    return prompt.strip()


# ======================================================
# RUN COPILOT CLI
# ======================================================

def run_copilot(job_id):

    job = get_job(job_id)

    if not job:
        raise RuntimeError("Job no longer exists.")

    prompt = build_agent_prompt(job)

    log("")
    log("==========================================")
    log("STARTING COPILOT")
    log("==========================================")

    log(f"Job ID: {job_id}")
    log(f"Model: {MODEL}")
    log(f"Runner MCP: {RUNNER_MCP_URL}")
    log(f"Repository: {job['metadata'].get('repo_path')}")
    log(f"Branch: {job['metadata'].get('branch')}")

    log("")
    log("========== COPILOT PROMPT ==========")
    log(prompt)
    log("====================================")

    repo_path = job["metadata"].get("repo_path")

    if not repo_path:
        raise RuntimeError("Missing repo_path in metadata.")

    if not os.path.isdir(repo_path):
        raise RuntimeError(
            f"Repository directory does not exist: {repo_path}"
        )

    # Copilot CLI uses the MCP server already registered
    # with the local Copilot installation.
    #
    # Register it once with:
    # copilot mcp add runnerMCP http://127.0.0.1:4330/mcp

    command = subprocess.list2cmdline([

        COPILOT_PATH,

        "-p",
        prompt,

        "-s",

        # Runner MCP
        "--allow-tool=runnerMCP",

        # Git operations
        "--allow-tool=shell(git:*)",

        # GitHub CLI, if needed for inspection
        "--allow-tool=shell(gh:*)",

        # File operations
        "--allow-tool=read",
        "--allow-tool=write"

    ])

    log("")
    log("========== PROCESS COMMAND ==========")
    log(command)
    log("=====================================")

    process = subprocess.Popen(

        command,

        cwd=repo_path,

        shell=True,

        stdin=subprocess.DEVNULL,

        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,

        text=True,
        encoding="utf-8",
        errors="replace",

        bufsize=1
    )

    # Store process reference so the Runner can cancel it.
    update_job(
        job_id,
        process=process,
        pid=process.pid
    )

    log(f"Copilot started. PID: {process.pid}")

    output_lines = []

    output_lock = threading.Lock()

    def read_output():

        try:

            for line in process.stdout:

                with output_lock:
                    output_lines.append(line)

                emit(line.rstrip("\r\n"))

        except Exception as exc:

            emit(f"Output reader error: {exc}")

    reader = threading.Thread(
        target=read_output,
        daemon=True
    )

    reader.start()

    start_time = time.time()

    try:

        while process.poll() is None:

            current_job = get_job(job_id)

            if not current_job:
                terminate_process_tree(process)
                raise RuntimeError("Job disappeared.")

            if current_job.get("cancel_requested"):

                terminate_process_tree(process)

                raise RuntimeError(
                    "Copilot was cancelled by the Runner."
                )

            if (
                COPILOT_TIMEOUT > 0
                and time.time() - start_time > COPILOT_TIMEOUT
            ):

                terminate_process_tree(process)

                raise RuntimeError(
                    "Copilot exceeded its local safety timeout."
                )

            time.sleep(0.25)

    finally:

        reader.join(timeout=10)

        update_job(
            job_id,
            process=None
        )

    output = "".join(output_lines).strip()

    return_code = process.returncode

    log("")
    log("========== COPILOT EXITED ==========")
    log(f"Return code: {return_code}")
    log("====================================")

    if return_code != 0:

        raise RuntimeError(
            output or f"Copilot exited with code {return_code}"
        )

    if not output:

        raise RuntimeError(
            "Copilot returned an empty response."
        )

    return output, return_code


# ======================================================
# BACKGROUND JOB WORKER
# ======================================================

def job_worker(job_id):

    log("")
    log("==========================================")
    log("BACKGROUND JOB STARTED")
    log(f"Job ID: {job_id}")
    log("==========================================")

    update_job(
        job_id,
        status="in_progress",
        started_at=utc_now()
    )

    try:

        output, exit_code = run_copilot(job_id)

        job = get_job(job_id)

        if not job:
            return

        if job.get("cancel_requested"):

            update_job(
                job_id,
                status="cancelled",
                output=output,
                exit_code=exit_code,
                completed_at=utc_now()
            )

            return

        update_job(
            job_id,
            status="completed",
            output=output,
            exit_code=exit_code,
            completed_at=utc_now()
        )

        log("")
        log("========== JOB COMPLETED ==========")
        log(f"Job ID: {job_id}")
        log("===================================")

    except Exception as exc:

        job = get_job(job_id)

        if job and job.get("cancel_requested"):

            update_job(
                job_id,
                status="cancelled",
                error=str(exc),
                completed_at=utc_now()
            )

            log(f"Job cancelled: {job_id}")

        else:

            update_job(
                job_id,
                status="failed",
                error=str(exc),
                completed_at=utc_now()
            )

            log("")
            log("========== JOB FAILED ==========")
            log(f"Job ID: {job_id}")
            log(str(exc))
            log("================================")

    finally:

        update_job(
            job_id,
            process=None
        )

        log(f"Background job finished: {job_id}")


# ======================================================
# START NEW JOB
# ======================================================

def start_job(prompt, metadata):

    prompt = normalize_prompt(prompt)

    if not prompt:
        raise ValueError("The task prompt is empty.")

    if not isinstance(metadata, dict):
        metadata = {}

    job_id = f"resp_{uuid.uuid4().hex}"

    job = {
        "id": job_id,

        "status": "queued",

        "prompt": prompt,
        "metadata": metadata,

        "created_at": utc_now(),
        "updated_at": utc_now(),

        "started_at": None,
        "completed_at": None,

        "output": None,
        "error": None,

        "exit_code": None,

        "cancel_requested": False,

        "process": None,
        "pid": None,

        "thread": None
    }

    with JOBS_LOCK:

        JOBS[job_id] = job

    thread = threading.Thread(
        target=job_worker,
        args=(job_id,),
        daemon=True
    )

    with JOBS_LOCK:
        job["thread"] = thread

    thread.start()

    log("")
    log("========== NEW JOB ACCEPTED ==========")
    log(f"Job ID: {job_id}")
    log(f"Issue: {metadata.get('issue_number')}")
    log(f"Branch: {metadata.get('branch')}")
    log("======================================")

    return job_id


# ======================================================
# HEALTH ENDPOINT
# ======================================================

@app.route("/health", methods=["GET"])
def health():

    with JOBS_LOCK:

        active_jobs = [
            job["id"]
            for job in JOBS.values()
            if job["status"] in (
                "queued",
                "in_progress"
            )
        ]

    return jsonify({
        "status": "ok",
        "service": "anything-factory-agent",
        "model": MODEL,
        "active_jobs": active_jobs,
        "runner_mcp": RUNNER_MCP_URL
    })


# ======================================================
# MODEL ENDPOINT
# ======================================================

@app.route("/v1/models", methods=["GET"])
def models():

    return jsonify({
        "object": "list",
        "data": [{
            "id": MODEL,
            "object": "model",
            "created": int(time.time()),
            "owned_by": "local"
        }]
    })


# ======================================================
# CREATE RESPONSE / START AGENT
# ======================================================

@app.route("/v1/responses", methods=["POST"])
def responses():

    data = request.get_json(silent=True) or {}

    log("")
    log("========== INCOMING RUNNER REQUEST ==========")
    log_json(data)
    log("=============================================")

    if data.get("model") and data["model"] != MODEL:

        return jsonify({
            "error": f"Unsupported model: {data['model']}"
        }), 400

    prompt = extract_user_prompt(
        data.get("input", [])
    )

    # Also support direct prompt/task fields.
    if not prompt:
        prompt = normalize_prompt(
            data.get("prompt") or data.get("task") or ""
        )

    if not prompt:

        return jsonify({
            "error": "No task prompt was provided."
        }), 400

    metadata = data.get("metadata") or {}

    if not isinstance(metadata, dict):
        metadata = {}

    # The Runner may send repo details in metadata.
    # Preserve the entire metadata object.

    try:

        job_id = start_job(
            prompt,
            metadata
        )

    except Exception as exc:

        return jsonify({
            "error": str(exc)
        }), 500

    job = get_job(job_id)

    response = format_job(job)

    response["status"] = "in_progress"

    return jsonify(response), 202


# ======================================================
# GET RESPONSE STATUS
# ======================================================

@app.route("/v1/responses/<job_id>", methods=["GET"])
def get_response(job_id):

    job = get_job(job_id)

    if not job:

        return jsonify({
            "error": "Response not found.",
            "id": job_id
        }), 404

    return jsonify(
        format_job(job)
    )


# ======================================================
# CANCEL RESPONSE
# ======================================================

@app.route(
    "/v1/responses/<job_id>/cancel",
    methods=["POST"]
)
def cancel_response(job_id):

    job = get_job(job_id)

    if not job:

        return jsonify({
            "error": "Response not found.",
            "id": job_id
        }), 404

    if job["status"] in (
        "completed",
        "failed",
        "cancelled"
    ):

        return jsonify(
            format_job(job)
        )

    update_job(
        job_id,
        cancel_requested=True
    )

    job = get_job(job_id)

    process = job.get("process")

    if process is not None:

        terminate_process_tree(process)

    update_job(
        job_id,
        status="cancelled",
        completed_at=utc_now(),
        process=None
    )

    log("")
    log("========== JOB CANCELLED ==========")
    log(f"Job ID: {job_id}")
    log("===================================")

    return jsonify(
        format_job(get_job(job_id))
    )


# ======================================================
# LIST JOBS
# ======================================================

@app.route("/jobs", methods=["GET"])
def list_jobs():

    with JOBS_LOCK:

        jobs = [
            format_job(job)
            for job in JOBS.values()
        ]

    return jsonify({
        "jobs": jobs,
        "count": len(jobs)
    })


# ======================================================
# TERMINAL UI COMMANDS
# ======================================================

def stop_all_jobs():

    log("Stopping all active Copilot jobs...")

    with JOBS_LOCK:

        active_jobs = [
            job
            for job in JOBS.values()
            if job["status"] in (
                "queued",
                "in_progress"
            )
        ]

    for job in active_jobs:

        job_id = job["id"]

        update_job(
            job_id,
            cancel_requested=True
        )

        process = job.get("process")

        if process is not None:
            terminate_process_tree(process)

        update_job(
            job_id,
            status="cancelled",
            completed_at=utc_now(),
            process=None
        )


def shutdown_application():

    if SHUTDOWN_REQUESTED.is_set():
        return

    SHUTDOWN_REQUESTED.set()

    log("")
    log("==========================================")
    log("APPLICATION SHUTDOWN REQUESTED")
    log("==========================================")

    stop_all_jobs()

    if SERVER is not None:

        threading.Thread(
            target=SERVER.shutdown,
            daemon=True
        ).start()

    log("Shutting down terminal...")


# ======================================================
# TERMINAL UI
# ======================================================

def create_terminal_ui():

    global UI_APPLICATION
    global OUTPUT_AREA
    global INPUT_AREA

    output_area = TextArea(
        text="Anything Factory Agent API ready.\n",
        read_only=False,
        scrollbar=True,
        focusable=False,
        wrap_lines=True
    )

    input_area = TextArea(
        height=1,
        prompt="› ",
        multiline=False,
        wrap_lines=False
    )

    OUTPUT_AREA = output_area
    INPUT_AREA = input_area

    bindings = KeyBindings()

    @bindings.add("enter")
    def submit_command(event):

        command = input_area.text.strip()

        input_area.text = ""

        if not command:
            return

        if command.lower() == "/stop":

            stop_all_jobs()

        elif command.lower() in (
            "/exit",
            "/quit"
        ):

            shutdown_application()
            event.app.exit()

        elif command.lower() == "/jobs":

            with JOBS_LOCK:
                jobs = list(JOBS.values())

            for job in jobs:

                emit(
                    f"{job['id']} | {job['status']} | "
                    f"Issue {job['metadata'].get('issue_number')}"
                )

        else:

            emit("")
            emit(f"Unknown command: {command}")
            emit("Commands: /jobs, /stop, /exit")

    @bindings.add("c-c", eager=True)
    def ctrl_c(event):

        shutdown_application()
        event.app.exit()

    @bindings.add("escape", eager=True)
    def escape(event):

        shutdown_application()
        event.app.exit()

    root = HSplit([

        Window(
            FormattedTextControl(
                " ANYTHING FACTORY AGENT API "
            ),
            height=1,
            style="class:header"
        ),

        Frame(
            output_area,
            title="Live Copilot output"
        ),

        Frame(
            input_area,
            title="Commands: /jobs | /stop | /exit | Esc"
        )

    ])

    style = Style.from_dict({
        "header": "bg:#1f2937 #ffffff bold",
        "frame.border": "#64748b",
        "frame.label": "#38bdf8 bold"
    })

    application = Application(
        layout=Layout(
            root,
            focused_element=input_area
        ),
        key_bindings=bindings,
        style=style,
        full_screen=True,
        mouse_support=True
    )

    UI_APPLICATION = application

    return application


# ======================================================
# UI OUTPUT QUEUE
# ======================================================

async def consume_ui_queue():

    while True:

        message = await UI_QUEUE.get()

        if OUTPUT_AREA is None:
            continue

        current = OUTPUT_AREA.text

        lines = (
            current + message + "\n"
        ).splitlines()

        if len(lines) > UI_MAX_LINES:
            lines = lines[-UI_MAX_LINES:]

        OUTPUT_AREA.text = "\n".join(lines) + "\n"

        OUTPUT_AREA.buffer.cursor_position = len(
            OUTPUT_AREA.text
        )

        if UI_APPLICATION:
            UI_APPLICATION.invalidate()


# ======================================================
# RUN TERMINAL UI
# ======================================================

async def run_terminal_ui():

    global UI_LOOP
    global UI_QUEUE

    UI_LOOP = asyncio.get_running_loop()
    UI_QUEUE = asyncio.Queue()

    application = create_terminal_ui()

    consumer = asyncio.create_task(
        consume_ui_queue()
    )

    try:

        await application.run_async()

    finally:

        consumer.cancel()

        try:
            await consumer
        except asyncio.CancelledError:
            pass


# ======================================================
# START FLASK SERVER
# ======================================================

def start_flask_server():

    global SERVER
    global SERVER_THREAD

    logging.getLogger("werkzeug").setLevel(
        logging.ERROR
    )

    SERVER = make_server(
        API_HOST,
        API_PORT,
        app,
        threaded=True
    )

    SERVER_THREAD = threading.Thread(
        target=SERVER.serve_forever,
        daemon=True
    )

    SERVER_THREAD.start()


# ======================================================
# APPLICATION ENTRY POINT
# ======================================================

if __name__ == "__main__":

    print("==========================================")
    print("       ANYTHING FACTORY AGENT API")
    print("==========================================")

    print(f"API:       http://127.0.0.1:{API_PORT}")
    print("Responses: http://127.0.0.1:4322/v1/responses")

    print(f"Runner MCP: {RUNNER_MCP_URL}")

    print(f"Copilot:   {COPILOT_PATH}")
    print(f"Model:     {MODEL}")

    print("")
    print("Starting Flask server...")
    print("==========================================")

    try:

        start_flask_server()

        print("Flask server started.")
        print("Starting interactive terminal...")

        asyncio.run(
            run_terminal_ui()
        )

    except KeyboardInterrupt:

        shutdown_application()

    finally:

        if not SHUTDOWN_REQUESTED.is_set():
            shutdown_application()

        if SERVER is not None:
            SERVER.server_close()

        if SERVER_THREAD is not None:
            SERVER_THREAD.join(timeout=5)

        log("")
        log("Anything Factory Agent API has shut down.")
