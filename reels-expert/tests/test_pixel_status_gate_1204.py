import json, pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "core"))

def test_pixel_offline_blocks_posting():
    import post_switch as PS
    orig_f, orig_l, orig_pw = PS.FILE, PS.LOCKF, PS.PHONE_WATCH
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        PS.FILE = td / "post_switch.json"
        PS.LOCKF = td / ".post_switch.lock"
        PS.PHONE_WATCH = td / "phone_watch.json"
        try:
            PS.PHONE_WATCH.write_text(json.dumps({"offline": True, "away_min": 120}), encoding="utf-8")
            ok, why = PS.allowed("ig_test")
            assert ok is False and "Pixel phone offline" in why
            PS.PHONE_WATCH.write_text(json.dumps({"offline": False, "away_min": 0}), encoding="utf-8")
            ok2, why2 = PS.allowed("ig_test")
            assert ok2 is True and why2 == ""
        finally:
            PS.FILE, PS.LOCKF, PS.PHONE_WATCH = orig_f, orig_l, orig_pw

def test_ai_label_and_unrecommended_flags_block():
    import post_switch as PS
    for bad_flag in ("not_recommendable", "unrecommended", "ai_label", "ai_generated"):
        res = PS.status_of({"account_status": {"value": "ok", "flags": [bad_flag], "at": "2026-12-04T08:00:00Z"}})
        assert res["bad"] is True, f"Expected bad=True for {bad_flag}"
    clean = PS.status_of({"account_status": {"value": "ok", "flags": [], "at": "2026-12-04T08:00:00Z"}})
    assert clean["bad"] is False and clean["clean"] is True
