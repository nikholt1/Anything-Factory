from flask import Flask, request, jsonify, Response
import uuid
import time
import json
import threading
import subprocess
from collections import deque

app = Flask(__name__)

# ======================================================
# CONFIGURATION
# ======================================================

API_KEY = "local"
MODEL = "local-agent"

COPILOT_PATH = r"C:\nvm4w\nodejs\copilot.cmd"
COPILOT_TIMEOUT = 1800

MCP_TIMEOUT_SECONDS = 120
RESPONSES_POLL_INTERVAL = 0.25

MCP_URL = "http://127.0.0.1:4322/mcp"

# Tools supplied by n8n.
N8N_TOOLS = []
N8N_TOOL_DEFINITIONS = []

CURRENT_AGENT_PROMPT = ""

# MCP request queue.
MCP_PENDING = deque()
MCP_CALLS = {}
MCP_LOCK = threading.Lock()
MCP_QUEUE_EVENT = threading.Event()

# Copilot execution state.
AGENT_DONE = threading.Event()
AGENT_RESULT = None
AGENT_ERROR = None
AGENT_RUNNING = False
AGENT_LOCK = threading.Lock()

WORKFLOW_LOCK = threading.Lock()


# ======================================================
# PROMPT NORMALIZATION
# ======================================================

def normalize_prompt(prompt):

    if not isinstance(prompt, str):
        return ""

    return " ".join(prompt.split())


# ======================================================
# AUTHENTICATION
# ======================================================

@app.before_request
def authenticate():

    key = request.headers.get("Authorization", "")

    if key != f"Bearer {API_KEY}":
        return jsonify({"error": "Invalid API key"}), 401


# ======================================================
# TOOL DEFINITIONS FROM N8N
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
        raise ValueError("n8n tools must be supplied as a list.")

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

    print("\n========== N8N TOOLS RECEIVED ==========")
    print("Number of tools:", len(N8N_TOOLS))

    for tool in N8N_TOOL_DEFINITIONS:

        name = extract_tool_name(tool)
        function = tool.get("function", {})

        description = (
            function.get("description", "")
            if isinstance(function, dict)
            else tool.get("description", "")
        )

        print("TOOL:", name)
        print("DESCRIPTION:", description)

    print("========== TOOL LIST SAVED =============")

    return len(N8N_TOOLS)


# ======================================================
# HARDCODED MCP TOOL DEFINITIONS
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
            "Set a GitHub issue status to Done after "
            "the task has been completed successfully."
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
    }

]


def get_mcp_tools():

    # TEMPORARY: Explicitly expose the four MCP tools.
    return MCP_TOOL_DEFINITIONS

    # ==================================================
    # DYNAMIC MCP TOOL DEFINITIONS FROM N8N
    # ==================================================
    #
    # Uncomment this section and remove the return above
    # when you want MCP tools to be generated dynamically.
    #
    # mcp_tools = []
    #
    # for tool in N8N_TOOL_DEFINITIONS:
    #
    #     function = tool.get("function")
    #
    #     if isinstance(function, dict):
    #
    #         name = function.get("name")
    #         description = function.get("description", "")
    #         parameters = function.get("parameters", {})
    #
    #     else:
    #
    #         name = tool.get("name")
    #         description = tool.get("description", "")
    #         parameters = tool.get("parameters", {})
    #
    #     if not name:
    #         continue
    #
    #     mcp_tools.append({
    #         "name": name,
    #         "description": description,
    #         "inputSchema": parameters or {
    #             "type": "object",
    #             "properties": {},
    #             "additionalProperties": True
    #         }
    #     })
    #
    # return mcp_tools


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
            print("No waiting MCP call for:", call_id)
            return False

        call["result"] = output
        call["event"].set()

        print("\n========== MCP CALL RESOLVED ==========")
        print("Call ID:", call_id)
        print("=======================================")

        return True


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

    print("\n========== MCP CALL QUEUED ==========")
    print("Tool:", tool_name)
    print("Call ID:", call_id)
    print("Arguments:", json.dumps(
        arguments,
        indent=2,
        ensure_ascii=False
    ))
    print("=====================================")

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

    print("\n========== MCP REQUEST ==========")
    print(json.dumps(data, indent=2, ensure_ascii=False))
    print("=================================")

    # Notifications do not require a JSON-RPC response.
    if method == "notifications/initialized":
        return Response(status=202)

    # MCP initialization.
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

    # MCP ping.
    if method == "ping":

        return jsonify({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {}
        })

    # Return the four explicitly registered tools.
    if method == "tools/list":

        tools = get_mcp_tools()

        print("\n========== RETURNING MCP TOOLS ==========")

        for tool in tools:
            print(" -", tool["name"])

        print("=========================================")

        response = {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "tools": tools
            }
        }

        print("\n========== FULL MCP TOOLS/LIST RESPONSE ==========")
        print(json.dumps(response, indent=2, ensure_ascii=False))
        print("===================================================")

        return jsonify(response)

    # Execute an MCP tool.
    if method == "tools/call":

        tool_name = params.get("name")
        arguments = params.get("arguments") or {}

        print("\n========== MCP TOOL EXECUTION ==========")
        print("Tool:", tool_name)
        print("Arguments:", json.dumps(
            arguments,
            indent=2,
            ensure_ascii=False
        ))
        print("========================================")

        try:

            # Validate against the four registered MCP tools.
            if tool_name not in get_mcp_tool_names():

                raise ValueError(
                    f"Unknown MCP tool: {tool_name}. "
                    f"Available tools: {get_mcp_tool_names()}"
                )

            if not isinstance(arguments, dict):

                raise ValueError(
                    "Tool arguments must be a JSON object."
                )

            # Validate required arguments.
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

            # Forward the call to n8n through the queue.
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

            print("\nMCP TOOL FAILED:")
            print(str(exc))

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

    # Unknown MCP method.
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

                    text = part.get("text", "")

                    if text:
                        parts.append(text)

            return normalize_prompt(" ".join(parts))

    return ""


