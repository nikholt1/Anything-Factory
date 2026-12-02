
from flask import Flask, request, jsonify, Response
import uuid
import time
import json
import threading
from collections import deque

app = Flask(__name__)

# ======================================================
# CONFIGURATION
# ======================================================

API_KEY = "local"
MODEL = "local-agent"

MCP_WINDOW_SECONDS = 15
MCP_TIMEOUT_SECONDS = 120

# Dynamically populated from tools supplied by n8n.
N8N_TOOLS = []
N8N_TOOL_DEFINITIONS = []

# MCP request queue and synchronization.
MCP_PENDING = deque()
MCP_CALLS = {}
MCP_LOCK = threading.Lock()


# ======================================================
# AUTHENTICATION
# ======================================================

@app.before_request
def authenticate():

    key = request.headers.get("Authorization", "")

    if key != f"Bearer {API_KEY}":
        return jsonify({"error": "Invalid API key"}), 401


# ======================================================
# MCP REQUEST QUEUE
# ======================================================

def get_next_mcp_call():

    with MCP_LOCK:

        if MCP_PENDING:
            return MCP_PENDING.popleft()

    return None


def resolve_mcp_call(call_id, output):

    with MCP_LOCK:

        call = MCP_CALLS.get(call_id)

        if call:
            call["result"] = output
            call["event"].set()

            print("\n========== MCP CALL RESOLVED ==========")
            print("Call ID:", call_id)
            print("=======================================")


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

    print("\n========== MCP CALL QUEUED ==========")
    print("Tool:", tool_name)
    print("Call ID:", call_id)
    print("Arguments:", json.dumps(arguments, indent=2))
    print("=====================================")

    # Wait for n8n to execute the tool and return its result.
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
# BUILD MCP TOOL DEFINITIONS
# ======================================================

def get_mcp_tools():

    mcp_tools = []

    for tool in N8N_TOOL_DEFINITIONS:

        name = tool.get("name")

        if not name and isinstance(tool.get("function"), dict):
            name = tool["function"].get("name")

        description = tool.get("description", "")
        parameters = tool.get("parameters", {})

        if isinstance(tool.get("function"), dict):

            function = tool["function"]

            description = function.get(
                "description",
                description
            )

            parameters = function.get(
                "parameters",
                parameters
            )

        if not name:
            continue

        mcp_tools.append({
            "name": name,
            "description": description,
            "inputSchema": parameters or {
                "type": "object",
                "properties": {},
                "additionalProperties": True
            }
        })

    return mcp_tools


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
    print(json.dumps(data, indent=2))
    print("=================================")

    # --------------------------------------------------
    # NOTIFICATIONS
    # --------------------------------------------------

    if method == "notifications/initialized":
        return Response(status=202)

    # --------------------------------------------------
    # INITIALIZE
    # --------------------------------------------------

    if method == "initialize":

        return jsonify({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": params.get(
                    "protocolVersion",
                    "2024-11-05"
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

    # --------------------------------------------------
    # PING
    # --------------------------------------------------

    if method == "ping":

        return jsonify({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {}
        })

    # --------------------------------------------------
    # LIST TOOLS
    # --------------------------------------------------

    if method == "tools/list":

        mcp_tools = get_mcp_tools()

        print("\n========== RETURNING MCP TOOLS ==========")

        for tool in mcp_tools:
            print(" -", tool["name"])

        print("=========================================")

        return jsonify({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "tools": mcp_tools
            }
        })

    # --------------------------------------------------
    # CALL TOOL
    # --------------------------------------------------

    if method == "tools/call":

        tool_name = params.get("name")
        arguments = params.get("arguments") or {}

        print("\n========== MCP TOOL EXECUTION ==========")
        print("Requested tool:", tool_name)
        print("Arguments:", json.dumps(arguments, indent=2))
        print("========================================")

        try:

            if not N8N_TOOLS:

                raise RuntimeError(
                    "No tools have been received from n8n yet. "
                    "Trigger an n8n request first."
                )

            if tool_name not in N8N_TOOLS:

                raise ValueError(
                    f"Unknown tool: {tool_name}. "
                    f"Available tools: {N8N_TOOLS}"
                )

            if not isinstance(arguments, dict):
                raise ValueError(
                    "Tool arguments must be a JSON object."
                )

            # Queue request and wait for n8n to execute it.
            result = queue_mcp_call(
                tool_name,
                arguments
            )

            return jsonify({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{
                        "type": "text",
                        "text": (
                            result
                            if isinstance(result, str)
                            else json.dumps(
                                result,
                                ensure_ascii=False
                            )
                        )
                    }],
                    "isError": False
                }
            })

        except Exception as e:

            print("\nMCP TOOL FAILED:")
            print(str(e))

            return jsonify({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{
                        "type": "text",
                        "text": str(e)
                    }],
                    "isError": True
                }
            })

    # --------------------------------------------------
    # UNKNOWN METHOD
    # --------------------------------------------------

    return jsonify({
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {
            "code": -32601,
            "message": f"Method not found: {method}"
        }
    })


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
# RESPONSES API
# ======================================================

