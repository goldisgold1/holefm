"""Deduplicate code-byte checks within one bounded request, never data/auth."""
from contextlib import contextmanager
from contextvars import ContextVar

_CHECKED = ContextVar('personal_reviewed_code_request', default=None)


@contextmanager
def code_request():
    # Every IPC dispatch starts a fresh set, even inside in-process fixtures.
    # Thus every original-grant/precommit callback verifies source bytes again.
    marker = _CHECKED.set(set())
    try:
        yield
    finally:
        _CHECKED.reset(marker)


def code_check(key, verify):
    checked = _CHECKED.get()
    if checked is not None and key in checked:
        return
    verify()
    if checked is not None:
        checked.add(key)
