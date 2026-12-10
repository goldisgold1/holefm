"""hud-plain-1125 (Vincent: "fix" -- the HUD objective / heist / task list still showed "Start Stage A on NC8 or NC9").
The HUD feed (game_events.payload / payload_person) carries plain words in every field a person reads; the stored records,
ids, refs and the option labels a reply is matched on stay exactly as they were (rename trap: writes find tasks by title).
Stubs only. Run: sudo -u admin .venv/bin/python tests/test_hud_plain_1125.py [core/game_events.py]"""
import copy, importlib.util, json, os, re, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "game_events.py"
T = Path(tempfile.mkdtemp()); os.environ["GAME_EVENTS_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core")]
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:400])
spec = importlib.util.spec_from_file_location("ge", SRC); GE = importlib.util.module_from_spec(spec); spec.loader.exec_module(GE)
import plain_names as PN  # noqa: E402

CODE = re.compile(r"\b(N?C\d+|CC\d+|IG\d+|camp_\d+|EC\d+|R-[A-Z-]+)\b|\bStage A\b|\bS\d\s")
URL = re.compile(r"https?://[^\s\"'<>]+")   # links keep their codes on purpose (pages open by them)
DISPLAY = set(PN.TEXT_KEYS) | {"body", "line", "fix", "how", "handle", "target", "target_sub"}
def coded(o, path=""):
    out = []
    if isinstance(o, dict):
        for k, v in o.items():
            if k in DISPLAY and isinstance(v, str) and CODE.search(URL.sub("", v)):
                out.append(f"{path}.{k}={v[:80]}")
            elif k in DISPLAY and isinstance(v, list):
                out += [f"{path}.{k}[]={x[:80]}" for x in v if isinstance(x, str) and CODE.search(x)]
            out += coded(v, f"{path}.{k}") if isinstance(v, (dict, list)) else []
    elif isinstance(o, list):
        for i, v in enumerate(o):
            out += coded(v, f"{path}[{i}]")
    return out

NM = {"NC8": "Yes no poll should i get them done wall", "NC9": "Bed goodnight POV", "NC11": "Boyfriend friends coming over", "C1": "Everyday help or service",
      "IG19": "@scarlett_2_rosie"}
NOW = datetime(2026, 11, 25, 3, 0, tzinfo=timezone.utc)
today = NOW.astimezone(GE.ICT).date().isoformat()
MITS = [{"id": "t1", "title": "Approve Stage A on NC8 or NC9 (the Strategist proposes)", "status": "Scheduled", "holefmMitSlot": 1, "day": today}]
HEISTS = [{"id": "heist:2026-11-23:2", "title": "Start Stage A on a new cluster (NC8 or NC9)", "setups": 1, "done": 0, "crew": ["Vincent"],
           "finale": 500, "complete": False,
           "steps": [{"id": "8745de55", "text": "Approve Stage A on NC8 or NC9 (the Strategist proposes)", "owner": "Vincent", "done": False, "day": today}],
           "board": {"target": "Stage A on NC9", "target_sub": "IG19 scarlett_2_rosie", "lane": {"handle": "@x", "why": "camp_0017 still open"},
                     "approaches": [{"cluster": "NC9", "name": "Bed goodnight POV", "pick_id": "pick:M1:ig_19:NC9"}]}}]
PLANNER = {"date": today, "planned": True, "next": "source", "done": 0, "of": 1,
           "steps": [{"id": "source", "part": "day", "title": "Add 5-10 new creators for Stage A", "how": "Done when added · Short of sources: Stage A NC9 1/14",
                      "time": "", "minutes": 20, "link": "https://dashboard.holeacquisition.com/#sourcing?c=NC9", "done": False}]}
CHAT = {"items": []}
DEC = {"built_at": "2026-11-25T02:00:00Z", "items": [{"key": "d1", "age_h": 1, "bot": "strategist", "state": "new",
                  "title": "Pick NC9 for Stage A? see https://dashboard.holeacquisition.com/x/NC9",
                  "options": [{"label": "NC9", "recommended": True}, {"label": "NC8"}]}]}
DOCTOR = [{"id": "noresult", "station": "test", "model": "M1", "label": "Stage A on C1 has no result", "fix": "make the missing Reels first (R-NORESULT exception)",
           "n": 1, "owner": "Strategist", "level": 3}]
LOOP = {"models": {"M1": {"order": {"step": "sources", "stage": "S2 Sources", "ask": "get usable sources for NC9", "bot": "strategist"}}}}
SOURCES = {"verdicts": {}, "portfolio": {}, "models": {}, "weeks": [], "mits": MITS, "sales": [], "sale_health": {}, "loop": LOOP,
           "texts_decisions": DEC, "texts_doctor": DOCTOR, "heists": HEISTS, "planner": PLANNER, "names": NM}
(T / "game_map.json").write_text(json.dumps({"districts": [{"id": "sourcing", "name": "Sourcing", "line": "NC9 1/14 · NC11 0/14"}],
                                             "properties": [{"id": "src:NC9", "label": "NC9", "sub": "Stage A · C1", "district": "sourcing", "state": "alert"},
                                                            {"id": "acct:ig_19", "label": "IG19 scarlett_2_rosie", "sub": "", "district": "model", "state": "idle"}]}))
(T / "game_stats.json").write_text(json.dumps({"business": {"supply_short": [{"cluster": "NC9", "have": 1, "need": 14}]},
                                               "coo": {"setup": [{"label": "IG19 scarlett_2_rosie", "left": 4}],
                                                       "barracks": [{"handle": "IG19 scarlett_2_rosie", "next": "Stage A on C1: read when the Reels are in"}]},
                                               "doctor": DOCTOR, "lines": {"M1": [{"id": "src", "label": "Sources", "sub": "NC9 1 · NC11 0"}]}}))
