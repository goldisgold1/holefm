"""checklist-1203: the Reel Inspector's answers, its shadow verdict store and the per-line score.

Vincent, Dec 3 2026 (approved "alright"): the Reel Worker self-checks every frame and render (gate 1); the Reel Inspector (agent
"Reviewer", Gemini 4 Hydrogen) is gate 2 before posting; Elle stops approving and only audits the Inspector; both bots follow ONE
checklist, trained by an answer key and per-line scores, not by fine-tuning.

One home for the checklist: state/playbooks/reel_checklist.md (synced to the bot server's Shared/holefm-sync; each bot reads a
sha-checked copy CHECKLIST.md in its skill folder). Line ids are read from that file ("### <ID> · ..."), never listed here.

Shadow mode: verdict_save stores to state/reel_verdicts.jsonl and nothing reads that file to gate posting. Moving the Inspector into
Elle's place is the machine-qa-mode switch, flipped only after the Inspector passes 80% per line on the answer key.

    python3 -m core.reel_inspector lines
    python3 -m core.reel_inspector score --key <answer_key.json> --answers inspector=<answers.txt> [--answers worker=<file>]
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("RI_STATE_DIR") or ROOT / "state")
CHECKLIST = Path(os.environ.get("RI_CHECKLIST") or ROOT / "state" / "playbooks" / "reel_checklist.md")
STORE_NAME = "reel_verdicts.jsonl"
VERDICTS = ("PASS", "FAIL", "FIX", "UNSURE")
CONFIDENCE = ("high", "medium", "low")
BAR = 0.8              # Vincent's floor for the Inspector to replace Elle's approve (engineer skill: 90% target, 80% floor)
REQ_PREFIX = "reviewer-"
IMG_PREFIX = "img:"      # storycar-1203: picture verdicts (the checklist PIC_* lines), scored apart from Reels
_HEAD = re.compile(r"^###\s+([A-Z][A-Z_]*)\s+·", re.M)
_SEC = re.compile(r"^\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?$")


class Refused(ValueError):
    """An answer or verdict that breaks the format; the message says what to fix."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def line_ids(text: str | None = None) -> list[str]:
    """The checklist's line ids, in file order, from the file itself (or the given text)."""
    if text is None:
        text = CHECKLIST.read_text(encoding="utf-8")
    out = []
    for m in _HEAD.finditer(text):
        if m.group(1) not in out:
            out.append(m.group(1))
    return out


def _check(verdict: str, lines: list, seconds: str, confidence: str, saw: str, ids: list) -> tuple[str, list, str, str]:
    v = str(verdict or "").strip().upper()
    if v not in VERDICTS:
        raise Refused(f"verdict must be one of {', '.join(VERDICTS)} (got {verdict!r})")
    ls = [str(x).strip().upper() for x in lines or [] if str(x).strip()]
    ls = [x for x in ls if x not in ("OK", "-")] if v == "PASS" else ls
    unknown = [x for x in ls if x not in ids]
    if v == "PASS" and ls:
        raise Refused(f"PASS takes line id OK only; {'+'.join(ls)} means something is broken: answer FAIL, FIX or UNSURE")
    if unknown:
        raise Refused(f"unknown line id {'+'.join(unknown)}; the checklist lines are {', '.join(ids)}")
    if v != "PASS" and not ls:
        raise Refused(f"{v} needs at least one checklist line id ({', '.join(ids)})")
    sec = str(seconds or "-").strip().replace(" ", "")
    if sec != "-":
        if not _SEC.match(sec):
            raise Refused(f"second must be '-', a number or a range like 2-5.5 (got {seconds!r})")
        if "-" in sec:
            a, b = (float(x) for x in sec.split("-"))
            if a > b:
                raise Refused(f"second range {sec} runs backwards")
    c = str(confidence or "").strip().lower()
    if c not in CONFIDENCE:
        raise Refused(f"confidence must be high, medium or low (got {confidence!r})")
    if v != "PASS" and not str(saw or "").strip():
        raise Refused(f"{v} needs what you saw (the 6th part): the evidence comes with the verdict")
    return v, ls, sec, c


