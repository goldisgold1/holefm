"""label_key (sourcing2-1202): the answer key of the Reel label reader (B13) and its score per field (C-SL08).

Vincent Nov 30: "whath appenmed to that new labeling system u told me to lable 20 reels". He labels 20 Reels blind on the tracker's
Step 4 sheet (format: talking / skit / mirror / dance / does not fit; desire: one plain sentence or "Cannot tell"); the sheet saves
in the tracker page's own store (collection "labels"). This module is the server side:

  IMPORT  PC Claude reads that collection (ArtifactData list) into a JSON file and runs `import`; each row is appended to
          state/label_answer_key.jsonl with who, when, where from. Only Vincent's or Elle's rows count. A row whose request id
          carries a bot name (market-, gold-, grok-) is a bot write and never his label (decision A34), also in the cluster
          relabels of core/label_corrections.
  SCORE   per field, the reader's label against his, with the count beside the rate (engineer skill: 80% floor, 90% target):
            format    exact, on the closed list (the video reader's format_closed; an old label's format mapped by core/format_level)
            desire    his sentence vs the reader's desire_read needs a judge (meaning, not words): judge rows
                      {"kind": "desire_verdict", "code", "same": true|false, "judge"}; unjudged pairs are listed, never guessed
            cluster   his cluster relabels (core/label_corrections) vs the reader's cluster_guess (merge alias followed)
            grouping  open-list fields (C-SL05): pairs he put together kept together, pairs apart kept apart (never exact words)
          Only Reels read by the CURRENT reader count (read = video, lv 4); older reads are counted apart, never mixed in.
  TRUST   state/label_scores.json; trusted(field) is True only for a field scored at 80%+ on MIN_N+ Reels. The video re-read of
          the backlog (core/reel_labels reread, D11) runs only while the format field is trusted ("Label re-reads and the backlog
          wait on this score").
No model call. CLI:
    python -m core.label_key import FILE [--by Vincent] [--source tracker-step4]   # FILE = ArtifactData rows (json list, jsonl, or the out_dir folder)
    python -m core.label_key score [--write]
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("LABEL_KEY_STATE_DIR") or ROOT / "state")
PEOPLE = ("Vincent", "Elle")
try:   # sourcing2-1202 C-SL19: one definition of a bot write (core/answer_key)
    from answer_key import BOT_PREFIXES, bot_write
except ImportError:  # run as core.<module> without core/ on the path
    from core.answer_key import BOT_PREFIXES, bot_write
BOT_PREFIX = BOT_PREFIXES                           # decision A34 (one home: core/answer_key)
FLOOR, TARGET = 0.80, 0.90                          # engineer skill bar (TARGET 90, floor 80)
MIN_N = 15                                          # GUESS: of his 20 (2 of the sheet's Reels are not in the source store)
CLOSED = ("talking", "skit", "mirror", "dance", "does_not_fit")
CODE_OK = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
# The tracker Step 4 sheet (picked at random with a fixed seed, 4 per old format group).
SHEET = ("DfzmKgCiITj", "DfKPb9pBLAN", "DeNAtNmhdI1", "Df8Q-W2hMiU", "DfQIJDbT97W", "DgHKRGdxtj8", "DgAcyo6hSXJ", "Df88LWdSU4i",
         "De0GrqXvOGr", "Dex-1j8sS4t", "DfxDIErOGs-", "DfTBj4ioCI4", "DfxmSUOMlp5", "DgF0DllBJUb", "De-afRnhH71", "DfFz7wxIryy",
         "Df80e3fyTN2", "DeVDm_mOXhJ", "Df5UvTGBV98", "Df6SxUEyviB")
# sourcing2-1202: DfzmKgCiITj (mirror) and Df6SxUEyviB (dance) are no longer in state/sourcing.json, so the reader cannot read them.
# Their proposed swaps (same old format group, video on this server: a free re-read) are accepted too.
SHEET_SWAPS = ("DgFaHwkii4c", "DfNV5yVzt8a")


def key_path() -> Path:
    return STATE / "label_answer_key.jsonl"


def scores_path() -> Path:
    return STATE / "label_scores.json"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_bot(row: dict) -> bool:
    """A34: a write whose request id carries a bot name, or by anyone but Vincent / Elle, is never his label."""
    rid = str((row or {}).get("request_id") or "").strip().lower()
    return any(rid.startswith(p) for p in BOT_PREFIX) or (row or {}).get("by") not in PEOPLE


# ------------------------------------------------------------------ the key
def read_rows(p: Path | None = None) -> list:
    try:
        text = (p or key_path()).read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for ln in text.splitlines():
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("code"):
            out.append(r)
    return out


def _append(rows: list) -> None:
    p = key_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def sheet_rows(docs: list, by: str, source: str, request_id: str | None = None, sheet=SHEET + SHEET_SWAPS) -> tuple:
    """Pure: the tracker store's docs ([{"id": code, "data": {"format", "desire", "at"}}] as ArtifactData lists them) -> (rows,
    refused [(code, why)]). A row needs a code on the sheet and a closed format or a desire (sentence or "unsure")."""
    if by not in PEOPLE:
        raise PermissionError("only Vincent's or Elle's labels make the answer key")
    rows, refused = [], []
    for d in docs or []:
        if not isinstance(d, dict):
            continue
        code = str(d.get("id") or d.get("code") or "").strip()
        x = d.get("data") if isinstance(d.get("data"), dict) else d
        if not CODE_OK.match(code) or code not in sheet:
            refused.append((code, "not a Reel on the sheet"))
            continue
        fmt = str(x.get("format") or "").strip()
        des = " ".join(str(x.get("desire") or "").split())[:240]
        if fmt and fmt not in CLOSED:
            refused.append((code, f"format {fmt!r} is not on the sheet's list"))
            continue
        if not fmt and not des:
            refused.append((code, "empty"))
            continue
        doc_by = x.get("by") or d.get("by")
        if doc_by and doc_by != by:
            refused.append((code, f"written by {doc_by}, not {by}"))
            continue
        row = {"kind": "label", "code": code, "format": fmt or None, "desire": des or None, "by": by, "at": str(x.get("at") or _now()),
               "source": source, "imported_at": _now()}
        rid = request_id or x.get("request_id") or d.get("request_id")
        if rid:
            row["request_id"] = str(rid)
        if is_bot(row):
            refused.append((code, "a bot write (A34)"))
            continue
        rows.append(row)
    return rows, refused


def load_docs(p: Path) -> list:
    """The tracker store's docs from a file (a JSON list, one JSON per line) or a folder of <code>.json files (ArtifactData
    out_dir: the file name is the code when the doc does not say it)."""
    if p.is_dir():
        out = []
        for f in sorted(p.glob("*.json")):
            x = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(x, dict):
                out.append(x if (x.get("id") or x.get("code")) else {**x, "id": f.stem})
        return out
    text = p.read_text(encoding="utf-8")
    try:
        docs = json.loads(text)
    except ValueError:
        docs = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
    return docs if isinstance(docs, list) else [docs]


def import_sheet(docs: list, by: str = "Vincent", source: str = "tracker-step4", request_id: str | None = None) -> dict:
    rows, refused = sheet_rows(docs, by, source, request_id)
    if rows:
        _append(rows)
    return {"imported": len(rows), "refused": refused}


def key(rows: list | None = None) -> dict:
    """{code: his newest label row} (bot rows never count)."""
    out = {}
    for r in rows if rows is not None else read_rows():
        if r.get("kind", "label") == "label" and not is_bot(r):
            out[str(r["code"])] = r
    return out


JUDGES = PEOPLE + ("Claude",)   # who may judge "same meaning" (his sentence vs the reader's); never a bot (A34)


def verdicts(rows: list | None = None) -> dict:
    """{code: newest desire verdict row} ({"same": bool, "judge", "label_at"}): only a named judge, never a bot write, and only
    with the label it judged (label_at): a verdict on an older read never counts for a newer one."""
    out = {}
    for r in rows if rows is not None else read_rows():
        rid = str(r.get("request_id") or "").strip().lower()
        if (r.get("kind") == "desire_verdict" and isinstance(r.get("same"), bool) and r.get("judge") in JUDGES
                and r.get("label_at") and not any(rid.startswith(p) for p in BOT_PREFIX)):
            out[str(r["code"])] = r
    return out


def corrections_key(rows: list | None = None) -> dict:
    """{code: cluster} from the owners' relabels (core/label_corrections), bot writes left out (A34)."""
    try:
        import label_corrections as LC
        rs = rows if rows is not None else LC.read_rows()
    except Exception:  # noqa: BLE001
        rs = rows or []
    return {str(r["code"]): str(r["to"]).upper() for r in rs if not is_bot(r) and r.get("to")}


