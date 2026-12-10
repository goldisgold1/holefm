"""market-bot-1111 (Vincent 2026-11-11: "lets actually add a Market bot that owns markets", plan approved; "use imperium system and
system thinking to think this through"). The Market bot's record on hole.fm and the server side of its loop.

Imperium frame (PDFs re-read Nov 11): the market is the Environment; competitor Reels are stimuli whose variables (desire,
face/body, persona, format, hook) are DNA strings; outliers show which strings have fitness there now. Strings decay with exposure
(stimulus fatigue), so the bot watches crowding as well as heat. Its own Polaris is NOT its opinions: it is the HIT RATE of its
bets, judged by our own Stage A reads (after their latency, with a minimum sample), against the clusters it did not back.

ONE store (state/market_desire.json, next to the competitor reads, through core/market_desire's lock): cards (one per watched
creator, keyed by her pack fingerprint), memos (one per ISO week), options (per desire x workshop step), bets (the ledger).
The bot PROPOSES: it never writes the desire bank, positions, models, creators or Tests (people decide). Every save is refused
unless request_id starts with "market-" (the bot's own id).

Server side (no model calls): due() = what the bot owes, read by the wake detector (core/wake_events EVENTS 'market_*'):
  competitor_due  a watched creator whose pack (core/market_pack) is ready, not stale, and has no card for this fingerprint
  memo_due        no memo for this ISO week (Monday from 05:00 ICT)
  options_due     a model picked a desire on the workshop and that desire has no options yet
Done = the record exists (the wake item clears when due() no longer lists it). judge_bets() runs hourly with the back-plan."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICT = timezone(timedelta(hours=7))
SWITCH = Path(os.environ.get("MARKET_BOT_SWITCH") or ROOT / "state" / "market_bot.json")
REQ = re.compile(r"^market-[A-Za-z0-9_.:-]{3,80}$")
CONF = ("low", "medium", "high")
MIN_EVIDENCE = 3
BET_MIN_TESTS = 3          # a hit rate needs this many judged Tests on each side (regression to the mean)
MAX_BETS = 3
MAXLEN = 400
# poscards-1122 (Task 5): v1 cards (no "v": 2) come due for ONE v2 re-read, oldest card first, at most this many a day (ICT day;
# every v2 card saved that day uses a slot). Live value: state/market_bot.json "reread_per_day" (0 until the v2 card save is live).
REREAD_PER_DAY = 8
DUE_ERROR = ROOT / "state" / "market_due_error.json"   # due() could not read the store; the tracker box market_store goes red
# the only values market_map.format_of can return besides "other": a format bet outside these can never be judged
FORMAT_TARGETS = ("talking_to_camera", "couple_skit", "pov_skit", "mirror", "dance_trend", "car", "carousel")


class StoreUnreadable(RuntimeError):
    pass


def snake(v) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(v or "").lower()).strip("_")

# the card = the workshop's fields (core/market_workshop.FIELDS) + what only a competitor has (desire, format, funnel)
# poscards-1122 (Task 4): card v2. age_look, face, hair, body left the text fields: persona and face / body are codebook values with
# frame cites (core/positioning_card.check_v2); the cluster block is filled by the server from the Analyst's Reel labels.
CARD_V = 2
CARD_FIELDS = {
    "core_desire": 220, "desire_group": 60, "format": 120,
    "style": 200,
    "job": 200, "role": 200, "voice": 200, "pillars": 300, "extra": 200, "not": 200,
    "remembered_for": 300, "proof": 300, "bio": 300,
    "market": 200, "context": 200, "desire": 200, "wanted_role": 200, "triggers": 300,
    "link_type": 120, "platform": 120, "cta": 200,
}
V2_BLOCKS = ("persona", "face_body", "outside_patterns")
REQUIRED = ("core_desire", "desire_group", "remembered_for", "role")
# v1 card (accepted exactly as before while state/market_bot.json "card_v2_required" is false: the connector schema for v2 arrives
# with the Task 12 release, which sets the switch to true)
V1_FIELDS = dict(CARD_FIELDS, face=300, age_look=80, hair=120, body=200)
V1_REQUIRED = ("core_desire", "desire_group", "remembered_for", "face", "role")


class Refused(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    # [coder-1114 tz] a stored time without a zone (e.g. a Test's started_at) is UTC; a naive/aware compare crashed judge_bets and
    # with it marketing_market_view ("saved domain data is unavailable") from 2026-11-13 ~11:21 UTC
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def week_of(t: datetime) -> str:
    y, w, _ = t.astimezone(ICT).isocalendar()
    return "%d-W%02d" % (y, w)


def on() -> bool:
    try:
        return json.loads(SWITCH.read_text(encoding="utf-8")).get("on", True) is not False
    except (OSError, ValueError):
        return True


def _req(rid: str) -> None:
    if not REQ.match(str(rid or "")):
        raise Refused("only the Market bot saves this (request_id market-...)")


def _txt(v, n) -> str:
    return " ".join(str(v if v is not None else "").split())[:n]


def gold_on() -> bool:
    """state/market_bot.json "gold_on" (default false): the monthly gold blind reads come due only once the connector
    release gives the bot a tool to save them (Task 12 sets it true)."""
    try:
        return json.loads(SWITCH.read_text(encoding="utf-8")).get("gold_on", False) is True
    except Exception:  # noqa: BLE001
        return False


HOLD_WHY = "waits: the gold check is under the bar, so only gold reads run (Vincent, Dec 1)"


def hold_on() -> bool:
    """fix1201 (Vincent Dec 1 2026, "yeah": stop new cards now). state/market_bot.json "hold_while_gate_closed" (default true).
    While the gold accuracy gate is closed (gate_open() False: the last monthly gold check failed, or the gold file cannot be
    read), due() still lists every item but marks all but the gold blind reads HELD: the wake queue never wakes the bot for them
    and never closes them as done; they are offered again once a monthly check passes. false = the old behaviour."""
    try:
        return json.loads(SWITCH.read_text(encoding="utf-8")).get("hold_while_gate_closed", True) is not False
    except (OSError, ValueError, AttributeError):
        return True


MEMO_HOLD_WHY = "waits: the weekly memo and its bets are paused until the positioning rebuild passes its exam (decision A23, Dec 2)"


def memo_hold() -> str | None:
    """posmap-1202 C-PS09 (decision A23, Dec 2 2026, under Vincent's "decide the rest yourself all of it base on our goals visions").
    state/market_bot.json "hold_memo_bets" (absent = true): while the positioning rebuild's exam (core/persona_exam,
    state/persona_exam.json) has not passed, the weekly memo is held (never woken, never closed as done) and memo_save refuses,
    so no new bet reaches the ledger. Card jobs keep their own hold (hold_while_gate_closed). An unreadable switch or exam = held
    (fails closed). false = the old behaviour."""
    try:
        on_ = json.loads(SWITCH.read_text(encoding="utf-8")).get("hold_memo_bets", True) is not False
    except (OSError, ValueError, AttributeError):
        on_ = True
    if not on_:
        return None
    try:
        try:
            import persona_exam as PE
        except ImportError:
            from core import persona_exam as PE
        if PE.passed():
            return None
    except Exception:  # noqa: BLE001 - an exam that cannot be read keeps the hold
        pass
    return MEMO_HOLD_WHY


def apply_memo_hold(items: list, why: str | None) -> list:
    """Pure (posmap-1202). Marks the memo items held; a reason already there stays first; every other kind is untouched."""
    if why:
        for x in items:
            if x.get("kind") == "memo" and not x.get("held"):
                x["held"] = why
    return items


def card_v2_required() -> bool:
    """state/market_bot.json "card_v2_required" (default false). True = a v1 card is refused (set at the Task 12 release)."""
    try:
        return json.loads(SWITCH.read_text(encoding="utf-8")).get("card_v2_required", False) is True
    except (OSError, ValueError, AttributeError):
        return False


def is_v2_card(card) -> bool:
    return card_v2_required() or (isinstance(card, dict) and any(k in card for k in V2_BLOCKS))


V3_BLOCKS = ("reel_side", "profile_side")


def card_v3_required() -> bool:
    """upbank-1125 Task 4.2: state/market_bot.json "card_v3_required" (default false). True = a card without the two halves is
    refused (set by the go-live of the connector release that carries the v3 card schema)."""
    try:
        return json.loads(SWITCH.read_text(encoding="utf-8")).get("card_v3_required", False) is True
    except (OSError, ValueError, AttributeError):
        return False


def is_v3_card(card) -> bool:
    return card_v3_required() or (isinstance(card, dict) and any(k in card for k in V3_BLOCKS))


# ------------------------------------------------------------------ pure checks (tested on stubs)
def _check_v1(card: dict, pack: dict, stored: dict | None) -> dict:
    """The v1 card check exactly as before poscards-1122 Task 4 (only while card_v2_required is false)."""
    if stored and stored.get("fingerprint") == pack["fingerprint"]:
        raise Refused("this pack is already read (same fingerprint): nothing new to read")
    bad = set(card) - set(V1_FIELDS) - {"evidence", "confidence"}
    if bad:
        raise Refused("unknown fields: " + ", ".join(sorted(bad)))
    out = {k: _txt(card.get(k), n) for k, n in V1_FIELDS.items() if card.get(k) not in (None, "")}
    miss = [k for k in V1_REQUIRED if len(out.get(k, "")) < 3]
    if miss:
        raise Refused("missing: " + ", ".join(miss))
    age = out.get("age_look", "")
    if age and re.search(r"\b(1[0-7]|teen|minor|child|kid|school ?girl|underage)\b", age, re.I):
        raise Refused("age look is adult only (18+)")
    codes = {r["code"] for r in (pack.get("recent") or []) + (pack.get("outliers") or [])}
    ev = []
    for c in card.get("evidence") or []:
        c = str(c).strip()
        if c not in codes:
            raise Refused(f"{c}: not one of the Reels in her pack")
        if c not in ev:
            ev.append(c)
    if len(ev) < MIN_EVIDENCE:
        raise Refused(f"evidence: {MIN_EVIDENCE}+ Reels from her pack")
    conf = str(card.get("confidence") or "").lower()
    if conf not in CONF:
        raise Refused("confidence: low / medium / high")
    out.update(evidence=ev[:12], confidence=conf, fingerprint=pack["fingerprint"], n=pack.get("picked"))
    if pack.get("content_fp"):
        out["content_fp"] = pack["content_fp"]
    return out


def check_card(card: dict, pack: dict | None, fingerprint_seen: str, stored: dict | None, *, book: dict | None = None,
               resolves=None, clusters: list | None = None) -> dict:
    """v2 (poscards-1122 Task 4): pack / fingerprint / once-only checks here, then positioning_card.check_v2 (codebook values,
    frame cites, banned words). clusters = the server's cluster block (card_save computes it from the labels); resolves(id) ->
    the cited frame is stored (default: proof_frames.resolves for her handle). Old v1 cards stay readable; none is deleted."""
    import positioning_card as PCARD
    import positioning_codebook as PC
    if not isinstance(card, dict):
        raise Refused("card must be an object")
    if not pack:
        raise Refused("not a watched creator (only people add creators on the Sourcing page)")
    if not pack.get("ready"):
        raise Refused(f"her pack has {pack.get('labeled')} labeled Reels; a read needs more (wait for the labels)")
    if str(fingerprint_seen or "") != pack["fingerprint"]:
        raise Refused("her pack changed since you looked (fingerprint differs): read the new pack")
    if not is_v2_card(card):
        return _check_v1(card, pack, stored)
    v3 = is_v3_card(card)   # upbank-1125 Task 4.2
    if stored and stored.get("fingerprint") == pack["fingerprint"] and stored.get("v") == (PCARD.CARD_V3 if v3 else CARD_V):
        raise Refused("this pack is already read (same fingerprint): nothing new to read")
    forb = [k for k in PCARD.FORBIDDEN if k in card]
    if forb:
        raise Refused(f"field(s) {', '.join(forb)} refused: " + ("the cluster block is filled by the server from the Analyst's Reel labels"
                      if forb == ["clusters"] else "ethnicity, nationality and age are never read or written") +
                      ("; age_look, face, hair, body moved into persona / face_body (card v2)" if "age_look" in forb else ""))
    bad = set(card) - set(CARD_FIELDS) - set(V2_BLOCKS) - (set(V3_BLOCKS) | {"clarity"} if v3 else set()) - {"evidence", "confidence"}
    if bad:
        moved = sorted(bad & {"face", "hair", "body"})
        raise Refused("unknown fields: " + ", ".join(sorted(bad)) +
                      (f" ({', '.join(moved)} moved into face_body: codebook values with frame cites)" if moved else ""))
    out = {k: _txt(card.get(k), n) for k, n in CARD_FIELDS.items() if card.get(k) not in (None, "")}
    miss = [k for k in REQUIRED if len(out.get(k, "")) < 3]
    if miss:
        raise Refused("missing: " + ", ".join(miss))
    conf = str(card.get("confidence") or "").lower()
    if conf not in CONF:
        raise Refused("confidence: low / medium / high")
    h = str(pack.get("handle") or "").lstrip("@").lower()
    if resolves is None:
        import proof_frames as PF
        resolves = lambda e: PF.resolves(h, e)  # noqa: E731
    try:
        v2 = (PCARD.check_v3 if v3 else PCARD.check_v2)(card, pack, book or PC.load(), resolves, clusters or [])
    except PC.Refused as e:
        raise Refused(str(e)) from None
    codes = {r["code"] for r in (pack.get("recent") or []) + (pack.get("outliers") or [])}
    ev = []
    for c in card.get("evidence") or []:
        c = str(c).strip()
        if c not in codes:
            raise Refused(f"{c}: not one of the Reels in her pack")
        if c not in ev:
            ev.append(c)
    for blk in [v2["persona"]] + [b for b in v2["face_body"].values()]:   # the cited Reels are the card's evidence
        for c in blk.get("cites") or []:
            code = c["id"].split(":", 1)[-1].split("#", 1)[0] if c["surface"] != "bio" else None
            if code and code not in ev:
                ev.append(code)
    out.update(v2)
    out.update(evidence=ev[:12], confidence=conf, fingerprint=pack["fingerprint"], n=pack.get("picked"))
    if pack.get("content_fp"):
        out["content_fp"] = pack["content_fp"]
    return out


def check_memo(memo: dict, packs: list, now: datetime) -> dict:
    if not isinstance(memo, dict):
        raise Refused("memo must be an object")
    fresh = [p for p in packs if not p.get("feed_stale")]
    if not packs or len(fresh) * 2 < len(packs):
        raise Refused(f"feed stale: {len(fresh)} of {len(packs)} watched creators scraped in the last 7 days; no memo on old data")
    bets = []
    for b in (memo.get("bets") or [])[:MAX_BETS]:
        kind = str(b.get("kind") or "")
        if kind not in ("cluster", "desire", "format"):
            raise Refused("each bet: kind cluster / desire / format")
        tgt = _txt(b.get("target"), 80)
        n = b.get("n")
        if not tgt or not isinstance(n, int) or n < 1:
            raise Refused("each bet: target + n (how many Reels / creators it rests on)")
        if kind == "format":   # poscards-1122: judged against the Test's format (market_map.format_of), so only those keys
            tgt = snake(tgt)
            if tgt not in FORMAT_TARGETS:
                raise Refused(f"format bet target must be one of {', '.join(FORMAT_TARGETS)} (the formats a Test can be judged on)")
        bets.append({"kind": kind, "target": tgt, "why": _txt(b.get("why"), 300), "n": n})
    if not bets:
        raise Refused("bets: 1-3, each with its sample")
    return {"week": week_of(now), "changed": _txt(memo.get("changed"), 1200), "why": _txt(memo.get("why"), 1200),
            "bets": bets, "drop": _txt(memo.get("drop"), 300), "crowding": _txt(memo.get("crowding"), 600),
            "creators_to_add": [_txt(h, 60) for h in (memo.get("creators_to_add") or [])[:10]],
            "feed": {"watched": len(packs), "fresh": len(fresh)}}


CARD_MIN_GAP_H = 6       # [coder-1115 mk, COS Nov 14 from the Market bot] no second card for the same creator within 6 h
CARD_LABEL_GAP_H = 24    # a change in labels only (same Reels) re-opens her card at most once a day


def _card_gap_ok(card: dict | None, pack: dict, now: datetime) -> bool:
    """Pure. Each re-open costs a full card read (~90k tokens); a new label alone rarely changes the card."""
    if not card:
        return True
    at = _ts(card.get("at"))
    if at is None:
        return True
    age_h = (now - at).total_seconds() / 3600
    label_only = bool(card.get("content_fp")) and card.get("content_fp") == pack.get("content_fp")
    return age_h >= (CARD_LABEL_GAP_H if label_only else CARD_MIN_GAP_H)


def due_pure(packs: list, cards: dict, memos: dict, picked_desires: set, options: dict, now: datetime,
             rereads: set = frozenset(), cap: int | None = None) -> list:
    """A changed pack is due as before (no cap). A card for the SAME pack is due for a v2 re-read when it is v1 or its handle is
    in rereads (e.g. a rolled-back value): key ...:v2, oldest card first, at most cap (default REREAD_PER_DAY) a day minus the
    v2 cards already saved today (ICT)."""
    cap = REREAD_PER_DAY if cap is None else max(0, int(cap))
    out, again = [], []
    for p in packs:
        h = p["handle"].lstrip("@")
        if not p.get("ready") or p.get("feed_stale") or not _card_gap_ok(cards.get(h), p, now):
            continue
        c = cards.get(h) or {}
        if c.get("fingerprint") != p["fingerprint"]:
            out.append({"kind": "competitor", "key": f"market:card:{h}:{p['fingerprint']}", "handle": p["handle"], "fingerprint": p["fingerprint"]})
        elif (c.get("v") or 1) < 2 or h in rereads:   # upbank-1125: a v3 card is not a v1 card
            again.append((_ts(c.get("at")) or datetime.min.replace(tzinfo=timezone.utc), h, p))
    today = now.astimezone(ICT).date()
    used = sum(1 for c in cards.values() if isinstance(c, dict) and (c.get("v") or 1) >= 2 and _ts(c.get("at"))
               and _ts(c["at"]).astimezone(ICT).date() == today)
    for _, h, p in sorted(again, key=lambda x: (x[0], x[1]))[:max(0, cap - used)]:
        out.append({"kind": "competitor", "key": f"market:card:{h}:{p['fingerprint']}:v2", "handle": p["handle"],
                    "fingerprint": p["fingerprint"], "reread": True})
    loc = now.astimezone(ICT)
    wk = week_of(now)
    if wk not in memos and not (loc.weekday() == 0 and loc.hour < 5):
        out.append({"kind": "memo", "key": f"market:memo:{wk}", "week": wk})
    for k in sorted(picked_desires):
        if not options.get(k):
            out.append({"kind": "options", "key": f"market:options:{k}", "desire": k})
    return out


def judge_bets_pure(bets: list, tests: list, now: datetime) -> dict:
    """bets = the ledger; tests = [{cluster, desire, format, started_at, decided_at, passed}] (decided Stage A Tests). A bet backs a Test
    when the Test's cluster (kind cluster), desire (kind desire) or format (kind format, snake_case keys) matches and the Test started AFTER the bet. Hit rate of backed
    Tests vs the rest; under BET_MIN_TESTS on either side = not enough data (never a verdict on a handful)."""
    backed, rest = [], []
    for t in tests:
        st = _ts(t.get("started_at"))
        if t.get("passed") is None or st is None:
            continue
        hit = any(_ts(b.get("at")) and _ts(b["at"]) <= st and (
            (b["kind"] == "cluster" and b["target"].upper() == str(t.get("cluster") or "").upper()) or
            (b["kind"] == "desire" and b["target"] == t.get("desire")) or
            (b["kind"] == "format" and snake(b["target"]) and snake(b["target"]) == snake(t.get("format")))) for b in bets)
        (backed if hit else rest).append(bool(t["passed"]))
    rate = lambda xs: round(100 * sum(xs) / len(xs)) if xs else None
    enough = len(backed) >= BET_MIN_TESTS and len(rest) >= BET_MIN_TESTS
    return {"backed": {"n": len(backed), "pass_pct": rate(backed)}, "other": {"n": len(rest), "pass_pct": rate(rest)},
            "enough": enough, "verdict": (None if not enough else "beats the rest" if rate(backed) > rate(rest) else "no better than the rest"),
            "rule": f"Stage A pass share of Tests the bot backed vs the others, {BET_MIN_TESTS}+ judged Tests on each side"}


# ------------------------------------------------------------------ desire guard (Vincent Nov 12: "ai agent are notorious for
# inventing new things i need 1 agent to recheck and merge any desires similar"). Fault class "one thing with two names".
# A worker can only REUSE a group; a new name is parked as PENDING (invisible to the workshop, the bank and the bets) until the
# merger (the Market bot's main agent, request_id market-merge-...) merges it into a group or keeps it as truly new with a reason.
# The server also flags near-duplicate pairs among real groups (no model) until they are merged or kept apart with a reason.
STOP = set("a an the to of and or by for her his him he she who with in on at it its is be from into than that this as your you me my "
           "one their them they".split())
NEAR, SAME = 0.5, 0.7      # word overlap: a pair to check / a "new" that must name what it differs from


def gkey(label) -> str:
    """ONE way to key a desire: market_desire.group_key (the same rule the competitor reads use)."""
    try:
        return _md().group_key(label)
    except Exception:  # noqa: BLE001  (pure tests without the store)
        return re.sub(r"[^a-z0-9]+", "_", str(label or "").lower()).strip("_")[:60]


def _words(*texts) -> set:
    return {w for t in texts for w in re.findall(r"[a-z]{3,}", str(t or "").lower()) if w not in STOP}


def similarity(a: dict, b: dict) -> float:
    wa, wb = _words(a.get("label"), a.get("description")), _words(b.get("label"), b.get("description"))
    return round(len(wa & wb) / len(wa | wb), 2) if wa and wb else 0.0


def resolve(key: str, aliases: dict) -> str:
    seen = set()
    while key in aliases and key not in seen:
        seen.add(key)
        key = aliases[key]
    return key


def place_group(label: str, real: dict, aliases: dict) -> tuple[str, bool]:
    """-> (group key, is_pending). real = {key: {label, description}} of real groups."""
    k = resolve(gkey(label), aliases)
    return (k, False) if k in real else (k, True)


def near_pairs(real: dict, apart: set) -> list:
    keys, out = sorted(real), []
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            s = similarity(real[a], real[b])
            if s >= NEAR and f"{a}|{b}" not in apart:
                out.append({"a": a, "b": b, "similarity": s})
    return sorted(out, key=lambda x: -x["similarity"])


def check_merge(target: str, action: str, into: str, why: str, differs_from: str, real: dict, pending: dict) -> dict:
    """Pure decision rules for one merge answer. Returns what to apply."""
    why = _txt(why, 400)
    if action == "merge":
        if target not in pending and target not in real:
            raise Refused(f"{target}: not a pending or real desire group")
        if into not in real or into == target:
            raise Refused("into: an existing real group (not itself)")
        if len(why) < 10:
            raise Refused("why: say why they are the same desire")
        return {"alias": (target, into)}
    if action == "new":
        if target not in pending:
            raise Refused(f"{target}: only a pending desire can be kept as new")
        if len(why) < 30:
            raise Refused("why: 30+ characters on what makes this desire different")
        near = sorted(((similarity(pending[target], g), k) for k, g in real.items()), reverse=True)[:1]
        if near and near[0][0] >= SAME and differs_from != near[0][1]:
            raise Refused(f"looks like '{near[0][1]}' ({near[0][0]}): merge it, or keep it new with differs_from={near[0][1]} and why")
        return {"promote": target}
    if action == "apart":
        if target not in real or into not in real or target == into:
            raise Refused("apart: two real groups (target + into)")
        if len(why) < 30:
            raise Refused("why: 30+ characters on how the two desires differ")
        return {"apart": "|".join(sorted((target, into)))}
    raise Refused("action: merge / new / apart")


# ------------------------------------------------------------------ live (one store, market_desire's lock)
def _md():
    import market_desire as MD
    return MD


def _store(d: dict) -> dict:
    m = d.setdefault("market", {})
    for k in ("cards", "memos", "options", "bets", "groups", "aliases", "apart"):
        m.setdefault(k, [] if k in ("bets", "apart") else {})
    return m


def real_groups(d: dict) -> dict:
    """Real desire groups: the competitor-read groups (market_desire.bank) + the Market bot's promoted groups, minus merged ones."""
    m = _store(d)
    out = {}
    try:
        for g in _md().bank(d, None)["groups"]:
            out[g["key"]] = {"label": g["label"], "description": (g.get("desires") or [{}])[0].get("core_desire") or ""}
    except Exception:  # noqa: BLE001
        pass
    for k, g in m["groups"].items():
        if g.get("state") == "real":
            out[k] = {"label": g.get("label"), "description": g.get("description") or ""}
    return {k: v for k, v in out.items() if k not in m["aliases"]}


