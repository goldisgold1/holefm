"""v236 wake endpoints: the Grok bots' webhook routine URL + key (task_v236, Vincent 2026-10-29 09:28 ICT "we need a better loop
where it onyl wake up when needed and call upon").

Secrets live in secrets/wake_endpoints.json (0600, root only, outside the dashboard web root). They never reach code, git, logs,
the dashboard, MCP output or the result JSON: everything shown is masked crsr_****last4. Non-secret knobs (caps, coalescing
window, header names, success test) are in state/wake_config.json (core/wake_dispatch.py DEFAULTS).

  python3 -m core.wake_config list                 bots, configured yes/no, masked key, enabled
  python3 -m core.wake_config set producer         reads 2 lines from stdin: the routine's "POST to" URL, then its key (no echo)
  python3 -m core.wake_config disable producer     keep the URL + key, stop waking (enable producer turns it back on)
  python3 -m core.wake_config clear producer       forget the URL + key
  python3 -m core.wake_config probe producer       one harmless POST {"v":1,"event":"probe"} (the bot's prompt ignores it)
Bots: producer, publisher, analyst, strategist, story_maker, rosie (v238: Rosie, the COO-side bot that relays to Elle),
chief (v239: the Chief of Staff, woken when the other bots need watching: stuck items, failed wakes, caps, account alerts,
new CEO blockers), carousel_maker (v245: the Carousel Maker, woken for the weekly carousel plan; it learns only from Elle via Rosie).
Run it on the server as root (Vincent, or the Chief of Staff through the existing secure route). Never paste a key in a chat."""
from __future__ import annotations

import fcntl
import getpass
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRETS = ROOT / "secrets" / "wake_endpoints.json"
BOTS = ("producer", "publisher", "analyst", "strategist", "story_maker", "rosie", "chief", "carousel_maker", "image_producer", "growth", "coder", "market", "labeller")   # market-bot-1111 + labeller-1202   # v238: + Rosie (COO
# side); v239: + COS; v245: + Carousel Maker
LABEL = {"producer": "Producer", "publisher": "Publisher", "analyst": "Analyst", "strategist": "Strategist", "story_maker": "Story Maker",
         "rosie": "Rosie", "chief": "Chief of Staff", "carousel_maker": "Carousel Maker", "image_producer": "Image Producer",
         "growth": "Growth", "coder": "Coder", "market": "Market", "labeller": "Labeller"}   # 2026-11-06 L30 (+market v253)
ALIASES = {"chief_of_staff": "chief", "cos": "chief",      # v239: wake_ack bot="Chief of Staff" / "COS" works too
           "carousels": "carousel_maker", "carousel": "carousel_maker", "carousels_maker": "carousel_maker",
           "image": "image_producer", "images": "image_producer", "growth_bot": "growth", "engineer": "coder"}   # 2026-11-06 L30   # v245
BOTS = BOTS + ("reviewer",)   # checklist-1203: the Reel Inspector (HoleBot agent "Reviewer"); shadow verdicts, never gates posting
LABEL["reviewer"] = "Reviewer"
ALIASES.update({"inspector": "reviewer", "reel_inspector": "reviewer", "reel_reviewer": "reviewer"})


def bot_id(name) -> str | None:
    """'Producer', 'story maker', 'Story Maker', 'story_maker' -> 'story_maker'; 'Chief of Staff' / 'COS' -> 'chief'; else None."""
    k = re.sub(r"[\s\-]+", "_", str(name or "").strip().lower())
    k = ALIASES.get(k, k)
    return k if k in BOTS else None


def mask(key: str | None) -> str:
    k = str(key or "")
    if not k:
        return ""
    return (k[:5] if k.startswith("crsr_") else "") + "****" + k[-4:] if len(k) > 8 else "****"


def _read() -> dict:
    try:
        d = json.loads(SECRETS.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d: dict) -> None:
    SECRETS.parent.mkdir(parents=True, exist_ok=True)
    tmp = SECRETS.with_name(SECRETS.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, SECRETS)


class _Lock:
    def __enter__(self):
        SECRETS.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(SECRETS.with_name(".wake_endpoints.lock"), "a")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def endpoint(bot: str) -> dict | None:
    """{url, key, enabled} for the dispatcher (root only). None = not configured."""
    e = _read().get(bot) or {}
    if not (e.get("url") and e.get("key")):
        return None
    return {"url": e["url"], "key": e["key"], "enabled": e.get("enabled", True) is not False}


