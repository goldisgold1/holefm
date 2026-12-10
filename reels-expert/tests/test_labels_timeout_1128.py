"""coder-timeout-1128: run budget + Whisper timeout in core/reel_labels.py."""
import sys, time
sys.path.insert(0, "core")
import reel_labels as R

# 1) a slow transcribe raises TimeoutError after ASR_TIMEOUT_S
R.ASR_TIMEOUT_S = 1
R.TRANSCRIBE_HOOK = lambda p: (time.sleep(3), "late")[1]
t = time.monotonic()
try:
    R.transcribe_locked("x")
    raise SystemExit("FAIL: no timeout")
except TimeoutError as e:
    assert time.monotonic() - t < 2.5, "timeout too slow"
    print("asr timeout OK:", e)
# 2) a fast transcribe still works and the alarm is cleared
R.TRANSCRIBE_HOOK = lambda p: "ok"
assert R.transcribe_locked("x") == "ok"
time.sleep(1.5)
print("fast transcribe OK, no stray alarm")
print("ALL OK")
