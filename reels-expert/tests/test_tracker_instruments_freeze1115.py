"""Instrument checks (freeze-1115, doctor.md step 3): the tracker stayed green while Gemini was out of credit (650 failed labels since
Nov 13) and Higgsfield was under its credit floor (0 Reels made), read the scraper from a stale list, and the funnel box had no targets.
Run: python3 tests/test_tracker_instruments_freeze1115.py [path to system_tracker.py]"""
import importlib.util, json, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "system_tracker.py"
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "core"))
spec = importlib.util.spec_from_file_location("st_under_test", SRC)
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)
NOW = datetime.now(timezone.utc)
iso = lambda h: (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
bad = 0


def case(name, r, ok):
    global bad
    good = r is not None and ok(r)
    bad += not good
    print("PASS" if good else "FAIL", name, (r or {}).get("status"), (r or {}).get("face"))


def run(check, files, cfg=None, jobs=None):
    tmp = Path(tempfile.mkdtemp())
    for n, d in files.items():
        (tmp / n).write_text(json.dumps(d))
    st.STATE = tmp
    if jobs is not None:
        st._bridge_jobs = lambda since: jobs
    fn = st.CHECKS.get(check)
    return None if fn is None else fn(st.Ctx(), cfg or {})


E402 = "RuntimeError: Gemini 402: Your prepayment credits are depleted."
labels_dead = {"labels": {f"c{i}": {"at": iso(i * 0.1), "error": E402} for i in range(30)}}
labels_ok = {"labels": {f"c{i}": {"at": iso(i * 0.1), "format": "pov_skit"} for i in range(30)}}
case("labels: Gemini 402 in the last 6 h is red", run("labels_health", {"reel_labels.json": labels_dead}),
     lambda r: r["status"] == "red" and "402" not in r["face"] and "Gemini" in r["face"])
case("labels: healthy labels are green", run("labels_health", {"reel_labels.json": labels_ok}), lambda r: r["status"] == "green")

# labels-backlog-1120 (Vincent Nov 20: "does that show up onto my task if it ever happens again" -> "Yes, do both"): the box stayed
# green ("50 of the last 50 worked") while 72 Reels with a live link were locked out and the sorter sat idle. A source link lives about
# 35 h, so Reels that are ready but not sorted within a day are lost. Red = more ready Reels waiting than one day of sorting.
def _src(n_ready, n_dead=0):
    ex = time.time()
    reels = {f"w{i}": {"creator": "a", "posted_at": iso(20), "media": {"video": "u", "expires_ts": ex + 7200}} for i in range(n_ready)}
    reels.update({f"x{i}": {"creator": "a", "posted_at": iso(200), "media": {"video": "u", "expires_ts": ex - 60}} for i in range(n_dead)})
    reels.update({f"c{i}": {"creator": "a", "posted_at": iso(20), "media": {"video": "u", "expires_ts": ex + 7200}} for i in range(30)})
    reels["gone"] = {"creator": "removed", "posted_at": iso(20), "media": {"video": "u", "expires_ts": ex + 7200}}
    reels["old"] = {"creator": "a", "posted_at": iso(24 * 90), "media": {"video": "u", "expires_ts": ex + 7200}}
    return {"handles": {"a": {}, "removed": {"removed_at": iso(5)}}, "reels": reels}


case("labels: 200 ready Reels not sorted is red even when the last 50 worked",
     run("labels_health", {"reel_labels.json": labels_ok, "sourcing.json": _src(200)}),
     lambda r: r["status"] == "red" and r["value"] == 200 and "200" in r["face"] and "credit" not in r["face"])
case("labels: 80 ready Reels not sorted is yellow",
     run("labels_health", {"reel_labels.json": labels_ok, "sourcing.json": _src(80)}), lambda r: r["status"] == "yellow" and r["value"] == 80)
case("labels: Reels whose link expired do not turn the box red, but the face counts them",
     run("labels_health", {"reel_labels.json": labels_ok, "sourcing.json": _src(0, 500)}),
     lambda r: r["status"] == "green" and "500" in r["face"])
case("labels: removed creators and Reels past the age limit are not backlog",
     run("labels_health", {"reel_labels.json": labels_ok, "sourcing.json": _src(0)}), lambda r: r["status"] == "green" and r["value"] == 0)
case("labels: out of credit still wins over the backlog text",
     run("labels_health", {"reel_labels.json": labels_dead, "sourcing.json": _src(200)}),
     lambda r: r["status"] == "red" and "credit" in r["face"])
# labels-link-1120: expired-preview Reels are fetched by their Instagram link; a refusal of the burner shows on the box
case("labels: Instagram refusing the burner today is yellow and says so",
     run("labels_health", {"reel_labels.json": {**labels_ok, "link_block": {"day": "x", "at": iso(2), "why": "login required"}},
                           "sourcing.json": _src(0, 500)}),
     lambda r: r["status"] == "yellow" and "Instagram refused" in r["face"] and "500" in r["face"])
case("labels: a refusal from two days ago is over",
     run("labels_health", {"reel_labels.json": {**labels_ok, "link_block": {"day": "x", "at": iso(50), "why": "login required"}},
                           "sourcing.json": _src(0, 500)}),
     lambda r: r["status"] == "green" and "by their Instagram link" in r["face"])
case("labels: the red line is a setting",
     run("labels_health", {"reel_labels.json": labels_ok, "sourcing.json": _src(200)}, {"backlog_red": 400, "backlog_yellow": 300}),
     lambda r: r["status"] == "green")

floor = [{"job_id": "j1", "state": "blocked", "updated_at": time.time() - 3600,
          "text": "Higgsfield balance 113.76 credits is under the video row's credit_floor 150 (rule: stop)"}]
spent = [{"job_id": "j2", "state": "blocked", "updated_at": time.time() - 3600, "text": "audit passed, Higgsfield 2 credits; 0 credits spent"}]
case("provider: a credit-floor refusal in 24 h is red and names the balance",
     run("provider_blocks", {}, jobs=floor), lambda r: r["status"] == "red" and "113.76" in r["face"] and "Higgsfield" in r["face"])
case("provider: 'credits spent' text is not a block", run("provider_blocks", {}, jobs=spent), lambda r: r["status"] == "green")

old_floor = [dict(floor[0], updated_at=time.time() - 30 * 3600)]
case("provider: still red 30 h later when nothing rendered since (no new jobs is not a fix)",
     run("provider_blocks", {"higgsfield_ledger_mirror.jsonl": None}, jobs=old_floor), lambda r: r["status"] == "red")
tmp_l = {"x": 1}
st._last_render = lambda: time.time() - 2 * 3600
case("provider: green once a render succeeded after the block", run("provider_blocks", {}, jobs=old_floor), lambda r: r["status"] == "green")
st._last_render = lambda: None
src = {"handles": {f"h{i}": {"last_scrape": iso(5), "error": None} for i in range(48)}}
src["handles"].update({f"dead{i}": {"last_scrape": None, "error": "profile not found"} for i in range(4)})
src["handles"]["late"] = {"last_scrape": iso(100), "error": None}
case("scraper reads sourcing.json and leaves dead handles out of the count",
     run("scraper", {"sourcing.json": src, "research_workspace.json": {"creators": [{"last_scraped_at": iso(200)}]}},
         {"red_below_pct": 70, "yellow_below_pct": 90, "fresh_h": 72}),
     lambda r: r["status"] == "green" and "48 of 49" in r["face"] and "4 dead" in r["face"])

st.funnel = lambda cx, days="7": ({"profile_visits": 240, "link_taps": 58, "bridge_visits": 46, "stacked_visitors": 26, "subscribers": 0}, "now")
cfg = {"marks": {"link_taps": 30, "stacked": 81, "subscribers": 12}, "min_sample": 30}
case("funnel: steps judged against their marks; subscribers not judged under 30 visitors",
     run("funnel_steps", {}, cfg), lambda r: r["status"] == "yellow" and "24% of 30%" in r["face"] and "too few" in r["face"])
st.funnel = lambda cx, days="7": ({"profile_visits": 400, "link_taps": 40, "bridge_visits": 40, "stacked_visitors": 35, "subscribers": 5}, "now")
case("funnel: a step under half its mark is red", run("funnel_steps", {}, cfg), lambda r: r["status"] == "red")
sys.exit(1 if bad else 0)