def pending_groups(d: dict) -> dict:
    return {k: g for k, g in _store(d)["groups"].items() if g.get("state") == "pending"}


def her_clusters(h: str) -> list:
    """The card's cluster block, filled by the server (never the bot): all her scraped Reels in state/sourcing.json, grouped by the
    Analyst pipeline's labels (market_trends.cluster_truth), 3+ Reels per cluster, at most 3, only ids of the live cluster bank."""
    import market_pack as MP
    import market_trends as MT
    import positioning_card as PCARD
    import positioning_codebook as PC
    book = PC.load()
    src = MP._load("sourcing.json", {}) or {}
    mine = [r for r in (src.get("reels") or {}).values() if isinstance(r, dict) and r.get("creator") == h]
    try:   # poscards-1122 T13: her carousel lane (the Analyst's score, else the automatic carousel label); one card, both lanes
        import carousel_labels as CL
        cars = CL.her_carousels(h)
    except Exception:  # noqa: BLE001  the Reel lane never waits for the carousel lane
        cars = []
    return PCARD.cluster_block(mine, MP._labels(), MT.cluster_truth, set(PC.clusters()),
                               PC.rule(book, "cluster_min_reels"), PC.rule(book, "cluster_max"), carousels=cars)


def _after_card(rec: dict, h: str) -> None:
    """Hand-offs after a saved v2 card; a failure here never undoes the save. outside_patterns -> the label queue first
    (reel_labels.prioritise); persona.proposed -> the new-value handler (positioning_values.propose, Task 8) once it exists."""
    codes = [c for p in rec.get("outside_patterns") or [] for c in p.get("reels") or []]
    if codes:
        try:
            import reel_labels as RL
            RL.prioritise(codes, by="market-card", hint="outside pattern @" + h + ": " +
                          "; ".join(p["name"] for p in rec["outside_patterns"]))
        except Exception:  # noqa: BLE001
            pass
    prop = (rec.get("persona") or {}).get("proposed")
    if isinstance(prop, dict) and prop.get("label"):
        try:
            import positioning_values as PV
        except ImportError:   # Task 8 not deployed yet: the proposal stays on the card (persona.proposed) and is picked up then
            return
        try:   # a failure leaves persona.proposed on the card: positioning_values.tick (from due()) picks it up
            PV.propose("persona", prop.get("label"), prop.get("definition") or "", prop.get("must_see") or [], prop.get("never") or [],
                       {"handle": "@" + h, "cites": (rec.get("persona") or {}).get("cites") or []},
                       by=rec.get("by") or "market", request_id=rec.get("request_id") or "")
        except Exception:  # noqa: BLE001
            pass


