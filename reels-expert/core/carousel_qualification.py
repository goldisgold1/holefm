"""First-post carousel Qualification evidence. No account or Production PASS.

The VPS-owned USR store retains immutable post recipes, reads and operator
reviews. Reel jobs, timed reads and the formal carousel pilot stay independent.
"""
from __future__ import annotations
import copy
import math
import secrets
from urllib.parse import urlparse

try:
    from . import usr_workflow as U
    from . import state as S
except ImportError:
    import usr_workflow as U
    import state as S

STAGE = 'carousel_qualification'
AGE_WINDOW_HOURS = 24
REVIEWS = {
    'continue': ('CONTINUE_QUALIFICATION', 'Continue profile-building posts in this thesis and record post-level geography.'),
    'iterate': ('ITERATE_USR', 'Check measurement and setup, then declare every changed variable in a new thesis version.'),
    'pilot_review': ('FORMAL_PILOT_REVIEW', 'Review readiness separately, then open the nine-post / seven-day formal carousel pilot.'),
    'retire': ('RETIRED', 'Preserve this evidence and select a new declared carousel direction.'),
}

def _url(value, required=False):
    value = str(value or '').strip()
    if not value and not required: return ''
    parsed = urlparse(value)
    if parsed.scheme not in {'http', 'https'} or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError('use a public http(s) post/source link without credentials')
    return value.rstrip('/')

def _number(value, label, maximum=None):
    if value is None or value == '': return None
    if isinstance(value, bool): raise ValueError(label + ' must be a number')
    try: value = float(value)
    except (ValueError, TypeError): raise ValueError(label + ' must be a number')
    if not math.isfinite(value) or value < 0 or maximum is not None and value > maximum:
        raise ValueError(label + ' is outside its valid range')
    return value

def _row(data, record_id):
    row = next((r for r in data.get('carousel_qualification', []) if r['id'] == record_id), None)
    if row is None: raise ValueError('Carousel Qualification post not found')
    return row

def _revision(row, expected):
    if row['revision'] != expected: raise U.Conflict('carousel record changed; reload before saving')

def save_post(payload, *, record_id=None, expected_revision=None):
    if not isinstance(payload, dict): raise ValueError('post must be an object')
    allowed = {'profile_id','cluster','source_carousel','package','variables','changed_variables',
               'post_url','posted_at','note','profile_coherence'}
    if set(payload) - allowed: raise ValueError('unknown post fields')
    if not str(payload.get('profile_id') or '').strip(): raise ValueError('select an account')
    cluster = payload.get('cluster') or {}
    if not isinstance(cluster, dict) or not cluster.get('id') or not cluster.get('label'):
        raise ValueError('select an existing Carousel Cluster')
    ref = payload.get('package') or {}
    if not isinstance(ref, dict) or not isinstance(ref.get('version'), int):
        raise ValueError('select an exact shared USR thesis version')
    for key in ('variables','changed_variables'):
        if not isinstance(payload.get(key, {}), dict): raise ValueError(key + ' must be an object')
    post_url = _url(payload.get('post_url'))
    posted_at = U.stamp(U.instant(payload['posted_at'], 'UTC')) if payload.get('posted_at') else None
    if bool(post_url) != bool(posted_at): raise ValueError('post link and posting time are required together')
    with U.transaction() as data:
        old = _row(data, record_id) if record_id else None
        if old:
            _revision(old, expected_revision)
            if old.get('posted_at'): raise U.Conflict('published recipe is frozen; create a new post/version')
        package = U.package(ref, data)
        if not package: raise ValueError('shared USR thesis version not found')
        if post_url and any(r.get('profile_id') == payload['profile_id'] and r.get('post_url') == post_url and
                            r['id'] != record_id for r in data.get('carousel_qualification', [])):
            raise ValueError('this account/post is already tracked, including archived records')
        row = {**copy.deepcopy(payload), 'source_carousel': _url(payload.get('source_carousel'), True),
               'post_url': post_url, 'posted_at': posted_at, 'stage': STAGE, 'evidence_domain': 'carousel',
               'id': record_id or 'CQ-' + secrets.token_hex(8), 'revision': (old or {}).get('revision', 0) + 1,
               'created_at': (old or {}).get('created_at') or U.stamp(), 'updated_at': U.stamp(),
               'package': {'id': package['id'], 'version': package['version']},
               'package_digest': package['digest'], 'thesis_snapshot': copy.deepcopy(package['spec']),
               'archived': (old or {}).get('archived', False)}
        if posted_at: package['frozen_at'] = package.get('frozen_at') or U.stamp()
        posts = data.setdefault('carousel_qualification', [])
        if old: posts[posts.index(old)] = row
        else: posts.append(row)
        return copy.deepcopy(row)