# ------------------------------------------------------------------ the reader's side
def current_read(lab) -> bool:
    """The reader being scored: the video reader (lv 4, read by video). Older reads are counted apart."""
    return isinstance(lab, dict) and lab.get("lv") == 4 and lab.get("read") == "video" and not lab.get("error")


def reader_format(lab: dict) -> str | None:
    if not isinstance(lab, dict) or lab.get("error") or not lab.get("format"):
        return None
    if lab.get("format_closed") in CLOSED:
        return lab["format_closed"]
    try:
        import format_level as FL
        return FL.assign(lab.get("format"))
    except Exception:  # noqa: BLE001
        return None


def _rate(agree: int, n: int, min_n: int = MIN_N) -> dict:
    rate = round(agree / n, 3) if n else None
    status = "too few" if n < min_n else ("ok" if rate >= FLOOR else "under floor")
    return {"agree": agree, "n": n, "rate": rate, "floor": FLOOR, "target": TARGET, "min_n": min_n, "status": status,
            "trusted": status == "ok", "at_target": bool(rate is not None and rate >= TARGET and n >= min_n)}


def pair_agreement(his: dict, reader: dict) -> dict:
    """Grouping score (open lists): every pair of Reels both sides grouped. agree = he put them together and so did the reader,
    or apart and apart. -> {"agree", "n" (pairs), "rate", "together": [kept, of], "apart": [kept, of]}."""
    codes = sorted(c for c in his if c in reader and his[c] is not None and reader[c] is not None)
    tog = [0, 0]
    apa = [0, 0]
    for i, a in enumerate(codes):
        for b in codes[i + 1:]:
            same_h, same_r = his[a] == his[b], reader[a] == reader[b]
            if same_h:
                tog[1] += 1
                tog[0] += same_r
            else:
                apa[1] += 1
                apa[0] += not same_r
    n = tog[1] + apa[1]
    return {"agree": tog[0] + apa[0], "n": n, "rate": round((tog[0] + apa[0]) / n, 3) if n else None, "together": tog, "apart": apa}


