"""reviewer-score-1201: ONE score of every Reel check on the answer key (the Reels Elle or Vincent decided), and the bar a check must
reach before it may decide a Reel alone in the Review.

Vincent, Dec 1: visual judgment runs on Gemini, not on local models. A check that judges is trusted only after it was compared with
the person whose judgment counts, the result is a number with its count, and the number is re-checked after any change.

THE KEY: core/face_gemini.answer_key() (every Reel a person decided whose decided file is on this server; its rules, reused) plus
Elle's reasons per Reel: her reason buttons and note words (core/machine_review.derive_tags, the one list of note words), the tags
a person ticked (core/machine_review.record_tags) and the face / hair truth of the face key. A send-back ("fix") counts as a reject.
A Reel dropped for a reason that is not about the video (a failed posting check, "its test is over") carries no truth: it is left
out of both sides.
THE CHECKS, each run the way the live Review runs it, on the decided file:
  source       core/reel_compare: the render next to its source (Gemini; only a variables card already written, no new card)
  words        core/prepub_transcript: the spoken lines vs the source (the stored result for this exact file, else the same steps)
  captions     core/qa_eyes text_read + text_verdict (local OCR; the live bars, tuned overrides included)
  face_gemini  core/face_gemini: her 2 locked pictures + her current hair (Gemini)
  flaws        core/reel_flaws: glitches and background, the source as reference (Gemini)
  Gemini checks run twice (repeatability), the others once.
PER CHECK: the catch rate on the rejects it is meant to catch (OWN, by Elle's reason, with counts; caught = EVERY run said fail),
false stops on approved Reels (stopped = ANY run said fail), how often two runs disagree, what it cost, what it could not read.
THE BAR (owner, Dec 1): catches at least 9 in 10 of its own reason's rejects, with at least 5 such rejects in the key, AND stops at
most 1 in 20 approved Reels, with at least 10 approvals in the key. proven(name) = the bar met in the newest score file, on a
complete run (every Reel of the key scored), under the same question, model and bars as live, no run older than 30 days. The bar
is recomputed from the counts here, never read from the file. core/machine_review.gate reads proven() and also needs the check's
own switch on.
SAFETY: refuses without --real (prints the cost first, sends nothing) and while the OpenRouter fallback is on; a 402
(core/face_gemini.NoCredit) stops it cleanly with what was paid saved; three failed Gemini calls in a row stop it; resumable (a finished
run is never paid twice; runs made under another question are redone); writes only its own file (state/reviewer_score.json,
0644). Gemini calls here are their own budget, not the Review's 40 a day. A Gemini check scored with fewer than 2 runs a Reel
never meets the bar. Only the main model is scored: an answer from core/reel_compare's second model never decides alone (gate).
KNOWN LIMITS: the source check is asked with the source's variables card only when one is already written (live writes one); the
reasons come from note words (core/machine_review.derive_tags), so a note in other words carries no reason: Elle's ticked tags fix
that Reel by Reel.
CLI (repo root):  .venv/bin/python -m core.reviewer_score [--real] [--runs 2] [--limit N] [--only flaws,face_gemini] [--out PATH]
                  .venv/bin/python -m core.reviewer_score --summary      (the owner's one line, from the newest file; no call)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
SCORE = Path(os.environ.get("REVIEWER_SCORE_FILE") or ROOT / "state" / "reviewer_score.json")
CHECKS = ["source", "words", "captions", "face_gemini", "flaws", "body", "hair_length"]
GEMINI = ("source", "face_gemini", "flaws", "body", "hair_length")
# body-check-1202: the silent body / hair-length read (core/body_check) is scored only when named (--only body,hair_length): one
# call per run serves both. A default run leaves them out (no surprise spend).
SILENT = ("body", "hair_length")
PLAIN = {"source": "source side-by-side", "words": "spoken words", "captions": "captions", "face_gemini": "face and hair",
         "flaws": "glitches and background", "body": "chest size", "hair_length": "hair length"}
# the reject reasons each check is meant to catch: the reel reject tags of core/machine_review.TAGS (Elle's reasons)
OWN = {"source": ["Source not followed", "Second person missing"], "words": ["Audio wrong"],
       "captions": ["Doubled or garbled captions"], "face_gemini": ["Face not hers", "Wrong hair"],
       "flaws": ["Glitch", "Background moves"], "body": ["Body size"], "hair_length": ["Wrong hair"]}
BAR = {"catch": 0.9, "min_rejects": 5, "max_stop": 0.05, "min_approved": 10, "max_age_days": 30}
NOT_VIDEO = re.compile(r"failed the posting check|its test is over", re.I)
HOOKS: dict = {}   # tests: check name -> fn(row, cache) -> run dict (or raises); "version" -> fn(name) -> str
# sample-1202 (Vincent Dec 2 2026: "Do it on a small sample isntrad of all 40 reels , and test lite as well"): a scoring run may
# ask the Gemini checks on another model (--model) and on a small balanced sample (--sample K), into its own file, side by side.
RUN_MODEL: str | None = None   # None = each check's live model
# price per call relative to Pro: Pro $2 in / $12 out per 1M tokens (core/face_gemini PRICE_IN/OUT, MEASURED Dec 1); Flash-Lite
# $0.25 / $1.50 (state/trend_settings.json, Google pricing page read Nov 7): 1/8 both ways, so the same tokens cost 1/8.
from reel_compare import PRICE_FACTOR  # noqa: E402  price-1202: one home (Pro 1, Flash-Lite 1/8)


class Skip(Exception):
    """What this check needs is not there for this Reel (no source clip, not her model, too big): never paid, counted apart."""


def _fg():
    import face_gemini as FG
    return FG


def _now(clock=time.time) -> str:
    return datetime.fromtimestamp(clock(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _read(p: Path) -> dict:
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def est_usd(name: str) -> float:
    """Per call. source MEASURED (mean costUsd of 19 live reads, Dec 1); face GUESS (core/face_gemini); flaws MEASURED (14 shadow
    calls); words GUESS (2 clips x ~15 s x $0.0000075 a second, hosted speech); captions local = $0. sample-1202: a Gemini check on
    another model is priced at that model's rate (PRICE_FACTOR)."""
    return {"source": 0.0205, "words": 0.0002, "captions": 0.0}[name] if name not in GEMINI else _est_live(name) * _factor(name)