def add_read(record_id, measurement, expected_revision):
    if not isinstance(measurement, dict): raise ValueError('read must be an object')
    allowed = {'profile_id','post_url','captured_at','accounts_reached','us_pct','geography_scope',
               'audience_basis','evidence_ref','organic','tracking_valid'}
    if set(measurement) - allowed: raise ValueError('unknown read fields; Reel watch/skip gates are not carousel fields')
    if measurement.get('geography_scope') not in {'post', 'followers', 'missing'}:
        raise ValueError('declare post-level, follower or missing geography')
    if measurement.get('audience_basis') not in {'accounts_reached','followers','unknown'}:
        raise ValueError('declare the geography audience basis')
    for key in ('organic','tracking_valid'):
        if measurement.get(key) not in (None, True, False): raise ValueError(key + ' must be true, false or unknown')
    captured = U.instant(measurement.get('captured_at'), 'UTC')
    reach = _number(measurement.get('accounts_reached'), 'reach')
    pct = _number(measurement.get('us_pct'), 'US reached-audience %', 100)
    with U.transaction() as data:
        row = _row(data, record_id); _revision(row, expected_revision)
        if not row.get('posted_at'): raise ValueError('record actual publication before adding a read')
        if measurement.get('profile_id') != row['profile_id'] or _url(measurement.get('post_url'), True) != row['post_url']:
            raise ValueError('the read account and post must match this published carousel')
        age = (captured - U.instant(row['posted_at'])).total_seconds() / 3600
        if age < 0: raise ValueError('read cannot precede publication')
        read = {'id':'CQ-READ-' + secrets.token_hex(8), 'record_id':record_id,
                'saved_at': U.stamp(), 'age_hours':age,
                'measurement':{**copy.deepcopy(measurement), 'captured_at':U.stamp(captured),
                               'post_url':row['post_url'], 'accounts_reached':reach, 'us_pct':pct}}
        data.setdefault('carousel_qualification_reads', []).append(read)
        row['revision'] += 1; row['updated_at'] = U.stamp()
        return copy.deepcopy(read)

def review(record_id, action, note, expected_revision):
    if action not in REVIEWS: raise ValueError('choose a Qualification next action; PASS is not available')
    with U.transaction() as data:
        row = _row(data, record_id); _revision(row, expected_revision)
        result = {'record_id':record_id,'action':action,'outcome':REVIEWS[action][0],
                  'next_action':REVIEWS[action][1], 'note':str(note or ''),'at':U.stamp()}
        data.setdefault('carousel_qualification_reviews', []).append(result)
        row['revision'] += 1; row['updated_at'] = U.stamp()
        return copy.deepcopy(result)

def archive(record_id, archived, expected_revision):
    if not isinstance(archived, bool): raise ValueError('archived must be true or false')
    with U.transaction() as data:
        row = _row(data, record_id); _revision(row, expected_revision)
        row['archived'] = archived; row['revision'] += 1; row['updated_at'] = U.stamp()
        return copy.deepcopy(row)

def signal(row, read):
    if not row.get('posted_at'):
        return {'gate_status':'WAIT','outcome':'PREPARATION','usr':None,'missing':['actual publication'],
                'next_action':'Complete the source/variables and record the actual post link and time.'}
    if not read:
        return {'gate_status':'UNSCORED','outcome':'MISSING_POST_GEOGRAPHY','usr':None,
                'missing':['matching post-level reached-audience geography'],
                'next_action':'Add a timestamped read for this post. Continue building a coherent profile.'}
    m=read['measurement']; missing=[]
    if m.get('geography_scope') != 'post': missing.append('post-level geography')
    if m.get('audience_basis') != 'accounts_reached': missing.append('reached-audience denominator')
    if m.get('accounts_reached') is None or m['accounts_reached'] <= 0: missing.append('positive reach at this read')
    if m.get('us_pct') is None: missing.append('US reached-audience percentage at this read')
    if not str(m.get('evidence_ref') or '').strip(): missing.append('same-read evidence reference')
    if m.get('organic') is not True: missing.append('confirmed unboosted organic read')
    if m.get('tracking_valid') is not True: missing.append('valid tracking')
    if missing:
        return {'gate_status':'UNSCORED','outcome':'MISSING_OR_INVALID_EVIDENCE','usr':None,'missing':missing,
                'next_action':'Check measurement/setup and add matching post geography; follower geography never substitutes.'}
    pct=m['us_pct']
    if pct >= 40: outcome, action='EXCELLENT_TARGET','Continue the thesis and review separately whether to open the formal carousel pilot.'
    elif pct >= 30: outcome, action='GOOD_REVIEW','30–39% is decent/good. Review the direction and next action; no automatic fail or pass.'
    else: outcome, action='LOW_USR_REVIEW','Check measurement/setup, then consider a declared variable iteration.'
    return {'gate_status':'DIRECTIONAL','outcome':outcome,'usr':pct,'missing':[], 'next_action':action}

