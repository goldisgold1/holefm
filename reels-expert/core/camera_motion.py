"""Does the camera move in this source video? Prints JSON. Run with the system python (cv2 is not in .venv). Reads only.
Static rule checked by eye on 6 sources, Nov 9 (3 fixed cameras p90 0.23-1.98; moving 5.06+, cuts 50+). The 2.5 mark is a GUESS until more are seen."""
import json
import sys

import cv2
import numpy as np

cv2.setNumThreads(1)
STATIC_P90 = 2.5


def measure(path):
    c = cv2.VideoCapture(path)
    fps = c.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, int(round(fps / 2)))
    prev, shifts, i = None, [], 0
    while i < fps * 12:
        if not c.grab():
            break
        if i % step == 0:
            ok, f = c.retrieve()
            if not ok:
                break
            h, w = f.shape[:2]
            g = cv2.cvtColor(cv2.resize(f, (240, int(h * 240 / w)), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            if prev is not None:
                pts = cv2.goodFeaturesToTrack(prev, 150, 0.01, 6)
                if pts is not None and len(pts) >= 12:
                    nx, st, _ = cv2.calcOpticalFlowPyrLK(prev, g, pts, None)
                    a, b = pts[st == 1], nx[st == 1]
                    if len(a) >= 12:
                        M, _ = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=1.0)
                        if M is not None:
                            shifts.append(float(np.hypot(M[0, 2], M[1, 2])))
            prev = g
        i += 1
    c.release()
    if len(shifts) < 3:
        return {"kind": "unknown", "p90": None}
    p90 = round(float(np.percentile(shifts, 90)), 2)
    return {"kind": "static" if p90 < STATIC_P90 else "moving", "p90": p90}


print(json.dumps(measure(sys.argv[1])))
