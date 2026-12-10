"""poscards-1122 Task 9: the gold set (Vincent's Sept research) and the monthly blind check.

state/positioning_gold.json holds Vincent's own labels per creator (ONLY owner writes them; import_rows is run for him),
the blind reads of each month (never stored in the cards), the monthly checks and the conflicts for him to decide.

Agreement: persona = same key; face = same face AND same build (gold parts that are cant_tell are skipped; a row with
neither is skipped); cluster = one shared cluster id, only over gold rows that carry ids (under 5 such rows -> None).
Under 10 reads -> pass None (no verdict). A month with pass False closes the gate: new cards stop counting until the next
passing month.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import positioning_codebook as PC  # noqa: E402
from answer_key import bot_write  # noqa: E402  (sourcing2-1202 C-SL19: a bot-signed row is never his label)

ROOT = HERE.parent
SCHEMA = "positioning-gold.v1"
SOURCE = {"sheet": "ICP + Positioning Research Review", "sheet_id": "1F1829L08kYBZgBAkXuSbQczhzXr8RH2860tFn9Fw_dQ",
          "persona_doc": "Positioning — What Matters", "imported_at": "", "by": ""}
MIN_READS = 10            # under this many reads a month gives no verdict
MIN_CLUSTER_ROWS = 5      # under this many gold rows with cluster ids -> cluster_pct None
RECENT_MONTHS = 2         # creators sampled in the last 2 months go to the back of the queue
FACE_DIMS = ("face", "build")
ROW_DIMS = ("face", "build", "chest", "hair_colour", "hair_length")
BLIND_DROP = {"card", "cards", "gold", "gold_row", "read", "reads", "old_read", "last_read", "persona", "positioning",
              "dossier"}   # marketbot-1202: the dossier carries her last card and her neighbours' labels


def path() -> Path:
    return Path(os.environ.get("POSITIONING_GOLD") or ROOT / "state" / "positioning_gold.json")


def _h(handle) -> str:
    return str(handle or "").strip().lstrip("@").lower()


def _empty() -> dict:
    return {"schema": SCHEMA, "source": dict(SOURCE), "creators": {}, "unmapped": [], "reads": {}, "checks": {}, "conflicts": []}


def load() -> dict:
    try:
        g = json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _empty()
    out = _empty()
    out.update(g if isinstance(g, dict) else {})
    return out


def _save(g: dict) -> None:
    p = path()
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(g, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, p)


class _Lock:
    def __enter__(self):
        try:
            self.f = open(str(path()) + ".lock", "a+")
        except PermissionError:   # lock file made by root: a read fd locks just as well
            self.f = open(str(path()) + ".lock", "r")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


# ---------- import (Vincent's Sept research -> gold rows) ----------

def import_rows_pure(rows: list[dict], book: dict) -> dict:
    """Every label is checked against the codebook. An off-codebook persona (incl. the dropped age-shaped personas) goes to
    `unmapped` as {handle, persona_label_sheet} and the creator is NOT added; an off-codebook face/body value becomes
    cant_tell and is listed as {handle, dim, value}. Nothing is guessed."""
    creators, unmapped = {}, []
    for r in rows:
        raw = str(r.get("handle") or "").strip()
        h = _h(raw)
        if not h:
            continue
        label = str(r.get("persona_label_sheet") or "").strip()
        try:
            persona = PC.check_value(book, "persona", label)
        except PC.Refused:
            unmapped.append({"handle": raw, "persona_label_sheet": label})
            continue
        row = {"persona": persona, "persona_label_sheet": label}
        for dim in ROW_DIMS:
            v = str(r.get(dim) or "").strip()
            if not v:
                row[dim] = PC.ALWAYS[dim]
                continue
            try:
                row[dim] = PC.check_value(book, dim, v)
            except PC.Refused:
                row[dim] = PC.ALWAYS[dim]
                unmapped.append({"handle": raw, "dim": dim, "value": v})
        row["clusters"] = [str(c).strip().upper() for c in (r.get("clusters") or []) if str(c).strip()]
        row["watched"] = bool(r.get("watched", False))
        notes = str(r.get("notes") or "").strip()[:300]
        row["notes"] = "" if PC.banned(notes) else notes
        creators[h] = row
    return {"creators": creators, "unmapped": unmapped}


def import_rows(rows: list[dict], by: str, now: datetime | None = None) -> dict:
    """Owner import: replaces creators + unmapped, keeps reads / checks / conflicts."""
    out = import_rows_pure(rows, PC.load())
    now = now or datetime.now(timezone.utc)
    with _Lock():
        g = load()
        g["creators"], g["unmapped"] = out["creators"], out["unmapped"]
        g["source"] = {**SOURCE, **{k: v for k, v in (g.get("source") or {}).items() if k not in ("imported_at", "by")},
                       "imported_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "by": str(by or "")[:60]}
        _save(g)
    per = {}
    for c in out["creators"].values():
        per[c["persona"]] = per.get(c["persona"], 0) + 1
    return {"creators": len(out["creators"]), "per_persona": dict(sorted(per.items())), "unmapped": out["unmapped"]}


# ---------- the monthly sample ----------

def _month(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m")


def _prev_months(month: str, k: int) -> list[str]:
    y, m = (int(x) for x in month.split("-"))
    out = []
    for _ in range(k):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        out.append(f"{y:04d}-{m:02d}")
    return out


def sample_pure(gold: dict, ready_handles: set[str], month: str, n: int = 10) -> list[str]:
    """Deterministic per month: gold creators with a ready pack, those not sampled in the last 2 months first, then by
    sha256(month + handle). Fewer than n available -> what exists."""
    ready = {_h(x) for x in ready_handles}
    pool = [h for h in (gold.get("creators") or {}) if h in ready]
    reads = gold.get("reads") or {}
    recent = set()
    for m in _prev_months(month, RECENT_MONTHS):
        recent |= set(reads.get(m) or {})
    pool.sort(key=lambda h: (h in recent, hashlib.sha256((month + h).encode()).hexdigest()))
    return pool[:max(0, int(n))]


def due_pure(gold: dict, ready_handles: set[str], now: datetime, n: int | None = None) -> list[dict]:
    """From the 1st of each month: one item per sampled creator not yet read this month (key market:gold:<month>:<handle>)."""
    month = _month(now)
    n = n or PC.rule(PC.load(), "gold_sample")
    done = set((gold.get("reads") or {}).get(month) or {})
    return [{"kind": "gold", "key": f"market:gold:{month}:{h}", "handle": "@" + h, "month": month}
            for h in sample_pure(gold, ready_handles, month, n) if h not in done]


def due(now: datetime | None = None) -> list[dict]:
    """For market_bot.due: the month's gold items. Watched creators with a ready pack only."""
    import market_pack as MP
    ready = {_h(p["handle"]) for p in MP.watched() if p.get("ready") and not p.get("feed_stale")}
    return due_pure(load(), ready, now or datetime.now(timezone.utc))


