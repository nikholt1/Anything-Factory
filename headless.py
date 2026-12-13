
import os
import sys
import re
import uuid
import time
import json
import signal
import shutil
import threading
import subprocess
import logging
import urllib.request
import urllib.error

from collections import deque
from pathlib import Path

from flask import Flask, request, jsonify, Response
from werkzeug.serving import make_server


# ============================================================
# CONFIGURATION
# ============================================================

API_KEY = "local"
MODEL = "local-agent"

HOST = "0.0.0.0"
PORT = 4322

MCP_URL = f"http://127.0.0.1:{PORT}/mcp"

# Allow Copilot to run longer than the 30-minute notification limit.
COPILOT_TIMEOUT = 7200

MCP_TIMEOUT_SECONDS = 120
RESPONSES_POLL_INTERVAL = 0.25

AGENT_MAX_RUNTIME = 30 * 60
AGENT_TIMEOUT_LABEL = "Timed Out"

N8N_TIMEOUT_WEBHOOK = (
    "http://127.0.0.1:5678/webhook/"
    "91e6b54a-3370-4e14-9027-7435c0737d35"
)

AGENT_MONITOR_INTERVAL = 5

IS_WINDOWS = os.name == "nt"
IS_LINUX = sys.platform.startswith("linux")

app = Flask(__name__)


# ============================================================
# GLOBAL STATE
# ============================================================

# Terminal
PRINT_LOCK = threading.Lock()
SHUTDOWN_REQUESTED = threading.Event()

# Flask server
SERVER = None
SERVER_THREAD = None

# Copilot
COPILOT_PATH = None
AGENT_PROCESS = None
AGENT_THREAD = None

AGENT_RUNNING = False
AGENT_STOP_REQUESTED = False

AGENT_RESULT = None
AGENT_ERROR = None
AGENT_DONE = threading.Event()

AGENT_LOCK = threading.Lock()
AGENT_PROCESS_LOCK = threading.Lock()
WORKFLOW_LOCK = threading.Lock()

# Current assignment
CURRENT_AGENT_PROMPT = ""
CURRENT_ISSUE_NUMBER = None

# Runtime tracking
AGENT_START_TIME = None
AGENT_START_MONOTONIC = None
AGENT_TIMEOUT_TRIGGERED = False

# n8n tools
N8N_TOOLS = []
N8N_TOOL_DEFINITIONS = []

# MCP queue
MCP_PENDING = deque()
MCP_CALLS = {}

MCP_LOCK = threading.Lock()
MCP_QUEUE_EVENT = threading.Event()


# ============================================================
# TERMINAL OUTPUT
# ============================================================

def log(message=""):
    """Print safely from any thread."""

    with PRINT_LOCK:
        print(str(message), flush=True)


def log_json(value):
    log(json.dumps(value, indent=2, ensure_ascii=False))


def section(title):
    log("")
    log("=" * 60)
    log(title)
    log("=" * 60)


# ============================================================
# PLATFORM
# ============================================================

def platform_name():

    if IS_WINDOWS:
        return "Windows"

    if IS_LINUX:
        return "Linux"

    return sys.platform


# ============================================================
# FIND COPILOT CLI
# ============================================================

def find_copilot():

    executable = shutil.which("copilot")

    if executable:
        return executable

    if IS_WINDOWS:

        candidates = [
            Path(os.environ.get("APPDATA", "")) / "npm" / "copilot.cmd",
            Path(os.environ.get("LOCALAPPDATA", "")) /
            "Programs" / "copilot" / "copilot.exe",
            Path(r"C:\nvm4w\nodejs\copilot.cmd"),
        ]

    elif IS_LINUX:

        home = Path.home()

        candidates = [
            home / ".local" / "bin" / "copilot",
            home / ".npm-global" / "bin" / "copilot",
            home / ".nvm" / "versions" / "node" /
            "current" / "bin" / "copilot",
            Path("/usr/local/bin/copilot"),
            Path("/usr/bin/copilot"),
        ]

    else:
        candidates = []

    for candidate in candidates:

        if candidate.is_file():
            return str(candidate)

    return None


COPILOT_PATH = find_copilot()


# ============================================================
# PROMPT HELPERS
# ============================================================

