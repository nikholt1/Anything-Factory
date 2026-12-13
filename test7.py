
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
import asyncio
import logging
import urllib.request
import urllib.error

from collections import deque
from pathlib import Path

from flask import Flask, request, jsonify, Response
from werkzeug.serving import make_server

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

COPILOT_TIMEOUT = 1800

MCP_TIMEOUT_SECONDS = 120
RESPONSES_POLL_INTERVAL = 0.25

HOST = "0.0.0.0"
PORT = 4322

MCP_URL = f"http://127.0.0.1:{PORT}/mcp"

IS_WINDOWS = os.name == "nt"
IS_LINUX = sys.platform.startswith("linux")


# ======================================================
# AGENT RUNTIME MONITOR
# ======================================================

# Maximum time before triggering the n8n workflow.
AGENT_MAX_RUNTIME = 30 * 60

# GitHub label to apply when the agent exceeds its limit.
AGENT_TIMEOUT_LABEL = "Timed Out"

# n8n webhook URL.
N8N_TIMEOUT_WEBHOOK = (
    "http://127.0.0.1:5678/webhook/91e6b54a-3370-4e14-9027-7435c0737d35"
)

# How frequently the runtime is checked.
AGENT_MONITOR_INTERVAL = 5

# Runtime tracking.
AGENT_START_TIME = None
AGENT_START_MONOTONIC = None

# Prevent triggering the webhook more than once.
AGENT_TIMEOUT_TRIGGERED = False

# Current GitHub issue number.
CURRENT_ISSUE_NUMBER = None


# ======================================================
# COPILOT CLI DISCOVERY
# ======================================================

