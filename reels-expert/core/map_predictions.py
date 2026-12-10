"""Market-Map Predictions Store (Station P2 — feeds judge.map_trust / market_scores.map_trust).

Logs each opened Stage A test's market-map prediction at open time into
state/map_predictions.json so Judge verdicts can score prediction accuracy over time
without retroactive drift.

Schema (state/map_predictions.json):
  {
    "schema": 1,
    "updated_at": "...",
    "predictions": {
      "<test_id>": {
        "test_id": "camp_0101",
        "vertical": "MR13",
        "model": "M1",
        "predicted_score": 4.5,
        "predicted_pass": true,
        "call": "strong",
        "median_x": 4.5,
        "outlier_rate": 0.6,
        "trend": "rising",
        "at": "2026-12-03T10:00:00Z"
      }
    }
  }

Env override: MAP_PREDICTIONS_STATE_DIR (used by tests; never touches live state in tests).
CLI: python -m core.map_predictions record --test-id ... --vertical ... [--model ...] | show
"""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STRONG_X = 2.0  # matches core/judge.STRONG_X


def _state_dir(state_dir: Path | str | None = None) -> Path:
    if state_dir is not None:
        return Path(state_dir)
    env = os.environ.get("MAP_PREDICTIONS_STATE_DIR")
    return Path(env) if env else ROOT / "state"


def _store_path(state_dir: Path | str | None = None) -> Path:
    return _state_dir(state_dir) / "map_predictions.json"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


@contextmanager
def _locked(sd: Path):
    sd.mkdir(parents=True, exist_ok=True)
    lk_path = sd / ".map_predictions.lock"
    with open(lk_path, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _atomic_save(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".map_predictions-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
            fh.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load(state_dir: Path | str | None = None) -> dict:
    d = _read_json(_store_path(state_dir), None)
    if isinstance(d, dict) and isinstance(d.get("predictions"), dict):
        return d
    return {"schema": 1, "updated_at": None, "predictions": {}}


def get(test_id: str | None, state_dir: Path | str | None = None) -> dict | None:
    if not test_id:
        return None
    p = (load(state_dir).get("predictions") or {}).get(str(test_id))
    return p if isinstance(p, dict) else None


def lookup_vertical(vertical: str | None, state_dir: Path | str | None = None) -> dict | None:
    """Read the current market_scores.json reel group entry for a vertical."""
    if not vertical:
        return None
    sd = _state_dir(state_dir)
    scores = _read_json(sd / "market_scores.json", {}) or {}
    g = (scores.get("reel") or {}).get(str(vertical))
    return g if isinstance(g, dict) else None


def record(
    test_id: str,
    vertical: str,
    *,
    model: str | None = None,
    predicted_score: float | None = None,
    predicted_pass: bool | None = None,
    at: str | None = None,
    force: bool = False,
    state_dir: Path | str | None = None,
) -> dict:
    """Record a Stage A test's opening market-map prediction (frozen on first write unless force=True)."""
    if not test_id or not vertical:
        raise ValueError("test_id and vertical are required")
    sd = _state_dir(state_dir)
    tid = str(test_id).strip()
    vert = str(vertical).strip()
    with _locked(sd):
        doc = load(sd)
        preds = doc.setdefault("predictions", {})
        if tid in preds and not force:
            return preds[tid]
        g = lookup_vertical(vert, sd) or {}
        score = predicted_score
        if score is None and g.get("median_x") is not None:
            try:
                score = float(g["median_x"])
            except (TypeError, ValueError):
                score = None
        ppass = predicted_pass
        if ppass is None and score is not None:
            ppass = bool(float(score) >= STRONG_X)
        call = ("strong" if ppass else "weak") if ppass is not None else None
        entry = {
            "test_id": tid,
            "vertical": vert,
            "model": model,
            "predicted_score": score,
            "predicted_pass": ppass,
            "call": call,
            "median_x": g.get("median_x") if g.get("median_x") is not None else score,
            "outlier_rate": g.get("outlier_rate"),
            "trend": g.get("trend"),
            "at": at or _now(),
        }
        preds[tid] = entry
        doc["updated_at"] = _now()
        _atomic_save(_store_path(sd), doc)
        return entry


def main(argv=None) -> None:
    import argparse
    ap = argparse.ArgumentParser(prog="core.map_predictions")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("show")
    rec = sub.add_parser("record")
    rec.add_argument("--test-id", required=True)
    rec.add_argument("--vertical", required=True)
    rec.add_argument("--model", default=None)
    rec.add_argument("--score", type=float, default=None)
    rec.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "record":
        out = record(args.test_id, args.vertical, model=args.model, predicted_score=args.score, force=args.force)
        print(json.dumps(out, indent=2))
    else:
        print(json.dumps(load(), indent=2))


if __name__ == "__main__":
    main()