def normalize_prompt(prompt):

    if not isinstance(prompt, str):
        return ""

    return " ".join(prompt.split())


def extract_issue_number(prompt):

    if not isinstance(prompt, str):
        return None

    patterns = [
        r'\bissueNumber\s*[:=]\s*#?(\d+)\b',
        r'\bissue\s*#\s*(\d+)\b',
        r'\bissue\s+(\d+)\b',
        r'\bgithub\s+issue\s*#?\s*(\d+)\b',
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            prompt,
            re.IGNORECASE
        )

        if match:
            return match.group(1)

    match = re.search(r'#(\d+)\b', prompt)

    if match:
        return match.group(1)

    return None


def extract_user_prompt(incoming):

    if isinstance(incoming, dict):
        incoming = [incoming]

    for item in incoming:

        if not isinstance(item, dict):
            continue

        if item.get("type") != "message":
            continue

        if item.get("role") != "user":
            continue

        content = item.get("content", "")

        if isinstance(content, str):
            return normalize_prompt(content)

        if isinstance(content, list):

            parts = []

            for part in content:

                if not isinstance(part, dict):
                    continue

                if part.get("type") in ("input_text", "text"):

                    value = part.get("text", "")

                    if value:
                        parts.append(value)

            return normalize_prompt(" ".join(parts))

    return ""


# ============================================================
# AUTHENTICATION
# ============================================================

@app.before_request
def authenticate():

    if request.path == "/mcp":
        return None

    key = request.headers.get("Authorization", "")

    if key != f"Bearer {API_KEY}":

        return jsonify({
            "error": "Invalid API key"
        }), 401


# ============================================================
# N8N TOOL REGISTRATION
# ============================================================

def extract_tool_name(tool):

    name = tool.get("name")

    if not name and isinstance(tool.get("function"), dict):
        name = tool["function"].get("name")

    return name


def save_n8n_tools(supplied_tools):

    global N8N_TOOLS
    global N8N_TOOL_DEFINITIONS

    if not isinstance(supplied_tools, list):
        raise ValueError("n8n tools must be a list.")

    definitions = []
    names = []

    for tool in supplied_tools:

        if not isinstance(tool, dict):
            continue

        name = extract_tool_name(tool)

        if not name:
            continue

        definitions.append(tool)
        names.append(name)

    N8N_TOOL_DEFINITIONS = definitions
    N8N_TOOLS = names

    section("N8N TOOLS RECEIVED")

    log(f"Registered tools: {len(names)}")

    for name in names:
        log(f"  - {name}")

    return len(names)


# ============================================================
# MCP TOOL DEFINITIONS
# ============================================================

MCP_TOOL_DEFINITIONS = [

    {
        "name": "Search_Graph_Rag",
        "description": (
            "Search the Anything Factory Graph RAG database "
            "for information relevant to a task or repository."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": True
        }
    },

    {
        "name": "Set_In_Progress",
        "description": (
            "Set a GitHub issue status to In Progress "
            "when work begins."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "issueNumber": {
                    "type": "integer",
                    "description": "GitHub issue number."
                }
            },
            "required": ["issueNumber"],
            "additionalProperties": False
        }
    },

    {
        "name": "Set_Done",
        "description": (
            "Set a GitHub issue status to On PR after "
            "implementation, testing, committing, pushing "
            "and creating a pull request."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "issueNumber": {
                    "type": "integer",
                    "description": "GitHub issue number."
                }
            },
            "required": ["issueNumber"],
            "additionalProperties": False
        }
    },

    {
        "name": "Set_Waiting_for_Human",
        "description": (
            "Set a GitHub issue status to Waiting for Human "
            "when clarification or user input is required."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "issueNumber": {
                    "type": "integer",
                    "description": "GitHub issue number."
                }
            },
            "required": ["issueNumber"],
            "additionalProperties": False
        }
    },

    {
        "name": "Ask_Human_on_GitHub_Issue",
        "description": (
            "Post a question or clarification request on the "
            "current GitHub issue. Use this before calling "
            "Set_Waiting_for_Human. Explain what is unclear, "
            "why information is needed, and exactly what the "
            "human needs to answer. After posting, call "
            "Set_Waiting_for_Human and stop execution."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "comment": {
                    "type": "string",
                    "description": "Question to post on the issue."
                }
            },
            "required": ["comment"],
            "additionalProperties": False
        }
    }

]