before = copy.deepcopy(SOURCES)

# R1: every field a person reads is plain -------------------------------------------------------------------------------
p = GE.payload(SOURCES, NOW)
left = coded(p)
case("R1 feed: no codes or jargon in any display field", not left, left)
case("R1 objective is the plain MIT", p["objective"]["title"] == "Approve first test on Yes no poll should i get them done wall or Bed goodnight POV (the Strategist proposes)", p["objective"])
h = (p.get("heists") or [{}])[0]
case("R1 heist title + setup text plain", h.get("title") == "Start first test on a new vertical (Yes no poll should i get them done wall or Bed goodnight POV)"
     and h["steps"][0]["text"].startswith("Approve first test on Yes no poll"), h)
case("R1 planner title + how plain", p["planner"]["steps"][0]["title"] == "Add 5-10 new creators for first test"
     and "Bed goodnight POV 1/14" in p["planner"]["steps"][0]["how"], p["planner"]["steps"][0])
case("R1 account handle reads once", p["stats"]["coo"]["barracks"][0]["handle"] == "@scarlett_2_rosie", p["stats"]["coo"])

# R2: ids, refs, codes used as keys, links and reply options are untouched ---------------------------------------------------
case("R2 objective ref unchanged", p["objective"]["ref"] == "mit:t1", p["objective"])
case("R2 heist + step ids unchanged", h.get("id") == "heist:2026-11-23:2" and h["steps"][0]["id"] == "8745de55", h)
case("R2 pick id + approach cluster unchanged", h["board"]["approaches"][0]["pick_id"] == "pick:M1:ig_19:NC9" and h["board"]["approaches"][0]["cluster"] == "NC9", h["board"])
case("R2 planner id + link unchanged", p["planner"]["steps"][0]["id"] == "source" and p["planner"]["steps"][0]["link"].endswith("#sourcing?c=NC9"), p["planner"]["steps"][0])
case("R2 map ids + stats cluster keys unchanged", p["map"]["properties"][0]["id"] == "src:NC9" and p["stats"]["business"]["supply_short"][0]["cluster"] == "NC9", p["map"])
tx = next((t for t in p["texts"] if t["id"].startswith("text:")), {})
case("R2 reply options stay the labels game_reply matches on", tx.get("options") == ["NC9", "NC8"], tx)
case("R2 a link inside a text keeps its code", "https://dashboard.holeacquisition.com/x/NC9" in tx.get("body", "") and "Pick Bed goodnight POV for first test" in tx.get("body", ""), tx.get("body"))

# R3: display-only -- the records the feed was built from are not changed (no rename) -------------------------------------------
case("R3 stored titles unchanged (sources not mutated)", SOURCES == before, "sources changed")
case("R3 stored map/stats files unchanged", "NC9" in (T / "game_map.json").read_text() and "IG19" in (T / "game_stats.json").read_text())

# R4: a names failure never breaks the feed (shows the old words, flagged) --------------------------------------------------------
class Boom(dict):
    def get(self, *a, **k):
        raise RuntimeError("names down")
bad_src = {**SOURCES, "names": Boom()}
try:
    q = GE.payload(bad_src, NOW)
    case("R4 names failure -> feed still served with its objective", q["objective"]["ref"] == "mit:t1" and q.get("heists"), q.get("objective"))
except Exception as exc:  # noqa: BLE001
    case("R4 names failure -> feed still served", False, repr(exc))

# R5: Elle's feed is plain too -----------------------------------------------------------------------------------------------
GE._heists = lambda s: copy.deepcopy(HEISTS)
GE._planner = lambda person="Vincent": copy.deepcopy(PLANNER)
if hasattr(GE, "_names"):
    GE._names = lambda: NM
e = GE.payload_person("Elle", mits=copy.deepcopy(MITS), now=NOW, doctor=copy.deepcopy(DOCTOR))
left = coded(e)
case("R5 Elle feed: no codes in display fields", not left, left)

# R6: the names + rules the HUD renderer uses for Self's own task titles ------------------------------------------------------
cr = getattr(PN, "client_rules", None)
if cr is None:
    case("R6 plain_names.client_rules exists", False, "missing")
else:
    r = cr(NM)
    case("R6 names passed through", r.get("names") == NM, r.get("names"))
    subs = r.get("subs") or []
    ok = bool(subs) and all(isinstance(a, str) and isinstance(b, str) and "\\1" not in b and "\\2" not in b for a, b in subs)
    for a, b in subs:
        re.compile(a)
    case("R6 subs are [pattern, JS replacement] pairs", ok, subs[:3])
    js_like = lambda t: [t := re.sub(a, b.replace("$", "\\"), t) for a, b in subs][-1]
    case("R6 JS-form subs give the same words as plain()", js_like("Stage A read · PVR 2% · EC14 · R-POST-GATE") == PN.plain("Stage A read · PVR 2% · EC14 · R-POST-GATE"),
         js_like("Stage A read · PVR 2% · EC14 · R-POST-GATE"))
    api = getattr(PN, "api_get", None)
    case("R6 api: signed-out refused, signed-in served", api is not None and api(None)[1] == 401 and api("Vincent", NM)[1] == 200,
         api and (api(None)[1], api("Vincent", NM)[1]))

print("FAILED" if bad else "ALL PASS", bad)
sys.exit(1 if bad else 0)
