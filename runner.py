import os
import time
import threading
import subprocess
import queue

from flask import Flask, request, jsonify

app = Flask(__name__)

REPO_PATH = os.environ.get("REPO_PATH", r"D:\projects\Anything-Factory")
REPO = os.environ.get("GITHUB_REPO", "nikholt1/Anything-Factory")

MAX_RUNTIME = 1800       # 30 minutes
STUCK_TIMEOUT = 300     # 5 minutes without output

process = None
agent = {}
lock = threading.Lock()


def monitor():
    global process

    output_queue = queue.Queue()
    output = []

    def reader():
        for line in process.stdout:
            output_queue.put(line)
        output_queue.put(None)

    threading.Thread(target=reader, daemon=True).start()

    reader_finished = False

    while process.poll() is None or not reader_finished:

        with lock:
            if agent.get("kill"):
                process.kill()
                agent["status"] = "killed"
                return

        if time.time() - agent["started"] > MAX_RUNTIME:
            process.kill()
            agent["status"] = "timeout"
            return

        try:
            line = output_queue.get(timeout=0.5)

            if line is None:
                reader_finished = True
                continue

            output.append(line)
            agent["last_output"] = time.time()

        except queue.Empty:
            pass

        agent["stuck"] = (
            time.time() - agent["last_output"] > STUCK_TIMEOUT
        )

    result = "".join(output)
    agent["output"] = result[-5000:]

    if "WAITING_FOR_HUMAN:" in result:
        question = result.split("WAITING_FOR_HUMAN:", 1)[1].strip()

        subprocess.run(
            ["gh", "issue", "edit", str(agent["issue_id"]),
             "--repo", REPO, "--add-label", "waiting for human"],
            cwd=REPO_PATH
        )

        subprocess.run(
            ["gh", "issue", "comment", str(agent["issue_id"]),
             "--repo", REPO, "--body", question],
            cwd=REPO_PATH
        )

        agent["status"] = "waiting_for_human"

    elif process.returncode == 0:
        agent["status"] = "completed"

    else:
        agent["status"] = "failed"

    agent["finished"] = time.time()


@app.route("/prompt", methods=["POST"])
def prompt():

    global process, agent

    data = request.json

    for field in ("id", "name", "description"):
        if field not in data:
            return jsonify({"error": f"Missing {field}"}), 400

    with lock:
        if process and process.poll() is None:
            return jsonify({"error": "Agent already running"}), 409

        issue_id = str(data["id"])

        prompt_text = f"""
You are a coding agent working on GitHub issue #{issue_id}.

Repository: {REPO}
Issue: {data['name']}
Description: {data['description']}

Rules:
- Work exclusively on branch issue-{issue_id}.
- Create the branch from main.
- Never commit or push to main.
- You may modify any files necessary in the repository.
- Implement the task and run relevant tests.
- Commit your changes to your issue branch.
- Create a pull request when finished.
- If you require human input, stop and output:

WAITING_FOR_HUMAN:
Your question here

Do not ask questions interactively.
"""

        process = subprocess.Popen(
            ["copilot", "-p", prompt_text,
             "--allow-all-tools", "--no-ask-user", "-s"],
            cwd=REPO_PATH,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )

        agent = {
            "issue_id": issue_id,
            "name": data["name"],
            "status": "running",
            "started": time.time(),
            "last_output": time.time(),
            "stuck": False,
            "kill": False,
            "output": ""
        }

    threading.Thread(target=monitor, daemon=True).start()

    return jsonify({"status": "started", "issue_id": issue_id}), 202


@app.route("/health", methods=["GET"])
def health():

    if not agent:
        return jsonify({"status": "idle"})

    result = agent.copy()

    if result.get("started"):
        result["runtime_seconds"] = int(time.time() - result["started"])

    if result.get("last_output"):
        result["idle_seconds"] = int(time.time() - result["last_output"])

    result.pop("kill", None)

    return jsonify(result)


@app.route("/kill", methods=["POST"])
def kill():

    with lock:
        if not process or process.poll() is not None:
            return jsonify({"error": "No running agent"}), 404

        agent["kill"] = True

    return jsonify({"status": "kill requested"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=4322)