def card_save(handle: str, card: dict, *, fingerprint_seen: str, by: str, request_id: str) -> dict:
    _req(request_id)
    import market_pack as MP
    MD = _md()
    h = str(handle or "").strip().lstrip("@").lower()
    cl = her_clusters(h) if is_v2_card(card) else []
    with MD._flock():
        d = MD.load()
        m = _store(d)
        rec = check_card(card, _bare_pack(MP, h), fingerprint_seen, m["cards"].get(h), clusters=cl)
        if (m["cards"].get(h) or {}).get("labels"):   # marketbot-1202: a new card keeps her labels (they have their own save)
            rec["labels"] = m["cards"][h]["labels"]
        rec.update(handle="@" + h, by=by, request_id=request_id, at=_iso(_now()))
        rec["gate_open"], rec["gate_why"] = gate_open()   # Task 9: a failed monthly gold check stops new cards counting
        k, pend = place_group(rec["desire_group"], real_groups(d), m["aliases"])   # reuse, or park as pending (never a new real group)
        rec["group_key"], rec["group_pending"] = k, pend
        if pend:
            g = m["groups"].setdefault(k, {"key": k, "label": rec["desire_group"], "description": rec.get("core_desire"), "state": "pending",
                                           "at": rec["at"], "by": by, "cards": []})
            g["cards"] = sorted(set(g.get("cards") or []) | {"@" + h})
        m["cards"][h] = rec
        d["history"].append({"at": rec["at"], "event": "market_card_saved", "handle": "@" + h, "by": by, "request_id": request_id,
                             "v": rec.get("v"), "counted": (rec.get("checks") or {}).get("counted")})
        MD._dump(d)
    _after_card(rec, h)
    return {"saved": True, "card": rec}