def _est_live(name: str) -> float:
    if name == "face_gemini":
        return _fg().EST_USD_CALL
    if name == "flaws":
        import reel_flaws as RF
        return RF.EST_USD_CALL
    if name in SILENT:   # one call serves both: each is priced as a full call here (never under-counted)
        import body_check as BC
        return BC.EST_USD_CALL
    return 0.0205


def run_model(name: str) -> str | None:
    """sample-1202: the model a scoring run asks this check on (None = not a Gemini check)."""
    return (RUN_MODEL or live_model(name)) if name in GEMINI else None


def _factor(name: str) -> float:
    """What a call costs relative to Pro on this run's model (an unknown model is priced as Pro: never under-counted)."""
    return PRICE_FACTOR.get(run_model(name) or "", 1.0)


def _scaled(usd, name: str) -> float:
    """The checks price their tokens at Pro's rate; a run on another model is re-priced at that model's rate."""
    return round(float(usd or 0.0) * _factor(name), 6)


def sample_rows(rows: list, names, k: int) -> list:
    """sample-1202: a small balanced sample of the key instead of all of it: for each check, up to k of the rejects it is meant to
    catch, plus up to k approved Reels (shared), in a fixed pseudo-random order (sha of the Reel id), so the same rows every time."""
    order = sorted((r for r in rows if r.get("label") in ("approved", "reject")),
                   key=lambda r: hashlib.sha1(str(r.get("rv")).encode()).hexdigest())
    pick = set()
    for n in names:
        pick.update(r["rv"] for r in [r for r in order if r["label"] == "reject"
                                      and any(t in OWN.get(n, []) for t in r.get("tags") or [])][:k])
    pick.update(r["rv"] for r in [r for r in order if r["label"] == "approved"][:k])
    return [r for r in order if r["rv"] in pick]


def sample_sets(rows: list, names, k: int) -> dict:
    """sample-trim-1202: per check, the sampled Reels it can learn from: up to k of its own kind of reject + up to k approved."""
    order = sorted((r for r in rows if r.get("label") in ("approved", "reject")),
                   key=lambda r: hashlib.sha1(str(r.get("rv")).encode()).hexdigest())
    appr = {r["rv"] for r in [r for r in order if r["label"] == "approved"][:k]}
    return {n: {r["rv"] for r in [r for r in order if r["label"] == "reject"
                                  and any(t in OWN.get(n, []) for t in r.get("tags") or [])][:k]} | appr for n in names}


def default_out(model: str | None, sample: int | None) -> Path:
    """The live score file only for a full run on the live models; a sample or another model writes its own file."""
    if not model and not sample:
        return SCORE
    tag = "live" if not model else "lite" if "lite" in model else "pro" if "pro" in model else re.sub(r"[^a-z0-9]+", "-", model.lower())
    return SCORE.with_name(f"reviewer_score_sample_{tag}.json" if sample else f"reviewer_score_{tag}.json")


def live_model(name: str) -> str | None:
    """The one model each Gemini check is scored on (an answer from any other model was never scored)."""
    if name == "source":
        import reel_compare as RC
        return RC.MODEL
    if name == "face_gemini":
        return _fg().MODEL
    if name == "flaws":
        import reel_flaws as RF
        return RF.MODEL
    if name in SILENT:
        import body_check as BC
        return BC.MODEL
    return None


def version(name: str) -> str:
    """What the live check runs now (question, model, bars). A score made under another version proves nothing."""
    if "version" in HOOKS:
        return HOOKS["version"](name)
    if name == "source":
        import reel_compare as RC
        parts = [run_model("source"), RC.question("{card}")]
    elif name == "face_gemini":
        FG = _fg()
        parts = [run_model("face_gemini"), FG.ASK_V]
    elif name == "flaws":
        import reel_flaws as RF
        parts = [run_model("flaws"), RF.ASK_V]
    elif name in SILENT:
        import body_check as BC
        parts = [run_model(name), BC.ASK_V, name]
    elif name == "words":
        import prepub_transcript as PT
        parts = [PT.MATCH_MIN, PT.MIN_WORDS] + ([PT.RULE] if hasattr(PT, "RULE") else [])
    else:
        import machine_review as MR
        parts = [MR.caption_bars()]
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:10]