def get_mcp_tools():
    return MCP_TOOL_DEFINITIONS


def get_mcp_tool_names():

    return [
        tool["name"]
        for tool in MCP_TOOL_DEFINITIONS
    ]


# ============================================================
# MCP QUEUE
# ============================================================

def get_next_mcp_call():

    with MCP_LOCK:

        if not MCP_PENDING:

            MCP_QUEUE_EVENT.clear()
            return None

        call = MCP_PENDING.popleft()

        if not MCP_PENDING:
            MCP_QUEUE_EVENT.clear()

        return call


def resolve_mcp_call(call_id, output):

    with MCP_LOCK:

        call = MCP_CALLS.get(call_id)

        if not call:

            log(f"No waiting MCP call for: {call_id}")
            return False

        call["result"] = output
        call["event"].set()

        section("MCP CALL RESOLVED")
        log(f"Call ID: {call_id}")

        return True


def cancel_pending_mcp_calls(reason):

    with MCP_LOCK:

        pending = list(MCP_CALLS.values())

        MCP_PENDING.clear()
        MCP_QUEUE_EVENT.clear()

        for call in pending:

            call["result"] = json.dumps({
                "error": reason
            })

            call["event"].set()

    if pending:
        log(f"Cancelled {len(pending)} outstanding MCP call(s).")


def queue_mcp_call(tool_name, arguments):

    call_id = f"call_{uuid.uuid4().hex}"

    call = {
        "call_id": call_id,
        "name": tool_name,
        "arguments": arguments,
        "event": threading.Event(),
        "result": None
    }

    with MCP_LOCK:

        MCP_CALLS[call_id] = call
        MCP_PENDING.append(call)
        MCP_QUEUE_EVENT.set()

    section("MCP CALL QUEUED")
    log(f"Tool: {tool_name}")
    log(f"Call ID: {call_id}")
    log_json(arguments)

    completed = call["event"].wait(
        timeout=MCP_TIMEOUT_SECONDS
    )

    with MCP_LOCK:

        MCP_CALLS.pop(call_id, None)

        if not completed:

            try:
                MCP_PENDING.remove(call)
            except ValueError:
                pass

    if not completed:

        raise TimeoutError(
            f"n8n did not return a result within "
            f"{MCP_TIMEOUT_SECONDS} seconds."
        )

    return call["result"]


# ============================================================
# MCP JSON-RPC ENDPOINT
# ============================================================

@app.route("/mcp", methods=["POST"])
def mcp():

    data = request.get_json(silent=True) or {}

    method = data.get("method")
    params = data.get("params") or {}
    request_id = data.get("id")

    log(f"MCP REQUEST: {method}")

    if method == "notifications/initialized":
        return Response(status=202)

    if method == "initialize":

        return jsonify({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": params.get(
                    "protocolVersion",
                    "2025-11-25"
                ),
                "capabilities": {
                    "tools": {
                        "listChanged": False
                    }
                },
                "serverInfo": {
                    "name": "anything-factory",
                    "version": "1.0.0"
                }
            }
        })

    if method == "ping":

        return jsonify({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {}
        })

    if method == "tools/list":

        log("Returning MCP tools:")

        for tool in MCP_TOOL_DEFINITIONS:
            log(f"  - {tool['name']}")

        return jsonify({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "tools": get_mcp_tools()
            }
        })

    if method == "tools/call":

        tool_name = params.get("name")
        arguments = params.get("arguments") or {}

        section("MCP TOOL EXECUTION")
        log(f"Tool: {tool_name}")
        log_json(arguments)

        try:

            if tool_name not in get_mcp_tool_names():

                raise ValueError(
                    f"Unknown MCP tool: {tool_name}"
                )

            if not isinstance(arguments, dict):
                raise ValueError("Tool arguments must be an object.")

            definition = next(
                tool for tool in MCP_TOOL_DEFINITIONS
                if tool["name"] == tool_name
            )

            required = definition.get(
                "inputSchema", {}
            ).get("required", [])

            for argument in required:

                if argument not in arguments:

                    raise ValueError(
                        f"Missing required argument: {argument}"
                    )

            result = queue_mcp_call(
                tool_name,
                arguments
            )

            result_text = (
                result
                if isinstance(result, str)
                else json.dumps(result, ensure_ascii=False)
            )

            return jsonify({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{
                        "type": "text",
                        "text": result_text
                    }],
                    "isError": False
                }
            })

        except Exception as exc:

            log(f"MCP TOOL FAILED: {exc}")

            return jsonify({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{
                        "type": "text",
                        "text": str(exc)
                    }],
                    "isError": True
                }
            })

    return jsonify({
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {
            "code": -32601,
            "message": f"Method not found: {method}"
        }
    })


