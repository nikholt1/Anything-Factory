from flask import Flask, request, jsonify, Response
import subprocess
import uuid
import time
import json
import urllib.request
import urllib.error
import threading
from pathlib import Path

app = Flask(__name__)

# ======================================================
# CONFIGURATION
# ======================================================

API_KEY = "local"
MODEL = "local-agent"

COPILOT_TIMEOUT = 120
N8N_TIMEOUT = 120

COPILOT_PATH = r"C:\nvm4w\nodejs\copilot.cmd"

# This must be the n8n Webhook URL that accepts:
# {"toolName": "Search_Graph_Rag", "arguments": {...}}
N8N_TOOL_ENDPOINT = "http://127.0.0.1:5678/webhook/anything-factory-tool"

MCP_HOST_URL = "http://127.0.0.1:4322/mcp"
MCP_PROTOCOL_VERSION = "2025-03-26"
MCP_SERVER_NAME = "anything-factory"
MCP_SERVER_VERSION = "1.0.0"

# The only tools the generic MCP caller is allowed to forward to n8n.
ALLOWED_TOOLS = {
    "Search_Graph_Rag",
    "Set_In_Progress",
    "Set_Done",
    "Set_Waiting_for_Human",
}

app.config["JSON_SORT_KEYS"] = False


# ======================================================
# LOGGING AND AUTHENTICATION
# ======================================================

@app.before_request
def inspect_request():
    print("\n========== INCOMING REQUEST ==========")
    print("Method:", request.method)
    print("URL:", request.url)

    for key, value in request.headers.items():
        if key.lower() == "authorization":
            value = "Bearer [REDACTED]"
        print(f"  {key}: {value}")

    # Avoid dumping large request bodies or secrets into logs.
    if request.path != "/v1/responses":
        print("Body:", request.get_data(as_text=True))
    else:
        print("Body: [omitted; Responses request]")
    print("======================================\n")

    key = request.headers.get("Authorization", "")
    if key != f"Bearer {API_KEY}":
        return jsonify({
            "error": {
                "message": "Invalid API key",
                "type": "authentication_error"
            }
        }), 401


# ======================================================
# COPILOT MCP REGISTRATION
# ======================================================

def register_mcp_with_copilot():
    """
    Register this Flask MCP server in the current Windows user's
    ~/.copilot/mcp-config.json. This is the persistent user-level
    configuration read by GitHub Copilot CLI.
    """
    config_dir = Path.home() / ".copilot"
    config_dir.mkdir(parents=True, exist_ok=True)
    config_path = config_dir / "mcp-config.json"

    if config_path.exists():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Invalid Copilot MCP config at {config_path}: {exc}"
            )
    else:
        config = {}

    if not isinstance(config, dict):
        raise RuntimeError("Copilot MCP configuration must be a JSON object")

    servers = config.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise RuntimeError("'mcpServers' in Copilot config must be an object")

    # Replace only our own named entry; preserve every other MCP server.
    servers[MCP_SERVER_NAME] = {
        "type": "http",
        "url": MCP_HOST_URL,
        "headers": {
            "Authorization": f"Bearer {API_KEY}"
        },
        "tools": ["call_tool"]
    }

    config_path.write_text(
        json.dumps(config, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print("\n========== COPILOT MCP REGISTERED ==========")
    print("Server:", MCP_SERVER_NAME)
    print("URL:", MCP_HOST_URL)
    print("Config:", str(config_path))
    print("Tool: call_tool")
    print("============================================\n")


# ======================================================
# N8N TOOL EXECUTION
# ======================================================

def n8n_request(tool_name, arguments):
    if tool_name not in ALLOWED_TOOLS:
        raise ValueError(f"Tool is not allowed: {tool_name}")

    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be a JSON object")

    payload = {
        "toolName": tool_name,
        "arguments": arguments
    }

    body = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        N8N_TOOL_ENDPOINT,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=N8N_TIMEOUT) as response:
            raw_result = response.read().decode("utf-8", errors="replace")

        try:
            return json.loads(raw_result)
        except json.JSONDecodeError:
            return {"result": raw_result}

    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"n8n returned HTTP {exc.code}: {error_body}"
        ) from exc

    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not connect to n8n: {exc}") from exc


# ======================================================
# MCP TOOL DEFINITION
# ======================================================

MCP_TOOLS = [
    {
        "name": "call_tool",
        "description": (
            "Execute one of the Anything Factory workflow tools through n8n. "
            "Set toolName to one of: Search_Graph_Rag, Set_In_Progress, "
            "Set_Done, Set_Waiting_for_Human. Put that tool's arguments "
            "inside the arguments object."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "toolName": {
                    "type": "string",
                    "enum": sorted(ALLOWED_TOOLS),
                    "description": "Exact name of the n8n workflow tool."
                },
                "arguments": {
                    "type": "object",
                    "description": "Arguments required by the selected n8n tool.",
                    "additionalProperties": True
                }
            },
            "required": ["toolName", "arguments"],
            "additionalProperties": False
        }
    }
]