def memo_save(memo: dict, *, by: str, request_id: str) -> dict:
    _req(request_id)
    why = memo_hold()   # posmap-1202 C-PS09: refused before the store is touched, so no bet reaches the ledger
    if why:
        raise Refused(why)
    import market_pack as MP
    MD = _md()
    now = _now()
    rec = check_memo(memo, MP.watched(), now)
    with MD._flock():
        d = MD.load()
        m = _store(d)
        pend = pending_groups(d)
        for b in rec["bets"]:   # desire guard: no bet on a desire the merger has not cleared
            if b["kind"] == "desire" and resolve(gkey(b["target"]), m["aliases"]) in pend:
                raise Refused(f"bet on '{b['target']}': that desire is still pending the merger")
        prev = m["memos"].get(rec["week"])
        rec.update(by=by, request_id=request_id, at=_iso(now), version=int((prev or {}).get("version") or 0) + 1)
        m["memos"][rec["week"]] = rec
        have = {(b["week"], b["kind"], b["target"]) for b in m["bets"]}
        for b in rec["bets"]:   # once only: one ledger row per week + target, whatever the number of revisions
            if (rec["week"], b["kind"], b["target"]) not in have:
                m["bets"].append(dict(b, week=rec["week"], at=rec["at"]))
        d["history"].append({"at": rec["at"], "event": "market_memo_saved", "week": rec["week"], "by": by, "request_id": request_id})
        MD._dump(d)
    return {"saved": True, "memo": rec}