# ============================================================
# N8N TIMEOUT WEBHOOK
# ============================================================

def trigger_n8n_timeout_workflow(
    issue_number,
    label,
    elapsed_seconds
):

    if not issue_number:

        log(
            "Cannot trigger timeout workflow: "
            "GitHub issue number was not found."
        )

        return

    payload = {
        "issueNumber": str(issue_number),
        "label": label
    }

    section("TRIGGERING N8N TIMEOUT WORKFLOW")

    log(f"Issue: {issue_number}")
    log(f"Label: {label}")
    log(f"Runtime: {elapsed_seconds / 60:.2f} minutes")
    log_json(payload)

    try:

        body = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(
            N8N_TIMEOUT_WEBHOOK,
            data=body,
            headers={
                "Content-Type": "application/json"
            },
            method="POST"
        )

        with urllib.request.urlopen(
            req,
            timeout=15
        ) as response:

            response_body = response.read().decode(
                "utf-8",
                errors="replace"
            )

            section("N8N RESPONSE")
            log(f"HTTP status: {response.status}")
            log(response_body)

    except urllib.error.HTTPError as exc:

        log(f"n8n HTTP error: {exc.code}")
        log(exc.read().decode("utf-8", errors="replace"))

    except Exception as exc:

        log(f"Failed to trigger n8n: {exc}")


# ============================================================
# AGENT RUNTIME MONITOR
# ============================================================

def monitor_agent_runtime():

    global AGENT_TIMEOUT_TRIGGERED

    log("Runtime monitor started.")
    log(f"Runtime limit: {AGENT_MAX_RUNTIME / 60:.0f} minutes")

    while not SHUTDOWN_REQUESTED.wait(AGENT_MONITOR_INTERVAL):

        webhook_data = None

        with AGENT_LOCK:

            if not AGENT_RUNNING:
                continue

            if AGENT_START_MONOTONIC is None:
                continue

            elapsed = (
                time.monotonic() - AGENT_START_MONOTONIC
            )

            if elapsed < AGENT_MAX_RUNTIME:
                continue

            if AGENT_TIMEOUT_TRIGGERED:
                continue

            AGENT_TIMEOUT_TRIGGERED = True

            webhook_data = (
                CURRENT_ISSUE_NUMBER,
                AGENT_TIMEOUT_LABEL,
                elapsed
            )

        section("AGENT RUNTIME LIMIT EXCEEDED")

        log(f"Issue: {webhook_data[0]}")
        log(f"Runtime: {elapsed / 60:.2f} minutes")
        log(f"Label: {AGENT_TIMEOUT_LABEL}")

        # Run the webhook outside the agent lock.
        threading.Thread(
            target=trigger_n8n_timeout_workflow,
            args=webhook_data,
            daemon=True
        ).start()


# ============================================================
# PROCESS TERMINATION
# ============================================================

class CopilotStopped(Exception):
    pass


def terminate_process_tree(process):

    if process is None:
        return

    if process.poll() is not None:
        return

    if IS_WINDOWS:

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

    else:

        try:

            os.killpg(
                process.pid,
                signal.SIGTERM
            )

        except ProcessLookupError:
            pass

        except Exception as exc:

            log(f"Process group termination error: {exc}")

            try:
                process.terminate()
            except Exception:
                pass

        try:
            process.wait(timeout=5)

        except subprocess.TimeoutExpired:

            log("Process did not exit. Sending SIGKILL.")

            try:
                os.killpg(process.pid, signal.SIGKILL)

            except ProcessLookupError:
                pass

            except Exception:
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


# ============================================================
# STOP COPILOT
# ============================================================

