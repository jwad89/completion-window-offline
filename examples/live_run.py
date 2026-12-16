"""Send one real background request with the window the tool picks, and record when it finished.

Costs money. Needs OPENAI_API_KEY in the environment. Standard library only.

    python -B examples/live_run.py --minutes 495 --model gpt-6-luna --log runs.jsonl

It submits a tiny prompt, polls GET /v1/responses/{id} every 60 seconds (the poll
interval caps how precisely the finish time is measured), and appends one JSON line:
requested window, the API's created_at, when this script first saw a terminal status,
elapsed minutes, whether that was inside the window, and the token usage the API reported.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from completion_window import trace  # noqa: E402

API = "https://api.openai.com/v1/responses"
TERMINAL = {"completed", "failed", "cancelled", "incomplete"}
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


def call(method, url, key, body=None, *, max_attempts=3, retry_delay=2.0):
    data = None if body is None else json.dumps(body).encode()
    for attempt in range(1, max_attempts + 1):
        request = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            if error.code not in RETRYABLE_STATUS or attempt == max_attempts:
                raise
        except (urllib.error.URLError, TimeoutError, socket.timeout):
            if attempt == max_attempts:
                raise
        time.sleep(retry_delay * (2 ** (attempt - 1)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--minutes", type=int, required=True)
    parser.add_argument("--model", default="gpt-6-luna")
    parser.add_argument("--prompt", default="Reply with the single word: ready.")
    parser.add_argument("--log", type=Path, default=Path("runs.jsonl"))
    parser.add_argument("--poll-seconds", type=int, default=60)
    args = parser.parse_args(argv)
    if args.poll_seconds < 1:
        parser.error("--poll-seconds must be at least 1.")
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        parser.error("Set OPENAI_API_KEY first.")
    plan = trace(args.minutes, False)
    if plan["request"] is None:
        parser.error(f"The tool chose {plan['choice']}; this example only measures 2h and 8h.")
    body = {"model": args.model, "input": args.prompt, **plan["request"]}
    submitted = time.time()
    response = call("POST", API, key, body)
    response_id = response.get("id")
    if not response_id:
        raise RuntimeError("API response did not include an id.")
    submission = {
        "event": "submitted",
        "response_id": response_id,
        "model": args.model,
        "window": plan["choice"],
        "window_minutes": plan["window_minutes"],
        "status": response.get("status"),
        "created_at": response.get("created_at") or submitted,
    }
    submission_log = args.log.with_suffix(".submitted.jsonl")
    with submission_log.open("a", encoding="utf-8") as log:
        log.write(json.dumps(submission) + "\n")
    print(json.dumps(submission), flush=True)
    limit = submitted + (plan["window_minutes"] + 60) * 60
    while response.get("status") not in TERMINAL and time.time() < limit:
        time.sleep(args.poll_seconds)
        response = call("GET", f"{API}/{response_id}", key)
    seen = time.time()
    created = response.get("created_at") or submitted
    elapsed = (seen - created) / 60 if response.get("status") in TERMINAL else None
    record = {
        "response_id": response_id,
        "model": args.model,
        "window": plan["choice"],
        "window_minutes": plan["window_minutes"],
        "status": response.get("status"),
        "created_at": created,
        "terminal_seen_at": seen if elapsed is not None else None,
        "elapsed_minutes": None if elapsed is None else round(elapsed, 1),
        "within_window": None if elapsed is None else elapsed <= plan["window_minutes"],
        "poll_seconds": args.poll_seconds,
        "usage": response.get("usage"),
    }
    with args.log.open("a", encoding="utf-8") as log:
        log.write(json.dumps(record) + "\n")
    print(json.dumps(record))
    return 0 if response.get("status") == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