def find_copilot():

    executable = shutil.which("copilot")

    if executable:
        return executable

    if IS_WINDOWS:

        candidates = [
            Path(os.environ.get("APPDATA", "")) / "npm" / "copilot.cmd",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "copilot" / "copilot.exe",
            Path(r"C:\nvm4w\nodejs\copilot.cmd"),
        ]

    elif IS_LINUX:

        home = Path.home()

        candidates = [
            home / ".local" / "bin" / "copilot",
            home / ".npm-global" / "bin" / "copilot",
            home / ".nvm" / "versions" / "node" / "current" / "bin" / "copilot",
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
# AGENT STATE
# ======================================================

N8N_TOOLS = []
N8N_TOOL_DEFINITIONS = []

CURRENT_AGENT_PROMPT = ""

MCP_PENDING = deque()
MCP_CALLS = {}

MCP_LOCK = threading.Lock()
MCP_QUEUE_EVENT = threading.Event()

AGENT_DONE = threading.Event()

AGENT_RESULT = None
AGENT_ERROR = None

AGENT_RUNNING = False
AGENT_STOP_REQUESTED = False

AGENT_PROCESS = None
AGENT_THREAD = None

AGENT_LOCK = threading.Lock()
AGENT_PROCESS_LOCK = threading.Lock()

WORKFLOW_LOCK = threading.Lock()


# ======================================================
# TERMINAL OUTPUT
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
# PROMPT NORMALIZATION
# ======================================================

def normalize_prompt(prompt):

    if not isinstance(prompt, str):
        return ""

    return " ".join(prompt.split())


# ======================================================
# EXTRACT GITHUB ISSUE NUMBER
# ======================================================

def extract_issue_number(prompt):

    if not isinstance(prompt, str):
        return None

    # Preferred patterns:
    # Issue #11
    # Issue 11
    # GitHub Issue #11
    # issueNumber: 11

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

    # Fallback: any GitHub-style #11 reference.
    match = re.search(
        r'#(\d+)\b',
        prompt
    )

    if match:
        return match.group(1)

    return None


# ======================================================
# AUTHENTICATION
# ======================================================

@app.before_request
def authenticate():

    if request.path == "/mcp":
        return None

    key = request.headers.get("Authorization", "")

    if key != f"Bearer {API_KEY}":

        return jsonify({
            "error": "Invalid API key"
        }), 401


# ======================================================
# N8N TOOL DEFINITIONS
# ======================================================

def extract_tool_name(tool):

    name = tool.get("name")

    if not name and isinstance(tool.get("function"), dict):
        name = tool["function"].get("name")

    return name


def save_n8n_tools(supplied_tools):

    global N8N_TOOLS
    global N8N_TOOL_DEFINITIONS

    if not isinstance(supplied_tools, list):

        raise ValueError(
            "n8n tools must be supplied as a list."
        )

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

    log("")
    log("========== N8N TOOLS RECEIVED ==========")
    log(f"Registered tools: {len(N8N_TOOLS)}")

    for name in N8N_TOOLS:
        log(f"  - {name}")

    log("========================================")

    return len(N8N_TOOLS)


# ======================================================
# HARDCODED MCP TOOLS
# ======================================================

MCP_TOOL_DEFINITIONS = [

    {
        "name": "Search_Graph_Rag",
        "description": (
            "Search the Anything Factory Graph RAG database "
            "for information relevant to a task or repository. "
            "Use this tool to retrieve relevant task context."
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
            "when work begins. Requires the GitHub issue number."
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
            "the task has been implemented, tested, committed, "
            "pushed and a pull request has been created."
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
            "Post a question or comment directly on the GitHub issue "
            "currently being processed when clarification, additional "
            "information, or a human decision is required. "
            "Use this tool before calling Set_Waiting_for_Human. "
            "The comment must clearly explain what is unclear, why "
            "the information is needed, and exactly what the human "
            "needs to answer. Do not use this tool for routine "
            "progress updates. After posting the question, call "
            "Set_Waiting_for_Human and stop execution until the "
            "human has responded."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "comment": {
                    "type": "string",
                    "description": (
                        "The question or clarification request to post "
                        "as a comment on the current GitHub issue. "
                        "Be specific and explain exactly what "
                        "information or decision is required."
                    )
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


# ======================================================
# MCP REQUEST QUEUE
# ======================================================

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

        log("")
        log("========== MCP CALL RESOLVED ==========")
        log(f"Call ID: {call_id}")
        log("=======================================")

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

    log("")
    log("========== MCP CALL QUEUED ==========")
    log(f"Tool: {tool_name}")
    log(f"Call ID: {call_id}")
    log_json(arguments)
    log("=====================================")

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
            f"n8n did not return the result within "
            f"{MCP_TIMEOUT_SECONDS} seconds."
        )

    return call["result"]


# ======================================================
# MCP JSON-RPC ENDPOINT
# ======================================================

@app.route("/mcp", methods=["POST"])
def mcp():

    data = request.get_json(silent=True) or {}

    method = data.get("method")
    params = data.get("params") or {}
    request_id = data.get("id")

    log("")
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

        tools = get_mcp_tools()

        log("Returning MCP tools:")

        for tool in tools:
            log(f"  - {tool['name']}")

        return jsonify({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "tools": tools
            }
        })

    if method == "tools/call":

        tool_name = params.get("name")
        arguments = params.get("arguments") or {}

        log("")
        log("========== MCP TOOL EXECUTION ==========")
        log(f"Tool: {tool_name}")
        log_json(arguments)
        log("========================================")

        try:

            if tool_name not in get_mcp_tool_names():

                raise ValueError(
                    f"Unknown MCP tool: {tool_name}. "
                    f"Available tools: {get_mcp_tool_names()}"
                )

            if not isinstance(arguments, dict):

                raise ValueError(
                    "Tool arguments must be a JSON object."
                )

            tool_definition = next(
                tool for tool in MCP_TOOL_DEFINITIONS
                if tool["name"] == tool_name
            )

            schema = tool_definition.get("inputSchema", {})
            required = schema.get("required", [])

            for required_argument in required:

                if required_argument not in arguments:

                    raise ValueError(
                        f"Missing required argument: "
                        f"{required_argument}"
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


# ======================================================
# EXTRACT ORIGINAL USER PROMPT
# ======================================================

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


# ======================================================
# BUILD COPILOT PROMPT
# ======================================================

def build_agent_prompt():

    with AGENT_LOCK:
        prompt = normalize_prompt(CURRENT_AGENT_PROMPT)

    if not prompt:

        raise RuntimeError(
            "No prompt was provided."
        )

    log("")
    log("========== COPILOT PROMPT ==========")
    log(prompt)
    log("====================================")
    log(f"Prompt length: {len(prompt)}")

    return prompt


# ======================================================
# N8N TIMEOUT WEBHOOK
# ======================================================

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

    log("")
    log("========== N8N TIMEOUT WEBHOOK ==========")
    log(f"Issue: {issue_number}")
    log(f"Label: {label}")
    log(f"Runtime: {elapsed_seconds / 60:.2f} minutes")
    log_json(payload)
    log("=========================================")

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

            log("")
            log("========== N8N RESPONSE ==========")
            log(f"HTTP status: {response.status}")
            log(response_body)
            log("==================================")

            if response.status < 200 or response.status >= 300:
                log("WARNING: n8n returned an unsuccessful status.")

    except urllib.error.HTTPError as exc:

        log(f"n8n HTTP error: {exc.code}")
        log(exc.read().decode("utf-8", errors="replace"))

    except Exception as exc:

        log(f"Failed to trigger n8n timeout workflow: {exc}")


# ======================================================
# AGENT RUNTIME MONITOR
# ======================================================

def monitor_agent_runtime():

    global AGENT_TIMEOUT_TRIGGERED

    log("Agent runtime monitor started.")
    log(
        f"Maximum runtime: "
        f"{AGENT_MAX_RUNTIME / 60:.0f} minutes"
    )

    while not SHUTDOWN_REQUESTED.is_set():

        time.sleep(AGENT_MONITOR_INTERVAL)

        webhook_data = None

        with AGENT_LOCK:

            if not AGENT_RUNNING:
                continue

            if AGENT_START_MONOTONIC is None:
                continue

            elapsed = (
                time.monotonic() - AGENT_START_MONOTONIC
            )

            if elapsed >= AGENT_MAX_RUNTIME:

                if AGENT_TIMEOUT_TRIGGERED:
                    continue

                AGENT_TIMEOUT_TRIGGERED = True

                webhook_data = (
                    CURRENT_ISSUE_NUMBER,
                    AGENT_TIMEOUT_LABEL,
                    elapsed
                )

                log("")
                log("==========================================")
                log("AGENT RUNTIME LIMIT EXCEEDED")
                log(f"Issue: {CURRENT_ISSUE_NUMBER}")
                log(f"Runtime: {elapsed / 60:.2f} minutes")
                log(f"Target label: {AGENT_TIMEOUT_LABEL}")
                log("Triggering n8n workflow...")
                log("==========================================")

        # Never perform network requests while holding AGENT_LOCK.
        if webhook_data:

            threading.Thread(
                target=trigger_n8n_timeout_workflow,
                args=webhook_data,
                daemon=True
            ).start()


# ======================================================
# PROCESS TERMINATION
# ======================================================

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

                os.killpg(
                    process.pid,
                    signal.SIGKILL
                )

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


# ======================================================
# STOP CURRENT AGENT
# ======================================================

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

    log("")
    log("==========================================")
    log("STOP REQUESTED")
    log("Terminating Copilot and child processes...")
    log("==========================================")

    cancel_pending_mcp_calls(
        "The Copilot agent was stopped by the user."
    )

    with AGENT_PROCESS_LOCK:
        process = AGENT_PROCESS

    if process is None:

        log("Waiting for Copilot process to start...")
        return True

    terminate_process_tree(process)

    log("Termination signal sent.")

    return True


# ======================================================
# BUILD COPILOT COMMAND
# ======================================================

def build_copilot_command(prompt):

    if not COPILOT_PATH:
        raise RuntimeError(
            "GitHub Copilot CLI was not found."
        )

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
        json.dumps(
            mcp_config,
            separators=(",", ":")
        ),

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


# ======================================================
# RUN COPILOT CLI
# ======================================================

def run_copilot(agent_prompt):

    global AGENT_PROCESS

    if not agent_prompt:

        raise RuntimeError(
            "No prompt was provided."
        )

    prompt = normalize_prompt(agent_prompt)

    command = build_copilot_command(prompt)

    log("")
    log("==========================================")
    log("SPAWNING COPILOT AGENT")
    log("==========================================")
    log(f"Operating system: {platform_name()}")
    log(f"Copilot executable: {COPILOT_PATH}")
    log(f"Prompt length: {len(prompt)}")
    log(f"Timeout: {COPILOT_TIMEOUT} seconds")
    log(f"MCP endpoint: {MCP_URL}")

    with AGENT_LOCK:

        if AGENT_STOP_REQUESTED:

            raise CopilotStopped(
                "Agent stopped before process startup."
            )

    process_options = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1
    }

    if IS_WINDOWS:

        process_options["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP
        )

    else:

        process_options["start_new_session"] = True

    process = subprocess.Popen(
        command,
        **process_options
    )

    with AGENT_PROCESS_LOCK:
        AGENT_PROCESS = process

    with AGENT_LOCK:
        stop_requested = AGENT_STOP_REQUESTED

    if stop_requested:

        terminate_process_tree(process)

        raise CopilotStopped(
            "Agent stopped during process startup."
        )

    log(f"Agent spawned. PID: {process.pid}")
    log("")
    log("========== LIVE AGENT OUTPUT ==========")

    output_lines = []

    def read_output():

        try:

            for line in process.stdout:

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

            with AGENT_LOCK:
                stop_requested = AGENT_STOP_REQUESTED

            if stop_requested:

                terminate_process_tree(process)

                raise CopilotStopped(
                    "Agent stopped by user."
                )

            if time.time() - start_time > COPILOT_TIMEOUT:

                emit("Copilot timeout reached.")

                terminate_process_tree(process)

                raise RuntimeError(
                    "Copilot CLI timed out."
                )

            time.sleep(0.1)

        return_code = process.returncode

    finally:

        reader.join(timeout=10)

        with AGENT_PROCESS_LOCK:

            if AGENT_PROCESS is process:
                AGENT_PROCESS = None

    output = "".join(output_lines).strip()

    log("")
    log("========== COPILOT PROCESS EXITED ==========")
    log(f"Return code: {process.returncode}")
    log("============================================")

    with AGENT_LOCK:
        stop_requested = AGENT_STOP_REQUESTED

    if stop_requested:

        raise CopilotStopped(
            "Agent stopped by user."
        )

    if return_code != 0:

        raise RuntimeError(
            output or f"Copilot exited with code {return_code}"
        )

    if not output:

        raise RuntimeError(
            "Copilot returned an empty response."
        )

    return output


def platform_name():

    if IS_WINDOWS:
        return "Windows"

    if IS_LINUX:
        return "Linux"

    return sys.platform


# ======================================================
# COPILOT BACKGROUND WORKER
# ======================================================

def copilot_worker(agent_prompt):

    global AGENT_RESULT
    global AGENT_ERROR
    global AGENT_RUNNING

    try:

        result = run_copilot(agent_prompt)

        with AGENT_LOCK:
            AGENT_RESULT = result
            AGENT_ERROR = None

        log("")
        log("========== AGENT COMPLETED ==========")

    except CopilotStopped as exc:

        with AGENT_LOCK:
            AGENT_RESULT = str(exc)
            AGENT_ERROR = None

        log("")
        log("========== AGENT STOPPED ==========")
        log(str(exc))

    except Exception as exc:

        with AGENT_LOCK:
            AGENT_ERROR = str(exc)
            AGENT_RESULT = None

        log("")
        log("========== AGENT ERROR ==========")
        log(str(exc))

    finally:

        with AGENT_LOCK:

            AGENT_RUNNING = False
            AGENT_DONE.set()

        log("")
        log("Agent session finished.")


# ======================================================
# START COPILOT
# ======================================================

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

            raise RuntimeError(
                "A Copilot agent is already running."
            )

        AGENT_RESULT = None
        AGENT_ERROR = None
        AGENT_STOP_REQUESTED = False

        # Start runtime tracking.
        AGENT_START_TIME = time.time()
        AGENT_START_MONOTONIC = time.monotonic()

        # Reset timeout trigger for this assignment.
        AGENT_TIMEOUT_TRIGGERED = False

        AGENT_DONE.clear()
        AGENT_RUNNING = True

    log("")
    log("==========================================")
    log("NEW AGENT STARTED")
    log(f"Issue: {CURRENT_ISSUE_NUMBER}")
    log(f"Maximum runtime: {AGENT_MAX_RUNTIME / 60:.0f} minutes")
    log(f"Timeout label: {AGENT_TIMEOUT_LABEL}")
    log("Runtime tracking started.")
    log("==========================================")

    thread = threading.Thread(
        target=copilot_worker,
        args=(agent_prompt,),
        daemon=True
    )

    AGENT_THREAD = thread
    thread.start()


# ======================================================
# RESET FOR A NEW ASSIGNMENT
# ======================================================

def register_new_assignment(prompt):

    global CURRENT_AGENT_PROMPT
    global AGENT_RESULT
    global AGENT_ERROR
    global AGENT_STOP_REQUESTED
    global CURRENT_ISSUE_NUMBER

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
                        "A different agent assignment was received "
                        "while another agent is still running."
                    )

                return False

            CURRENT_AGENT_PROMPT = prompt

            # Extract GitHub issue number.
            CURRENT_ISSUE_NUMBER = extract_issue_number(prompt)

            AGENT_RESULT = None
            AGENT_ERROR = None
            AGENT_STOP_REQUESTED = False

            AGENT_START_TIME = None
            AGENT_START_MONOTONIC = None
            AGENT_TIMEOUT_TRIGGERED = False

            AGENT_DONE.clear()

        log("")
        log("========== NEW ASSIGNMENT REGISTERED ==========")
        log(f"Issue number: {CURRENT_ISSUE_NUMBER or 'NOT FOUND'}")
        log(f"Prompt length: {len(prompt)}")
        log("Previous agent state reset.")
        log("===============================================")

    return True


# ======================================================
# RESPONSES API HELPERS
# ======================================================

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

    log("")
    log("========== RETURNING FUNCTION CALL TO N8N ==========")
    log(f"Tool: {mcp_call['name']}")
    log(f"Call ID: {mcp_call['call_id']}")
    log_json(mcp_call["arguments"])
    log("====================================================")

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


# ======================================================
# WAIT FOR COPILOT TOOL REQUEST OR COMPLETION
# ======================================================

def wait_for_agent_or_tool():

    log("")
    log("Waiting for agent or MCP request...")

    while True:

        mcp_call = get_next_mcp_call()

        if mcp_call:

            if mcp_call["name"] not in N8N_TOOLS:

                error = (
                    f"MCP tool '{mcp_call['name']}' was called, "
                    f"but n8n did not supply a matching tool. "
                    f"n8n tools: {N8N_TOOLS}"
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


# ======================================================
# OPENAI-COMPATIBLE ENDPOINTS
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
# RESPONSES ENDPOINT
# ======================================================

@app.route("/v1/responses", methods=["POST"])
def responses():

    data = request.get_json(silent=True) or {}

    log("")
    log("========== INCOMING MODEL REQUEST ==========")

    incoming = data.get("input", [])

    if isinstance(incoming, dict):
        incoming = [incoming]

    # 1. Save n8n tools.

    supplied_tools = data.get("tools", [])

    if supplied_tools:

        try:
            save_n8n_tools(supplied_tools)

        except Exception as exc:

            return jsonify({
                "error": f"Could not save n8n tools: {exc}"
            }), 400

    # 2. Handle n8n tool outputs first.

    tool_outputs = [
        item for item in incoming
        if isinstance(item, dict)
        and item.get("type") == "function_call_output"
    ]

    for item in tool_outputs:

        call_id = item.get("call_id")
        output = item.get("output", "")

        log("")
        log("========== N8N TOOL OUTPUT ==========")
        log(f"Call ID: {call_id}")
        log(str(output))
        log("=====================================")

        resolved = resolve_mcp_call(
            call_id,
            output
        )

        if not resolved:

            log(
                "WARNING: Tool output did not match "
                "a waiting MCP request."
            )

    # 3. Check whether this is a new assignment.

    original_prompt = extract_user_prompt(incoming)

    if original_prompt:

        try:

            register_new_assignment(original_prompt)

        except Exception as exc:

            return jsonify({
                "error": str(exc)
            }), 409

    # 4. Start Copilot if there is an assignment
    #    and no agent is currently running.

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


# ======================================================
# TERMINAL UI COMMANDS
# ======================================================

def shutdown_application():

    if SHUTDOWN_REQUESTED.is_set():
        return

    SHUTDOWN_REQUESTED.set()

    log("")
    log("==========================================")
    log("APPLICATION SHUTDOWN REQUESTED")
    log("==========================================")

    stop_copilot()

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
        text="Anything Factory agent console ready.\n",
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

    # --------------------------------------------------
    # ENTER: Submit terminal command
    # --------------------------------------------------

    @bindings.add("enter")
    def submit_command(event):

        command = input_area.text.strip()

        input_area.text = ""

        if not command:
            return

        if command.lower() == "/stop":

            stop_copilot()

        elif command.lower() in ("/exit", "/quit"):

            shutdown_application()
            event.app.exit()

        else:

            emit("")
            emit(f"Unknown command: {command}")
            emit("Available commands: /stop, /exit")

    # --------------------------------------------------
    # CTRL+C: Shut down the entire application
    # --------------------------------------------------

    @bindings.add("c-c", eager=True)
    def ctrl_c(event):

        shutdown_application()
        event.app.exit()

    # --------------------------------------------------
    # ESC: Shut down the entire application
    # --------------------------------------------------

    @bindings.add("escape", eager=True)
    def escape(event):

        shutdown_application()
        event.app.exit()

    # --------------------------------------------------
    # UI LAYOUT
    # --------------------------------------------------

    root = HSplit([

        Window(
            FormattedTextControl(
                " ANYTHING FACTORY  |  INTERACTIVE AGENT CONSOLE "
            ),
            height=1,
            style="class:header"
        ),

        Frame(
            output_area,
            title="Live agent output"
        ),

        Frame(
            input_area,
            title="Commands: /stop | /exit | Esc to quit"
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

        lines = (current + message + "\n").splitlines()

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


# ======================================================
# APPLICATION ENTRY POINT
# ======================================================

if __name__ == "__main__":

    print("==========================================")
    print("       ANYTHING FACTORY MCP API")
    print("==========================================")

    print(f"Operating system: {platform_name()}")
    print(f"API:              http://127.0.0.1:{PORT}")
    print(f"Responses:        http://127.0.0.1:{PORT}/v1/responses")
    print(f"MCP:              {MCP_URL}")
    print(f"Copilot:          {COPILOT_PATH or 'NOT FOUND'}")

    print("")
    print("MCP tools:", ", ".join(get_mcp_tool_names()))
    print("Copilot timeout:", COPILOT_TIMEOUT, "seconds")
    print(f"Agent runtime limit: {AGENT_MAX_RUNTIME / 60:.0f} minutes")
    print(f"Timeout label: {AGENT_TIMEOUT_LABEL}")
    print(f"n8n webhook: {N8N_TIMEOUT_WEBHOOK}")
    print("")

    if not COPILOT_PATH:

        print("WARNING: Copilot CLI was not found.")
        print("Install Copilot CLI or add it to your PATH.")
        print("")

    print("Starting Flask server...")
    print("==========================================")

    try:

        start_flask_server()

        print("Flask server started.")

        # Start independent agent runtime monitor.
        runtime_monitor = threading.Thread(
            target=monitor_agent_runtime,
            daemon=True
        )

        runtime_monitor.start()

        print("Agent runtime monitor started.")
        print("Starting interactive terminal...")

        asyncio.run(run_terminal_ui())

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
        log("Anything Factory has shut down.")