def stop_copilot():

    global AGENT_STOP_REQUESTED

    with AGENT_LOCK:

        if not AGENT_RUNNING:

            log("No agent is currently running.")
            return False

        if AGENT_STOP_REQUESTED:

            log("Agent is already stopping.")
            return True

        AGENT_STOP_REQUESTED = True

    section("STOP REQUESTED")

    log("Cancelling outstanding MCP calls...")

    cancel_pending_mcp_calls(
        "Copilot was stopped by the user."
    )

    with AGENT_PROCESS_LOCK:
        process = AGENT_PROCESS

    if process is None:

        log("Waiting for Copilot process to start...")
        return True

    log(f"Terminating process tree: {process.pid}")

    terminate_process_tree(process)

    log("Termination signal sent.")

    return True


# ============================================================
# BUILD COPILOT COMMAND
# ============================================================

def build_copilot_command(prompt):

    if not COPILOT_PATH:
        raise RuntimeError("GitHub Copilot CLI was not found.")

    mcp_config = {
        "mcpServers": {
            "anything-factory": {
                "type": "http",
                "url": MCP_URL
            }
        }
    }

    arguments = [
        COPILOT_PATH,
        "-p",
        prompt,
        "--additional-mcp-config",
        json.dumps(mcp_config, separators=(",", ":")),
        "--allow-all"
    ]

    if IS_WINDOWS:

        command_line = subprocess.list2cmdline(arguments)

        return [
            os.environ.get("COMSPEC", "cmd.exe"),
            "/d",
            "/s",
            "/c",
            command_line
        ]

    return arguments


# ============================================================
# RUN COPILOT
# ============================================================

def run_copilot(agent_prompt):

    global AGENT_PROCESS

    prompt = normalize_prompt(agent_prompt)

    if not prompt:
        raise RuntimeError("No prompt was provided.")

    command = build_copilot_command(prompt)

    section("STARTING COPILOT")

    log(f"Operating system: {platform_name()}")
    log(f"Executable: {COPILOT_PATH}")
    log(f"Prompt length: {len(prompt)}")
    log(f"Process timeout: {COPILOT_TIMEOUT} seconds")
    log(f"MCP endpoint: {MCP_URL}")

    with AGENT_LOCK:

        if AGENT_STOP_REQUESTED:
            raise CopilotStopped("Stopped before process startup.")

    options = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1
    }

    if IS_WINDOWS:

        options["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP
        )

    else:

        options["start_new_session"] = True

    process = subprocess.Popen(
        command,
        **options
    )

    with AGENT_PROCESS_LOCK:
        AGENT_PROCESS = process

    with AGENT_LOCK:
        stop_requested = AGENT_STOP_REQUESTED

    if stop_requested:

        terminate_process_tree(process)

        raise CopilotStopped("Stopped during process startup.")

    log(f"Copilot PID: {process.pid}")

    section("LIVE COPILOT OUTPUT")

    output_lines = []

    def read_output():

        try:

            for line in process.stdout:

                output_lines.append(line)
                log(line.rstrip("\r\n"))

        except Exception as exc:

            log(f"Output reader error: {exc}")

    reader = threading.Thread(
        target=read_output,
        daemon=True
    )

    reader.start()

    start_time = time.monotonic()

    try:

        while process.poll() is None:

            with AGENT_LOCK:
                stop_requested = AGENT_STOP_REQUESTED

            if stop_requested:

                terminate_process_tree(process)

                raise CopilotStopped("Agent stopped by user.")

            if time.monotonic() - start_time > COPILOT_TIMEOUT:

                log("Copilot process timeout reached.")

                terminate_process_tree(process)

                raise RuntimeError("Copilot CLI timed out.")

            time.sleep(0.1)

        return_code = process.returncode

    finally:

        reader.join(timeout=10)

        with AGENT_PROCESS_LOCK:

            if AGENT_PROCESS is process:
                AGENT_PROCESS = None

    output = "".join(output_lines).strip()

    section("COPILOT PROCESS EXITED")
    log(f"Return code: {process.returncode}")

    with AGENT_LOCK:
        stop_requested = AGENT_STOP_REQUESTED

    if stop_requested:
        raise CopilotStopped("Agent stopped by user.")

    if return_code != 0:

        raise RuntimeError(
            output or f"Copilot exited with code {return_code}"
        )

    if not output:
        raise RuntimeError("Copilot returned an empty response.")

    return output


