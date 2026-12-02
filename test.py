
from flask import Flask, request, jsonify, Response
import uuid
import time
import json
import urllib.request
import urllib.error

app = Flask(__name__)

# ======================================================
# CONFIGURATION
# ======================================================

API_KEY = "local"
MODEL = "local-agent"

# Must match the active n8n Webhook node's Production URL.
N8N_TOOL_ENDPOINT = (
    "http://127.0.0.1:5678/webhook/anything-factory-tool"
)

AVAILABLE_TOOLS = [
    "Search_Graph_Rag",
    "Set_In_Progress",
    "Set_Done",
    "Set_Waiting_for_Human"
]


# ======================================================
# AUTHENTICATION
# ======================================================

@app.before_request
def authenticate():

    key = request.headers.get("Authorization", "")

    if key != f"Bearer {API_KEY}":
        return jsonify({"error": "Invalid API key"}), 401


# ======================================================
# N8N TOOL EXECUTION
# ======================================================

def execute_n8n_tool(tool_name, arguments):

    if tool_name not in AVAILABLE_TOOLS:
        raise ValueError(f"Unknown tool: {tool_name}")

    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be a JSON object")

    payload = {
        "toolName": tool_name,
        "arguments": arguments
    }

    print("\n========== N8N TOOL CALL ==========")
    print("Tool:", tool_name)
    print("Arguments:", json.dumps(arguments, indent=2))
    print("Endpoint:", N8N_TOOL_ENDPOINT)
    print("==================================")

    req = urllib.request.Request(
        N8N_TOOL_ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            result = response.read().decode("utf-8")

            print("\n========== N8N RESPONSE ==========")
            print(result)
            print("==================================\n")

            return result

    except urllib.error.HTTPError as e:

        error_body = e.read().decode(
            "utf-8",
            errors="replace"
        )

        raise RuntimeError(
            f"n8n returned HTTP {e.code}: {error_body}"
        )

    except urllib.error.URLError as e:

        raise RuntimeError(
            f"Could not reach n8n: {e}"
        )


# ======================================================
# MCP TOOL DEFINITIONS
# Each workflow is exposed as its own MCP tool.
# ======================================================

MCP_TOOLS = [
    {
        "name": tool_name,
        "description": (
            f"Execute the {tool_name} workflow through n8n. "
            "Provide the arguments required by that workflow."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": True
        }
    }
    for tool_name in AVAILABLE_TOOLS
]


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

        print("Returning MCP tools:")
        for tool in MCP_TOOLS:
            print(" -", tool["name"])

        return jsonify({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "tools": MCP_TOOLS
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

            # The MCP tool name is now the actual workflow name.
            result = execute_n8n_tool(
                tool_name,
                arguments
            )

            return jsonify({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": result
                        }
                    ],
                    "isError": False
                }
            })

        except Exception as e:

            error_message = str(e)

            print("\nMCP TOOL FAILED:")
            print(error_message)

            return jsonify({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": error_message
                        }
                    ],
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
        "data": [
            {
                "id": MODEL,
                "object": "model",
                "created": int(time.time()),
                "owned_by": "local"
            }
        ]
    })



@app.route("/v1/responses", methods=["POST"])
def responses():

    data = request.get_json(silent=True) or {}

    print("\n========== INCOMING MODEL REQUEST ==========")
    print(json.dumps(data, indent=2))
    print("============================================")

    # --------------------------------------------------
    # CHECK WHETHER N8N HAS RETURNED A TOOL RESULT
    # --------------------------------------------------


    # --------------------------------------------------
    # CHECK AND PRINT TOOL RESULTS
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

            # Pretty-print JSON when possible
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

        print("\n============================================")


    # --------------------------------------------------
    # PHASE 2: TOOL HAS EXECUTED
    # Return hello as the final model response.
    # --------------------------------------------------

    if tool_result_received:

        print("\nTool result received from n8n.")
        print("Returning final response: hello")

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
    # PHASE 1: FORCE A TOOL CALL
    # --------------------------------------------------

    tool_name = "Search_Graph_Rag"
    tool_arguments = {}

    # Inspect the tools n8n supplied.
    supplied_tools = data.get("tools", [])

    supplied_names = []

    for tool in supplied_tools:

        name = tool.get("name")

        if not name and isinstance(tool.get("function"), dict):
            name = tool["function"].get("name")

        if name:
            supplied_names.append(name)

    print("\n========== AVAILABLE N8N TOOLS ==========")
    print(json.dumps(supplied_names, indent=2))
    print("=========================================")

    print("\n========== FORCING TOOL CALL ==========")
    print("Tool:", tool_name)
    print("Arguments:", json.dumps(tool_arguments))
    print("=======================================")

    if supplied_names and tool_name not in supplied_names:

        return jsonify({
            "error": (
                f"Tool '{tool_name}' was not supplied by n8n. "
                f"Available tools: {supplied_names}"
            )
        }), 400

    call_id = f"call_{uuid.uuid4().hex}"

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
    print("n8n:      ", N8N_TOOL_ENDPOINT)

    print("\nAvailable MCP tools:")

    for tool in AVAILABLE_TOOLS:
        print(" -", tool)

    print("\nCopilot execution: handled by connected agent")
    print("MCP tools: ENABLED")
    print("==========================================\n")

    app.run(
        host="0.0.0.0",
        port=4322,
        debug=False,
        threaded=True
    )
