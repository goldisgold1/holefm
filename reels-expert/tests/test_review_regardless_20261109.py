import sys; sys.path.insert(0,sys.argv[1]); sys.path.append('/home/admin/reels-expert/core')
import review_queue as Q
f=Q.review_regardless; fails=0
for name,v,want in [("Nov 9 +0100",{"completed_at":"2026-11-09T06:49:25+0100"},True),("Nov 8 +0100",{"completed_at":"2026-11-08T11:34:52+0100"},True),("Oct 29",{"completed_at":"2026-10-29T06:00:00+0100"},False),("Z form",{"completed_at":"2026-11-09T01:00:00Z"},True),("none",{},False),("bad",{"completed_at":"x"},False)]:
    g=f(v); print("PASS" if g==want else "FAIL",name,g); fails+=g!=want
sys.exit(fails)