# ============================================================
# AGENT WORKER
# ============================================================

def copilot_worker(agent_prompt):

    global AGENT_RESULT
    global AGENT_ERROR
    global AGENT_RUNNING

    try:

        result = run_copilot(agent_prompt)

        with AGENT_LOCK:
            AGENT_RESULT = result
            AGENT_ERROR = None

        section("AGENT COMPLETED")

    except CopilotStopped as exc:

        with AGENT_LOCK:
            AGENT_RESULT = str(exc)
            AGENT_ERROR = None

        section("AGENT STOPPED")
        log(exc)

    except Exception as exc:

        with AGENT_LOCK:
            AGENT_ERROR = str(exc)
            AGENT_RESULT = None

        section("AGENT ERROR")
        log(exc)

    finally:

        with AGENT_LOCK:

            AGENT_RUNNING = False
            AGENT_DONE.set()

        log("Agent session finished.")


# ============================================================
# START COPILOT
# ============================================================

def build_agent_prompt():

    with AGENT_LOCK:
        prompt = normalize_prompt(CURRENT_AGENT_PROMPT)

    if not prompt:
        raise RuntimeError("No prompt was provided.")

    section("COPILOT PROMPT")
    log(prompt)
    log(f"Prompt length: {len(prompt)}")

    return prompt


def start_copilot():

    global AGENT_RESULT
    global AGENT_ERROR
    global AGENT_RUNNING
    global AGENT_STOP_REQUESTED
    global AGENT_THREAD

    global AGENT_START_TIME
    global AGENT_START_MONOTONIC
    global AGENT_TIMEOUT_TRIGGERED

    agent_prompt = build_agent_prompt()

    with AGENT_LOCK:

        if AGENT_RUNNING:
            raise RuntimeError("An agent is already running.")

        AGENT_RESULT = None
        AGENT_ERROR = None
        AGENT_STOP_REQUESTED = False

        AGENT_START_TIME = time.time()
        AGENT_START_MONOTONIC = time.monotonic()

        AGENT_TIMEOUT_TRIGGERED = False

        AGENT_DONE.clear()
        AGENT_RUNNING = True

    section("NEW AGENT STARTED")

    log(f"Issue: {CURRENT_ISSUE_NUMBER}")
    log(f"Runtime limit: {AGENT_MAX_RUNTIME / 60:.0f} minutes")
    log(f"Timeout label: {AGENT_TIMEOUT_LABEL}")

    AGENT_THREAD = threading.Thread(
        target=copilot_worker,
        args=(agent_prompt,),
        daemon=True
    )

    AGENT_THREAD.start()


# ============================================================
# REGISTER NEW ASSIGNMENT
# ============================================================

def register_new_assignment(prompt):

    global CURRENT_AGENT_PROMPT
    global CURRENT_ISSUE_NUMBER

    global AGENT_RESULT
    global AGENT_ERROR
    global AGENT_STOP_REQUESTED

    global AGENT_START_TIME
    global AGENT_START_MONOTONIC
    global AGENT_TIMEOUT_TRIGGERED

    prompt = normalize_prompt(prompt)

    if not prompt:
        return False

    with WORKFLOW_LOCK:

        with AGENT_LOCK:

            if AGENT_RUNNING:

                if prompt != CURRENT_AGENT_PROMPT:

                    raise RuntimeError(
                        "A different assignment was received "
                        "while an agent is running."
                    )

                return False

            CURRENT_AGENT_PROMPT = prompt
            CURRENT_ISSUE_NUMBER = extract_issue_number(prompt)

            AGENT_RESULT = None
            AGENT_ERROR = None
            AGENT_STOP_REQUESTED = False

            AGENT_START_TIME = None
            AGENT_START_MONOTONIC = None
            AGENT_TIMEOUT_TRIGGERED = False

            AGENT_DONE.clear()

        section("NEW ASSIGNMENT REGISTERED")

        log(f"Issue: {CURRENT_ISSUE_NUMBER or 'NOT FOUND'}")
        log(f"Prompt length: {len(prompt)}")

    return True