# ======================================================
# MCP JSON-RPC HELPERS
# ======================================================

def rpc_result(request_id, result):
    return jsonify({
        "jsonrpc": "2.0",
        "id": request_id,
        "result": result
    })


def rpc_error(request_id, code, message):
    return jsonify({
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {
            "code": code,
            "message": message
        }
    }), 400


# ======================================================
# MCP ENDPOINT
# ======================================================

@app.route("/mcp", methods=["POST"])
def mcp():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return rpc_error(None, -32700, "Request body must be valid JSON")

    if data.get("jsonrpc") != "2.0":
        return rpc_error(data.get("id"), -32600, "Expected JSON-RPC 2.0")

    request_id = data.get("id")
    method = data.get("method")
    params = data.get("params") or {}

    if not isinstance(params, dict):
        return rpc_error(request_id, -32602, "params must be an object")

    print("\n========== MCP REQUEST ==========")
    print("Method:", method)
    print("Request:", json.dumps(data, indent=2, ensure_ascii=False))
    print("=================================\n")

    # MCP initialization handshake.
    if method == "initialize":
        requested_version = params.get("protocolVersion")
        supported_versions = {
            "2024-11-05",
            "2025-03-26"
        }
        protocol_version = (
            requested_version
            if requested_version in supported_versions
            else MCP_PROTOCOL_VERSION
        )

        return rpc_result(request_id, {
            "protocolVersion": protocol_version,
            "capabilities": {
                "tools": {
                    "listChanged": False
                }
            },
            "serverInfo": {
                "name": MCP_SERVER_NAME,
                "version": MCP_SERVER_VERSION
            },
            "instructions": (
                "Use call_tool to invoke the available Anything Factory "
                "workflow tools. Do not claim a tool was executed unless "
                "the call_tool response confirms it."
            )
        })

    # Notification: client has completed initialization.
    if method == "notifications/initialized":
        return Response(status=202)

    # MCP ping.
    if method == "ping":
        return rpc_result(request_id, {})

    # Tool discovery.
    if method == "tools/list":
        return rpc_result(request_id, {
            "tools": MCP_TOOLS
        })

    # Generic tool invocation.
    if method == "tools/call":
        mcp_tool_name = params.get("name")
        arguments = params.get("arguments") or {}

        if mcp_tool_name != "call_tool":
            return rpc_error(
                request_id,
                -32602,
                f"Unknown MCP tool: {mcp_tool_name}"
            )

        if not isinstance(arguments, dict):
            return rpc_error(
                request_id,
                -32602,
                "call_tool arguments must be an object"
            )

        tool_name = arguments.get("toolName")
        tool_arguments = arguments.get("arguments", {})

        if tool_name not in ALLOWED_TOOLS:
            return rpc_error(
                request_id,
                -32602,
                f"Unknown or disallowed workflow tool: {tool_name}"
            )

        if not isinstance(tool_arguments, dict):
            return rpc_error(
                request_id,
                -32602,
                "The nested arguments value must be an object"
            )

        print("\n========== FORWARDING TOOL TO N8N ==========")
        print("Tool:", tool_name)
        print("Arguments:", json.dumps(tool_arguments, indent=2))
        print("============================================\n")

        try:
            result = n8n_request(tool_name, tool_arguments)

            print("\n========== N8N TOOL RESULT ==========")
            print(json.dumps(result, indent=2, ensure_ascii=False))
            print("=====================================\n")

            return rpc_result(request_id, {
                "content": [{
                    "type": "text",
                    "text": json.dumps(result, ensure_ascii=False)
                }],
                "isError": False
            })

        except Exception as exc:
            print("N8N TOOL ERROR:", str(exc))

            return rpc_result(request_id, {
                "content": [{
                    "type": "text",
                    "text": str(exc)
                }],
                "isError": True
            })

    return rpc_error(
        request_id,
        -32601,
        f"Method not found: {method}"
    )


# ======================================================
# MCP SELF-TEST / PING
# ======================================================

def mcp_self_test():
    """
    Exercise the local MCP endpoint before starting Copilot:
    initialize -> initialized notification -> ping -> tools/list.
    This checks the MCP server itself; it does not execute an n8n tool.
    """
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream"
    }

    def post_rpc(payload, expect_response=True):
        req = urllib.request.Request(
            MCP_HOST_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=15) as response:
            body = response.read().decode("utf-8", errors="replace")
            if not expect_response or not body:
                return None
            return json.loads(body)

    initialize_result = post_rpc({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {
                "name": "anything-factory-self-test",
                "version": "1.0.0"
            }
        }
    })

    if not initialize_result or "result" not in initialize_result:
        raise RuntimeError(f"MCP initialize failed: {initialize_result}")

    post_rpc({
        "jsonrpc": "2.0",
        "method": "notifications/initialized"
    }, expect_response=False)

    ping_result = post_rpc({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "ping"
    })

    if not ping_result or "result" not in ping_result:
        raise RuntimeError(f"MCP ping failed: {ping_result}")

    tools_result = post_rpc({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/list"
    })

    tool_names = [
        item.get("name")
        for item in tools_result.get("result", {}).get("tools", [])
    ]

    if "call_tool" not in tool_names:
        raise RuntimeError(
            f"MCP tool discovery failed. Returned tools: {tool_names}"
        )

    print("\n========== MCP SELF-TEST PASSED ==========")
    print("Initialize: OK")
    print("Ping: OK")
    print("Discovered tools:", tool_names)
    print("==========================================\n")


