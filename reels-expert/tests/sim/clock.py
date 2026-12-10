"""The simulated clock. The machine reads "now" through time.time / time.gmtime() / time.localtime() / time.strftime(fmt) and
datetime.now / utcnow / date.today. We never edit the machine: the time module's functions are wrapped at the boundary, and each
sandbox module's global `datetime` / `date` name (bound by `from datetime import ...`) is swapped for a subclass that asks the
simulated clock. time.sleep advances the clock instead of waiting (a lock wait of 120 x 1 s costs nothing)."""
from __future__ import annotations

import datetime as _dt
import sys
import time as _time

_REAL = {"time": _time.time, "gmtime": _time.gmtime, "localtime": _time.localtime, "strftime": _time.strftime,
         "sleep": _time.sleep, "time_ns": _time.time_ns}
NOW = {"ts": None}
SLEPT = {"s": 0.0}


def now_ts() -> float:
    return NOW["ts"] if NOW["ts"] is not None else _REAL["time"]()


def set_now(dt_or_ts) -> None:
    NOW["ts"] = dt_or_ts.timestamp() if isinstance(dt_or_ts, _dt.datetime) else float(dt_or_ts)


def advance(hours: float = 0, days: float = 0, seconds: float = 0) -> None:
    NOW["ts"] = now_ts() + hours * 3600 + days * 86400 + seconds


def now_dt() -> _dt.datetime:
    return _dt.datetime.fromtimestamp(now_ts(), _dt.timezone.utc)


def iso(ts: float | None = None) -> str:
    return _dt.datetime.fromtimestamp(now_ts() if ts is None else ts, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class SimDatetime(_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        d = _dt.datetime.fromtimestamp(now_ts(), tz or _dt.timezone.utc)
        if tz is None:
            d = _dt.datetime.fromtimestamp(now_ts())
        return cls(d.year, d.month, d.day, d.hour, d.minute, d.second, d.microsecond, d.tzinfo)

    @classmethod
    def utcnow(cls):
        d = _dt.datetime.fromtimestamp(now_ts(), _dt.timezone.utc)
        return cls(d.year, d.month, d.day, d.hour, d.minute, d.second, d.microsecond)

    @classmethod
    def today(cls):
        return cls.now()


class SimDate(_dt.date):
    @classmethod
    def today(cls):
        d = _dt.datetime.fromtimestamp(now_ts())
        return cls(d.year, d.month, d.day)


class _DtModule:
    """Stands in for `import datetime` inside a sandbox module: datetime.datetime.now() asks the simulated clock."""
    def __getattr__(self, k):
        if k == "datetime":
            return SimDatetime
        if k == "date":
            return SimDate
        return getattr(_dt, k)


DT_MODULE = _DtModule()


def _gmtime(s=None):
    return _REAL["gmtime"](now_ts() if s is None else s)


def _localtime(s=None):
    return _REAL["localtime"](now_ts() if s is None else s)


def _strftime(fmt, t=None):
    return _REAL["strftime"](fmt, _localtime() if t is None else t)


def _sleep(s):
    SLEPT["s"] += float(s or 0)
    advance(seconds=float(s or 0))


def install() -> None:
    _time.time = now_ts
    _time.time_ns = lambda: int(now_ts() * 1e9)
    _time.gmtime = _gmtime
    _time.localtime = _localtime
    _time.strftime = _strftime
    _time.sleep = _sleep


def patch_module(mod) -> None:
    """Swap the module's datetime / date names (bound at import) for the clocked ones."""
    g = getattr(mod, "__dict__", {})
    if g.get("datetime") is _dt.datetime:
        g["datetime"] = SimDatetime
    elif g.get("datetime") is _dt:
        g["datetime"] = DT_MODULE
    if g.get("date") is _dt.date:
        g["date"] = SimDate
    if g.get("dt") is _dt:
        g["dt"] = DT_MODULE
    if g.get("_dt") is _dt:
        g["_dt"] = DT_MODULE


def patch_loaded(core_dir: str) -> int:
    n = 0
    for m in list(sys.modules.values()):
        f = getattr(m, "__file__", None) or ""
        if f.startswith(core_dir):
            patch_module(m)
            n += 1
    return n