# poscards-1122 Task 8: the bot's workshop options carry codebook picks next to the free text (required once card v2 is live,
# state/market_bot.json card_v2_required); age_look left the BOT's options (the owner's own workshop field stays).
OPTION_CODES = {"face": {"face_code": "face", "build_code": "build", "chest_code": "chest"}, "persona": {"persona_code": "persona"}}
OPTION_DROPPED = ("age_look",)


def clean_options(step: str, options: list, fields, book: dict | None = None, require: bool = False) -> list:
    """Pure: the options check of options_save. Codes must be codebook values (positioning_codebook.check_value)."""
    import positioning_codebook as PC
    if not isinstance(options, list) or not 1 <= len(options) <= 3:
        raise Refused("options: 1-3")
    codes = OPTION_CODES.get(step) or {}
    allowed = (set(fields) - set(OPTION_DROPPED)) | {"why"} | set(codes)
    clean = []
    for o in options:
        if not isinstance(o, dict):
            raise Refused("each option is an object")
        drop = [k for k in o if k in OPTION_DROPPED]
        if drop:
            raise Refused(f"{', '.join(drop)} refused: ethnicity, nationality and age are never read or written (codebook)")
        if set(o) - allowed:
            raise Refused("each option uses only this step's fields: " + ", ".join(sorted(allowed - {"why"})))
        row = {k: _txt(v, MAXLEN) for k, v in o.items() if k not in codes}
        for k, dim in codes.items():
            if o.get(k) in (None, ""):
                if require:
                    raise Refused(f"{k}: a codebook {dim} value (state/playbooks/codebook.md) next to the free text")
                continue
            try:
                row[k] = PC.check_value(book or PC.load(), dim, o[k])
            except PC.Refused as e:
                raise Refused(f"{k}: {e}") from None
        for k, v in row.items():
            bad = PC.banned(v) if codes and k not in codes else []   # face / persona steps only (position names the market)
            if bad:
                raise Refused(f"{k}: banned word(s) {', '.join(bad)} (ethnicity, nationality and age are never written)")
        clean.append(row)
    return clean


