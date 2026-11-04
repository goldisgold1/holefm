import sys
sys.path.insert(0, '.')
import adspower as A

info = A.start('k1f0jatp')
pw = A.pw_start()
b = pw.chromium.connect_over_cdp(info['cdp'])
p = b.contexts[0].pages[0]
p.goto('https://www.facebook.com/professional_dashboard/profile_insights/interactions/?date_range=LAST_28D', wait_until='domcontentloaded', timeout=45000)
p.wait_for_timeout(8000)
for i, line in enumerate(p.inner_text('body').splitlines()):
    if i < 45:
        print(i, repr(line))
b.close()
pw.stop()
