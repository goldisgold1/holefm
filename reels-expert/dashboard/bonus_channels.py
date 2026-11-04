"""Bonus channels (owner 2026-10-21): one Facebook and one Snapchat account per IG account repost its Reels (the COO posts
them by hand in a daily batch). An extension of the funnel, never a test. The stats live in core/funnels.bonus_channels
(also the connector tool marketing_bonus_channels); this module adds the dashboard's save actions."""
import funnels as F

PLATFORM_LABEL = {"facebook": "Facebook", "snapchat": "Snapchat"}


def view(window: str = "month") -> dict:
    d = F.bonus_channels(window)
    try:  # owner 2026-10-22: the Bridge link box lists every bridge page and which account it serves
        pages = bridge_pages()
        d["bridge_pages"] = pages
        for a in d.get("accounts") or []:
            a["bridge_page_ids"] = [p["id"] for p in pages if p["account_id"] == a.get("id")]
    except Exception as exc:
        d["bridge_pages_error"] = str(exc)[:200]
    return d


def bridge_pages() -> list[dict]:
    import bridge_admin as BA
    code, cfg = BA.get_config()
    if code != 200:
        raise ValueError("the bridge did not return its pages")
    routes = cfg.get("routes") or []
    labels = {p.get("id"): p.get("label") or p.get("id") for p in F.profiles(include_archived=True)}
    out = []
    for p in cfg.get("pages") or []:
        addr = [f"{r.get('host')}{'' if r.get('path') in (None, '', '/') else r.get('path')}" for r in routes
                if r.get("page_id") == p.get("id") and r.get("host") not in ("localhost", "127.0.0.1")]
        aid = str(p.get("account_id") or "")
        out.append({"id": p.get("id"), "name": p.get("name") or "", "address": addr[0] if addr else "", "enabled": bool(p.get("enabled")),
                    "account_id": aid, "account_label": labels.get(aid, aid)})
    return sorted(out, key=lambda x: (x["address"] or "~", x["id"] or ""))


def attach_bridge(profile_id: str, page_id: str) -> dict:
    """Point one bridge page at this bonus channel (only the page's account_id changes)."""
    import bridge_admin as BA
    code, cfg = BA.get_config()
    if code != 200:
        raise ValueError("the bridge did not return its pages")
    page = next((p for p in cfg.get("pages") or [] if p.get("id") == page_id), None)
    if not page:
        raise ValueError("that bridge page no longer exists")
    if str(page.get("account_id") or "") == profile_id:
        return {"page_id": page_id, "changed": False}
    before = page.get("account_id")
    page["account_id"] = profile_id
    code, out = BA.save_config(cfg)
    if code == 409:
        raise ValueError("someone saved the bridge pages at the same moment; try again")
    if code != 200:
        raise ValueError("the bridge refused the change")
    return {"page_id": page_id, "changed": True, "was": before, "revision": out.get("revision")}


def clear() -> None:
    F.bonus_channels_clear()


def save(body: dict) -> dict:
    """create {ig_id, platform, handle, label?, stacked_link_ids?} · update {profile_id, patch} · archive {profile_id, archived}."""
    action = str(body.get("action") or "create")
    if action == "create":
        standalone = str(body.get("ig_id") or "") == "standalone"   # owner 2026-10-21: no IG account needed
        source = {"id": "standalone"} if standalone else F.profile(str(body.get("ig_id") or ""))
        if not standalone and (not source or source.get("platform") != "instagram" or source.get("bonus_of")):
            raise ValueError("choose the Instagram account this channel reposts, or add it standalone")
        platform = str(body.get("platform") or "").lower()
        handle = str(body.get("handle") or "").strip().lstrip("@")
        if not handle:
            raise ValueError("the Facebook page / Snapchat handle is required")
        label = str(body.get("label") or "").strip() or f"{PLATFORM_LABEL.get(platform, platform)} @{handle}"
        base = (f"bonus_{platform[:2]}_sa_" + "".join(ch if ch.isalnum() else "_" for ch in handle.lower()))[:44] if standalone \
            else f"bonus_{platform[:2]}_{source['id']}"[:44]
        pid, n = base, 2
        while F.profile(pid):            # an archived channel keeps its id; the replacement gets a new one
            pid, n = f"{base}_{n}", n + 1
        row = F.create_profile({"label": label, "platform": platform, "bonus_of": source["id"], "handle": handle, "id": pid,
                                "stacked_link_ids": body.get("stacked_link_ids") or "", "fb_page_id": body.get("fb_page_id") or ""})
    elif action == "attach_bridge":
        pid = str(body.get("profile_id") or "")
        if not (F.profile(pid) or {}).get("bonus_of"):
            raise ValueError("not a bonus channel")
        res = attach_bridge(pid, str(body.get("page_id") or ""))
        clear()
        return {"ok": True, **res}
    elif action in ("update", "archive"):
        pid = str(body.get("profile_id") or "")
        if not (F.profile(pid) or {}).get("bonus_of"):
            raise ValueError("not a bonus channel")
        row = (F.update_profile(pid, body.get("patch") or {}) if action == "update"
               else F.archive_profile(pid, bool(body.get("archived", True))))
    else:
        raise ValueError("unknown action")
    clear()
    return {"ok": True, "account": row}