# ------------------------------------------------------------------------------------------------ the answer key
def _person_tags() -> dict:
    """rv -> reject tags a person ticked on her own decision (core/machine_review.record_tags)."""
    import machine_review as MR
    allowed = set(MR.TAGS["reel"]["reject"])
    out = {}
    for x in MR._load().get("tags") or []:
        if x.get("kind") == "reel":
            out.setdefault(str(x.get("id")), []).extend(t for t in x.get("tags") or [] if t in allowed)
    return out


def with_reasons(r: dict, person_tags: dict | None = None) -> dict:
    """One key row + label (approved / reject / not about the video) + Elle's reasons as reject tags."""
    import machine_review as MR
    note = str(r.get("note") or "")
    if r.get("decision") == "approved":
        return {**r, "label": "approved", "tags": []}
    if NOT_VIDEO.search(note):
        return {**r, "label": "not about the video", "tags": []}
    tags = MR.derive_tags("reel", note, r.get("reasons") or [])
    tags += [t for t in (person_tags or {}).get(str(r.get("rv")), []) if t not in tags]
    tr = r.get("truth") or {}
    for want, tag in ((tr.get("same_woman") == "no", "Face not hers"), (tr.get("hair") == "no", "Wrong hair")):
        if want and tag not in tags:
            tags.append(tag)
    return {**r, "label": "reject", "tags": tags}