def blind_pure(pack: dict) -> dict:
    return {k: v for k, v in (pack or {}).items() if k not in BLIND_DROP}


def blind_pack(handle: str) -> dict:
    """Her pack WITHOUT her card, her gold row or her old read (the pack never carries them; dropped again to be sure)."""
    import market_pack as MP
    try:
        p = MP.pack(_h(handle), dossier=False)
    except TypeError:   # an older market_pack without the dossier switch (blind_pure drops it anyway)
        p = MP.pack(_h(handle))
    if not p:
        raise PC.Refused(f"@{_h(handle)} has no pack (not watched)")
    return blind_pure(p)


# ---------- reads, agreement, gate ----------

def agreement_pure(gold_rows: dict, reads: dict) -> dict:
    gold_rows = {_h(k): v for k, v in (gold_rows or {}).items() if not bot_write(v)}
    pairs = [(gold_rows[_h(h)], r or {}) for h, r in (reads or {}).items() if _h(h) in gold_rows]
    n = len(pairs)
    pct = lambda a, b: round(100 * a / b) if b else None  # noqa: E731
    persona_ok = sum(1 for g, r in pairs if g.get("persona") == r.get("persona"))
    face_n = face_ok = 0
    cl_n = cl_ok = 0
    for g, r in pairs:
        dims = [d for d in FACE_DIMS if g.get(d) and g.get(d) != PC.ALWAYS[d]]
        if dims:
            face_n += 1
            face_ok += all(g.get(d) == r.get(d) for d in dims)
        gc = set(g.get("clusters") or [])
        if gc:
            cl_n += 1
            cl_ok += bool(gc & set(r.get("clusters") or []))
    persona_pct = pct(persona_ok, n)
    face_pct = pct(face_ok, face_n)
    cluster_pct = pct(cl_ok, cl_n) if cl_n >= MIN_CLUSTER_ROWS else None
    bar = 80
    try:
        bar = PC.rule(PC.load(), "gold_min_agree_pct")
    except Exception:  # noqa: BLE001
        pass
    verdict = None
    if n >= MIN_READS:
        verdict = all(x is None or x >= bar for x in (persona_pct, face_pct, cluster_pct))
    return {"n": n, "persona_pct": persona_pct, "face_pct": face_pct, "cluster_pct": cluster_pct, "pass": verdict}


