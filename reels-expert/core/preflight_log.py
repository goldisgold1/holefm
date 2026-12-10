"""launch1202 C-RR04 (plans_rules row 14; market-space T15): the pre-flight score of every Reel WE make, logged beside its 48 h result.
SHADOW: it gates nothing. Turning the score into a gate is Vincent's rule, after it is calibrated on our own Reels here.

  run(max_n)  scores our finished Reel files not scored yet by the current model (core/preflight.score_video: 6 frames -> picture
              vector -> odds the Reel becomes an outlier, x >= 3 vs her own median; local CPU in .venv-embed, no API, no spend),
              then join(). Called every night by core/fingerprints.nightly.
  join()      for each scored file that posted: its 48 h read from state/zernio_reel_reads.json (by the post's link), her median
              48 h views on that account, x = views / median, outlier = x >= 3. Missing = missing (never 0).
  summary     n scored, n with a 48 h read, outliers, and once MIN_PAIRS pairs exist the ranking AUC on OUR Reels (the model's own
              AUC 0.75 is on market Reels).
Owner of state/fingerprints/preflight_own.json. Rows are keyed by the output link (one file is scored once per model)."""
from __future__ import annotations

import fcntl
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("FINGERPRINTS_STATE_DIR") or ROOT / "state")
MAX_RUN = 20          # TARGET: files scored a night (CPU only)
MIN_PAIRS = 20        # TARGET: pairs before an AUC is shown
OUTLIER = 3.0         # core/preflight.OUTLIER
SCORE_HOOK = None     # tests: fn(path) -> {"p_outlier": float} | None
LOCAL_HOOK = None     # tests: fn(output) -> (path, is_temporary)
MODEL_HOOK = None     # tests: fn() -> {"trained_at": str}
POSTED = ("uploading", "sent", "scheduled", "published", "unknown")


def _file() -> Path:
    return STATE / "fingerprints" / "preflight_own.json"


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _model() -> dict:
    if MODEL_HOOK:
        return MODEL_HOOK()
    return _read(STATE / "fingerprints" / "preflight.json", {}) or {}


def _posts() -> list:
    import reel_post as RP
    return RP._read()["posts"]


def _cards() -> list:
    import reel_workspace as RW
    return RW._read()["cards"]


def targets(posts: list, cards: list) -> list:
    """Every finished Reel file of ours (QA not failed, card not archived); the ones that posted first (they pair soonest)."""
    went = {(p.get("ec_id"), p.get("rv_id")) for p in posts if p.get("status") in POSTED and p.get("kind") != "bonus"}
    out = []
    for c in cards:
        w = c.get("workspace") or {}
        if w.get("archived_at") or w.get("deleted_at"):
            continue
        for v in c.get("variants") or []:
            if v.get("output") and v.get("qa_status") != "failed":
                out.append({"ec_id": c.get("id"), "rv_id": v.get("id"), "output": v["output"], "posted": (c.get("id"), v.get("id")) in went})
    return sorted(out, key=lambda t: not t["posted"])


def _url(u) -> str:
    return str(u or "").split("?")[0].rstrip("/").lower()


def join(rows: dict, posts: list, reads: dict) -> None:
    post_of = {}
    for p in posts:
        if p.get("status") == "published" and p.get("kind") != "bonus" and p.get("post_url"):
            post_of[(p.get("ec_id"), p.get("rv_id"))] = p
    by_url, med = {}, {}
    for pid, rr in (reads or {}).items():
        if not isinstance(rr, dict):
            continue
        v48 = []
        for r in rr.values():
            if isinstance(r, dict) and r.get("url"):
                by_url[_url(r["url"])] = (pid, r)
                x = ((r.get("reads") or {}).get("48") or {}).get("views")
                if isinstance(x, (int, float)):
                    v48.append(x)
        med[pid] = statistics.median(v48) if v48 else None
    for row in rows.values():
        p = post_of.get((row.get("ec_id"), row.get("rv_id")))
        if not p:
            continue
        row["post_url"] = p["post_url"]
        hit = by_url.get(_url(p["post_url"]))
        r48 = ((hit[1].get("reads") or {}).get("48") or {}) if hit else {}
        views = r48.get("views")
        if not isinstance(views, (int, float)):
            continue
        m = med.get(hit[0])
        row.update(views_48h=views, read_48h_at=r48.get("read_at"), median_48h=m,
                   x_48h=round(views / m, 2) if m else None, outlier=(views / m >= OUTLIER) if m else None)