def _decided_files(log_path=None) -> dict:
    """history-rows-1202: every PERSON decision (Elle / Vincent) that names its decided file, grouped by (Reel id, file on this
    server), in log order. Generic ids (RV1, NEW-RV1) are left out, as in the key (they collide across cards)."""
    import machine_review as MR
    FG = _fg()
    out: dict = {}
    for line in Path(log_path or ROOT / "state" / "review_log.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        rv = str(r.get("rv_id") or "")
        if (not FG.REEL_ID.match(rv) or r.get("action") not in FG.DECIDED or r.get("person") not in MR.PEOPLE
                or not r.get("output")):
            continue
        path = FG._decided_file(r.get("output"))
        if path:
            out.setdefault((rv, path), []).append(r)
    return out


def _conflict(rs: list) -> bool:
    """Two person decisions on the SAME file disagree (one approved it, one rejected or sent it back): that file has no single
    truth, so it is left out of both sides. A drop for a reason not about the video takes no side (NOT_VIDEO)."""
    FG = _fg()
    sides = {"approved" if FG.DECIDED.get(r.get("action")) == "approved" else "reject" for r in rs
             if not NOT_VIDEO.search(str(r.get("note") or ""))}
    return len(sides) > 1


def answer_key(log_path=None, eyes_path=None) -> tuple[list, list]:
    """history-rows-1202 (launch1202): the key is per decided FILE, not only the last decision of each Reel. Seen Dec 1: Vincent's
    Nov 7 send-backs ("you didnt replace the girl", "include the video as the references") were on earlier files of Reels that
    were later decided again, so the source check had 0 of its own rejects; EC13's reject was lost behind a later remake answer
    with no file. Added: each earlier file a person decided (own row id "<Reel>@<file>"); a file two people decided both ways is
    "conflict" (no side). Reasons stay what her notes and buttons say (with_reasons)."""
    import machine_review as MR
    FG = _fg()
    rows, skipped = FG.answer_key(log_path, eyes_path) if (log_path or eyes_path) else FG.answer_key()
    pt = _person_tags()
    try:
        files = _decided_files(log_path)
    except OSError:
        files = {}
    out, have = [], set()
    for r in rows:
        k = with_reasons(r, pt)
        have.add((r["rv"], r["path"]))
        if k["label"] in ("approved", "reject") and _conflict(files.get((r["rv"], r["path"])) or []):
            k = {**k, "label": "conflict", "tags": []}
        out.append(k)
    names, made_for = FG._model_names(), FG._render_models()
    for (rv, path), rs in sorted(files.items(), key=lambda x: (x[0][0], str(x[1][0].get("at")))):
        if (rv, path) in have:
            continue
        lr = dict(rs[-1])
        bad = [x for x in rs if FG.DECIDED.get(x.get("action")) != "approved"]
        if bad and FG.DECIDED.get(lr.get("action")) != "approved":   # every reject note and button on this file, her words kept
            lr["note"] = " | ".join(dict.fromkeys(str(x.get("note") or "").strip() for x in bad if str(x.get("note") or "").strip()))
            lr["reasons"] = [y for x in bad for y in FG._labels(x.get("reasons")) + FG._labels(x.get("reason_labels"))]
            lr["reason_labels"] = []
        ec = re.sub(r"-RV\d+$", "", rv)
        k = FG.key_row(rv, FG.DECIDED[lr["action"]], lr, path, made_for.get(ec) or MR._only_model(), names)
        k = with_reasons({**k, "rv": f"{rv}@{hashlib.sha1(path.encode()).hexdigest()[:8]}", "file_of": rv, "earlier_file": True}, pt)
        if k["label"] in ("approved", "reject") and _conflict(rs):
            k = {**k, "label": "conflict", "tags": []}
        out.append(k)
    return out, skipped


def key_counts(rows: list) -> dict:
    out = {"reels": len(rows), "approved": 0, "rejects": 0, "not about the video": 0, "no reason given": 0, "by_reason": {},
           "own": {n: 0 for n in CHECKS}, "conflict": 0, "earlier files": sum(1 for r in rows if r.get("earlier_file"))}
    for r in rows:
        if r["label"] == "conflict":   # history-rows-1202: two people decided this file both ways: no side
            out["conflict"] += 1
        elif r["label"] == "approved":
            out["approved"] += 1
        elif r["label"] == "reject":
            out["rejects"] += 1
            if not r["tags"]:
                out["no reason given"] += 1
            for t in r["tags"]:
                out["by_reason"][t] = out["by_reason"].get(t, 0) + 1
            for n in CHECKS:
                out["own"][n] += any(t in OWN[n] for t in r["tags"])
        else:
            out["not about the video"] += 1
    return out


# ------------------------------------------------------------------------------------------------ one run of each check
def _money(exc: Exception) -> None:
    """core/reel_compare._call raises RuntimeError("Gemini <status>: <message>"): a money refusal becomes NoCredit."""
    from clients.gemini_route import MONEY_WORDS
    m = re.match(r"Gemini (\d{3}): (.*)", str(exc), re.S)
    if m and (m.group(1) == "402" or (m.group(1) in ("403", "429") and MONEY_WORDS.search(m.group(2)))):
        raise _fg().NoCredit(str(exc)[:240]) from exc


def _too_big(*videos) -> None:
    import reel_compare as RC
    if max(len(v) for v in videos) > RC.MAX_MB * 1024 * 1024:
        raise Skip(f"a video is over {RC.MAX_MB} MB even small")


def run_source(row: dict, cache: dict) -> dict:
    import machine_review as MR
    import reel_compare as RC
    FG = _fg()
    if "source" not in cache:
        src, hint = MR._source_input({"ec_id": row["ec_id"]}, make_card=False)
        if not src:
            raise Skip("no source clip on record")
        cache["source"] = (RC.small(src), RC.small(row["path"]), hint)
    sb, rb, hint = cache["source"]
    _too_big(sb, rb)
    try:
        txt, usage = RC._call(RC.question(hint), sb, rb, run_model("source"))   # one model per run: the score is of that model
    except RuntimeError as exc:
        _money(exc)
        raise
    try:
        j = json.loads(txt)
        if not isinstance(j, dict) or j.get("verdict") not in ("kept", "partly", "lost"):
            raise ValueError("no verdict in the answer")
    except (ValueError, TypeError) as exc:
        raise FG.BadAnswer(f"{type(exc).__name__}: {str(exc)[:160]}", FG.cost(usage)) from exc
    bad = MR._source_would(j)
    return {"would": "fail" if bad else "pass", "usd": _scaled(FG.cost(usage), "source"), "hinted": bool(hint),
            "what": (RC.reason({**j, "ok": True}) or str(j.get("verdict")))[:200]}


def run_face(row: dict, cache: dict) -> dict:
    import reel_compare as RC
    FG = _fg()
    if "face" not in cache:
        pics, why = FG.locked_pictures(row.get("model"))
        if not pics:
            raise Skip(why)
        cache["face"] = (pics, RC.small(row["path"]), FG.current_hair(row.get("model"), row.get("ec_id") or ""),
                         FG.duration(row["path"]))
    pics, small, hair, dur = cache["face"]
    _too_big(small)
    a = FG.ask(small, pics, hair, dur, model=run_model("face_gemini"))
    return {"would": a["would"], "usd": _scaled(a["usd"], "face_gemini"), "what": (FG.reason(a) or f"face {a['same_woman']}, hair {a['hair_matches']}")[:200]}


def run_flaws(row: dict, cache: dict) -> dict:
    import machine_review as MR
    import reel_compare as RC
    import reel_flaws as RF
    if "flaws" not in cache:
        src = MR._source_of(row["ec_id"])
        if not src:
            raise Skip("no source clip on record")
        cache["flaws"] = (RC.small(row["path"]), RC.small(src), _fg().duration(row["path"]))
    ren, sb, dur = cache["flaws"]
    _too_big(ren, sb)
    a = RF.ask(ren, sb, dur, model=run_model("flaws"))
    return {"would": a["would"], "usd": _scaled(a["usd"], "flaws"), "what": (RF.reason(a) or f"glitch {a['glitch']}, background {a['background']}")[:200]}


def run_words(row: dict, cache: dict) -> dict:
    """The stored live result for this exact file (by its sha) when there is one, else the same steps as
    core/prepub_transcript.check_one on the decided file (its source cache is private here: the live store is never written)."""
    import prepub_transcript as PT
    path = Path(row["path"])
    sha = PT._sha(path)
    rule = getattr(PT, "RULE", None)   # from-source-1202: a stored result counts only when made under today's rule
    st = next((r for r in PT.load()["by_output"].values() if r.get("rv_sha") == sha and r.get("verdict") != "not_checked"
               and (r.get("rule") == rule or r.get("verdict") == "no_source_speech")), None)
    usd = 0.0
    if not st:
        import reel_workspace as RW
        card = next((c for c in RW._read().get("cards") or [] if c.get("id") == row["ec_id"]), {})
        sid = PT._source_id(card)
        sp = PT.source_file(sid)
        if not sp and PT.stored_source_text(sid) is None:
            raise Skip(f"no source transcript for {sid or 'this card'}")
        rv_text, tag, engine = PT.transcribe2(path)
        if sp:
            s_text, s_tag, _ = PT.transcribe2(sp, force_local=(tag == "local"))
            if s_tag != tag:
                raise RuntimeError("the speech service failed between the two reads")
        else:
            s_text = PT.stored_source_text(sid)
        reads = int(getattr(PT, "READS", 1))
        rv_texts = [rv_text] + [PT.transcribe2(path, force_local=(tag == "local"))[0] for _ in range(reads - 1)]
        st = PT.judge(s_text, rv_texts) if hasattr(PT, "judge") else PT.compare(s_text, rv_text)
        usd = 0.0 if tag == "local" else est_usd("words") * reads
    v = st.get("verdict")
    return {"would": "fail" if v in ("drift", "speech_missing") else "pass", "usd": usd, "stored": usd == 0.0 and "rv_sha" in st,
            "what": PT.summary_line(st)[:200]}


def run_captions(row: dict, cache: dict) -> dict:
    import machine_review as MR   # the one caller of the local eyes reader (tests/test_qa_eyes_1129 guards that)
    c = MR.captions_read(row["path"])
    br, un = c["broken"], c["unsure"]
    return {"would": "fail" if br else ("unsure" if un else "pass"), "usd": 0.0, "what": "; ".join(br + un)[:200]}


def _body_answer(row: dict, cache: dict, name: str) -> tuple[dict, float]:
    """body-check-1202: ONE core/body_check call serves both "body" and "hair_length": the i-th run of each uses the i-th call
    made for this Reel in this scoring run (a new call only when the other check has not made it yet). (answer, usd paid here)."""
    import body_check as BC
    import reel_compare as RC
    FG = _fg()
    if "body" not in cache:
        pics, why = FG.locked_pictures(row.get("model"))
        if not pics:
            raise Skip(why)
        cache["body"] = {"in": (pics, RC.small(row["path"]), FG.current_hair(row.get("model"), row.get("ec_id") or "")),
                         "answers": [], "used": {}}
    b = cache["body"]
    pics, small, hair = b["in"]
    _too_big(small)
    i = b["used"].get(name, 0)
    if i < len(b["answers"]):
        a, paid = b["answers"][i], 0.0
    else:
        a = BC.ask(small, pics, hair.get("words") or "", model=run_model(name))
        b["answers"].append(a)
        paid = a["usd"]
    b["used"][name] = i + 1
    return a, paid


def run_body(row: dict, cache: dict) -> dict:
    a, paid = _body_answer(row, cache, "body")
    return {"would": a["body_would"], "usd": _scaled(paid, "body"), "what": (a.get("body_what") or a["chest_matches"])[:200]}


def run_hair_length(row: dict, cache: dict) -> dict:
    a, paid = _body_answer(row, cache, "hair_length")
    return {"would": a["hair_length_would"], "usd": _scaled(paid, "hair_length"),
            "what": (a.get("hair_length_what") or a["hair_length_matches"])[:200]}


RUNNERS = {"source": run_source, "words": run_words, "captions": run_captions, "face_gemini": run_face, "flaws": run_flaws,
           "body": run_body, "hair_length": run_hair_length}


def _need(name: str, runs: int) -> int:
    return max(1, runs) if name in GEMINI else 1


# ------------------------------------------------------------------------------------------------ numbers per check + the bar
def stats(results: dict, name: str, ver: str, runs: int) -> dict:
    need = _need(name, runs)
    own = set(OWN[name])
    s = {"name": name, "plain": PLAIN[name], "version": ver, "own_reasons": OWN[name], "runs_per_reel": need, "own_n": 0,
         "caught": 0, "own_unsure": 0, "by_reason": {}, "approved_n": 0, "stopped": 0, "approved_unsure": 0, "other_rejects_n": 0,
         "other_rejects_failed": 0, "repeat_n": 0, "repeat_differ": 0, "not_read": 0, "not_read_why": {}, "incomplete": 0,
         "calls": 0, "usd": 0.0, "first_run": None, "last_run": None, "hinted": 0}
    for r in results.values():
        if not r.get("in_key") or r.get("label") not in ("approved", "reject"):
            continue
        c = (r.get("checks") or {}).get(name) or {}
        if c.get("version") != ver:
            s["incomplete"] += 1
            continue
        s["usd"] += float(c.get("failed_usd") or 0)
        if c.get("skip"):
            s["not_read"] += 1
            w = str(c["skip"])[:60]
            s["not_read_why"][w] = s["not_read_why"].get(w, 0) + 1
            continue
        ok = [x for x in c.get("runs") or [] if x.get("ok")]
        s["calls"] += len(ok)
        s["usd"] += sum(float(x.get("usd") or 0) for x in ok)
        for x in ok:
            for k, pick in (("first_run", min), ("last_run", max)):
                s[k] = pick(s[k], x["at"]) if s[k] else x["at"]
        if len(ok) < need:
            s["incomplete"] += 1
            continue
        ws = [x.get("would") for x in ok[:need]]
        s["hinted"] += bool(ok[0].get("hinted"))   # source: asked with the source's variables card, as live asks when one exists
        if need >= 2:
            s["repeat_n"] += 1
            s["repeat_differ"] += len(set(ws)) > 1
        if r["label"] == "approved":
            s["approved_n"] += 1
            if "fail" in ws:
                s["stopped"] += 1
            elif "unsure" in ws:
                s["approved_unsure"] += 1
            continue
        mine = [t for t in r.get("tags") or [] if t in own]
        if not mine:
            s["other_rejects_n"] += 1
            s["other_rejects_failed"] += "fail" in ws
            continue
        hit = all(w == "fail" for w in ws)
        s["own_n"] += 1
        s["caught"] += hit
        s["own_unsure"] += (not hit) and "unsure" in ws
        for t in mine:
            b = s["by_reason"].setdefault(t, {"n": 0, "caught": 0})
            b["n"] += 1
            b["caught"] += hit
    s["usd"] = round(s["usd"], 4)
    s["complete"] = s["incomplete"] == 0
    s["meets_bar"], s["bar_why"] = meets(s)
    return s


def meets(s: dict, bar: dict = BAR) -> tuple[bool, str]:
    why = []
    if not s.get("complete"):
        why.append(f"not every Reel of the key is scored yet ({s.get('incomplete')} left)")
    if s.get("name") in GEMINI and int(s.get("runs_per_reel") or 0) < 2:
        why.append(f"scored with {s.get('runs_per_reel')} run a Reel (a Gemini check needs 2: repeatability)")
    if s["own_n"] < bar["min_rejects"]:
        why.append(f"only {s['own_n']} of its own rejects in the key (needs {bar['min_rejects']})")
    elif s["caught"] / s["own_n"] < bar["catch"]:
        why.append(f"catches {s['caught']} of {s['own_n']} (needs 9 in 10)")
    if s["approved_n"] < bar["min_approved"]:
        why.append(f"only {s['approved_n']} approved Reels scored (needs {bar['min_approved']})")
    elif s["stopped"] / s["approved_n"] > bar["max_stop"]:
        why.append(f"stops {s['stopped']} of {s['approved_n']} approved (at most 1 in 20)")
    return (not why), "; ".join(why)


def proven(name: str, now: datetime | None = None, path=None) -> bool:
    """The check met the bar in the newest score file, on a complete run, under the version that runs live, no run older than
    30 days. Anything unreadable = False (the check does not decide alone)."""
    try:
        s = (_read(Path(path or SCORE)).get("checks") or {}).get(name)
        if not s:
            return False
        now = now or datetime.now(timezone.utc)
        first = _ts(s.get("first_run"))
        if not first or now - first > timedelta(days=BAR["max_age_days"]):
            return False
        if s.get("version") != version(name):
            return False
        return meets(s)[0]
    except Exception:  # noqa: BLE001
        return False


def _switch_of(n: str) -> bool | None:
    """The check's own switch in the Review (core/machine_review.GATE_SWITCH); None = not a Review check that can decide."""
    import machine_review as MR
    sw = MR.GATE_SWITCH.get(n)
    return MR._named_on(sw) if sw else None


def summary(path=None, now: datetime | None = None, switch=None) -> str:
    """The owner's one line: per check what it caught and stopped, and which may decide alone (and whether it is switched on)."""
    d = _read(Path(path or SCORE))
    if not d.get("checks"):
        return "Review checks: not scored yet (needs Gemini credit, then: python -m core.reviewer_score --real)."
    switch = switch or _switch_of
    k = d.get("key_counts") or {}
    bits, ready = [], []
    for n in CHECKS:
        s = d["checks"].get(n)
        if not s or (n in SILENT and not s.get("calls") and not s.get("not_read")):   # body-check-1202: never scored = not shown
            continue
        on = switch(n)
        ok = proven(n, now, path) and on is not None
        if s["own_n"] < BAR["min_rejects"]:
            bits.append(f"{s['plain']}: {s['own_n']} of its rejects on file (needs {BAR['min_rejects']}),"
                        f" stopped {s['stopped']} of {s['approved_n']} good")
        else:
            bits.append(f"{s['plain']}: caught {s['caught']} of {s['own_n']}, stopped {s['stopped']} of {s['approved_n']} good"
                        + (" - ready" if ok else " - scored only, not a Review check" if on is None and proven(n, now, path)
                           else " - not ready"))
        if ok:
            ready.append(s["plain"] + (" (on)" if on else " (switch off)"))
    return (f"Review checks scored {str(d.get('at'))[:10]} on {k.get('reels', '?')} Reels a person decided: " + "; ".join(bits)
            + ". May decide alone: " + (", ".join(ready) if ready else "none") + ".")


def report(d: dict) -> list:
    lines = []
    for n in CHECKS:
        s = (d.get("checks") or {}).get(n)
        if not s or (n in SILENT and not s.get("calls") and not s.get("not_read")):
            continue
        lines.append(f"-- {n} ({s['plain']}) --")
        lines.append(f"  its own rejects ({', '.join(s['own_reasons'])}): caught {s['caught']} of {s['own_n']}"
                     f" (unsure {s['own_unsure']})" + "".join(f" | {t}: {b['caught']} of {b['n']}" for t, b in s["by_reason"].items()))
        lines.append(f"  approved Reels: stopped {s['stopped']} of {s['approved_n']} (sent to Elle as unsure {s['approved_unsure']})")
        lines.append(f"  other rejects it failed: {s['other_rejects_failed']} of {s['other_rejects_n']} (no truth for this check)")
        if s["runs_per_reel"] >= 2:
            lines.append(f"  repeatability: {s['repeat_differ']} of {s['repeat_n']} Reels differ between the two runs")
        lines.append(f"  not read: {s['not_read']}" + "".join(f" | {w}: {c}" for w, c in s["not_read_why"].items())
                     + f" | not scored yet: {s['incomplete']}")
        if n == "source":
            lines.append(f"  asked with the source's variables card (as live asks when one exists): {s.get('hinted', 0)} of"
                         f" {s['approved_n'] + s['own_n'] + s['other_rejects_n']} scored Reels (the scorer never writes a new card)")
        lines.append(f"  cost ${s['usd']:.3f} for {s['calls']} answered runs | bar: "
                     + ("MET" if s["meets_bar"] else "not met: " + s["bar_why"]))
    return lines


# ------------------------------------------------------------------------------------------------ the command
def score(real: bool = False, runs: int = 2, limit: int | None = None, only=None, out=None, key=None, log=print,
          clock=time.time, sample: int | None = None) -> int:
    """0 done | 2 refused (no --real) | 3 stopped: no credit (402) | 4 stopped: three failed calls in a row."""
    out = Path(out or SCORE)
    names = [n for n in CHECKS if (n in only if only else n not in SILENT)]   # body-check-1202: silent checks only when named
    rows, skipped = key if key is not None else answer_key()
    todo_rows = sample_rows(rows, names, sample) if sample else rows[:limit] if limit is not None else rows
    sets = sample_sets(rows, names, sample) if sample else None   # sample-trim-1202: each check only on its own Reels
    d = _read(out)
    results = d.get("results") or {}
    vers = {n: version(n) for n in CHECKS}
    todo = {n: 0 for n in names}
    for r in todo_rows:
        if r["label"] not in ("approved", "reject"):
            continue
        for n in names:
            if sets is not None and r["rv"] not in sets[n]:
                continue
            c = ((results.get(r["rv"]) or {}).get("checks") or {}).get(n) or {}
            if c.get("version") == vers[n] and c.get("skip"):
                continue
            have = len([x for x in c.get("runs") or [] if x.get("ok")]) if c.get("version") == vers[n] else 0
            todo[n] += max(0, _need(n, runs) - have)
    est = {n: todo[n] * est_usd(n) for n in names}
    from clients import gemini_route as GR
    fb = "fallback off" if not GR.enabled() else "FALLBACK ON: calls may be answered and billed by OpenRouter"
    log(f"Estimated cost: ~${sum(est.values()):.2f} for {sum(todo.values())} runs (" + ", ".join(
        f"{n} {todo[n]} x ${est_usd(n):.4f}" for n in names) + "). Prices: source and flaws MEASURED, face and words GUESS,"
        f" captions local. Gemini runs {_need('flaws', runs)} per Reel, Google first ({fb})."
        + (f" Model: {RUN_MODEL} (priced at {PRICE_FACTOR.get(RUN_MODEL, 1.0):g} x Pro)." if RUN_MODEL else "")
        + (f" Sample: {len(todo_rows)} Reels (up to {sample} of each check's own rejects + {sample} approved)." if sample else ""))
    kc = key_counts(rows)
    log(f"Answer key: {kc['reels']} Reels a person decided | approved {kc['approved']} | rejected or sent back {kc['rejects']}"
        f" | dropped for a reason not about the video {kc['not about the video']} | decided both ways (no side) {kc['conflict']}"
        f" | earlier files of a Reel {kc['earlier files']} | skipped (file not here / not a full id) {len(skipped)}")
    log("Rejects by Elle's reason: " + ", ".join(f"{t} {c}" for t, c in sorted(kc["by_reason"].items(), key=lambda x: -x[1]))
        + f", no reason given {kc['no reason given']}")
    log("Each check's own rejects in the key (the bar needs 5): " + ", ".join(f"{PLAIN[n]} {kc['own'][n]}" for n in CHECKS))
    if not real:
        log("Refused: nothing was sent. Add --real to spend (paid Gemini calls).")
        return 2
    if GR.enabled() and any(n in GEMINI for n in names):
        log("Refused: the OpenRouter fallback is on (state/.gemini_fallback_off is missing), so a Google refusal could be answered and"
            " billed elsewhere and a 402 would not stop the run. Nothing was sent. The score is of Google's answers only.")
        return 2
    keyed = {r["rv"] for r in rows}
    for rv, res in results.items():
        res["in_key"] = rv in keyed

    def save():
        doc = {"at": _now(clock), "runs": runs, "bar": BAR, "key_counts": kc, "skipped": skipped[:200],
               "model": RUN_MODEL or "live", "sample": sample,
               "checks": {n: stats(results, n, vers[n], runs) for n in CHECKS}, "results": results}
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name("." + out.name + ".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, out)
        return doc

    for r in rows:   # every key row is on file (a --limit run is then plainly incomplete)
        res = results.setdefault(r["rv"], {})
        res.update({k: r.get(k) for k in ("rv", "ec_id", "decision", "by", "label", "tags", "group", "note", "path", "model")})
        res["in_key"] = True
        res.setdefault("checks", {})
    errors = 0
    FG = _fg()
    for r in todo_rows:
        if r["label"] not in ("approved", "reject"):
            continue
        res, cache, said = results[r["rv"]], {}, []
        for n in names:
            if sets is not None and r["rv"] not in sets[n]:
                continue
            c = res["checks"].setdefault(n, {})
            if c.get("version") != vers[n]:   # made under another question / model / bars: redone
                c.clear()
                c["version"] = vers[n]
            if c.get("skip"):
                continue
            c["runs"] = [x for x in c.get("runs") or [] if x.get("ok")]
            while len(c["runs"]) < _need(n, runs):
                try:
                    a = (HOOKS.get(n) or RUNNERS[n])(r, cache)
                    c["runs"].append({"ok": True, "at": _now(clock), **a})
                    c.pop("error", None)
                    errors = 0
                except Skip as exc:
                    c["skip"] = str(exc)[:200]
                    break
                except FG.NoCredit as exc:
                    doc = save()
                    log(f"STOPPED: {exc}. No more calls were sent. What was paid is saved in {out}; run the same command after"
                        f" the top-up (finished runs are skipped).")
                    for line in report(doc):
                        log(line)
                    return 3
                except Exception as exc:  # noqa: BLE001  recorded; the Reel stays not scored for this check
                    errors += n in GEMINI   # three failed PAID calls in a row stop the run; a local reader's failure does not
                    c["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
                    if getattr(exc, "usd", 0):   # billed, not usable: still in the cost
                        c["failed_billed"] = int(c.get("failed_billed") or 0) + 1
                        c["failed_usd"] = round(float(c.get("failed_usd") or 0) + float(exc.usd), 6)
                    log(f"{r['rv']}: {n} failed ({c['error']})")
                    save()
                    if errors >= 3:
                        log(f"STOPPED: three failed runs in a row. Results so far: {out}")
                        for line in report(_read(out)):
                            log(line)
                        return 4
                    break
                save()
            said.append(f"{n} " + ("-" if c.get("skip") else "/".join(str(x.get("would")) for x in c.get("runs") or [])))
        log(f"{r['rv']:28} {r['label']:8} {','.join(r.get('tags') or [])[:40]:40} " + " | ".join(said))
    doc = save()
    for line in report(doc):
        log(line)
    log(summary(out))
    log(f"Results: {out}")
    return 0


def compare(paths) -> list:
    """sample-1202: two or more score files side by side (e.g. Pro and Flash-Lite on the same sample): per Gemini check its catches,
    false stops, repeat and cost, and how often the first two files agree Reel by Reel (a Reel fails when any run failed)."""
    docs = [(Path(p), _read(Path(p))) for p in paths]
    lines = []
    for n in GEMINI:
        rows = [(p, d, (d.get("checks") or {}).get(n)) for p, d in docs]
        if not any(s and (s.get("own_n") or s.get("approved_n")) for _p, _d, s in rows):
            continue
        lines.append(f"-- {PLAIN[n]} --")
        for p, d, s in rows:
            if not s:
                continue
            lines.append(f"  {d.get('model', 'live')} ({p.name}): caught {s['caught']} of {s['own_n']} of its rejects, stopped"
                         f" {s['stopped']} of {s['approved_n']} approved, runs differ {s['repeat_differ']} of {s['repeat_n']},"
                         f" cost ${float(s.get('usd') or 0):.3f}")
        if len(docs) >= 2:
            def verdicts(d):
                out = {}
                for rv, r in (d.get("results") or {}).items():
                    runs = ((r.get("checks") or {}).get(n) or {}).get("runs") or []
                    if runs:
                        out[rv] = "fail" if any(x.get("would") == "fail" for x in runs) else "pass"
                return out
            a, b = verdicts(docs[0][1]), verdicts(docs[1][1])
            both = [rv for rv in a if rv in b]
            lines.append(f"  the two agree on {sum(1 for rv in both if a[rv] == b[rv])} of {len(both)} Reels")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="reviewer_score", description="score every Reel check on the answer key (paid; needs --real)")
    ap.add_argument("--real", action="store_true", help="send the paid calls (without it: prints the plan and the cost only)")
    ap.add_argument("--runs", type=int, default=2, help="runs per Reel for the Gemini checks (default 2)")
    ap.add_argument("--limit", type=int, default=None, help="score only the first N Reels of the key (the run stays incomplete)")
    ap.add_argument("--only", default="", help="comma list of checks: " + ",".join(CHECKS))
    ap.add_argument("--out", default=None, help="default: the live score file; a --sample or --model run gets its own file")
    ap.add_argument("--model", default=None, help="sample-1202: ask the Gemini checks on this model, e.g. " + ", ".join(PRICE_FACTOR))
    ap.add_argument("--sample", type=int, default=None, help="sample-1202: a balanced sample: up to K own rejects per check + K approved")
    ap.add_argument("--compare", nargs="+", default=None, help="sample-1202: print two or more score files side by side and stop")
    ap.add_argument("--summary", action="store_true", help="print the owner's one line from the newest score file and stop")
    a = ap.parse_args(argv)
    if a.compare:
        for line in compare(a.compare):
            print(line)
        return 0
    if a.summary:
        print(summary(a.out))
        return 0
    only = [x.strip() for x in a.only.split(",") if x.strip()] or None
    bad = [x for x in only or [] if x not in CHECKS]
    if bad:
        print(f"unknown check(s): {bad}; known: {CHECKS}")
        return 2
    global RUN_MODEL
    RUN_MODEL = a.model or None
    out = Path(a.out) if a.out else default_out(RUN_MODEL, a.sample)
    return score(real=a.real, runs=max(1, a.runs), limit=a.limit, only=only, out=out, sample=a.sample)


if __name__ == "__main__":
    sys.exit(main())
