
import json
import urllib.request
import urllib.error

WEBHOOK_URL = "http://127.0.0.1:5678/webhook/91e6b54a-3370-4e14-9027-7435c0737d35"

payload = {
    "issueNumber": "25",
    "label": "Stuck"
}

print("Sending test webhook...")
print(json.dumps(payload, indent=4))

try:

    data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        WEBHOOK_URL,
        data=data,
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(req, timeout=15) as response:

        print("\nWebhook response:")
        print("HTTP status:", response.status)
        print(response.read().decode("utf-8"))

        print("\nTest completed successfully.")

except urllib.error.HTTPError as exc:

    print("HTTP error:", exc.code)
    print(exc.read().decode("utf-8"))

except Exception as exc:

    print("Test failed:", exc)
