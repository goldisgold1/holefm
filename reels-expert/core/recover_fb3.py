"""One-time state repair from the already captured live FB3 dashboard probe."""
import json
from pathlib import Path
p = Path('state/facebook_insights/fb_3/latest.json')
r = json.loads(p.read_text(encoding='utf-8'))
a = r.setdefault('account', {})
a.update({'views': 659342, 'interactions': 19728, 'engagement_rate': round(100*19728/659342, 2),
          'three_second_views': 277386, 'reactions': 17825, 'comments': 1739, 'shares': 164,
          'profile_visits': None,
          'profile_visits_note': 'Facebook Professional Dashboard does not expose profile visits on this page.'})
r['recovery_note'] = 'Restored from the live FB3 Professional Dashboard probe captured during the read-only scan; no account action was taken.'
p.write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding='utf-8')
print('fb_3 restored', a['views'], a['interactions'], a['engagement_rate'])