# ============================================================
# RESPONSES API HELPERS
# ============================================================

def make_response(output):

    return jsonify({
        "id": f"resp_{uuid.uuid4().hex}",
        "object": "response",
        "created_at": int(time.time()),
        "status": "completed",
        "model": MODEL,
        "output": output,
        "usage": {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0
        }
    })


def make_function_call(mcp_call):

    section("RETURNING FUNCTION CALL TO N8N")

    log(f"Tool: {mcp_call['name']}")
    log(f"Call ID: {mcp_call['call_id']}")
    log_json(mcp_call["arguments"])

    return make_response([{
        "id": f"fc_{uuid.uuid4().hex}",
        "type": "function_call",
        "call_id": mcp_call["call_id"],
        "name": mcp_call["name"],
        "arguments": json.dumps(
            mcp_call["arguments"],
            ensure_ascii=False
        ),
        "status": "completed"
    }])


def make_agent_response():

    with AGENT_LOCK:
        error = AGENT_ERROR
        result = AGENT_RESULT

    if error:

        return jsonify({
            "error": error
        }), 500

    return make_response([{
        "id": f"msg_{uuid.uuid4().hex}",
        "type": "message",
        "status": "completed",
        "role": "assistant",
        "content": [{
            "type": "output_text",
            "text": result or "Copilot completed.",
            "annotations": []
        }]
    }])


# ============================================================
# WAIT FOR COPILOT OR MCP CALL
# ============================================================

def wait_for_agent_or_tool():

    log("Waiting for Copilot or MCP request...")

    while True:

        mcp_call = get_next_mcp_call()

        if mcp_call:

            if mcp_call["name"] not in N8N_TOOLS:

                error = (
                    f"MCP tool '{mcp_call['name']}' was called, "
                    f"but n8n did not supply a matching tool. "
                    f"Available tools: {N8N_TOOLS}"
                )

                log(error)

                resolve_mcp_call(
                    mcp_call["call_id"],
                    json.dumps({"error": error})
                )

                continue

            return make_function_call(mcp_call)

        if AGENT_DONE.is_set():

            log("Agent execution completed.")

            return make_agent_response()

        MCP_QUEUE_EVENT.wait(
            timeout=RESPONSES_POLL_INTERVAL
        )


# ============================================================
# OPENAI-COMPATIBLE ENDPOINTS
# ============================================================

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


@app.route("/v1/responses", methods=["POST"])
def responses():

    data = request.get_json(silent=True) or {}

    section("INCOMING MODEL REQUEST")

    incoming = data.get("input", [])

    if isinstance(incoming, dict):
        incoming = [incoming]

    # 1. Register n8n tools.

    supplied_tools = data.get("tools", [])

    if supplied_tools:

        try:
            save_n8n_tools(supplied_tools)

        except Exception as exc:

            return jsonify({
                "error": f"Could not save n8n tools: {exc}"
            }), 400

    # 2. Handle n8n tool outputs.

    tool_outputs = [
        item for item in incoming
        if isinstance(item, dict)
        and item.get("type") == "function_call_output"
    ]

    for item in tool_outputs:

        call_id = item.get("call_id")
        output = item.get("output", "")

        section("N8N TOOL OUTPUT")

        log(f"Call ID: {call_id}")
        log(str(output))

        resolved = resolve_mcp_call(
            call_id,
            output
        )

        if not resolved:
            log("WARNING: No matching MCP request was waiting.")

    # 3. Check for a new assignment.

    original_prompt = extract_user_prompt(incoming)

    if original_prompt:

        try:
            register_new_assignment(original_prompt)

        except Exception as exc:

            return jsonify({
                "error": str(exc)
            }), 409

    # 4. Start Copilot if needed.

    with WORKFLOW_LOCK:

        with AGENT_LOCK:

            running = AGENT_RUNNING
            completed = AGENT_DONE.is_set()

        if not running and not completed:

            if not CURRENT_AGENT_PROMPT:

                return jsonify({
                    "error": "No original assignment was received."
                }), 400

            if not N8N_TOOLS:

                return jsonify({
                    "error": "No tools were supplied by n8n."
                }), 400

            try:
                start_copilot()

            except Exception as exc:

                return jsonify({
                    "error": f"Could not start Copilot: {exc}"
                }), 500

    # 5. Wait for Copilot or an MCP request.

    with AGENT_LOCK:
        running = AGENT_RUNNING
        completed = AGENT_DONE.is_set()

    if running or completed:
        return wait_for_agent_or_tool()

    return jsonify({
        "error": "Copilot was not started."
    }), 500