def dataset(profile_id=None):
    data=U.read(); posts=[]
    for row in data.get('carousel_qualification', []):
        if profile_id and row['profile_id'] != profile_id: continue
        reads=[r for r in data.get('carousel_qualification_reads', []) if r['record_id']==row['id']]
        reviews=[r for r in data.get('carousel_qualification_reviews', []) if r['record_id']==row['id']]
        latest=reads[-1] if reads else None
        posts.append({**copy.deepcopy(row), 'reads':copy.deepcopy(reads), 'latest_read':copy.deepcopy(latest),
                      'reviews':copy.deepcopy(reviews), 'latest_review':copy.deepcopy(reviews[-1]) if reviews else None,
                      'signal':signal(row,latest)})
    groups={}
    for row in posts:
        if row.get('archived') or not row.get('posted_at'): continue
        key=(row['profile_id'],row['cluster']['id'],row['package']['id'],row['package']['version'],row['package_digest'])
        groups.setdefault(key,[]).append(row)
    comparisons=[]
    for key, rows in groups.items():
        eligible=[r for r in rows if r['signal']['usr'] is not None]
        ages=sorted(r['latest_read']['age_hours'] for r in eligible)
        complete=len(eligible)==len(rows)
        # owner 2026-10-25: comparable = every read taken within one 24-hour window (was an exact float match)
        comparable=complete and bool(ages) and ages[-1]-ages[0]<=AGE_WINDOW_HOURS
        reach=sum(r['latest_read']['measurement']['accounts_reached'] for r in eligible)
        numerator=sum(r['latest_read']['measurement']['accounts_reached']*r['signal']['usr']/100 for r in eligible)
        ref=rows[0]['package']; reel_results=[]
        for b in data['bindings']:
            if b['profile_id'] != key[0] or b['package'] != ref: continue
            camp=S.get_campaign(b['test_id'])
            evidence=U.evidence(camp) if camp and (camp.get('measurement_policy') or {}).get('schema_version') == U.POLICY else None
            reel_results.append({'test_id':b['test_id'],'read_posts':(evidence or {}).get('sample',{}).get('reels',0),
                                 'usr':(evidence or {}).get('metrics',{}).get('usr')})
        comparisons.append({'profile_id':key[0],'cluster':rows[0]['cluster'],'package':ref,
                            'thesis':rows[0]['thesis_snapshot']['thesis'],'posts':len(rows),'scored_posts':len(eligible),
                            'read_age_hours':round(ages[len(ages)//2],1) if comparable else None,
                            'read_age_range_hours':[round(ages[0],1),round(ages[-1],1)] if ages else None,
                            'reach':reach if comparable else None,'usr':round(numerator/reach*100,4) if comparable and reach else None,
                            'status':'DIRECTIONAL' if comparable else 'MIXED_READ_AGES' if complete else 'INCOMPLETE_EVIDENCE',
                            'reel_results':reel_results,'causal_conclusion':None})
    return {'stage':STAGE,'posts':posts,'comparisons':comparisons,'automatic_qualification':False,
            'production_pass':False,'formal_pilot':{'distinct_posts':9,'read_age_days':7,'separate':True,
            'baseline_pass':False},'workflow':[
            {'stage':'Qualification','outcome':'DIRECTIONAL / UNSCORED','action':'Build a coherent profile from first post; record matching post US reach and declare variable iterations.'},
            {'stage':'Formal pilot / first baseline','outcome':'BASELINE / UNSCORED','action':'Use the separate nine-distinct-post pilot, each read at seven days; the first nine cannot pass against themselves.'},
            {'stage':'A','outcome':'WAIT / PASS / FAIL via formal carousel evaluator','action':'Use a new declared carousel test against the frozen comparable baseline.'},
            {'stage':'B / Production','outcome':'Existing carousel-only lane decision','action':'Supply fresh ECs in the working direction; Qualification percentages never grant Production PASS.'},
            {'stage':'C1','outcome':'Declared treatment result','action':'Change one treatment in the existing story; keep carousel evidence separate.'},
            {'stage':'C2 (optional)','outcome':'Declared format result','action':'Translate existing ECs into a challenger format; do not replace their stories.'}]}
