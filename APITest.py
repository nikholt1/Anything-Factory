
from flask import Flask, request, jsonify, Response
import subprocess
import uuid
import time
import json

app = Flask(__name__)

API_KEY = "local"
MODEL = "local-agent"
COPILOT_TIMEOUT = 120


@app.before_request
def inspect_request():

    print("\n========== INCOMING REQUEST ==========")
    print("Method:", request.method)
    print("URL:", request.url)
    print("Headers:")

    for key, value in request.headers.items():
        # Do not print API keys
        if key.lower() == "authorization":
            value = "Bearer [REDACTED]"

        print(f"  {key}: {value}")

    print("Body:", request.get_data(as_text=True))
    print("======================================\n")

    key = request.headers.get("Authorization", "")

    if key != f"Bearer {API_KEY}":
        return jsonify({
            "error": {
                "message": "Invalid API key",
                "type": "authentication_error"
            }
        }), 401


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


def extract_text(content):

    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts = []

        for item in content:
            if isinstance(item, str):
                parts.append(item)

            elif isinstance(item, dict):
                text = item.get("text")

                if text:
                    parts.append(text)

        return "\n".join(parts)

    if isinstance(content, dict):
        return content.get("text", "")

    return ""


def extract_prompt(data):

    prompt_parts = []

    # Include system/developer instructions
    instructions = extract_text(data.get("instructions", ""))

    if instructions:
        prompt_parts.append(instructions)

    # Extract the actual input
    input_data = data.get("input", "")

    if isinstance(input_data, str):
        prompt_parts.append(input_data)

    elif isinstance(input_data, list):

        for item in input_data:

            if isinstance(item, str):
                prompt_parts.append(item)
                continue

            if not isinstance(item, dict):
                continue

            role = item.get("role", "")
            content = extract_text(item.get("content", ""))

            if content:
                prompt_parts.append(
                    f"{role.upper()}:\n{content}"
                    if role else content
                )

    return "\n\n".join(prompt_parts).strip()


def run_copilot(prompt):

    if not prompt:
        raise RuntimeError("No prompt was provided")

    print("\n========== STARTING COPILOT ==========")
    print("Prompt:\n", prompt)
    print("======================================\n")

    try:

        result = subprocess.run(
            ["copilot", "-p", prompt, "-s"],
            capture_output=True,
            text=True,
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
            raise RuntimeError(
                "Copilot CLI returned an empty response"
            )

        print("======================================\n")

        return result.stdout.strip()

    except subprocess.TimeoutExpired:
        raise RuntimeError("Copilot CLI timed out")

    except FileNotFoundError:
        raise RuntimeError(
            "Could not find Copilot CLI. Check PATH."
        )


@app.route("/v1/responses", methods=["POST"])
def responses():

    data = request.get_json(silent=True) or {}

    print("\n========== EXTRACTED REQUEST ==========")
    print("Model:", data.get("model"))
    print("Input:", data.get("input"))
    print("Instructions:", data.get("instructions"))
    print("Tools:", data.get("tools"))
    print("Tool choice:", data.get("tool_choice"))
    print("Streaming:", data.get("stream"))
    print("=======================================\n")

    # Extract the actual prompt sent by n8n
    prompt = extract_prompt(data)

    # Execute GitHub Copilot CLI with that prompt
    try:
        response_text = run_copilot(prompt)

    except RuntimeError as e:
        return jsonify({
            "error": {
                "message": str(e),
                "type": "server_error"
            }
        }), 500

    response_id = f"resp_{uuid.uuid4().hex}"
    message_id = f"msg_{uuid.uuid4().hex}"
    created_at = int(time.time())

    output = [{
        "id": message_id,
        "type": "message",
        "status": "completed",
        "role": "assistant",
        "content": [{
            "type": "output_text",
            "text": response_text,
            "annotations": []
        }]
    }]

    usage = {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0
    }

    # Non-streaming response
    if not data.get("stream", False):

        return jsonify({
            "id": response_id,
            "object": "response",
            "created_at": created_at,
            "status": "completed",
            "error": None,
            "incomplete_details": None,
            "model": MODEL,
            "output": output,
            "usage": usage
        })

    # Streaming response (SSE)
    def generate():

        def event(event_type, payload):
            return (
                f"event: {event_type}\n"
                f"data: {json.dumps(payload)}\n\n"
            )

        yield event("response.created", {
            "type": "response.created",
            "response": {
                "id": response_id,
                "object": "response",
                "created_at": created_at,
                "status": "in_progress",
                "model": MODEL
            }
        })

        yield event("response.output_item.added", {
            "type": "response.output_item.added",
            "output_index": 0,
            "item": {
                "id": message_id,
                "type": "message",
                "status": "in_progress",
                "role": "assistant",
                "content": []
            }
        })

        yield event("response.content_part.added", {
            "type": "response.content_part.added",
            "item_id": message_id,
            "output_index": 0,
            "content_index": 0,
            "part": {
                "type": "output_text",
                "text": "",
                "annotations": []
            }
        })

        yield event("response.output_text.delta", {
            "type": "response.output_text.delta",
            "item_id": message_id,
            "output_index": 0,
            "content_index": 0,
            "delta": response_text
        })

        yield event("response.output_text.done", {
            "type": "response.output_text.done",
            "item_id": message_id,
            "output_index": 0,
            "content_index": 0,
            "text": response_text
        })

        yield event("response.content_part.done", {
            "type": "response.content_part.done",
            "item_id": message_id,
            "output_index": 0,
            "content_index": 0,
            "part": {
                "type": "output_text",
                "text": response_text,
                "annotations": []
            }
        })

        yield event("response.output_item.done", {
            "type": "response.output_item.done",
            "output_index": 0,
            "item": output[0]
        })

        yield event("response.completed", {
            "type": "response.completed",
            "response": {
                "id": response_id,
                "object": "response",
                "created_at": created_at,
                "status": "completed",
                "model": MODEL,
                "output": output,
                "usage": usage
            }
        })

        yield "data: [DONE]\n\n"

    return Response(
        generate(),
        content_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no"
        }
    )


if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=4322,
        debug=False,
        threaded=True
    )