# ======================================================
# BUILD COPILOT PROMPT
# ======================================================

def build_agent_prompt():

    if not CURRENT_AGENT_PROMPT:
        raise RuntimeError("No prompt was provided.")

    prompt = normalize_prompt(CURRENT_AGENT_PROMPT)

    print("\n========== COPILOT PROMPT ==========")
    print(prompt)
    print("====================================")

    print("Prompt length:", len(prompt))
    print("Prompt contains newline:", "\n" in prompt)

    return prompt


# ======================================================
# RUN GITHUB COPILOT CLI
# ======================================================

def run_copilot(agent_prompt):

    if not agent_prompt:
        raise RuntimeError("No prompt was provided.")

    prompt = normalize_prompt(agent_prompt)

    command = subprocess.list2cmdline([
        COPILOT_PATH,
        "-p",
        prompt,
        "-s",
        "--allow-tool=anything-factory"
    ])

    print("\n========== STARTING COPILOT CLI ==========")
    print("Command:", COPILOT_PATH)
    print("Prompt:", prompt)
    print("Prompt length:", len(prompt))
    print("Prompt contains newline:", "\n" in prompt)

    process = subprocess.Popen(
        command,
        shell=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1
    )

    print("Copilot process started. PID:", process.pid)
    print("========== LIVE COPILOT OUTPUT ==========")

    output_lines = []

    def read_output():

        for line in process.stdout:
            print(line, end="", flush=True)
            output_lines.append(line)

    reader = threading.Thread(
        target=read_output,
        daemon=True
    )

    reader.start()

    try:

        return_code = process.wait(
            timeout=COPILOT_TIMEOUT
        )

    except subprocess.TimeoutExpired:

        process.kill()
        process.wait()

        raise RuntimeError("Copilot CLI timed out.")

    reader.join()

    output = "".join(output_lines).strip()

    print("\n========== COPILOT PROCESS EXITED ==========")
    print("Return code:", return_code)
    print("============================================")

    if return_code != 0:

        raise RuntimeError(
            output or f"Copilot exited with code {return_code}"
        )

    if not output:
        raise RuntimeError("Copilot returned an empty response.")

    return output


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

        print("\n========== COPILOT RESULT ==========")
        print(result)
        print("====================================")

    except Exception as exc:

        with AGENT_LOCK:
            AGENT_ERROR = str(exc)
            AGENT_RESULT = None

        print("\n========== COPILOT ERROR ==========")
        print(str(exc))
        print("===================================")

    finally:

        with AGENT_LOCK:
            AGENT_RUNNING = False

        AGENT_DONE.set()


def start_copilot():

    global AGENT_RESULT
    global AGENT_ERROR
    global AGENT_RUNNING

    agent_prompt = build_agent_prompt()

    with AGENT_LOCK:

        if AGENT_RUNNING:
            raise RuntimeError(
                "A Copilot agent is already running."
            )

        AGENT_RESULT = None
        AGENT_ERROR = None
        AGENT_RUNNING = True
        AGENT_DONE.clear()

    print("\n========== LAUNCHING COPILOT WORKER ==========")

    thread = threading.Thread(
        target=copilot_worker,
        args=(agent_prompt,),
        daemon=True
    )

    thread.start()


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

    print("\n========== RETURNING FUNCTION CALL TO N8N ==========")
    print("Tool:", mcp_call["name"])
    print("Call ID:", mcp_call["call_id"])
    print("Arguments:", json.dumps(
        mcp_call["arguments"],
        indent=2,
        ensure_ascii=False
    ))
    print("====================================================")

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

    if AGENT_ERROR:

        return jsonify({
            "error": AGENT_ERROR
        }), 500

    return make_response([{
        "id": f"msg_{uuid.uuid4().hex}",
        "type": "message",
        "status": "completed",
        "role": "assistant",
        "content": [{
            "type": "output_text",
            "text": AGENT_RESULT or "Copilot completed.",
            "annotations": []
        }]
    }])


