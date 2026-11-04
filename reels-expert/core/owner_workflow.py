"""Approved owner workflow corrections; agencies retain their existing behavior."""
from __future__ import annotations
import copy


def enabled():
    try:
        from . import config_loader as C
    except ImportError:
        import config_loader as C
    return not bool(C.key("HOLEAI_TENANT").strip())


def qualification_failed(account):
    return bool(account.get("qualification_failure"))


def _alive(test):
    return not test.get("failed") and test.get("phase") != "failed" and not test.get("archived") and test.get("active") is not False


def bio_link_required(account, tests):
    """Consume canonical evaluated Test rows; never score or promote an account."""
    if qualification_failed(account) or account.get("archived") or account.get("discarded"):
        return False
    mine = [t for t in tests if t.get("profile_id") == account.get("id") and t.get("evidence_domain", "reel") == "reel"]
    # A newly recorded Test-only failure does not revoke an account's already
    # established lifecycle. Ambiguous legacy failures remain for owner review.
    alive = [t for t in mine if _alive(t) or (t.get("failure_scope") == "test" and
             not t.get("archived") and t.get("active") is not False)]
    # Existing downstream lines keep route-health monitoring as roles evolve.
    if any(t.get("stage") in {"stage_b", "c1", "c2", "production", "usr_repair", "pvr_repair", "formal_repair"} for t in alive):
        return True
    passed = any(t.get("stage") == "account_qualification" and str(t.get("gate_status") or "").upper() == "PASS" for t in mine)
    tester = str(account.get("job") or account.get("role") or "").lower() == "tester"
    return passed and tester and any(t.get("stage") == "stage_a" for t in alive)


def progress(account, tests, previous):
    """Keep account disposition distinct from individual Test failure/history."""
    row = copy.deepcopy(previous)
    if qualification_failed(account):
        failure = account["qualification_failure"]
        row.update(macro=None, column="failed", label="Qualification failed (account decision)",
                   next=failure.get("reason") or "Owner marked account qualification failed")
        return row
    passed = [t for t in tests if t.get("stage") == "account_qualification" and str(t.get("gate_status") or "").upper() == "PASS"]
    if passed and row["column"] not in {"stage_a", "production"}:
        row.update(test_id=passed[0]["id"], macro=3, column="qualified", label="Qualified",
                   next="Set up Stage A; qualification evidence remains separate from Test failure")
    elif row["column"] == "failed":
        failed = [t for t in tests if t.get("phase") == "failed"]
        decision = account.get("qualification_decision") or {}
        known_test_only = decision.get("value") == "qualifying" or (failed and all(t.get("failure_scope") == "test" for t in failed))
        row.update(macro=2 if known_test_only else None, column="qualifying" if known_test_only else "review",
                   label=("Qualifying (account decision)" if decision.get("value") == "qualifying" else "Test failed; account not failed") if known_test_only else "Account decision needed",
                   next="Choose the next declared qualification work" if known_test_only else
                        "Historical Test failure has no account-level provenance; confirm the account decision")
    return row
