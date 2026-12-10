"""positioning_codebook (poscards-1122, Task 1): the ONE codebook for persona and face / body values and the rule numbers.

Data: state/positioning_codebook.json (values with definition, must_see, never, examples, state; banned words; rules).
Cluster ids and DNA are never copied here: clusters() reads the live cluster bank (sourcing.clusters() +
cluster_intelligence.dataset(), read only). render_md() / write_md() generate state/playbooks/codebook.md, which every
playbook links to. Ethnicity, nationality and age are never a dimension nor a value. Hierarchy (Vincent Nov 22, no
separate look layer; looks live in the USR look store): Market -> Face -> Persona -> Position, and the content side Format -> Vertical
(R-FORMAT-LEVEL, R-VERTICAL Nov 30: a vertical = a format + a desire + a one-line concept; a closed list).

Run once after a codebook change: python3 -m core.positioning_codebook  (writes state/playbooks/codebook.md)."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core"
if str(CORE) not in sys.path:
    sys.path.append(str(CORE))
PATH = ROOT / "state" / "positioning_codebook.json"
MD_PATH = ROOT / "state" / "playbooks" / "codebook.md"
SOURCE_CLUSTERS = ROOT / "state" / "source_clusters.json"

DIMS = ("persona", "face", "build", "chest", "hair_colour", "hair_length")
ALWAYS = {"persona": "unclear", "face": "cant_tell", "build": "cant_tell", "chest": "cant_tell",
          "hair_colour": "cant_tell", "hair_length": "cant_tell"}
NEVER_DIMS = {"ethnicity", "race", "age", "age_look", "nationality"}
EXTRA_FORMATS = {"thirst_trap", "talking_head", "viral", "captioned_movement", "carousel"}
GENERATED = "<!-- GENERATED from state/positioning_codebook.json: do not edit -->"


class Refused(ValueError):
    """A value or text the codebook does not allow; the message names what is allowed."""


def load(path: Path | None = None) -> dict:
    book = json.loads(Path(path or PATH).read_text(encoding="utf-8"))
    if book.get("schema") != "positioning-codebook.v1":
        raise ValueError(f"codebook schema {book.get('schema')!r} is not positioning-codebook.v1")
    dims = book.get("dims") or {}
    bad = NEVER_DIMS & set(dims)
    if bad:
        raise ValueError(f"codebook holds a dimension that is never read: {sorted(bad)}")
    for d in DIMS:
        if ALWAYS[d] not in ((dims.get(d) or {}).get("values") or {}):
            raise ValueError(f"codebook dimension {d!r} is missing or lacks {ALWAYS[d]!r}")
    return book


def _norm(text: str) -> str:
    t = str(text or "").strip().lower().replace("'", "").replace("’", "")
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def values(book: dict, dim: str, states=("fixed", "provisional")) -> set[str]:
    vals = ((book.get("dims") or {}).get(dim) or {}).get("values") or {}
    return {k for k, v in vals.items() if (v or {}).get("state", "fixed") in states}


def check_value(book: dict, dim: str, value: str) -> str:
    """Canonical key for `value` in `dim` (key or label, any case); raises Refused naming the allowed keys."""
    if dim not in DIMS or dim not in (book.get("dims") or {}):
        raise Refused(f"{dim!r} is not a codebook dimension; dimensions: {', '.join(DIMS)}")
    allowed = values(book, dim)
    v = _norm(value)
    if v == ALWAYS[dim]:
        return v
    if v not in allowed:
        labels = {_norm(x.get("label")): k for k, x in book["dims"][dim]["values"].items() if k in allowed}
        v = labels.get(v, v)
    banned_vals = {_norm(x) for x in ((book.get("banned_values") or {}).get(dim) or [])}
    if v in allowed and v not in banned_vals:
        return v
    why = " (never a value: dropped or banned)" if v in banned_vals else ""
    raise Refused(f"{dim} {value!r} is not in the codebook{why}; allowed: {', '.join(sorted(allowed))}")


def _banned_res(book: dict) -> list[tuple[str, re.Pattern]]:
    out = [(w, re.compile(r"(?<![a-z])" + re.escape(w.lower()) + r"(?![a-z])")) for w in book.get("banned") or []]
    out += [(p, re.compile(r"(?<![a-z0-9])" + p + r"(?![a-z])")) for p in book.get("banned_patterns") or []]
    return out


_BANNED: list | None = None


def banned(text: str) -> list[str]:
    """Banned ethnicity / nationality / age words found in `text` (word boundaries). Colour words alone are not banned."""
    global _BANNED
    if _BANNED is None:
        _BANNED = _banned_res(load())
    t = str(text or "").lower()
    hits = []
    for word, rx in _BANNED:
        m = rx.search(t)
        if m and m.group(0) not in hits:
            hits.append(m.group(0))
    return hits


def rule(book: dict, name: str) -> int:
    return int(book["rules"][name])


def is_format(text: str) -> bool:
    """A Format is never a cluster in the REEL lane. Carousel clusters (CC ids, lane carousel) are format families by design
    (poscards-1122 T13), so this check is never applied to them."""
    fmts = set(EXTRA_FORMATS)
    try:
        import reel_labels
        fmts |= {_norm(x) for x in reel_labels.FORMATS}
    except Exception:  # noqa: BLE001 - reel_labels is optional here; the extras still apply
        pass
    try:
        import market_supply
        fmts |= {_norm(x) for x in market_supply.FMT}
    except Exception:  # noqa: BLE001
        pass
    return _norm(text) in fmts


CC_RE = re.compile(r"^CC\d{1,3}$")
CAROUSEL_CLUSTERS = ROOT / "state" / "carousel_clusters.json"


def clusters_pure(bank_rows: list, cc_registry: dict, full: dict | None = None, disc: dict | None = None) -> dict:
    """Pure half of clusters(). bank_rows = sourcing.clusters() (the Reel bank), cc_registry = carousel_clusters.json "clusters".
    -> {id: {name, dna, guardrail, state, lane}}. Reel rows: lane reel. Carousel rows (poscards-1122 T13): lane carousel,
    dna = {situation: description, central_action: format}; retired ones left out; state provisional / live / proposed."""
    out = {}
    for row in bank_rows or []:
        cid = str((row or {}).get("id") or "")
        if not cid or CC_RE.match(cid.upper()):
            continue
        c = (full or {}).get(cid) or {}
        d = (disc or {}).get(cid) if isinstance((disc or {}).get(cid), dict) else {}
        prov = bool(d.get("provisional")) or str(d.get("state") or "") == "provisional"
        out[cid] = {"name": str(row.get("name") or cid), "dna": dict(c.get("dna") or {}),
                    "guardrail": str(c.get("guardrail") or ""), "state": "provisional" if prov else "live", "lane": "reel"}
    for key, c in (cc_registry or {}).items():
        if not isinstance(c, dict) or c.get("status") == "retired":
            continue
        cid = str(c.get("cluster_id") or key).upper()
        if not CC_RE.match(cid):
            continue
        st = "provisional" if c.get("state") == "provisional" else "live" if c.get("status") == "confirmed" else str(c.get("status") or "proposed")
        out[cid] = {"name": str(c.get("name") or cid), "dna": {"situation": str(c.get("description") or ""), "central_action": str(c.get("format") or "")},
                    "guardrail": "", "state": st, "lane": "carousel", "format": c.get("format")}
    return out


def clusters() -> dict:
    """The live cluster bank, read only: {id: {name, dna, guardrail, state, lane}} for both lanes (Reel bank + Elle's carousel
    registry). state = provisional for rows marked provisional, else live (carousel examples never confirmed: proposed)."""
    import cluster_intelligence as CI
    import sourcing
    full = {str(c.get("id")): c for c in CI.dataset().get("clusters") or [] if isinstance(c, dict) and c.get("id")}
    try:
        disc = (json.loads(SOURCE_CLUSTERS.read_text(encoding="utf-8")) or {}).get("discovered") or {}
    except (OSError, ValueError):
        disc = {}
    try:
        reg = (json.loads(CAROUSEL_CLUSTERS.read_text(encoding="utf-8")) or {}).get("clusters") or {}
    except (OSError, ValueError):
        reg = {}
    return clusters_pure(sourcing.clusters(), reg, full, disc)


def _cell(text) -> str:
    return str(text or "").replace("|", "/").replace("\n", " ").strip()


def render_md(book: dict, clusters: dict) -> str:
    L = [GENERATED, "", f"# Positioning codebook (v{book.get('version')})", "",
         "The only allowed values for a positioning card. Pick from here or use the always-allowed "
         "`unclear` / `cant_tell`. Ethnicity, nationality and age are never read or written.", "",
         "Hierarchy: " + " -> ".join(book.get("hierarchy") or []), ""]
    for dim in DIMS:
        d = book["dims"][dim]
        L += [f"## {d.get('label') or dim} (`{dim}`)", ""]
        if d.get("read_from"):
            L += [f"Read from: {d['read_from']}.", ""]
        for key, v in d["values"].items():
            st = v.get("state", "fixed")
            L.append(f"### {v.get('label') or key} (`{key}`)" + ("" if st == "fixed" else f" [{st}]"))
            L.append("")
            if v.get("definition"):
                L.append(v["definition"])
            for m in v.get("must_see") or []:
                L.append(f"- Must see: {m}")
            for n in v.get("never") or []:
                L.append(f"- Never counts: {n}")
            exs = [e.get("handle") for e in v.get("examples") or [] if e.get("handle")]
            if dim == "persona" and key != ALWAYS["persona"]:
                L.append("- Examples: " + (", ".join(exs) if exs else "none yet") +
                         (" (more wait for the gold import)" if len(exs) < 2 else ""))
            L.append("")
    L += ["## Vertical bank (read live from the bank, never copied)", "",
          "Format sits above vertical: a vertical = a format + a desire + a one-line concept (R-VERTICAL), a closed list only Vincent adds "
          "to; a new pattern joins a vertical or waits as open ground (R-CLUSTER-BIRTH). Ids keep their form (C2, C5, NCn, CCn). "
          "Two lanes, one card per creator (persona and face / body serve both). Reel lane: membership = 3+ of her Reels match the "
          "DNA; a Format is never a Reel vertical. Carousel lane (CC ids): membership = 3+ of her carousels; a carousel vertical is a "
          "format family by design (situation = what the set shows, central action = the format). Up to 3 verticals per creator per lane.", "",
          "| Id | Lane | Name | Situation x central action | Guardrail | State |", "|---|---|---|---|---|---|"]
    for cid, c in clusters.items():
        dna = c.get("dna") or {}
        L.append(f"| {cid} | {c.get('lane') or 'reel'} | {_cell(c.get('name'))} | {_cell(dna.get('situation'))} x {_cell(dna.get('central_action'))} "
                 f"| {_cell(c.get('guardrail'))} | {c.get('state') or 'live'} |")
    L += ["", "## Rules", "", "| Rule | Value |", "|---|---|"]
    ENDED = {"new_cluster_min_reels", "new_cluster_min_creators"}   # BIRTHGATE: the old birth bar; births follow R-CLUSTER-BIRTH / R-VERTICAL
    L += [f"| {k} | {v}" + (" (ended Nov 30: no micro births; a new vertical only at the R-BANK-GATE volume, Vincent adds it)" if k in ENDED else "")
          + " |" for k, v in (book.get("rules") or {}).items()]
    L.append("| format_never_a_cluster | reel lane only: carousel verticals (CC, lane carousel) are format families by design |")
    L.append("")
    return "\n".join(L)


def write_md() -> Path:
    text = render_md(load(), clusters())
    MD_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(MD_PATH.parent), prefix=".codebook.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, MD_PATH)
    return MD_PATH


if __name__ == "__main__":
    print(write_md())