# ======================================================
# RESPONSES API HELPERS
# ======================================================

def extract_text(content):
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text_value = item.get("text")
                if text_value:
                    parts.append(text_value)
        return "\n".join(parts)

    if isinstance(content, dict):
        return content.get("text", "")

    return ""


def extract_prompt(data):
    input_data = data.get("input", "")

    if isinstance(input_data, str):
        return input_data.strip()

    if isinstance(input_data, list):
        messages = []

        for item in input_data:
            if not isinstance(item, dict):
                continue

            if item.get("type") != "message":
                continue

            if item.get("role") != "user":
                continue

            content = extract_text(item.get("content", ""))
            if content:
                messages.append(content)

        return "\n".join(messages).strip()

    return ""


# ======================================================
# COPILOT CLI
# ======================================================

def run_copilot(prompt):
    if not prompt:
        raise RuntimeError("No prompt was provided")

    # Ensure Copilot knows this MCP server before starting a session.
    register_mcp_with_copilot()

    # Verify the local MCP endpoint and its tool list.
    mcp_self_test()

    agent_prompt = prompt + """

IMPORTANT MCP REQUIREMENTS:
- Use the "anything-factory" MCP server.
- Its available MCP tool is "call_tool".
- Use call_tool with toolName set to the exact workflow tool name.
- Available workflow tools: Search_Graph_Rag, Set_In_Progress,
  Set_Done, Set_Waiting_for_Human.
- Invoke Set_In_Progress when starting work.
- Invoke Search_Graph_Rag when repository/task context is needed.
- Invoke Set_Waiting_for_Human if blocked on human input.
- Invoke Set_Done only after the pull request has been created.
- Wait for actual tool results. Never claim a tool was called if it was not.
"""

    print("\n========== STARTING COPILOT ==========")
    print("Prompt:", repr(agent_prompt))
    print("======================================\n")

    # Keep the existing working Windows command invocation.
    command = (
        f'"{COPILOT_PATH}" '
        + subprocess.list2cmdline(["-p", agent_prompt, "-s"])
    )

    try:
        result = subprocess.run(
            ["cmd.exe", "/d", "/s", "/c", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=COPILOT_TIMEOUT
        )

        print("Return code:", result.returncode)
        print("CLI output:", result.stdout)
        print("CLI errors:", result.stderr)

        if result.returncode != 0:
            raise RuntimeError(
                result.stderr or "Copilot CLI failed"
            )

        if not result.stdout.strip():
            raise RuntimeError("Copilot returned an empty response")

        return result.stdout.strip()

    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Copilot CLI timed out") from exc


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
# RESPONSES ENDPOINT
# ======================================================

@app.route("/v1/responses", methods=["POST"])
def responses():
    data = request.get_json(silent=True) or {}
    user_prompt = extract_prompt(data)

    if not user_prompt:
        return jsonify({
            "error": {
                "message": "No user prompt provided",
                "type": "invalid_request_error"
            }
        }), 400

    print("\n========== INCOMING USER PROMPT ==========")
    print(user_prompt)
    print("===========================================\n")

    try:
        response_text = run_copilot(user_prompt)

    except Exception as exc:
        print("COPILOT ERROR:", str(exc))
        return jsonify({
            "error": {
                "message": str(exc),
                "type": "server_error"
            }
        }), 500

    return jsonify({
        "id": f"resp_{uuid.uuid4().hex}",
        "object": "response",
        "created_at": int(time.time()),
        "status": "completed",
        "error": None,
        "incomplete_details": None,
        "model": MODEL,
        "output": [{
            "id": f"msg_{uuid.uuid4().hex}",
            "type": "message",
            "status": "completed",
            "role": "assistant",
            "content": [{
                "type": "output_text",
                "text": response_text,
                "annotations": []
            }]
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
    print("Starting Local Copilot API...")
    print("Model:", MODEL)
    print("MCP:", MCP_HOST_URL)
    print("Responses:", "http://127.0.0.1:4322/v1/responses")
    print("n8n tool endpoint:", N8N_TOOL_ENDPOINT)
    print("Port: 4322")

    app.run(
        host="0.0.0.0",
        port=4322,
        debug=False,
        threaded=True
    )