def _bare_pack(MP, h):
    """Her pack without the dossier (marketbot-1202: the dossier is for the bot's read, never needed by a server-side check)."""
    try:
        return MP.pack(h, dossier=False)
    except TypeError:   # an older market_pack (or a stub) without the dossier switch
        return MP.pack(h)


def _source_bios(handles: list) -> list:
    try:
        src = json.loads((ROOT / "state" / "sourcing.json").read_text(encoding="utf-8")).get("handles") or {}
    except (OSError, ValueError):
        src = {}
    return [str((src.get(str(h).lstrip("@").lower()) or {}).get("bio") or "") for h in handles or []]


def _packs_for(handles: list) -> dict:
    import market_pack as MP
    out = {}
    for h in handles or []:
        try:
            out[str(h).lstrip("@").lower()] = _bare_pack(MP, h) or {}
        except Exception:  # noqa: BLE001
            pass
    return out


def options_save(desire: str, step: str, options: list, *, by: str, request_id: str) -> dict:
    _req(request_id)
    if str(desire or "").startswith("model:"):   # upbank-1125 Task 5.3: options to model a persona version after (model:<id>:<half>)
        import model_after as MA
        parts = str(desire).split(":")
        if len(parts) != 3 or step != "persona":
            raise Refused("model options: desire model:<id>:<reel|profile>, step persona")
        rq = ((MA._load().get("requests") or {}).get(f"{parts[1]}:{parts[2]}") or {})
        try:
            return MA.save_options(parts[1], parts[2], options, by=by, request_id=request_id,
                                   source_bios=_source_bios(rq.get("handles")), packs=_packs_for(rq.get("handles")) if parts[2] == "reel" else {})
        except ValueError as e:
            raise Refused(str(e)) from None
    import market_workshop as MW
    MD = _md()
    fields = MW.FIELDS.get(step)
    if not fields or step == "bet":
        raise Refused("step: face / persona / position / brand")
    clean = clean_options(step, options, fields, require=card_v2_required())
    with MD._flock():
        d = MD.load()
        rows = MD.desire_rows(d)
        if desire not in rows:
            raise Refused("desire: a key of the approved desire bank")
        m = _store(d)
        m["options"].setdefault(desire, {})[step] = {"options": clean, "by": by, "request_id": request_id, "at": _iso(_now())}
        d["history"].append({"at": _iso(_now()), "event": "market_options_saved", "desire": desire, "step": step, "by": by})
        MD._dump(d)
    return {"saved": True}


def merge_save(target: str, action: str, *, into: str = "", why: str = "", differs_from: str = "", by: str, request_id: str) -> dict:
    """The merger's answer (the Market bot's main agent only: request_id market-merge-...). merge: target -> into (every card moves);
    new: a pending desire becomes a real group (the bank still changes only on Vincent's approval); apart: two real groups that look
    alike are different (with why). Every answer is logged with its reason and can be undone by merging back."""
    if not str(request_id or "").startswith("market-merge-"):
        raise Refused("only the merger answers this (request_id market-merge-...)")
    MD = _md()
    t, i = gkey(target), gkey(into)
    with MD._flock():
        d = MD.load()
        m = _store(d)
        real, pend = real_groups(d), pending_groups(d)
        act = check_merge(t, action, i, why, gkey(differs_from), real, pend)
        now = _iso(_now())
        if "alias" in act:
            m["aliases"][t] = i
            if t in m["groups"]:
                m["groups"][t].update(state="merged", merged_into=i, why=_txt(why, 400), merged_at=now)
            for c in m["cards"].values():
                if c.get("group_key") == t:
                    c.update(group_key=i, group_pending=False)
        elif "promote" in act:
            m["groups"][t].update(state="real", why=_txt(why, 400), promoted_at=now, differs_from=gkey(differs_from) or None)
            for c in m["cards"].values():
                if c.get("group_key") == t:
                    c["group_pending"] = False
        else:
            if act["apart"] not in m["apart"]:
                m["apart"].append(act["apart"])
        d["history"].append({"at": now, "event": "market_desire_" + action, "target": t, "into": i or None, "why": _txt(why, 300), "by": by,
                             "request_id": request_id})
        MD._dump(d)
    return {"saved": True, "action": action, "target": t, "into": i or None}