def parse_answer(line: str, ids: list | None = None) -> dict:
    """`file | verdict | lines | seconds | confidence [| saw]` -> dict, or Refused with the reason."""
    ids = ids if ids is not None else line_ids()
    parts = [p.strip() for p in str(line or "").strip().strip("`").split("|")]
    if len(parts) < 5:
        raise Refused(f"an answer has 5 or 6 fields split by | (file | verdict | line ids | second | confidence | what you saw); got {len(parts)}")
    f, verdict, lines, seconds, conf = parts[:5]
    saw = " | ".join(parts[5:]).strip()
    if not f:
        raise Refused("the file name is empty")
    v, ls, sec, c = _check(verdict, re.split(r"[+,\s]+", lines), seconds, conf, saw, ids)
    return {"file": f, "verdict": v, "lines": ls, "seconds": sec, "confidence": c, "saw": saw[:600]}


def parse_answers(text: str, ids: list | None = None) -> tuple[list[dict], list[str]]:
    """Every line with at least 4 '|' is an answer; other lines (chatter) are skipped. (rows, errors)."""
    ids = ids if ids is not None else line_ids()
    rows, errs = [], []
    for ln in str(text or "").splitlines():
        if ln.count("|") < 4:
            continue
        try:
            rows.append(parse_answer(ln, ids))
        except Refused as exc:
            errs.append(f"{ln.strip()[:80]}: {exc}")
    return rows, errs