def gate_pure(checks: dict) -> dict:
    """counting False after a month whose check failed; True again after the next passing check; True with no verdict yet."""
    last = None
    for m in sorted(checks or {}):
        p = (checks[m] or {}).get("pass")
        if p is not None:
            last = (m, p)
    if last is None:
        return {"counting": True, "since": None, "why": "no gold check yet"}
    m, p = last
    if p:
        return {"counting": True, "since": m, "why": f"gold check {m} passed"}
    return {"counting": False, "since": m, "why": f"gold check {m} under the agreement bar: new cards do not count"}


def gate() -> dict:
    return gate_pure(load().get("checks") or {})


# ---------- per-field agreement of the live cards (fix1201, Vincent Dec 1 2026: "count per field") ----------
FIELD_MIN_ITEMS = 8      # a card field counts on the map only with this many gold creators scored, at the agreement bar
# card field -> (key in his gold row, path into a v2+ card)
FIELDS = {"persona": ("persona", ("persona", "value")),
          "face": ("face", ("face_body", "face", "value")),
          "build": ("build", ("face_body", "build", "value")),
          "chest": ("chest", ("face_body", "chest", "value")),
          "hair_colour": ("hair_colour", ("face_body", "hair", "colour")),
          "hair_length": ("hair_length", ("face_body", "hair", "length")),
          "desire": ("desire", ("group_key",))}
_UNSET = {"", "unclear", "cant_tell", "none"}


def _at(card: dict, path: tuple) -> str:
    cur = card
    for k in path:
        cur = cur.get(k) if isinstance(cur, dict) else None
    return str(cur or "").strip()


def _examples(book: dict | None, dim: str) -> set[str]:
    vals = ((((book or {}).get("dims") or {}).get(dim) or {}).get("values")) or {}
    return {_h(e.get("handle")) for v in vals.values() for e in ((v or {}).get("examples") or []) if isinstance(e, dict) and e.get("handle")}


def field_scores_pure(gold_rows: dict, cards: dict, book: dict | None = None, bar: int = 80,
                      min_items: int = FIELD_MIN_ITEMS) -> dict:
    """Per card field: of the gold creators Vincent labelled for that field (not unclear / can't tell) who have a v2+ card, how
    many cards carry HIS value. A card's unclear / can't tell is a miss, as in the monthly check. Creators the codebook names as
    examples for that field are left out (the bot reads codebook.md: a prompt example never scores). counts = min_items+ scored
    and agree >= bar% of them. -> {field: {agree, n, pct, bar, min_items, counts, skipped_examples, misses: [{handle, gold, card}]}}"""
    gold_rows = {_h(k): v or {} for k, v in (gold_rows or {}).items() if not bot_write(v)}
    cards = {_h(k): v or {} for k, v in (cards or {}).items() if isinstance(v, dict)}
    out = {}
    for field, (gkey, path) in FIELDS.items():
        ex = _examples(book, field)
        agree = n = skipped = 0
        misses = []
        for h, g in sorted(gold_rows.items()):
            gv = str(g.get(gkey) or "").strip()
            c = cards.get(h)
            if gv.lower() in _UNSET or not c or int(c.get("v") or 1) < 2:
                continue
            if h in ex:
                skipped += 1
                continue
            cv = _at(c, path)
            n += 1
            if cv == gv:
                agree += 1
            else:
                misses.append({"handle": "@" + h, "gold": gv, "card": cv or "missing"})
        out[field] = {"agree": agree, "n": n, "pct": round(100 * agree / n) if n else None, "bar": bar, "min_items": min_items,
                      "counts": n >= min_items and agree * 100 >= bar * n, "skipped_examples": skipped, "misses": misses}
    return out