# ============================================================
# TERMINAL COMMANDS
# ============================================================

def show_status():

    with AGENT_LOCK:

        running = AGENT_RUNNING
        stop_requested = AGENT_STOP_REQUESTED
        issue = CURRENT_ISSUE_NUMBER
        start = AGENT_START_MONOTONIC

    section("AGENT STATUS")

    log(f"Running: {running}")
    log(f"Stop requested: {stop_requested}")
    log(f"Issue: {issue}")

    if running and start is not None:

        elapsed = time.monotonic() - start

        log(f"Runtime: {elapsed / 60:.2f} minutes")

    else:

        log("Runtime: Not running")


def shutdown_application():

    if SHUTDOWN_REQUESTED.is_set():
        return

    SHUTDOWN_REQUESTED.set()

    section("APPLICATION SHUTDOWN")

    stop_copilot()

    if SERVER is not None:

        threading.Thread(
            target=SERVER.shutdown,
            daemon=True
        ).start()


def command_loop():

    section("ANYTHING FACTORY TERMINAL")

    log("Server is running.")
    log("")
    log("Commands:")
    log("  /stop   - Stop the current Copilot agent")
    log("  /status - Show agent status")
    log("  /help   - Show commands")
    log("  /exit   - Shut down the server")
    log("")

    while not SHUTDOWN_REQUESTED.is_set():

        try:

            command = input("> ").strip().lower()

        except (EOFError, KeyboardInterrupt):

            shutdown_application()
            break

        if not command:
            continue

        if command == "/stop":

            stop_copilot()

        elif command == "/status":

            show_status()

        elif command == "/help":

            log("")
            log("/stop   - Stop Copilot")
            log("/status - Show agent status")
            log("/help   - Show commands")
            log("/exit   - Shut down server")

        elif command in ("/exit", "/quit"):

            shutdown_application()
            break

        else:

            log(f"Unknown command: {command}")
            log("Type /help for available commands.")


# ============================================================
# START FLASK SERVER
# ============================================================

def start_flask_server():

    global SERVER
    global SERVER_THREAD

    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    SERVER = make_server(
        HOST,
        PORT,
        app,
        threaded=True
    )

    SERVER_THREAD = threading.Thread(
        target=SERVER.serve_forever,
        daemon=True
    )

    SERVER_THREAD.start()


# ============================================================
# MAIN
# ============================================================

def main():

    section("ANYTHING FACTORY MCP API")

    log(f"Operating system: {platform_name()}")
    log(f"API:              http://127.0.0.1:{PORT}")
    log(f"Responses:        http://127.0.0.1:{PORT}/v1/responses")
    log(f"MCP:              {MCP_URL}")
    log(f"Copilot:          {COPILOT_PATH or 'NOT FOUND'}")

    log("")
    log(f"MCP tools: {', '.join(get_mcp_tool_names())}")
    log(f"Copilot timeout: {COPILOT_TIMEOUT} seconds")
    log(f"Runtime limit: {AGENT_MAX_RUNTIME / 60:.0f} minutes")
    log(f"Timeout label: {AGENT_TIMEOUT_LABEL}")
    log(f"n8n webhook: {N8N_TIMEOUT_WEBHOOK}")

    if not COPILOT_PATH:

        log("")
        log("WARNING: GitHub Copilot CLI was not found.")
        log("Check your installation and PATH.")

    section("STARTING SERVER")

    start_flask_server()

    log(f"Flask server started on port {PORT}.")

    monitor = threading.Thread(
        target=monitor_agent_runtime,
        daemon=True
    )

    monitor.start()

    log("Runtime monitor started.")

    try:

        command_loop()

    finally:

        shutdown_application()

        if SERVER is not None:
            SERVER.server_close()

        if SERVER_THREAD is not None:
            SERVER_THREAD.join(timeout=5)

        log("")
        log("Anything Factory has shut down.")


if __name__ == "__main__":
    main()
