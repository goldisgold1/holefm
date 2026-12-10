"""v210 (task_v210, 2026-10-27): exact source-use for Strategy Cluster source Reels.

A source Reel is `used` when an EC uses it: its shortcode is on an EC card (any status, incl. the account-qualification
ECs of camp_0004 / camp_0007) or on a published Reel's lineage row. This is the same derivation the source supply uses
since v209 (source_supply.ec_texts / uses_of / flagged): one rule, not a second copy.

Per cluster: total, judged (has a fit grade / performance tag other than UNSCORED), unscored, used, unused_ready
(judged, not used by any EC, not flagged rejected/rerouted, US fit >= us_fit_min, fit grade not NO FIT).
"""
from __future__ import annotations

import source_supply as SS


def _code(r: dict) -> str:
    return SS.CC.code(r.get("url")) or str(r.get("content_id") or "").split(":")[-1]


def texts() -> list[tuple[str, str]]:
    return SS.ec_texts(SS.CC._read(SS.CC.EPISODES, {}), SS.CC._read(SS.CC.LINEAGE, {}))


def _cfg(cluster: str = "") -> dict:
    """The source-supply settings for this cluster (state source_supply config, per cluster), else the defaults."""
    try:
        cfg = SS.config() or {}
        base = cfg.get(str(cluster).upper()) or next(iter(cfg.values()), None) or {}
        return {**SS.DEFAULTS, **base}
    except Exception:
        return dict(SS.DEFAULTS)


def unscored(r: dict) -> bool:
    return (str(r.get("fit_grade") or "").strip().lower() in ("", "unscored")
            or str(r.get("performance_tag") or "").strip().upper() == "UNSCORED")


def row_use(r: dict, tx: list[tuple[str, str]], max_uses: int) -> dict:
    code = _code(r)
    ecs = SS.uses_of(code, tx) if code else []
    return {"used": bool(ecs), "used_by": ecs, "use_count": len(ecs), "uses_remaining": max(0, max_uses - len(ecs))}


def cluster_use(reels: list[dict], tx: list[tuple[str, str]] | None = None, cluster: str = "") -> tuple[dict, dict]:
    """(per content_id use, summary) for one cluster's saved source Reels."""
    tx = texts() if tx is None else tx
    cfg = _cfg(cluster)
    us_min, max_uses = int(cfg.get("us_fit_min") or 60), int(cfg.get("max_uses") or 4)
    per, s = {}, {"total": 0, "judged": 0, "unscored": 0, "used": 0, "unused_ready": 0}
    for r in reels:
        u = row_use(r, tx, max_uses)
        per[r.get("content_id")] = u
        s["total"] += 1
        if unscored(r):
            s["unscored"] += 1
        else:
            s["judged"] += 1
        if u["used"]:
            s["used"] += 1
        elif (not unscored(r) and not SS.flagged(r) and int(r.get("us_fit_score") or 0) >= us_min
              and str(r.get("fit_grade") or "").strip().upper() != "NO FIT"):
            s["unused_ready"] += 1
    s.update(us_fit_min=us_min, max_uses=max_uses,
             rule="used = on an EC card or a published Reel's lineage (any status, incl. qualification ECs); unused_ready = "
                  "judged, unused, not flagged, US >= us_fit_min, not NO FIT")
    return per, s