def auc(pairs: list) -> float | None:
    """Ranking AUC (Mann-Whitney): the chance an outlier got a higher score than a non-outlier."""
    pos = [p for p, o in pairs if o]
    neg = [p for p, o in pairs if not o]
    if not pos or not neg:
        return None
    wins = sum(1.0 if a > b else 0.5 if a == b else 0.0 for a in pos for b in neg)
    return round(wins / (len(pos) * len(neg)), 3)


def summary(rows: dict) -> dict:
    scored = [r for r in rows.values() if isinstance(r.get("p_outlier"), (int, float))]
    pairs = [(r["p_outlier"], bool(r["outlier"])) for r in scored if r.get("outlier") is not None]
    out = {"scored": len(scored), "with_48h": len(pairs), "outliers": sum(1 for _, o in pairs if o)}
    out["auc_our_reels"] = auc(pairs) if len(pairs) >= MIN_PAIRS else None
    out["auc_why"] = None if len(pairs) >= MIN_PAIRS else f"needs {MIN_PAIRS} Reels with a 48 h read (has {len(pairs)})"
    return out


def run(max_n: int = MAX_RUN) -> dict:
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE / ".preflight_own.lock", "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"busy": True}
        store = _read(f, {}) or {}
        rows = store.setdefault("rows", {})
        model = _model()
        ver = model.get("trained_at")
        done = failed = 0
        posts = _posts()
        if not ver:
            store["note"] = "no pre-flight model on record (core/preflight.train): nothing scored"
        else:
            for t in targets(posts, _cards()):
                if done + failed >= max_n:
                    break
                old = rows.get(t["output"]) or {}
                if old.get("model_trained_at") == ver and "p_outlier" in old:
                    continue
                path = temp = None
                try:
                    path, temp = (LOCAL_HOOK or __import__("reel_post")._local_file)(t["output"])
                    if not LOCAL_HOOK and not (path and Path(path).exists()):
                        raise FileNotFoundError("the Reel file is not on this host")
                    if SCORE_HOOK:
                        s = SCORE_HOOK(str(path))
                    else:
                        import preflight as PF
                        s = PF.score_video(str(path))
                    if not s:
                        raise RuntimeError("no score (no frames or no model)")
                    rows[t["output"]] = {"ec_id": t["ec_id"], "rv_id": t["rv_id"], "p_outlier": s["p_outlier"], "gates": False,
                                         "model_trained_at": ver, "model_auc_market": model.get("auc"),
                                         "scored_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                    done += 1
                except Exception as exc:  # noqa: BLE001  one file never stops the others; tried again next night
                    rows[t["output"]] = {**old, "ec_id": t["ec_id"], "rv_id": t["rv_id"], "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
                    failed += 1
                finally:
                    if temp and path:
                        Path(path).unlink(missing_ok=True)
        join(rows, posts, _read(STATE / "zernio_reel_reads.json", {}) or {})
        store["summary"] = summary(rows)
        store["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        fd, tmp = tempfile.mkstemp(prefix=".pfo-", dir=str(f.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(store, fh, indent=1)
        os.chmod(tmp, 0o644)
        os.replace(tmp, f)
    return {"scored": done, "failed": failed, **store["summary"]}


if __name__ == "__main__":
    print(json.dumps(run(int(sys.argv[1]) if len(sys.argv) > 1 else MAX_RUN)))