def public() -> dict:
    """Configured / enabled / masked key per bot. Safe to show anywhere."""
    d = _read()
    out = {}
    for b in BOTS:
        e = d.get(b) or {}
        ok = bool(e.get("url") and e.get("key"))
        out[b] = {"configured": ok, "enabled": ok and e.get("enabled", True) is not False,
                  "key": mask(e.get("key")) if ok else "", "set_at": e.get("set_at"), "set_by": e.get("set_by")}
    return out


def validate(url: str, key: str, cfg: dict | None = None) -> None:
    cfg = cfg or {}
    allow = cfg.get("url_allow") or ["https://api2.cursor.sh/automations/webhook/"]
    url, key = str(url or "").strip(), str(key or "").strip()
    if not any(url.startswith(a) for a in allow) or not re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d{2,5})?/[A-Za-z0-9_\-/]+", url):
        raise ValueError("the URL must be the routine's 'POST to' address (" + ", ".join(allow) + "<routine-id>, no query string)")
    pre = cfg.get("key_prefix", "crsr_")
    if not key.startswith(pre) or len(key) < len(pre) + 8 or re.search(r"\s", key):
        raise ValueError(f"the key must be the routine's secret ({pre}...), one line, no spaces")


def set_endpoint(bot: str, url: str, key: str, by: str = "owner (server CLI)") -> dict:
    b = bot_id(bot)
    if not b:
        raise ValueError("bot must be one of " + ", ".join(BOTS))
    import wake_dispatch as WD
    validate(url, key, WD.config())
    with _Lock():
        d = _read()
        d[b] = {"url": url.strip(), "key": key.strip(), "enabled": True, "set_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "set_by": str(by)[:80]}
        _write(d)
    WD.endpoint_changed(b, "set")
    return public()[b]


def set_enabled(bot: str, on: bool) -> dict:
    b = bot_id(bot)
    if not b:
        raise ValueError("bot must be one of " + ", ".join(BOTS))
    with _Lock():
        d = _read()
        if b not in d:
            raise ValueError(f"{LABEL[b]} is not configured")
        d[b]["enabled"] = bool(on)
        _write(d)
    import wake_dispatch as WD
    WD.endpoint_changed(b, "enabled" if on else "disabled")
    return public()[b]


def clear(bot: str) -> dict:
    b = bot_id(bot)
    if not b:
        raise ValueError("bot must be one of " + ", ".join(BOTS))
    with _Lock():
        d = _read()
        d.pop(b, None)
        _write(d)
    import wake_dispatch as WD
    WD.endpoint_changed(b, "cleared")
    return public()[b]


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("list", "set", "enable", "disable", "clear", "probe"):
        print(__doc__)
        return 2
    cmd, bot = argv[0], (argv[1] if len(argv) > 1 else "")
    try:
        if cmd == "list":
            for b, e in public().items():
                print(f"{LABEL[b]:<12} {'configured' if e['configured'] else 'not configured':<15} "
                      f"{'enabled' if e['enabled'] else 'off':<8} {e['key']}")
            return 0
        if cmd == "set":
            if sys.stdin.isatty():
                url = input("POST to (URL): ").strip()
                key = getpass.getpass("key (hidden): ").strip()
            else:
                lines = [x.strip() for x in sys.stdin.read().splitlines() if x.strip()]
                if len(lines) < 2:
                    raise ValueError("send 2 lines on stdin: the URL, then the key")
                url, key = lines[0], lines[1]
            e = set_endpoint(bot, url, key)
            print(f"{LABEL[bot_id(bot)]}: saved, key {e['key']}, enabled. Next: python3 -m core.wake_config probe {bot_id(bot)}")
            return 0
        if cmd in ("enable", "disable"):
            e = set_enabled(bot, cmd == "enable")
            print(f"{LABEL[bot_id(bot)]}: {'enabled' if e['enabled'] else 'disabled'}")
            return 0
        if cmd == "clear":
            clear(bot)
            print(f"{LABEL[bot_id(bot)]}: URL and key removed")
            return 0
        if cmd == "probe":
            import wake_dispatch as WD
            r = WD.probe(bot_id(bot) or "")
            print(json.dumps(r, indent=1))
            return 0 if r.get("ok") else 1
    except ValueError as exc:
        print("error:", exc, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
