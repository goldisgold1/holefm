"""[PC Claude 2026-11-07, read-cache-v1] Run one timer job's script with dashboard/read_cache.py installed.

Usage (systemd ExecStart): .venv/bin/python dashboard/run_cached.py core/<job>.py [args...]
                           .venv/bin/python dashboard/run_cached.py -m core.<job> [args...]   (lights3-1202, C-LH45)
The job runs exactly as `python core/<job>.py [args...]` (or `python -m core.<job> [args...]`) would (same sys.argv, sys.path[0],
__main__), except that state.get_campaign(s) / read_campaigns_strict and work_planning._read parse their file once per change
instead of once per call (the heavy timer jobs spent about half their CPU re-parsing campaigns.json; Dec 2 load build: the doctor,
usr-frame and sale-feed, run as modules, spent 27-42% of their CPU there). If the cache cannot be installed the job still runs,
uncached. Remove the systemd drop-in (*.service.d/read-cache.conf) to go back."""
import importlib.util
import os
import runpy
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
if len(sys.argv) < 2 or (sys.argv[1] == "-m" and len(sys.argv) < 3):
    sys.exit("usage: run_cached.py <script.py> [args...] | -m <module> [args...]")
module = sys.argv[2] if sys.argv[1] == "-m" else None
if module:
    sys.argv = [module] + sys.argv[3:]            # runpy.run_module(alter_sys=True) sets argv[0] to the module's file
    sys.path[0] = os.getcwd()                      # what `python -m` puts first: the working directory
else:
    script = sys.argv[1]
    sys.argv = sys.argv[1:]
    sys.path[0] = os.path.dirname(os.path.realpath(script))     # what `python <script>` puts first (not this wrapper's dir)
# -m: the cache patches the TOP-LEVEL copies (state, work_planning, ...) the job imports after it puts its own package folder
# first on sys.path; the working directory holds a data folder named state/, which would import as an empty namespace package.
# So the package folder goes first while the cache installs, and a namespace package left behind is dropped again.
_pkg = os.path.join(os.getcwd(), *module.split(".")[:-1]) if module and "." in module else None
if _pkg:
    sys.path.insert(0, _pkg)
try:
    spec = importlib.util.spec_from_file_location("dashboard_read_cache", os.path.join(HERE, "read_cache.py"))
    _rc = importlib.util.module_from_spec(spec)
    sys.modules["dashboard_read_cache"] = _rc
    spec.loader.exec_module(_rc)
    _rc.install()
except Exception as exc:  # noqa: BLE001
    print(f"run_cached: read cache not installed ({type(exc).__name__}: {exc}); running uncached", file=sys.stderr)
finally:
    if _pkg and sys.path and sys.path[0] == _pkg:
        sys.path.pop(0)
    for _n in ("state", "work_planning", "fresh_accounts", "reel_workspace"):
        if _n in sys.modules and getattr(sys.modules[_n], "__file__", None) is None:
            sys.modules.pop(_n, None)
if module:
    runpy.run_module(module, run_name="__main__", alter_sys=True)
else:
    runpy.run_path(script, run_name="__main__")