@app.route("/v1/responses", methods=["POST"])
def responses():

    global N8N_TOOLS
    global N8N_TOOL_DEFINITIONS

    data = request.get_json(silent=True) or {}

    print("\n========== INCOMING MODEL REQUEST ==========")
    print(json.dumps(data, indent=2))
    print("============================================")

    # --------------------------------------------------
    # SAVE N8N TOOLS
    # --------------------------------------------------

    supplied_tools = data.get("tools", [])
    supplied_names = []

    for tool in supplied_tools:

        name = tool.get("name")

        if not name and isinstance(tool.get("function"), dict):
            name = tool["function"].get("name")

        if name:
            supplied_names.append(name)

    if supplied_names:

        N8N_TOOLS = supplied_names.copy()
        N8N_TOOL_DEFINITIONS = supplied_tools.copy()

    print("\n========== SAVED N8N TOOLS ==========")
    print(json.dumps(N8N_TOOLS, indent=2))
    print("=====================================")

    # --------------------------------------------------
    # CHECK FOR TOOL RESULTS
    # --------------------------------------------------

    incoming = data.get("input", [])

    if isinstance(incoming, dict):
        incoming = [incoming]

    tool_outputs = [
        item for item in incoming
        if isinstance(item, dict)
        and item.get("type") == "function_call_output"
    ]

    tool_result_received = len(tool_outputs) > 0

    if tool_result_received:

        print("\n========== TOOL OUTPUTS RECEIVED ==========")

        for index, item in enumerate(tool_outputs, 1):

            call_id = item.get("call_id")
            output = item.get("output")

            print(f"\n--- TOOL RESULT {index} ---")
            print("Call ID:", call_id)
            print("Raw output:")

            try:

                parsed_output = (
                    json.loads(output)
                    if isinstance(output, str)
                    else output
                )

                print(json.dumps(
                    parsed_output,
                    indent=2,
                    ensure_ascii=False
                ))

            except (json.JSONDecodeError, TypeError):

                print(output)

            # Deliver the result to the waiting MCP request.
            resolve_mcp_call(call_id, output)

        print("\n============================================")

        # Preserve the original test response.
        return jsonify({
            "id": f"resp_{uuid.uuid4().hex}",
            "object": "response",
            "created_at": int(time.time()),
            "status": "completed",
            "model": MODEL,
            "output": [{
                "id": f"msg_{uuid.uuid4().hex}",
                "type": "message",
                "status": "completed",
                "role": "assistant",
                "content": [{
                    "type": "output_text",
                    "text": "hello",
                    "annotations": []
                }]
            }],
            "usage": {
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0
            }
        })

    # --------------------------------------------------
    # WAIT 15 SECONDS FOR MCP REQUEST
    # --------------------------------------------------

    print(
        f"\nWaiting {MCP_WINDOW_SECONDS} seconds "
        "for an MCP tool request..."
    )

    for remaining in range(MCP_WINDOW_SECONDS, 0, -1):

        print(f"MCP window: {remaining} seconds remaining")
        time.sleep(1)

    # --------------------------------------------------
    # CHECK MCP QUEUE
    # --------------------------------------------------

    mcp_call = get_next_mcp_call()

    if mcp_call:

        tool_name = mcp_call["name"]
        tool_arguments = mcp_call["arguments"]
        call_id = mcp_call["call_id"]

        print("\n========== EXECUTING MCP REQUEST ==========")
        print("Tool:", tool_name)
        print("Call ID:", call_id)
        print("Arguments:", json.dumps(tool_arguments, indent=2))
        print("===========================================")

    else:

        # Original hardcoded test behaviour.
        tool_name = "Search_Graph_Rag"
        tool_arguments = {}
        call_id = f"call_{uuid.uuid4().hex}"

        print("\nNo MCP request received.")
        print("Using original hardcoded test call.")

    # --------------------------------------------------
    # VALIDATE TOOL
    # --------------------------------------------------

    if N8N_TOOLS and tool_name not in N8N_TOOLS:

        return jsonify({
            "error": (
                f"Tool '{tool_name}' was not supplied by n8n. "
                f"Available tools: {N8N_TOOLS}"
            )
        }), 400

    # --------------------------------------------------
    # RETURN FUNCTION CALL TO N8N
    # --------------------------------------------------

    print("\n========== RETURNING FUNCTION CALL ==========")
    print("Tool:", tool_name)
    print("Arguments:", json.dumps(tool_arguments))
    print("Call ID:", call_id)
    print("=============================================")

    return jsonify({
        "id": f"resp_{uuid.uuid4().hex}",
        "object": "response",
        "created_at": int(time.time()),
        "status": "completed",
        "model": MODEL,
        "output": [{
            "id": f"fc_{uuid.uuid4().hex}",
            "type": "function_call",
            "call_id": call_id,
            "name": tool_name,
            "arguments": json.dumps(tool_arguments),
            "status": "completed"
        }],
        "usage": {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0
        }
    })


# ======================================================
# START SERVER
# ======================================================

if __name__ == "__main__":

    print("\n==========================================")
    print("       ANYTHING FACTORY MCP API")
    print("==========================================")

    print("API:       http://127.0.0.1:4322")
    print("Responses: http://127.0.0.1:4322/v1/responses")
    print("MCP:       http://127.0.0.1:4322/mcp")

    print("\nWaiting for n8n to supply tools...")
    print("MCP tools: ENABLED")
    print("MCP window:", MCP_WINDOW_SECONDS, "seconds")
    print("==========================================\n")

    app.run(
        host="0.0.0.0",
        port=4322,
        debug=False,
        threaded=True
    )
