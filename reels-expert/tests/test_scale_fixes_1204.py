import json, pathlib, sys, tempfile
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "core"))

def test_post_switch_multi_model_isolation():
    import post_switch as PS
    orig_file, orig_lock = PS.FILE, PS.LOCKF
    with tempfile.TemporaryDirectory() as td:
        PS.FILE = pathlib.Path(td) / "post_switch.json"
        PS.LOCKF = pathlib.Path(td) / ".post_switch.lock"
        try:
            mmap = ({"a1": "M1", "a2": "M1", "b1": "M2"}, {"M1": ["a1", "a2"], "M2": ["b1"]}, 2)
            assert PS.note_checkpoint("a1", "zernio", model_map=mmap) is False
            assert PS.note_checkpoint("a2", "zernio", model_map=mmap) is True
            st = PS.load()
            # M1 isolated; global stop_all NOT tripped; M2 still allowed!
            assert st["stopped"] is None
            assert "a1" in st["paused"] and "a2" in st["paused"]
            assert "b1" not in st["paused"]
            # Now a second model (M2) hits a checkpoint -> global stop_all trips!
            assert PS.note_checkpoint("b1", "zernio", model_map=mmap) is True
            st2 = PS.load()
            assert st2["stopped"] is not None
        finally:
            PS.FILE, PS.LOCKF = orig_file, orig_lock

def test_post_switch_single_model_unchanged():
    import post_switch as PS
    orig_file, orig_lock = PS.FILE, PS.LOCKF
    with tempfile.TemporaryDirectory() as td:
        PS.FILE = pathlib.Path(td) / "post_switch.json"
        PS.LOCKF = pathlib.Path(td) / ".post_switch.lock"
        try:
            mmap = ({"a1": "M1", "a2": "M1"}, {"M1": ["a1", "a2"]}, 1)
            assert PS.note_checkpoint("a1", "zernio", model_map=mmap) is False
            assert PS.note_checkpoint("a2", "zernio", model_map=mmap) is True
            assert PS.load()["stopped"] is not None
        finally:
            PS.FILE, PS.LOCKF = orig_file, orig_lock