# ------------------------------------------------------------------------------------------------------------ the verdict tool
def verdict_save(*, item: str, verdict: str, lines: list, seconds: str, confidence: str, saw: str, by: str, request_id: str,
                 ids: list | None = None, judge: str = "inspector") -> dict:
    """The Inspector's verdict on one Reel (rv id or answer-key file), stored in shadow: never read by any posting gate."""
    ids = ids if ids is not None else line_ids()
    rid = str(request_id or "")
    if not rid.startswith(REQ_PREFIX) or len(rid) > 120:
        raise Refused(f"request_id must start with {REQ_PREFIX} (the Reviewer's verdicts only), at most 120 characters")
    it = str(item or "").strip()
    if not it or len(it) > 120:
        raise Refused("item is the RV id (or the answer-key file name), 1-120 characters")
    v, ls, sec, c = _check(verdict, lines, seconds, confidence, saw, ids)
    STATE.mkdir(parents=True, exist_ok=True)
    store = STATE / STORE_NAME
    with open(STATE / ".reel_verdicts.lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if store.exists():
            for ln in store.read_text(encoding="utf-8").splitlines():
                try:
                    if json.loads(ln).get("request_id") == rid:
                        return {"saved": False, "why": "duplicate request_id", "gates_posting": False}
                except ValueError:
                    continue
        row = {"at": _now(), "item": it, "verdict": v, "lines": ls, "seconds": sec, "confidence": c, "saw": str(saw or "")[:600],
               "by": str(by or "")[:80], "judge": judge, "request_id": rid, "shadow": True, "kind": kind_of(it)}
        with open(store, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    live = inspector_live()
    routed = None
    if live and v in ("FAIL", "FIX") and kind_of(it) == "reel":
        try:
            try:
                from . import review_queue as _RQ
            except ImportError:
                import review_queue as _RQ
            if _RQ.STATE == STATE:
                routed = route_reel_verdict(it, row)
        except Exception as exc:  # noqa: BLE001  verdict is already saved; never fail save on routing
            routed = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    ret = {"saved": True, "shadow": not live, "gates_posting": live, "row": row}
    if routed is not None:
        ret["routed"] = routed
    return ret


def kind_of(item: str) -> str:
    """storycar-1203: a picture verdict's item is img:<id> (Story picture or carousel slide); everything else is a Reel."""
    return "image" if str(item or "").startswith(IMG_PREFIX) else "reel"


def stored_answers(judge: str = "inspector", kind: str | None = None) -> dict:
    """item -> newest stored verdict of that judge (for the score); kind image|reel keeps one kind (None = all)."""
    out = {}
    p = STATE / STORE_NAME
    if p.exists():
        for ln in p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("judge", "inspector") == judge and (kind is None or r.get("kind", kind_of(r.get("item"))) == kind):
                out[r["item"]] = r
    return out


# ------------------------------------------------------------------------------------------------------------ the score
def _bad(v) -> bool:
    return v in ("FAIL", "FIX")


def score(key: list, judges: dict) -> dict:
    """Per checklist line, per judge: flagged by the person (count), caught (non-PASS verdict citing the line), UNSURE, false
    alarms (cited on a row whose person decision lacks the line), rate and bar. Line OK = the person's passes the judge passed.
    UNSURE and missing answers are never a catch. Example rows (role example) are never scored."""
    rows = [k for k in key if k.get("role", "score") == "score"]
    names = sorted({ln for k in rows for ln in k.get("lines") or []} | {ln for a in judges.values() for x in a.values()
                                                                       for ln in x.get("lines") or []})
    rep = {"bar": BAR, "scored_rows": len(rows), "judges": {}, "pairs": {}}
    for name, ans in judges.items():
        lines = {}
        for ln in names:
            flagged = [k for k in rows if ln in (k.get("lines") or [])]
            caught = [k for k in flagged if _bad((ans.get(k["file"]) or {}).get("verdict")) and ln in ans[k["file"]].get("lines", [])]
            unsure = [k for k in flagged if (ans.get(k["file"]) or {}).get("verdict") == "UNSURE"]
            fa = [k for k in rows if ln not in (k.get("lines") or []) and _bad((ans.get(k["file"]) or {}).get("verdict"))
                  and ln in (ans.get(k["file"]) or {}).get("lines", [])]
            n = len(flagged)
            lines[ln] = {"flagged": n, "caught": len(caught), "unsure": len(unsure), "false_alarms": len(fa),
                         "rate": round(len(caught) / n, 3) if n else None, "meets_bar": bool(n) and len(caught) / n >= BAR}
        passes = [k for k in rows if k["decision"] == "PASS"]
        ok = [k for k in passes if (ans.get(k["file"]) or {}).get("verdict") == "PASS"]
        lines["OK"] = {"flagged": len(passes), "caught": len(ok), "unsure": sum(1 for k in passes if (ans.get(k["file"]) or {}).get("verdict") == "UNSURE"),
                       "false_alarms": None, "rate": round(len(ok) / len(passes), 3) if passes else None,
                       "meets_bar": bool(passes) and len(ok) / len(passes) >= BAR}
        exact = sum(1 for k in rows if (ans.get(k["file"]) or {}).get("verdict") == k["decision"])
        bad_truth = [k for k in rows if _bad(k["decision"])]
        rep["judges"][name] = {
            "lines": lines, "missing": sum(1 for k in rows if k["file"] not in ans),
            "verdict": {"exact": {"n": len(rows), "agree": exact},
                        "caught_bad": {"n": len(bad_truth), "agree": sum(1 for k in bad_truth if _bad((ans.get(k["file"]) or {}).get("verdict")))},
                        "passed_good": {"n": len(passes), "agree": len(ok)},
                        "unsure": sum(1 for k in rows if (ans.get(k["file"]) or {}).get("verdict") == "UNSURE")}}
    who = {**judges, "elle": {k["file"]: {"verdict": k["decision"], "lines": k.get("lines") or []} for k in rows}}
    order = [n for n in ("worker", "inspector") if n in who] + [n for n in who if n not in ("worker", "inspector", "elle")] + ["elle"]
    files = {k["file"] for k in rows}
    for i, a in enumerate(order):
        for b in order[i + 1:]:
            both = [f for f in files if f in who[a] and f in who[b] and who[a][f]["verdict"] != "UNSURE" and who[b][f]["verdict"] != "UNSURE"]
            rep["pairs"][f"{a}~{b}"] = {"n": len(both), "agree": sum(1 for f in both if _bad(who[a][f]["verdict"]) == _bad(who[b][f]["verdict"]))}
    return rep


def table(rep: dict) -> str:
    out = [f"Scored rows: {rep['scored_rows']} (examples left out). Bar {int(rep['bar'] * 100)}% per line. Counts beside every rate."]
    for name, j in rep["judges"].items():
        out += ["", f"{name}: missing {j['missing']}, UNSURE {j['verdict']['unsure']}; exact verdict {j['verdict']['exact']['agree']} of "
                f"{j['verdict']['exact']['n']}; caught bad {j['verdict']['caught_bad']['agree']} of {j['verdict']['caught_bad']['n']}; "
                f"passed good {j['verdict']['passed_good']['agree']} of {j['verdict']['passed_good']['n']}",
                "| line | person flagged | caught | rate | unsure | false alarms | bar |", "|---|---|---|---|---|---|---|"]
        for ln, s in j["lines"].items():
            rate = "-" if s["rate"] is None else f"{s['rate'] * 100:.0f}%"
            out.append(f"| {ln} | {s['flagged']} | {s['caught']} | {rate} | {s['unsure']} | {'-' if s['false_alarms'] is None else s['false_alarms']} | "
                       f"{'ok' if s['meets_bar'] else ('no data' if not s['flagged'] else 'under')} |")
    if rep["pairs"]:
        out += ["", "| pair | both answered | agree (pass vs not pass) |", "|---|---|---|"]
        out += [f"| {p} | {v['n']} | {v['agree']} |" for p, v in rep["pairs"].items()]
    return "\n".join(out)


def _load_answers(path: str) -> dict:
    p = Path(path)
    if p.suffix == ".json":
        d = json.loads(p.read_text(encoding="utf-8"))
        return {k: {"verdict": str(v.get("verdict", "")).upper(), "lines": v.get("lines") or []} for k, v in d.items()}
    rows, errs = parse_answers(p.read_text(encoding="utf-8"))
    for e in errs:
        print("refused:", e, file=sys.stderr)
    return {r["file"]: r for r in rows}




# ------------------------------------------------------------------------------------------------------------ v1-reviewer-qa 1207: live gate + wake_rows
REEL_SWITCH = STATE / "reel_inspector.json"
UPSTREAM_FILE = STATE / "upstream.json"
REELS_PER_WAKE = 10


def inspector_live(state_dir: Path | None = None) -> bool:
    """Live posting gate switch in state/upstream.json (switches.inspector_live == True). Default False (shadow)."""
    p = (state_dir or STATE) / "upstream.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("switches", {}).get("inspector_live") is True
    except (OSError, ValueError, AttributeError):
        return False


def wake_switch_on(state_dir: Path | None = None) -> bool:
    """Shadow wake switch in state/reel_inspector.json (wake == True)."""
    p = (state_dir or STATE) / "reel_inspector.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("wake") is True
    except (OSError, ValueError, AttributeError):
        return False


def reel_verdict(rv_id: str, judge: str = "inspector") -> dict | None:
    """Latest stored Reel verdict for rv_id, or None."""
    if not rv_id:
        return None
    return stored_answers(judge, kind="reel").get(str(rv_id))


def inspector_ok(rv_id: str, state_dir: Path | None = None) -> dict | None:
    """When switches.inspector_live is True, return approval dict iff the Reel Inspector's latest verdict is PASS."""
    if not inspector_live(state_dir):
        return None
    r = reel_verdict(rv_id)
    if r and r.get("verdict") == "PASS":
        return {"by": "Reel Inspector", "at": r.get("at"), "verdict": "PASS", "inspector": True, "lines": r.get("lines") or []}
    return None


def inspector_held_reason(rv_id: str) -> str:
    """Plain-English reason why a Reel is held when inspector_live is True."""
    r = reel_verdict(rv_id)
    if not r:
        return f"Awaiting Reel Inspector verdict for {rv_id} (inspector_live is on)"
    v = r.get("verdict")
    ls = "+".join(r.get("lines") or []) or "-"
    saw = str(r.get("saw") or "")[:140]
    if v == "UNSURE":
        return f"Reel Inspector UNSURE ({ls}): awaits Elle/Vincent — {saw}"
    return f"Reel Inspector {v} ({ls}): {saw}"


_RQ_REASON_MAP = {
    "FIRST_FRAME": "first_frame",
    "GLITCH": "motion",
    "CLOTHES": "outfit",
    "BACKGROUND": "background",
    "CAPTIONS": "text",
}


def route_reel_verdict(rv_id: str, row: dict | None = None) -> dict | None:
    """When switches.inspector_live is True, route a Reel Inspector FAIL/FIX verdict into review_queue.sendback
    as Machine reviewer (R-MACHINE-QA / R-REMAKE-OK / R-RENDER-CAP). Never overrides a human decision."""
    rv_id = str(rv_id or "").strip()
    if not rv_id or kind_of(rv_id) != "reel" or not inspector_live():
        return None
    r = row or reel_verdict(rv_id)
    if not r or str(r.get("verdict") or "").upper() not in ("FAIL", "FIX"):
        return None
    try:
        from . import review_queue as _RQ, reel_workspace as _RW, reel_post as _RP
    except ImportError:
        import review_queue as _RQ, reel_workspace as _RW, reel_post as _RP
    matches = [
        (c, v)
        for c in _RW._read().get("cards") or []
        for v in c.get("variants") or []
        if v.get("id") == rv_id
    ]
    ec_id = ""
    out = ""
    if len(matches) == 1:
        card, rv = matches[0]
        ec_id = str(card.get("id") or "")
        out = str(rv.get("output") or "")
        if not out:
            return {"skipped": "no output attached"}
        if _RP.publish_as_is(rv_id, out):
            return {"skipped": "person already approved for publish"}
        cur = (_RQ._store().get("items") or {}).get(rv_id) or {}
        if cur.get("state") == "rejected":
            return {"skipped": "already rejected in Review"}
        if cur.get("state") in ("approved", "sent_back", "sent_back_dry", "redo_ready") and cur.get("output") == out:
            if cur.get("by") not in (None, "", "Machine reviewer"):
                return {"skipped": f"person already decided ({cur.get('state')} by {cur.get('by')})"}
            if cur.get("state") in ("sent_back", "redo_ready"):
                return {"skipped": "already sent back for this file"}
    reasons: list[str] = []
    for ln in r.get("lines") or []:
        mapped = _RQ_REASON_MAP.get(str(ln).upper(), "other")
        if mapped not in reasons:
            reasons.append(mapped)
    if not reasons:
        reasons = ["other"]
    ls = "+".join(r.get("lines") or [])
    saw = str(r.get("saw") or "").strip()
    note = (f"Reel Inspector {r.get('verdict')} ({ls}): {saw}" if ls else f"Reel Inspector {r.get('verdict')}: {saw}")[:400]
    return _RQ.sendback("Machine reviewer", rv_id, ec_id, reasons=reasons, note=note)


def image_inspector_ok(key: str, state_dir: Path | None = None) -> dict | None:
    """When switches.inspector_live is True, return approval dict iff Image Inspector's latest verdict for img:<key> is PASS."""
    if not inspector_live(state_dir) or not key:
        return None
    item = key if str(key).startswith(IMG_PREFIX) else f"{IMG_PREFIX}{key}"
    r = stored_answers("inspector", kind="image").get(item)
    if r and r.get("verdict") == "PASS":
        return {"by": "Image Inspector", "at": r.get("at"), "verdict": "PASS", "inspector": True}
    return None


def _live_waiting_from_review_queue(done: dict) -> list[dict]:
    """Live Switch C path: read waiting Reels from inspector_live_queue.json / review_list_cache / review_queue.build(),
    returning only deduplicated Reels whose evidence pack is staged in state/inspector_packs/<rv_id>/."""
    import time
    from collections import Counter

    packs_dir = STATE / "inspector_packs"

    def _pack_ready(rid: str) -> bool:
        d = packs_dir / rid
        return (d / "metrics.json").exists() and (d / "face_strip.jpg").exists()

    # Fast path 1: lightweight cache written every 5 min by core.reel_face_pack build-live
    lq = STATE / "inspector_live_queue.json"
    if lq.exists():
        try:
            age = time.time() - lq.stat().st_mtime
            if age < 3600:
                data = json.loads(lq.read_text(encoding="utf-8"))
                items = data.get("items") or []
                out = []
                for it in items:
                    rid = str(it.get("rv_id") or "").strip()
                    if not rid or rid in done or not _pack_ready(rid):
                        continue
                    out.append({"rv_id": rid, "output": str(it.get("output") or ""), "account": str(it.get("account") or "")})
                return sorted(out, key=lambda x: x["rv_id"])
        except (OSError, ValueError):
            pass

    # Fast path 2: newest review_list_cache snapshot (< 1h old)
    rows_raw = None
    cache_dir = STATE / "review_list_cache"
    if cache_dir.is_dir():
        try:
            fs = sorted(cache_dir.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
            if fs and (time.time() - fs[0].stat().st_mtime) < 3600:
                cd = json.loads(fs[0].read_text(encoding="utf-8"))
                tabs = (cd.get("tabs") or {}) if isinstance(cd, dict) else {}
                rows_raw = [
                    r for trows in tabs.values() for r in (trows or [])
                    if isinstance(r, dict) and (r.get("review") or {}).get("state") in ("new", "redo_ready")
                ]
        except (OSError, ValueError):
            rows_raw = None

    # Fallback: live review_queue.build()
    if rows_raw is None:
        try:
            if str(ROOT / "core") not in sys.path:
                sys.path.insert(0, str(ROOT / "core"))
            import review_queue as RQ
            rq = RQ.build()
            rows_raw = [
                r for trows in (rq.get("tabs") or {}).values() for r in (trows or [])
                if isinstance(r, dict) and (r.get("review") or {}).get("state") in ("new", "redo_ready")
            ]
        except Exception:  # noqa: BLE001
            rows_raw = []

    counts = Counter(str(r.get("rv_id") or "").strip() for r in rows_raw)
    out = []
    seen = set()
    for r in rows_raw:
        rid = str(r.get("rv_id") or "").strip()
        if not rid or rid in seen or rid in done or counts[rid] > 1:
            continue
        if not _pack_ready(rid):
            continue
        seen.add(rid)
        out.append({"rv_id": rid, "output": str(r.get("output") or ""), "account": str(r.get("account") or "")})
    return sorted(out, key=lambda x: x["rv_id"])


def pending_reels(snap: dict | None = None) -> list[dict]:
    """Finished Reels with an output file that lack an Inspector verdict (for reel_review_due shadow/live wakes)."""
    done = stored_answers("inspector", kind="reel")
    rvs = []
    explicit_source = False
    if isinstance(snap, dict) and isinstance(snap.get("rvs"), (list, dict)):
        raw = snap["rvs"]
        rvs = list(raw.values()) if isinstance(raw, dict) else list(raw)
        explicit_source = True
    else:
        p = STATE / "reel_workspace.json"
        if p.exists():
            explicit_source = True
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                rvs = list((d.get("rvs") or {}).values()) if isinstance(d.get("rvs"), dict) else list(d.get("rvs") or [])
            except (OSError, ValueError):
                rvs = []
    if not explicit_source:
        return _live_waiting_from_review_queue(done)
    out = []
    for rv in rvs:
        if not isinstance(rv, dict):
            continue
        rid = str(rv.get("id") or "")
        if not rid or rid in done or not rv.get("output"):
            continue
        if str(rv.get("status") or "").lower() in ("archived", "dropped", "cancelled", "published"):
            continue
        out.append({"rv_id": rid, "output": str(rv.get("output") or ""), "account": str(rv.get("account") or "")})
    return sorted(out, key=lambda x: x["rv_id"])


def wake_rows(now=None, snap: dict | None = None) -> list[dict]:
    """Wake rows for det_reel_review_due: 1 wake item per Reel (up to REELS_PER_WAKE per batch) so wake_dispatch sends every rv_id in ref."""
    day = (now.date().isoformat() if now is not None else _now()[:10])
    pend = pending_reels(snap)[:REELS_PER_WAKE]
    rows = []
    for x in pend:
        rid = x["rv_id"]
        rows.append({
            "key": f"reelreview:{rid}",
            "bot": "reviewer",
            "event": "reel_review_due",
            "kind": "reel_review",
            "ref": rid,
            "rv_id": rid,
            "account": x.get("account") or "Finished Reels",
            "cluster": "",
            "due": day,
            "gone_means": "done",
            "note": f"inspect Reel {rid}",
        })
    if not wake_switch_on():
        for r in rows:
            r["held"] = "reel Inspector wakes are off (state/reel_inspector.json wake false)"
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="reel_inspector")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("lines")
    sc = sub.add_parser("score")
    sc.add_argument("--key", required=True)
    sc.add_argument("--answers", action="append", default=[], help="judge=file (answer lines or json file->verdict)")
    sc.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "lines":
        print(" ".join(line_ids()))
        return 0
    key = json.loads(Path(a.key).read_text(encoding="utf-8"))
    key = key.get("rows", key) if isinstance(key, dict) else key
    judges = {}
    for spec in a.answers:
        name, _, path = spec.partition("=")
        judges[name] = stored_answers(name) if path == "store" else _load_answers(path)
    rep = score(key, judges)
    print(json.dumps(rep, indent=1) if a.json else table(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
