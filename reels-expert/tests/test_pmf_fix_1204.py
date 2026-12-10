import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "core"))

def test_cluster_choice_handles_vertical_v1():
    import cluster_choice as CC
    assert CC.cluster_id({"id": "v-1", "label": "V-1"}) == "V-1"
    assert CC.cluster_id("V-1") == "V-1"
    assert CC.cluster_id("C5") == "C5"
    camp = {"id": "camp_0031", "ofm_stage": "stage_a", "profile_id": "ig_test",
            "strategy_cluster": {"id": "v-1", "label": "V-1"}}
    res = CC.check(camp, tests=[camp])
    assert res["applies"] is True
    assert res["declared"] is not None
    assert res["declared"]["cluster_id"] == "V-1"
    assert res["declared"]["brand_fit"] == "High"

def test_job_starter_stage_a_enabled():
    p = pathlib.Path(__file__).resolve().parent.parent / "state" / "job_starter.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d.get("on") is True
    assert d.get("stage_a") is True

def test_test_picker_dry_runs():
    import test_picker as TP
    doc = TP.today(dry=True)
    assert isinstance(doc, dict) and "picks" in doc