def score(labels: dict, rows: list | None = None, corr_rows: list | None = None, resolve=None, min_n: int = MIN_N) -> dict:
    """Per field, the current reader against his key. resolve = cluster id -> its vertical (merge alias), default identity."""
    rows = rows if rows is not None else read_rows()
    k, vd = key(rows), verdicts(rows)
    resolve = resolve or (lambda c: c)
    out: dict = {"at": _now(), "key_reels": len(k), "fields": {}, "not_read_by_current_reader": [], "unjudged_desire": []}
    agree = n = 0
    d_agree = d_n = d_unsure = 0
    for code, row in sorted(k.items()):
        lab = (labels or {}).get(code)
        if not current_read(lab):
            out["not_read_by_current_reader"].append(code)
            continue
        if row.get("format"):
            n += 1
            agree += reader_format(lab) == row["format"]
        des = str(row.get("desire") or "")
        if des:
            if des.lower() == "unsure":
                d_unsure += 1          # "Cannot tell": no meaning to compare; counted, never scored
            elif code in vd and vd[code].get("label_at") == lab.get("at"):
                d_n += 1
                d_agree += bool(vd[code]["same"])
            else:
                out["unjudged_desire"].append({"code": code, "his": des, "reader": lab.get("desire_read")})
    out["fields"]["format"] = _rate(agree, n, min_n)
    out["fields"]["desire"] = {**_rate(d_agree, d_n, min_n), "cannot_tell": d_unsure,
                               "judges": sorted({str(vd[c].get("judge")) for c in vd if c in k})}
    ck = corrections_key(corr_rows)
    c_agree = c_n = 0
    for code, cl in ck.items():
        lab = (labels or {}).get(code)
        if not current_read(lab):
            continue
        c_n += 1
        c_agree += str(resolve(str(lab.get("cluster_guess") or "new")).upper()) == str(resolve(cl)).upper()
    out["fields"]["cluster"] = _rate(c_agree, c_n, min_n)
    return out


def write_scores(sc: dict) -> None:
    p = scores_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(sc, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def trusted(field: str, sc: dict | None = None) -> bool:
    """True only for a field scored at the floor on enough Reels. No score yet = not trusted."""
    if sc is None:
        try:
            sc = json.loads(scores_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
    f = ((sc or {}).get("fields") or {}).get(field) or {}
    try:   # the numbers are re-checked, never the stored flag alone
        return bool(f.get("trusted")) and int(f.get("n") or 0) >= MIN_N and float(f.get("rate") or 0) >= FLOOR
    except (TypeError, ValueError):
        return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="the label reader's answer key and score")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("import")
    i.add_argument("file")
    i.add_argument("--by", required=True, choices=PEOPLE)
    i.add_argument("--source", default="tracker-step4")
    i.add_argument("--request-id", default=None)
    s = sub.add_parser("score")
    s.add_argument("--write", action="store_true")
    ns = ap.parse_args(argv)
    if ns.cmd == "import":
        print(json.dumps(import_sheet(load_docs(Path(ns.file)), ns.by, ns.source, ns.request_id), indent=1))
        return 0
    import reel_labels as RL
    try:
        import cluster_bank as CB
        resolve = CB._resolver(CB.load())
    except Exception:  # noqa: BLE001
        resolve = None
    sc = score(RL.load()["labels"], resolve=resolve)
    if ns.write:
        write_scores(sc)
    print(json.dumps(sc, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