# ------------------------------------------------------------------ marketbot-1202: the creator labels (core/market_dossier)
# Vincent, Dec 2 2026: "how do i make the market bot use the fingerprint and 4a systems to output crazy good positioning, persona, and
# body/face labels". Rules of record 2026.12.02-25: creator-level labels, re-checked every 2 weeks against the whole market. The labels
# live on her card (one home: card["labels"]); the save check is market_dossier.check_labels. Saved through the connector tool
# marketing_market_labels_save (staged release; until then nothing calls this). Batches come due only with state/market_bot.json
# "labels_on" true (absent = off), and they are held like every card job while the gold gate is closed.
def labels_on() -> bool:
    try:
        return json.loads(SWITCH.read_text(encoding="utf-8")).get("labels_on", False) is True
    except (OSError, ValueError, AttributeError):
        return False


def labels_save(handle: str, labels: dict, *, fingerprint_seen: str, by: str, request_id: str, now: datetime | None = None) -> dict:
    _req(request_id)
    import market_dossier as MDOS
    import market_pack as MP
    MD = _md()
    h = str(handle or "").strip().lstrip("@").lower()
    now = now or _now()
    pack = _bare_pack(MP, h)
    if not pack:
        raise Refused("not a watched creator (only people add creators on the Sourcing page)")
    if str(fingerprint_seen or "") != pack.get("fingerprint"):
        raise Refused("her pack changed since you looked (fingerprint differs): read her dossier again")
    with MD._flock():
        stored = _store(MD.load())["cards"].get(h)
    if not stored:
        raise Refused("save her card first (competitor card job); her labels sit on her card")
    if not MDOS.labels_due(stored, now) and (stored.get("labels") or {}).get("fingerprint") == pack.get("fingerprint"):
        raise Refused(f"labels not due: saved {(stored.get('labels') or {}).get('at')} on this same pack; re-checked every "
                      f"{MDOS.RELABEL_DAYS} days or when her pack changes")
    dos = MDOS.dossier(h, pack=pack, now=now, with_screen=False)
    try:
        rec = MDOS.check_labels(labels, dos or {}, MDOS.codebook(), stored.get("labels"))
    except MDOS.Refused as e:
        raise Refused(str(e)) from None
    rec.update(at=_iso(now), by=by, request_id=request_id, fingerprint=pack.get("fingerprint"))
    with MD._flock():
        d = MD.load()
        m = _store(d)
        card = m["cards"].get(h)
        if not card:
            raise Refused("her card is gone: save her card first")
        card["labels"] = rec
        d["history"].append({"at": rec["at"], "event": "market_labels_saved", "handle": "@" + h, "by": by, "request_id": request_id,
                             "changes": rec.get("changes") or []})
        MD._dump(d)
    return {"saved": True, "handle": "@" + h, "changes": rec.get("changes") or [], "cell": (rec.get("positioning") or {}).get("cell")}


def label_items(now: datetime | None = None) -> list:
    """The label batches (market_dossier.plan, whole map groups) while labels_on; [] otherwise or when the plan cannot be built."""
    if not labels_on():
        return []
    try:
        import market_dossier as MDOS
        return [dict(b) for b in (MDOS.plan(now or _now()).get("batches") or [])]
    except Exception:  # noqa: BLE001 - the label plan never blocks the Market bot's other items
        return []


def label_note(x: dict) -> str:
    return (f"LABELS batch {x.get('group')}: {len(x.get('handles') or [])} creators, judged against each other. Skill market-labels: "
            "marketing_market_pack per creator (its dossier), then marketing_market_labels_save each (request_id market-labels-...).")


def view(strict: bool = False) -> dict:
    """strict: raise StoreUnreadable instead of returning an empty record when the store cannot be read (poscards-1122:
    market_desire.load() turns a permission error into an empty store, and an empty record means 'everything is due')."""
    if strict and not _md().readable():
        raise StoreUnreadable(f"cannot read {getattr(_md(), 'STORE', 'state/market_desire.json')} as uid {os.getuid()} (file rights)")
    try:
        d = _md().load()
    except Exception as e:  # noqa: BLE001
        if strict:
            raise StoreUnreadable(f"market_desire.load failed: {type(e).__name__}") from e
        return {}
    return dict(_store(dict(d)))


def _reread_cap() -> int:
    try:
        return max(0, int(json.loads(SWITCH.read_text(encoding="utf-8")).get("reread_per_day", REREAD_PER_DAY)))
    except (OSError, ValueError, TypeError):
        return REREAD_PER_DAY


def _due_error(why: str, now: datetime) -> None:
    try:
        DUE_ERROR.write_text(json.dumps({"at": _iso(now), "why": why[:300]}), encoding="utf-8")
    except OSError:
        pass


def _in_read_guard() -> bool:
    """coder-1123: True inside a read-only MCP call (hole_mcp backend read_guard). due() then skips PV.tick, the
    periodic write pass; the wake sender (wake_events.det_market) still runs it every minute."""
    import contextvars
    import sys
    for mod in list(sys.modules.values()):
        try:
            g = getattr(mod, "_READ_GUARD", None)
            if isinstance(g, contextvars.ContextVar) and g.get() is not None:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def due(now: datetime | None = None) -> list:
    """Fails closed: a store this user cannot read gives NO due items and a red tracker box (market_store), never 'all due'."""
    if not on():
        return []
    now = now or _now()
    try:
        m = view(strict=True)
    except StoreUnreadable as e:
        _due_error(str(e), now)
        return []
    import market_pack as MP
    import models as M
    picked = {((x.get("workshop") or {}).get("desire") or {}).get("key") for x in M.load()["models"].values()} - {None}
    rr = set()
    try:   # poscards-1122 Task 8: new values handled automatically; cards touched by an added / merged / rolled-back value re-read
        import positioning_values as PV
        if not _in_read_guard():   # coder-1123: never the write pass inside a read-only MCP call (market_view)
            PV.tick(now, cards=m.get("cards") or {})
        rr = PV.rereads(PV.load_store(), m.get("cards") or {})
    except Exception:  # noqa: BLE001 - the value handler never blocks the Market bot's own items
        pass
    out = due_pure(MP.watched(), m.get("cards") or {}, m.get("memos") or {}, picked, m.get("options") or {}, now,
                   rereads=rr, cap=_reread_cap())
    try:   # upbank-1125 Task 5.3: Vincent asked for options to model a persona version after (model + half)
        import model_after as MA
        out += MA.due_items()
    except Exception:  # noqa: BLE001
        pass
    try:   # the desire guard: every pending desire and every near-duplicate pair waits for the merger (max 5 at a time)
        d = _md().load()
        for k, g in sorted(pending_groups(d).items())[:5]:
            out.append({"kind": "merge", "key": f"market:merge:{k}", "group": k, "label": g.get("label")})
        for p in near_pairs(real_groups(d), set(_store(d)["apart"]))[:5]:
            out.append({"kind": "pair", "key": f"market:pair:{p['a']}|{p['b']}", "a": p["a"], "b": p["b"], "similarity": p["similarity"]})
    except Exception:  # noqa: BLE001
        pass
    try:   # poscards-1122 Task 9: the month's gold items (blind reads of the sampled creators); off until the bot can save them
        if gold_on():
            import positioning_gold as PG
            out += list(PG.due(now) or [])
    except Exception:  # noqa: BLE001
        pass
    out += label_items(now)   # marketbot-1202: off unless state/market_bot.json labels_on
    if hold_on() and not gate_open()[0]:   # fix1201: while the gold gate is closed only the gold blind reads are offered
        for x in out:
            if x.get("kind") != "gold":
                x["held"] = HOLD_WHY
    apply_memo_hold(out, memo_hold())   # posmap-1202 C-PS09: memo + bets wait for the positioning exam
    return out


