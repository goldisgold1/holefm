"""Refresh only this candidate's source-backed capability evidence."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import csv
import hashlib
import json

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build():
    old = json.loads((ROOT / 'admin_expansion/native_coverage.json').read_text(encoding='utf-8'))
    ceiling = json.loads((ROOT / 'production_validation/v8-discovery-ceiling.json').read_text(encoding='utf-8'))
    baseline = {t['name'] for p in ceiling['people'] for t in p['tools']}
    native_map = {
        ('GET', '/api/conversations/:id'): ['chatting_saved_draft_detail'],
        ('GET', '/api/conversations'): ['chatting_saved_drafts'],
        ('POST', '/api/jobs/:id/reject'): ['chatting_saved_draft_reject'],
        ('GET', '/api/creators/:id/fans'): ['chatting_fan_note_context'],
        ('PUT', '/api/creators/:id/fans/:fanId/note'): ['chatting_fan_note_update'],
        ('PATCH', '/api/conversations/:id/nickname'): ['chatting_fan_nickname_update'],
    }
    functions = {
        '/api/creators/:id/fans': 'crm.listFans / crm.fanKey (bounded saved note subset)',
        '/api/creators/:id/fans/:fanId/note': 'crm.setFanNote',
        '/api/jobs/:id/reject': 'app.createApp inline reject handler (exact pinned source; ready/review subset)',
        '/api/conversations/:id/nickname': 'app.createApp inline nickname handler (exact pinned source)',
        '/api/conversations/:id': 'app.createApp conversation detail / underlying Store records (saved job subset; avoids Engine.decision/context)',
        '/api/conversations': 'app.createApp conversation list / underlying Store records (bounded saved job subset; avoids Engine.decision)',
    }
    routes = []
    for row in old['routes']:
        if row['service'] != 'holeai' or row['path'].startswith('/api/generate'):
            continue
        native = ROOT / row['file']
        if not native.is_file() or not row['path'] in native.read_text(encoding='utf-8'):
            raise RuntimeError('Native route reference no longer matches source')
        existing = [t for t in row['tools_active'] if t in baseline]
        prepared = list(dict.fromkeys([*row.get('tools_inactive', []), *row.get('tools_admin_candidate', [])]))
        new = native_map.get((row['method'], row['path']), [])
        if new:
            status = 'new_local_candidate_not_deployed'
        elif prepared:
            status = 'existing_local_candidate_not_deployed'
        elif existing:
            status = 'baseline_deployed_projection_partial'
        elif row['coverage'] == 'excluded/separate-action':
            status = 'excluded_separate_authorization_or_security'
        elif not row['read_operation']:
            status = 'native_write_not_wrapped'
        else:
            status = 'native_read_not_wrapped'
        routes.append({
            'native_exists': True, 'method': row['method'], 'path': row['path'],
            'native_function': functions.get(row['path'], 'native route handler; see source reference'),
            'native_source': row['source_reference'], 'source_sha256': sha(native),
            'baseline_tools': existing, 'existing_prepared_tools': prepared, 'new_candidate_tools': new,
            'status': status,
            'baseline_deployed_evidence': 'saved v8 eligibility ceiling; not a fresh host inventory or consent proof' if existing else None,
            'new_candidate_deployed': False,
            'tests': ['test_service.mjs', 'test_current_access.mjs', 'test_catalog_bridge.py'] if new else
                     ['admin_expansion/verification-results.json'] if row.get('tools_admin_candidate') else
                     ['root v8 deployment/test receipts; no new live check'] if existing else [],
            'native_side_effect_warning': row.get('native_side_effect_warning'),
            'limitation': row['note'],
        })
    pins = json.loads((OUT / 'source-pins.json').read_text(encoding='utf-8'))
    desktop = Path('C:/Users/Administrator/Documents/New project/creator-chatbot')
    comparisons = []
    for name, expected in pins.items():
        comparisons.append({'source': name, 'snapshot_sha256': expected,
                            'desktop_sha256': sha(desktop / name),
                            'desktop_matches_snapshot': sha(desktop / name) == expected})
    report = {'recorded_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'scope': 'HoleAI non-Generate backend routes; not UI-form/full-product parity',
              'network_attempted': False, 'live_validation_performed': False,
              'native_desktop_comparison': comparisons, 'native_route_count': len(routes),
              'counts': dict(sorted(Counter(r['status'] for r in routes).items())),
              'routes': routes,
              'native_feature_gaps': [
                  {'capability': 'Persist an edited reply without approving/queuing it', 'native_exists': False,
                   'evidence': '_inspect/holeai/server/engine.ts:348; approve(id,content) sets status=queued',
                   'resolution': 'Requires native product design; no invented draft-save or send approval wrapper'},
                  {'capability': 'Recoverably archive/restore reply drafts', 'native_exists': False,
                   'evidence': '_inspect/holeai/server/app.ts:453; native reject only, no saved job archive operation',
                   'resolution': 'No invented archive state or deletion'},
                  {'capability': 'List saved AI mass-message draft records', 'native_exists': False,
                   'evidence': '_inspect/holeai/server/outreach.ts:draftMass returns string[]; stores usage only',
                   'resolution': 'Transient paid generation remains separate; saved queue is not relabeled a draft library'},
              ]}
    (OUT / 'capability-matrix.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    with (OUT / 'capability-matrix.csv').open('w', newline='', encoding='utf-8') as stream:
        fields = ['method', 'path', 'native_function', 'native_source', 'baseline_tools', 'existing_prepared_tools', 'new_candidate_tools', 'status', 'tests', 'native_side_effect_warning', 'limitation']
        writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader()
        for row in routes:
            writer.writerow({k: '; '.join(row[k]) if isinstance(row[k], list) else row[k] for k in fields})
    return {'native_route_count': len(routes), 'counts': report['counts'],
            'all_native_desktop_sources_match': all(r['desktop_matches_snapshot'] for r in comparisons)}


if __name__ == '__main__':
    print(json.dumps(build(), sort_keys=True))