def _evidence_n(card: dict) -> int:
    ev = card.get("persona_cites")
    if not ev and isinstance(card.get("evidence"), dict):
        ev = card["evidence"].get("persona")
    if not ev and isinstance(card.get("persona"), dict):
        ev = card["persona"].get("cites")
    return len(ev) if isinstance(ev, list) else 0


def read_save(handle, card: dict, by, request_id, now: datetime | None = None) -> dict:
    """A blind read of a sampled gold creator. Stored in reads[month] of the gold file, never in the cards."""
    rid = str(request_id or "")
    if not rid.startswith("gold-") or len(rid) > 90:
        raise PC.Refused("request_id must start with 'gold-'")
    book = PC.load()
    h = _h(handle)
    now = now or datetime.now(timezone.utc)
    month = _month(now)
    def val(d):   # flat {"persona": "everyday"} or a v2 block {"persona": {"value": "everyday", ...}}
        v = (card or {}).get(d)
        return (v.get("value") if isinstance(v, dict) else v) or ""
    rec = {"persona": PC.check_value(book, "persona", val("persona"))}
    for d in FACE_DIMS:
        rec[d] = PC.check_value(book, d, val(d) or PC.ALWAYS[d])
    cl = [c.get("id") if isinstance(c, dict) else c for c in ((card or {}).get("clusters") or [])]
    rec["clusters"] = [str(c).strip().upper() for c in cl if c and str(c).strip()][:3]
    rec.update({"by": str(by or "")[:60], "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "request_id": rid})
    with _Lock():
        g = load()
        gold = (g.get("creators") or {}).get(h)
        if not gold:
            raise PC.Refused(f"@{h} is not in the gold set")
        g.setdefault("reads", {}).setdefault(month, {})[h] = rec
        if (gold.get("persona") not in (None, "unclear") and rec["persona"] not in ("unclear", gold.get("persona"))
                and _evidence_n(card or {}) >= PC.rule(book, "persona_min_cites")):
            g.setdefault("conflicts", []).append({"month": month, "handle": "@" + h, "dim": "persona", "gold": gold.get("persona"),
                                                  "read": rec["persona"], "at": rec["at"], "state": "open"})
        chk = agreement_pure(g["creators"], g["reads"][month])
        g.setdefault("checks", {})[month] = {**chk, "at": rec["at"]}
        _save(g)
    return {"ok": True, "month": month, "handle": "@" + h, "check": g["checks"][month]}


# ---------- marketbot-1202: Vincent's labels for the Market bot's answer key (persona, position, verticals) ----------
# Face / body, look family and age band go to state/look_labels.json (core/looks.label_save, their one home); this block holds the rest.
LABEL_KEY_FIELDS = ("persona_name", "position_name", "verticals")


def label_key_save(person: str, handle: str, values: dict, *, request_id: str | None = None, now: datetime | None = None) -> dict:
    """Vincent only; a bot-signed write (request id market-, gold-, grok-) is refused. persona_name / position_name are his own plain
    words (scored pairwise: who he puts together); verticals are bank ids. The old row goes to history."""
    if person != "Vincent" or bot_write({"request_id": request_id}):
        raise PermissionError("Only Vincent labels the answer key (bot writes never count).")
    h = _h(handle)
    if not h:
        raise ValueError("handle missing")
    row = {}
    for k, v in (values or {}).items():
        if k not in LABEL_KEY_FIELDS:
            raise ValueError(f"{k}: not an answer-key field here ({', '.join(LABEL_KEY_FIELDS)}); look fields go to looks.label_save")
        if k == "verticals":
            row[k] = [str(x).strip().upper() for x in (v or []) if str(x).strip()][:3]
        else:
            row[k] = " ".join(str(v or "").split())[:80]   # his own words; only the bot's words are checked
    now = now or datetime.now(timezone.utc)
    with _Lock():
        g = load()
        key = g.setdefault("label_key", {})
        old = key.get(h) or {}
        hist = list(old.get("history") or [])
        if old:
            hist.append({k: v for k, v in old.items() if k != "history"})
        key[h] = {**row, "by": person, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "history": hist}
        _save(g)
    return key[h]


def main(argv=None) -> int:
    g = load()
    print(json.dumps({"creators": len(g.get("creators") or {}), "unmapped": len(g.get("unmapped") or []), "gate": gate_pure(g.get("checks") or {})}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