def gate_open() -> tuple[bool, str]:
    """poscards-1122 Task 9: do new cards count (positioning_gold.gate)? Fails closed: an unreadable gold file -> False."""
    try:
        import positioning_gold as PG
        g = PG.gate() or {}
        return g.get("counting") is True, _txt(g.get("why"), 200)
    except Exception as e:  # noqa: BLE001
        return False, f"gold check unreadable ({type(e).__name__}): fails closed"


def _tests() -> list:
    """Decided Stage A Tests with cluster + desire tag (core/market_desire.cluster_evidence gives pass / tested per cluster; per
    Test dates come from the campaigns)."""
    MD = _md()
    out = []
    try:   # the same pass rule as market_desire.cluster_evidence (one definition of a Stage A pass)
        import market_map as MM   # format_of: the one Test -> format key mapping (format bets are judged on it)
        tests, verdicts = MD._tests_verdicts()
        tags = MD.load().get("cluster_tags") or {}
        for t in tests:
            if t.get("ofm_stage") not in MD.STAGE_A or t.get("evidence_domain") not in (None, "reel") or t.get("archived"):
                continue
            cl = MD._cluster_of(t)
            v = (verdicts or {}).get(t.get("id")) or {}
            dec = MD._decision(t)
            res = str(v.get("evidence_result") or "").upper()
            passed = True if ((res in MD.PASS_RESULTS or dec in MD.PASS_DECISIONS) and not t.get("failed")) else (
                False if (dec or res or t.get("failed")) else None)
            out.append({"cluster": cl, "desire": ((tags.get(cl) or {}).get("desire") or {}).get("confirmed"),
                        "format": MM.format_of(t), "started_at": t.get("start") or t.get("created"), "passed": passed, "id": t.get("id")})
    except Exception:  # noqa: BLE001
        return out
    return out


def judge_bets(now: datetime | None = None) -> dict:
    m = view()
    return judge_bets_pure(m.get("bets") or [], _tests(), now or _now())


# ------------------------------------------------------------------ wake detector (core/wake_events EVENTS)
def det_market(snap: dict) -> list[dict]:
    rows = []
    for x in due():
        if x["kind"] == "competitor" and x.get("reread"):
            note = (f"Re-read competitor {x['handle']} for the v2 card (codebook persona + face/body, frame cites): marketing_market_pack "
                    f"then marketing_market_card_save, fingerprint {x['fingerprint']}.")
        elif x["kind"] == "competitor":
            note = (f"Read competitor {x['handle']}: marketing_market_pack (handle) then marketing_market_card_save with fingerprint "
                    f"{x['fingerprint']}. Spawn a Market Worker (Opus 5.5 medium) for the read when several are due.")
        elif x["kind"] == "gold":
            note = (f"Gold check {x.get('month')}: read {x['handle']} BLIND (positioning_gold blind pack, no old card or gold row) "
                    "and save the read for the monthly agreement check.")
        elif x["kind"] == "memo":
            note = (f"Write this week's market memo ({x['week']}): what changed, why, so what (1-3 bets each with its sample n, one thing "
                    "to drop, crowding), from the cards + trends; marketing_market_memo_save. Refused on a stale feed: say so.")
        elif x["kind"] == "merge":
            note = (f"MERGER: new desire '{x['label']}' ({x['group']}) waits. Compare with the real groups (marketing_market_view); "
                    "marketing_market_desire_merge: merge into one, or keep new with why (and differs_from when close).")
        elif x["kind"] == "pair":
            note = (f"MERGER: '{x['a']}' and '{x['b']}' look alike ({x['similarity']}). marketing_market_desire_merge: merge one into the "
                    "other, or apart with why they differ.")
        elif x["kind"] == "labels":   # marketbot-1202
            note = label_note(x)
        elif x["kind"] == "options_model":   # upbank-1125 Task 5.3
            note = (f"Vincent asks: 2-3 {'Reel look (outfit + hair)' if x['half'] == 'reel' else 'profile'} options for {x['model']} "
                    f"modeled after {', '.join(x.get('handles') or [])}: marketing_market_options_save desire model:{x['model']}:{x['half']}, "
                    "step persona, only that half's fields; her own words, never a copied bio.")
        else:
            note = f"Write 2-3 options per workshop step for desire {x['desire']}: marketing_market_options_save (face, persona, position, brand)."
        rows.append({"key": x["key"], "bot": "market", "event": "market_" + x["kind"], "kind": "routine", "ref": x["key"], "test_id": None,
                     "account": "the market", "cluster": "", "due": _now().astimezone(ICT).date().isoformat(), "gone_means": "done",
                     "note": note[:200], **({"held": x["held"]} if x.get("held") else {})})
    return rows


INSTRUCTION = ("You are the Market bot (playbook market.md). Each item names one job: a competitor card, the weekly memo or workshop "
               "options. You propose; people decide the desire bank, positions, models, creators and Tests. Every claim carries its "
               "evidence Reels and sample n; audience country is unknown, never guess it. Ack each item done after its save.")

if __name__ == "__main__":
    import sys
    sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
    print(json.dumps({"due": due(), "bets": judge_bets()}, indent=1, default=str)[:4000])