# ======================================================
# WAIT FOR COPILOT TOOL REQUEST OR COMPLETION
# ======================================================

def wait_for_agent_or_tool():

    print("\n========== WAITING FOR COPILOT OR MCP ==========")

    while True:

        mcp_call = get_next_mcp_call()

        if mcp_call:

            # The MCP tool must also exist in the n8n tool list.
            if mcp_call["name"] not in N8N_TOOLS:

                error = (
                    f"MCP tool '{mcp_call['name']}' was called, "
                    f"but n8n did not supply a matching tool. "
                    f"n8n tools: {N8N_TOOLS}"
                )

                print("\n========== TOOL FORWARDING FAILED ==========")
                print(error)
                print("============================================")

                resolve_mcp_call(
                    mcp_call["call_id"],
                    json.dumps({"error": error})
                )

                continue

            return make_function_call(mcp_call)

        if AGENT_DONE.is_set():

            print("\nCopilot execution completed.")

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

    global CURRENT_AGENT_PROMPT

    data = request.get_json(silent=True) or {}

    print("\n========== INCOMING MODEL REQUEST ==========")
    print(json.dumps(data, indent=2, ensure_ascii=False))
    print("============================================")

    incoming = data.get("input", [])

    if isinstance(incoming, dict):
        incoming = [incoming]

    # 1. Save tools supplied by n8n.

    supplied_tools = data.get("tools", [])

    if supplied_tools:

        try:
            save_n8n_tools(supplied_tools)

        except Exception as exc:

            return jsonify({
                "error": f"Could not save n8n tools: {exc}"
            }), 400

    # 2. Save the original assignment.

    original_prompt = extract_user_prompt(incoming)

    if original_prompt:

        CURRENT_AGENT_PROMPT = normalize_prompt(original_prompt)

        print("\n========== ORIGINAL ASSIGNMENT ==========")
        print(CURRENT_AGENT_PROMPT)
        print("=========================================")
        print("Prompt length:", len(CURRENT_AGENT_PROMPT))
        print("Contains newline:", "\n" in CURRENT_AGENT_PROMPT)

    # 3. Handle tool outputs returned by n8n.

    tool_outputs = [
        item for item in incoming
        if isinstance(item, dict)
        and item.get("type") == "function_call_output"
    ]

    for item in tool_outputs:

        call_id = item.get("call_id")
        output = item.get("output", "")

        print("\n========== N8N TOOL OUTPUT ==========")
        print("Call ID:", call_id)
        print("Output:", output)
        print("=====================================")

        resolved = resolve_mcp_call(
            call_id,
            output
        )

        if not resolved:

            print(
                "WARNING: Tool output did not match "
                "a waiting MCP request."
            )

    # 4. Start Copilot after receiving tools and prompt.

    if not AGENT_RUNNING and not AGENT_DONE.is_set():

        if not CURRENT_AGENT_PROMPT:

            return jsonify({
                "error": "No original assignment was received."
            }), 400

        if not N8N_TOOLS:

            return jsonify({
                "error": "No tools were supplied by n8n."
            }), 400

        try:

            with WORKFLOW_LOCK:

                if not AGENT_RUNNING and not AGENT_DONE.is_set():
                    start_copilot()

        except Exception as exc:

            return jsonify({
                "error": f"Could not start Copilot: {exc}"
            }), 500

    # 5. Wait for Copilot to request a tool or finish.

    if AGENT_RUNNING or AGENT_DONE.is_set():

        return wait_for_agent_or_tool()

    return jsonify({
        "error": "Copilot was not started."
    }), 500


# ======================================================
# START SERVER
# ======================================================

if __name__ == "__main__":

    print("\n==========================================")
    print("       ANYTHING FACTORY MCP API")
    print("==========================================")

    print("API:       http://127.0.0.1:4322")
    print("Responses: http://127.0.0.1:4322/v1/responses")
    print("MCP:       " + MCP_URL)
    print("Copilot:   " + COPILOT_PATH)

    print("\nWaiting for n8n to supply tools and assignment...")
    print("Copilot CLI: ENABLED")
    print("MCP bridge: ENABLED")
    print("MCP tools:", ", ".join(get_mcp_tool_names()))
    print("Copilot timeout:", COPILOT_TIMEOUT, "seconds")

    print("==========================================\n")

    app.run(
        host="0.0.0.0",
        port=4322,
        debug=False,
        threaded=True
    )