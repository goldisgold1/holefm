"""[models-1111 part 12] One question, one owner: "may this content go on this account?"

Vincent 2026-11-10: "upgrade the backend to support multiple model now, like all the part of productions and live check".
Every flow that RE-USES content on another account asks here before it pairs a file with an account: the Qualification
Databank (core/qual_bank, core/qual_flow), the Facebook feed (core/fb_feed), the Facebook reposts and the Stories
(core/repost_pipeline), and new Stacked links (core/stacked_links). A model's content only ever goes to her own accounts.

Rules:
- One model on the server: every answer is yes and nothing changes anywhere.
- Two or more: the account must belong to a model, and the content's model must be the same one.
- Whose content it is: an explicit tag (for_model) > its Test > the account it was first posted on. Content with none of
  these was made before a second model existed, so it is the first model's.
- The check cannot run while a second model exists: the answer is no (never a guess).

Reads core/models only. Writes nothing.
"""
from __future__ import annotations


def _M():
    import models as M
    return M


def many(d: dict | None = None) -> bool:
    M = _M()
    return len((d or M.load())["models"]) > 1


def first(d: dict | None = None) -> str:
    M = _M()
    return M.default(d or M.load())


def first_name() -> str:
    return _M().first_name()


def name_of(model_id: str | None, d: dict | None = None) -> str:
    M = _M()
    d = d or M.load()
    return str((d["models"].get(model_id or "") or {}).get("name") or model_id or "no model")


def model_of(account: str | None, d: dict | None = None) -> str | None:
    """The account's model. A bonus channel (Facebook / Snapchat row) with none set follows its Instagram account."""
    M = _M()
    d = d or M.load()
    account = str(account or "")
    mid = M.of_account(account, d)
    if mid or not account:
        return mid
    for p in M._profiles():
        if p.get("id") == account and p.get("bonus_of") and p.get("bonus_of") != account:
            return M.of_account(str(p["bonus_of"]), d)
    return None


def content_model(*, source_account: str | None = None, test_id: str | None = None, tagged: str | None = None, d: dict | None = None) -> str:
    M = _M()
    d = d or M.load()
    if tagged and tagged in d["models"]:
        return tagged
    if test_id:
        m = M.of_test(str(test_id), d)
        if m:
            return m
    if source_account:
        m = model_of(source_account, d)
        if m:
            return m
    return M.default(d)


def ok(account: str | None, *, source_account: str | None = None, test_id: str | None = None, tagged: str | None = None) -> tuple[bool, str]:
    """(yes/no, why not). Never raises."""
    try:
        M = _M()
        d = M.load()
        if len(d["models"]) <= 1:
            return True, ""
        tm = model_of(account, d)
        if not tm:
            return False, "this account belongs to no model yet (Vincent or Elle sets it on the Models page)"
        cm = content_model(source_account=source_account, test_id=test_id, tagged=tagged, d=d)
        if cm == tm:
            return True, ""
        return False, f"this content is {name_of(cm, d)}'s and the account is {name_of(tm, d)}'s: a model's content only goes to her own accounts"
    except Exception as exc:  # noqa: BLE001
        try:
            second = (_M().STATE / "models.json").exists()
        except Exception:  # noqa: BLE001
            second = True
        return (False, f"the model check could not run ({type(exc).__name__}): nothing is paired until it can") if second else (True, "")


def keep(rows, account: str | None, *, source=None, test=None, tag=None) -> list:
    """rows that may go on this account; source / test / tag = functions reading a row."""
    if not many():
        return list(rows)
    return [r for r in rows if ok(account, source_account=source(r) if source else None, test_id=test(r) if test else None,
                                  tagged=tag(r) if tag else None)[0]]
