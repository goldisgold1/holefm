"""Register hole.fm's Stacked webhook ONCE and store its signing secret (empire-hud-1117 Task 6). NOT RUN until Vincent says so.

    python3 core/stacked_webhook_setup.py --yes-vincent-approved --key-file /root/stacked-webhooks-api.key [--creator <id>]

WHY       core/stacked_webhook.py answers 503 "webhook not set up" until /root/stacked-webhook.secret exists; this writes it.
KEY       a Stacked API key with the `webhooks:manage` scope, read from --key-file (0600) and never printed. Stacked allows ONE
          destination per API key per creator (an agency key without --creator = one agency-wide destination). HoleAI's own
          key may already own one, so a separate key is the safe choice; a 409 says the key is taken.
ONCE      Stacked's create has no Idempotency-Key ("naturally idempotent: one destination per key and creator"). So: list
          first and stop if any destination already points at our URL; then ONE POST, never retried. A timeout / network
          error = UNCERTAIN: list again before anything else (a destination whose secret we never saw must be deleted in
          Stacked and made again; the secret is shown only once).
SECRET    the response `secret` ("whsec_...") goes to --secret-out with O_EXCL + 0600; never printed or logged. An existing
          file stops the run (delete it on purpose first).
EVENTS    payment.succeeded, payment.refunded, payment.failed, subscription.created, subscription.renewed,
          subscription.cancelled, subscription.expired (the payment.* / subscription.* names in WEBHOOK_EVENT_TYPES and
          Stacked's WebhookEventType enum; bare "payment" / "subscription" are not valid names there and would get a 400).
UNPINNED."""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.stacked.com/external-service/v1/webhooks"
DEFAULT_URL = "https://dashboard.holeacquisition.com/api/stacked/webhook"
DEFAULT_SECRET_OUT = "/root/stacked-webhook.secret"
EVENTS = ["payment.succeeded", "payment.refunded", "payment.failed",
          "subscription.created", "subscription.renewed", "subscription.cancelled", "subscription.expired"]
TIMEOUT_S = 30


def _http(method: str, url: str, key: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {key}", "Accept": "application/json", **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def _err(d: dict) -> str:
    e = (d or {}).get("error")
    if isinstance(e, dict):
        return str(e.get("code") or e.get("message") or "")[:160]
    return str(e or (d or {}).get("message") or "")[:160]


def main(argv: list[str] | None = None, http=None) -> int:
    ap = argparse.ArgumentParser(description="Create hole.fm's Stacked webhook once (needs Vincent's OK).")
    ap.add_argument("--yes-vincent-approved", action="store_true")
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--creator", default=None, help="creatorUserId; omit for an agency-wide destination (agency key)")
    ap.add_argument("--secret-out", default=DEFAULT_SECRET_OUT)
    a = ap.parse_args(argv)
    http = http or _http
    if not a.yes_vincent_approved:
        print("REFUSED: registering a Stacked webhook needs Vincent's explicit OK. Re-run with --yes-vincent-approved once he said yes.")
        return 2
    if os.path.exists(a.secret_out):
        print(f"STOP: {a.secret_out} already exists. A webhook may already be set up; delete the file on purpose first.")
        return 3
    try:
        key = open(a.key_file, encoding="utf-8").read().strip()
    except OSError as exc:
        print(f"STOP: cannot read the API key file ({type(exc).__name__}).")
        return 3
    if not key:
        print("STOP: the API key file is empty.")
        return 3
    q = f"?{urllib.parse.urlencode({'creatorUserId': a.creator})}" if a.creator else ""
    try:
        code, listed = http("GET", API + q, key)
    except Exception as exc:  # noqa: BLE001
        print(f"STOP: listing webhooks failed ({type(exc).__name__}); nothing created.")
        return 4
    if code != 200:
        print(f"STOP: listing webhooks answered {code} {_err(listed)}; nothing created.")
        return 4
    hooks = listed.get("webhooks") or []
    ours = [h for h in hooks if str(h.get("url") or "").rstrip("/") == a.url.rstrip("/")]
    if ours:
        print(f"STOP: a webhook already points at {a.url} (id {ours[0].get('id')}, events {ours[0].get('events')}). Nothing created. "
              "If its secret is lost, delete it in Stacked and run this again.")
        return 5
    if hooks:
        print(f"note: this key already owns {len(hooks)} destination(s) elsewhere: {[h.get('url') for h in hooks]}; "
              "Stacked allows one per key per creator, so the create may answer 409.")
    body = {"url": a.url, "events": EVENTS}
    print(f"creating ONE webhook: url {a.url}, events {EVENTS}, scope {'creator ' + a.creator if a.creator else 'agency-wide'}")
    try:
        code, made = http("POST", API + q, key, body)          # ONE try, never retried (no idempotency key)
    except Exception as exc:  # noqa: BLE001
        print(f"UNCERTAIN: the create call failed with {type(exc).__name__}; Stacked may or may not have made it. Do NOT re-run "
              "blindly: list webhooks first (re-running this script does that and stops if ours exists).")
        return 6
    if code not in (200, 201):
        print(f"NOT CREATED: Stacked answered {code} {_err(made)}.")
        return 7
    secret = str(made.get("secret") or "")
    if not secret.startswith("whsec_"):
        print(f"CREATED id {made.get('id')} but the response had no usable secret; delete it in Stacked and run again.")
        return 8
    fd = os.open(a.secret_out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, secret.encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(a.secret_out, 0o600)
    print(f"CREATED webhook id {made.get('id')} at {made.get('createdAt')}: url {made.get('url')}, events {made.get('events')}. "
          f"Secret saved to {a.secret_out} (0600, not shown). The receiver accepts events from now on.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
