"""VPS-owned tracking of already scheduled posts. Never schedules or publishes.

Imports preserve an exact operator design and use provider post IDs for identity.
Provider status refresh is explicit and read-only; metric age starts at actual
publication. This store never enrolls or scores a canonical qualification Test.
"""
from __future__ import annotations
import copy
import json
import urllib.error
import urllib.request
from datetime import datetime,timezone
from urllib.parse import urlparse
try:
    from . import usr_workflow as U, state as S, config_loader as C, test_design as TD
except ImportError:
    import usr_workflow as U
    try:
        import test_design as TD
    except ImportError:  # loaded by file path (tests): fall back to the sibling module
        import importlib.util as _ilu
        from pathlib import Path as _Path
        _spec = _ilu.spec_from_file_location("test_design", _Path(__file__).with_name("test_design.py"))
        TD = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(TD)
    import state as S
    import config_loader as C

KEY='reel_schedule_batches'
IMMUTABLE=('post_id','account_id','account','profile_id','ec','rv','drive_id','filename',
           'source_sha256','size','public_media_url','scheduled_for','delivery','idempotency_key')

def _utc(value):return U.stamp(U.instant(value,'UTC'))
def _account_id(value):return str(value.get('_id') or '') if isinstance(value,dict) else str(value or '')
def _safe_url(value):
    value=str(value or '').strip();p=urlparse(value)
    if not value:return None
    if p.scheme not in {'http','https'} or not p.netloc or p.username or p.password:raise ValueError('invalid public media/post URL')
    return value

def _validate(payload):
    if not isinstance(payload,dict) or not payload.get('batch_id') or not isinstance(payload.get('posts'),list):
        raise ValueError('batch identity and post list are required')
    if payload.get('standard_qualification_matrix') is not False or not payload.get('design') or not payload.get('authorization'):
        raise ValueError('preserve the explicit operator design and nonstandard matrix declaration')
    rows=[];seen=set();assets=set()
    for raw in payload['posts']:
        if any(raw.get(k) in (None,'') for k in IMMUTABLE):raise ValueError('missing scheduled-post identity, source or mapping')
        if raw['post_id'] in seen or raw['drive_id'] in assets:raise ValueError('duplicate provider post or source file')
        if raw['rv'] not in (1,2,3) or not isinstance(raw['rv'],int):raise ValueError('invalid RV identity')
        if len(raw['source_sha256'])!=64 or any(c not in '0123456789abcdef' for c in raw['source_sha256']):raise ValueError('invalid source media hash')
        seen.add(raw['post_id']);assets.add(raw['drive_id'])
        row=copy.deepcopy(raw);row['scheduled_for']=_utc(raw['scheduled_for']);row['public_media_url']=_safe_url(raw['public_media_url'])
        if raw.get('status') != 'scheduled' or raw.get('published_at') or raw.get('post_url'):
            raise ValueError('this import is scheduled evidence, not actual publication')
        row.update(provider_status='scheduled',published_at=None,post_url=None,performance={},usr=None,
                   evidence_status='UNSCORED',history=[],imported_at=U.stamp())
        rows.append(row)
    expected=(payload.get('validation') or {}).get('files')
    if expected is not None and len(rows)!=expected:raise ValueError('post count differs from approved ledger')
    return rows

def import_batch(payload):
    rows=_validate(payload)
    metadata={k:copy.deepcopy(v) for k,v in payload.items() if k!='posts'}
    metadata_digest=U.digest(metadata)
    with U.transaction() as data:
        batches=data.setdefault(KEY,[])
        old=next((b for b in batches if b['batch_id']==payload['batch_id']),None)
        if old and old['metadata_digest']!=metadata_digest:raise U.Conflict('existing batch design differs; inspect before changing it')
        globally={p['post_id']:(b,p) for b in batches for p in b['posts']}
        additions=[]
        for row in rows:
            prior=globally.get(row['post_id'])
            if prior:
                batch,post=prior
                if batch['batch_id']!=payload['batch_id'] or any(post.get(k)!=row.get(k) for k in IMMUTABLE):
                    raise U.Conflict('provider post mapping conflicts with existing tracking: '+row['post_id'])
                continue
            additions.append(row)
        if old is None:
            old={**metadata,'metadata_digest':metadata_digest,'created_at':U.stamp(),'posts':[],'revision':0,
                 'provider_checked_at':payload.get('provider_verified_at'),'task_status':'SCHEDULED_AWAITING_PUBLICATION'}
            batches.append(old)
        if additions:old['posts'].extend(additions);old['revision']+=1
        return {'batch_id':old['batch_id'],'added':len(additions),'already_tracked':len(rows)-len(additions),'total':len(old['posts'])}

def reconcile(batch_id, provider_posts, *, checked_at=None):
    """Save one provider observation without substituting scheduled time for publication."""
    checked_at=checked_at or U.stamp()
    by_id={p.get('_id'):p for p in provider_posts}
    with U.transaction() as data:
        batch=next((b for b in data.get(KEY,[]) if b['batch_id']==batch_id),None)
        if batch is None:raise ValueError('scheduled batch not found')
        changes=[]
        for row in batch['posts']:
            raw=by_id.get(row['post_id'])
            if raw is None:
                row['last_check_status']='MISSING_PROVIDER_RECORD';continue
            platforms=[p for p in raw.get('platforms',[]) if p.get('platform')=='instagram' and _account_id(p.get('accountId'))==row['account_id']]
            if len(platforms)!=1:raise U.Conflict('provider account mapping changed; no refresh applied')
            p=platforms[0]
            scheduled=_utc(raw.get('scheduledFor')) if raw.get('scheduledFor') else row['scheduled_for']
            status=str(raw.get('status') or p.get('status') or 'unknown')
            actual=raw.get('publishedAt') or p.get('publishedAt')
            actual=_utc(actual) if actual and status=='published' else None
            url=_safe_url(p.get('platformPostUrl') or raw.get('platformPostUrl')) if status=='published' else None
            update={'provider_status':status,'provider_scheduled_for':scheduled,'published_at':actual,
                    'post_url':url,'platform_post_id':p.get('platformPostId'),
                    'last_check_status':'SCHEDULE_CHANGED' if scheduled!=row['scheduled_for'] else 'MATCHED'}
            # An incomplete later provider response cannot erase verified publication.
            if row.get('published_at') and not actual:update['published_at']=row['published_at'];update['post_url']=url or row.get('post_url')
            if any(row.get(k)!=v for k,v in update.items()):
                row['history'].append({'checked_at':checked_at,**update});row.update(update);changes.append(row['post_id'])
        batch['provider_checked_at']=checked_at;batch['revision']+=1
        statuses=[p['provider_status'] for p in batch['posts']]
        batch['task_status']='PUBLICATION_REVIEW' if any(s in {'failed','error','cancelled'} for s in statuses) else 'PUBLISHED_AWAITING_VALID_READS' if all(s=='published' for s in statuses) else 'SCHEDULED_AWAITING_PUBLICATION'
        result={'batch_id':batch_id,'checked':len(batch['posts']),'changed':len(changes),'task_status':batch['task_status']}
    freeze_test_publication_clocks(batch_id)
    return result

def _provider_get(path):
    token=C.key('ZERNIO_API_KEY').strip().strip('"').strip("'")
    if not token:raise ValueError('existing Zernio API key is not configured on this host')
    req=urllib.request.Request('https://zernio.com/api/v1'+path,headers={'Authorization':'Bearer '+token,'User-Agent':'Mozilla/5.0'})
    try:
        with urllib.request.urlopen(req,timeout=30) as r:return json.load(r)
    except urllib.error.HTTPError as exc:raise ValueError('Zernio read failed: HTTP '+str(exc.code)) from None

def refresh(batch_id):
    wanted={p['post_id'] for b in U.read().get(KEY,[]) if b['batch_id']==batch_id for p in b['posts']}
    if not wanted:raise ValueError('scheduled batch not found')
    posts=[];page=1
    while True:
        data=_provider_get('/posts?limit=100&page='+str(page))
        posts.extend(p for p in data.get('posts',[]) if p.get('_id') in wanted)
        if page>=int((data.get('pagination') or {}).get('pages') or 1):break
        page+=1
    return reconcile(batch_id,posts)

def view(profile_id=None):
    batches=[];now=datetime.now(timezone.utc)
    for stored in U.read().get(KEY,[]):
        batch=copy.deepcopy(stored);posts=[]
        for row in batch['posts']:
            if profile_id and row['profile_id']!=profile_id:continue
            row['age_hours']=round((now-U.instant(row['published_at'])).total_seconds()/3600,4) if row.get('published_at') else None
            cache=S.get_my_reels(row['profile_id'])
            metric=next((r for r in cache.get('reels',[]) if r.get('id')==row['post_id'] or row.get('post_url') and r.get('url','').rstrip('/')==row['post_url'].rstrip('/')),None)
            if metric and row.get('published_at'):
                row['performance']=copy.deepcopy(metric.get('metrics') or {})
            row['evidence_status']='UNSCORED';row['usr']=None
            row['binding_status']='CUSTOM_QUALIFICATION_TEST_LINKED' if row.get('test_id') else 'TRACKING_ONLY_NO_CANONICAL_TEST_BINDING'
            posts.append(row)
        if not posts:continue
        batch['posts']=sorted(posts,key=lambda p:(p['scheduled_for'],p['account']))
        batch['counts']={s:sum(p['provider_status']==s for p in posts) for s in {p['provider_status'] for p in posts}}
        batch['total']=len(posts);batch['published_with_actual_time']=sum(bool(p.get('published_at')) for p in posts)
        batches.append(batch)
    return {'batches':batches,'total':sum(b['total'] for b in batches),'automatic_collection':False,
            'provider_status_refresh':'explicit_on_demand','qualification_pass':False,
            'actual_publication_controls_metric_age':True}


def qualification_test_view(camp):
    """Exact scheduled membership; scheduled time is never a measurement clock."""
    declaration=camp.get('qualification_schedule') or {}
    batch=next((b for b in view()['batches'] if b['batch_id']==declaration.get('batch_id')),None)
    if not batch:return {'posts':[],'total':0,'status':'UNSCORED_MISSING_LEDGER','first_published_at':None}
    wanted=set(declaration.get('post_ids') or [])
    posts=[p for p in batch['posts'] if p['post_id'] in wanted and p['profile_id']==camp['profile_id']]
    actual=[p['published_at'] for p in posts if p.get('published_at')]
    frozen=declaration.get('first_published_at')
    first=frozen or (min(actual,key=U.instant) if actual else None)
    conflict=bool(frozen and actual and min(map(U.instant,actual))<U.instant(frozen))
    return {'batch_id':batch['batch_id'],'design':batch['design'],'standard_qualification_matrix':False,
            'posts':posts,'total':len(posts),'scheduled':sum(p['provider_status']=='scheduled' for p in posts),
            'published':sum(p['provider_status']=='published' for p in posts),
            'first_published_at':first,'clock_conflict':conflict,
            'status':'CLOCK_REVIEW' if conflict else 'PRELAUNCH_SCHEDULED' if not first else 'PUBLISHED_AWAITING_VALID_READS',
            'read_age_policy':declaration.get('read_age_policy'),'automatic_qualification':False,
            'unique_ec':len({p['ec'] for p in posts}),
            'rv_counts':{str(rv):sum(p['rv']==rv for p in posts) for rv in (1,2,3)}}


def freeze_test_publication_clocks(batch_id):
    for camp in S.get_campaigns():
        if camp.get('archived'):continue
        declaration=camp.get('qualification_schedule') or {}
        if declaration.get('batch_id')!=batch_id:continue
        tracking=qualification_test_view(camp)
        if tracking.get('first_published_at') and not declaration.get('first_published_at'):
            declaration=copy.deepcopy(declaration)
            declaration['first_published_at']=tracking['first_published_at']
            declaration['clock_started_from']='verified provider actual publication, not scheduled time'
            S.upsert_campaign({**camp,'qualification_schedule':declaration,'updated':U.stamp()})


READ_DECISIONS=('QUALIFY','REPLACE','V2')
# Per-Reel numbers a read can carry (Zernio or typed in from Instagram Insights) and the audience splits (percent per bucket).
READ_COUNTS=('views','reach','profile_visits','link_clicks','follows','likes','comments','shares','saves','replays',
             'non_follower_reach')  # replays from Zernio; non-follower reach typed from Insights (owner 2026-10-19)
READ_SPLITS=('geo','age','gender')
READ_PCTS=('three_second_watch_pct','skip_pct')      # Stage A attention (Insights retention); percent 0-100
READ_EXTRA=('avg_watch_seconds','read_age_hours')
READ_MEDIA=('thumbnail_url','media_url')             # Zernio's thumbnail and video file, so each row plays its Reel
PRODUCTION_READ_AGE_HOURS=72                        # v178: Production keeps its 72 h read (72-96 h band, production_health); only Qualification / Stage A tests moved to 48 h
READ_AGE_HOURS=48                                   # equal-age read: Zernio numbers freeze when a Reel turns 48 hours old (owner 2026-10-26: "i think 48 hours are enough tbh" (was 72))
# Per stage: fields Zernio fills (auto), fields the owner reads from Instagram Insights (manual), ids Codex sets.
STAGE_FIELDS={'account_qualification':{'auto':('views','reach'),'manual':('us_pct',),'ids':()}}
# Owner 2026-10-19: skip <= 40% IS the retention check (3-second watch = 100 - skip), so 3-second watch is not typed.
LATER_FIELDS={'auto':('views','reach','skip_pct'),'manual':('us_pct','profile_visits'),'ids':('ec_id','rv_id')}
READ_IDS=('rv_id','ec_id')                            # Reel variant / Execution Concept ids for Stage A and later
# The owner's call per stage. Qualification: qualify, one US-signal V2, or replace. Later stages: pass or below target.
STAGE_DECISIONS={'account_qualification':('QUALIFY','V2','REPLACE'),
                 # v180 (owner 2026-10-26): PVR is not a Stage A KPI, so A_PASS_PENDING_PVR is retired (old records still read)
                 'stage_a':('PASS','FAIL'),'usr_repair':('PASS','FAIL')}
OTHER_DECISIONS=('PASS','FAIL')
STAGE_PASS={'stage_a':('A_PASS','PRODUCE_FRESH_ECS'),'usr_repair':('A_PASS','PRODUCE_FRESH_ECS'),
            'pvr_repair':('A_PASS','PRODUCE_FRESH_ECS'),'stage_b':('B_PASS','PRODUCE_FRESH_ECS'),
            'c1':('KEEP_TREATMENT_VARIANT','PRODUCE_FRESH_ECS'),'c2':('FORMAT_PASS','PRODUCE_FRESH_ECS'),
            'production':('PRODUCTION_ACTIVE','PRODUCE_FRESH_ECS')}
US_KEYS=('us','usa','united states','united states of america')
# Owner override 2026-10-13: qualify at organic US >= 30% (the playbook's Macro 3 default is 40%). A read's own policy wins.
# v180 (Vincent 2026-10-26 12:23 ICT: "reach in qualification doesn't matter as long as it's not under 100 views"):
# no combined-reach floor; a Reel counts only with >= min_views views (under it = LOW_VIEWS, out of the sample and the USR).
QUALIFICATION_POLICY={'usr_target':30.0,'min_views':100.0,'sample_size':9,'basis':'owner override 2026-10-13 (playbook 40%)'}
STAGE_REACH_FLOOR=3000.0   # Stage A and later keep their own 3,000 combined reach (iterative_ofm.RULES); display only here


def _low_views(camp,r):
    """v180: a posted qualification Reel under QUALIFICATION_POLICY min_views (100) views is LOW_VIEWS and does not count."""
    if (camp or {}).get('ofm_stage')!='account_qualification':return False
    v=_num(r.get('views'))
    return v is not None and v<QUALIFICATION_POLICY['min_views']


def _num(value):
    try:return None if value is None or value=='' else float(value)
    except (TypeError,ValueError):return None


def _hours_since(ts):
    try:return (datetime.now(timezone.utc)-datetime.fromisoformat(str(ts).replace('Z','+00:00'))).total_seconds()/3600
    except (TypeError,ValueError):return None


def stage_fields(camp):
    return STAGE_FIELDS.get(camp.get('ofm_stage'),LATER_FIELDS)


def _geo_threshold():
    """Owner 2026-10-19: Instagram hides a Reel's audience geography under some reach; below that, organic US is
    'not measurable' (never 0, never a fill-in reminder). Unset (None) = every missing US% is still asked for."""
    try:return _num(C.get('next_test.geo_reach_threshold',None))
    except Exception:return None


def _not_measurable(r):
    thr=_geo_threshold()
    return thr is not None and _num(r.get('us_pct')) is None and _num(r.get('reach')) is not None and _num(r.get('reach'))<thr


def _posted(r):
    """v174 (2026-10-25): a Reel counts as posted once it has a publication time, a Reel link or typed numbers.
    A scheduled row (pre-assigned before publication) is not a posted Reel and is never counted as one."""
    return bool(r.get('published_at') or r.get('reel_url') or _num(r.get('reach')) is not None or _num(r.get('views')) is not None)


def read_age_for(camp):
    """v178: the equal-age read for this test: 72 h for Production records, READ_AGE_HOURS (48 h) for every other test."""
    return PRODUCTION_READ_AGE_HOURS if (camp or {}).get('ofm_stage')=='production' else READ_AGE_HOURS


def _needs(camp,live):
    """What each live Reel still needs for this test's stage. A Reel is 'planned' until it publishes, 'collecting' while
    Zernio polls it (under READ_AGE_HOURS, 48 h), then 'due': its manual fields (organic US, profile visits, 3-second watch) are
    the owner's to fill from Insights; 'complete' once nothing is missing."""
    f=stage_fields(camp);rows=[];due=[];upcoming=[];auto_late=[];ids=[];ra=read_age_for(camp)
    for r in live:
        age=_hours_since(r.get('published_at'))
        auto=[k for k in f['auto'] if _num(r.get(k)) is None]
        manual=[k for k in f['manual'] if _num(r.get(k)) is None and not (k=='us_pct' and (_not_measurable(r) or _low_views(camp,r)))]
        idm=[k for k in f['ids'] if not r.get(k)]
        typed=_num(r.get('reach')) is not None or _num(r.get('views')) is not None  # typed-in numbers count as read
        if not (r.get('published_at') or r.get('reel_url')) and not typed:state='planned'
        elif r.get('post_id') and not r.get('locked_at') and age is not None and age<ra:state='collecting'
        elif auto or manual or idm:state='due'
        else:state='complete'
        rows.append({'n':r.get('n'),'state':state,'auto':auto,'manual':manual,'ids':idm,
                     'age_hours':round(age,1) if age is not None else None})
        if manual:(due if state=='due' else upcoming).append({'n':r.get('n'),'fields':manual})
        if auto and state=='due' and (age is None or age>=24):auto_late.append({'n':r.get('n'),'fields':auto})
        if idm:ids.append({'n':r.get('n'),'fields':idm})
    return {'stage_fields':{k:list(v) for k,v in f.items()},'row_needs':rows,'due_manual':due,'upcoming_manual':upcoming,
            'auto_missing':auto_late,'ids_missing':ids,
            'equal_age':bool(live) and all(r.get('locked_at') or not r.get('post_id') for r in live)}


def creative_signals(rows):
    """Playbook creative signals over the Reels that have both counts (raw numerator and denominator kept):
    sends (Instagram shares) and saves per 1,000 reached, replays per 1,000 reached, non-follower reach share.
    Targets: sends > 5, saves > 10 per 1,000; non-follower share >= 60%. Diagnostic only; never a gate."""
    def ratio(key,per,target,cmp):
        use=[r for r in rows if _num(r.get(key)) is not None and _num(r.get('reach'))]
        if not use:return {'value':None,'numerator':None,'denominator':None,'reels':0,'target':target}
        num=sum(_num(r[key]) for r in use);den=sum(_num(r['reach']) for r in use)
        val=round(num/den*per,2)
        return {'value':val,'numerator':num,'denominator':den,'reels':len(use),'target':target,
                'meets':(val>target) if cmp=='gt' else (val>=target)}
    return {'sends_per_1000':ratio('shares',1000,5.0,'gt'),'saves_per_1000':ratio('saves',1000,10.0,'gt'),
            'replays_per_1000':{**ratio('replays',1000,0.0,'gt'),'target':None,'meets':None},  # no playbook target
            'non_follower_share_pct':ratio('non_follower_reach',100,60.0,'ge')}


def read_summary(camp):
    """Score an explicit qualification read (owner 2026-10-14). Zernio gives publication, views and reach; organic-US %
    is entered by hand from Instagram Insights. USR = sum(reach x US%) / sum(reach) over rows that have both; the
    combined reach counts every row with reach. Rows without reach (not yet matched to a post) are not scored.
    v180 (owner 2026-10-26): Qualification has no reach floor; a Reel under 100 views is LOW_VIEWS and is left out of the
    counted sample and the USR. Stage A and later are unchanged here (their reach floor is iterative_ofm's)."""
    read=camp.get('qualification_read') or {}
    if not read:return None
    rows=read.get('rows') or [];policy=read.get('policy') or {}
    P=QUALIFICATION_POLICY
    target=_num(policy.get('usr_target'));target=P['usr_target'] if target is None else target
    q=camp.get('ofm_stage')=='account_qualification'
    floor=_num(policy.get('reach_floor'));floor=STAGE_REACH_FLOOR if floor is None else floor
    if q:floor=None   # v180: no combined-reach floor in Qualification (a stored policy floor is ignored)
    min_views=P['min_views'] if q else None
    size=int(_num(policy.get('sample_size')) or TD.reels(camp,P['sample_size']))  # the test's own design, else legacy nine
    live=[r for r in rows if r.get('status')!='removed']  # a Reel removed from Instagram can never be a valid sample Reel
    scheduled=[r for r in live if not _posted(r)]  # v174: scheduled, not published yet - never counted as posted
    with_reach=[r for r in live if _num(r.get('reach')) is not None]
    low=[r for r in live if _low_views(camp,r)]
    counting=[r for r in live if _posted(r) and r not in low]   # Qualification: posted Reels with >= 100 views (or views unread)
    scored=[r for r in with_reach if _num(r.get('us_pct')) is not None and r not in low]
    combined=sum(_num(r['reach']) for r in with_reach)
    totals={k:(sum(_num(r[k]) for r in live if _num(r.get(k)) is not None)
               if any(_num(r.get(k)) is not None for r in live) else None) for k in READ_COUNTS}
    pv=[r for r in live if _num(r.get('profile_visits')) is not None and _num(r.get('reach'))]
    lc=[r for r in live if _num(r.get('link_clicks')) is not None and _num(r.get('profile_visits'))]
    pvr=round(sum(_num(r['profile_visits']) for r in pv)/sum(_num(r['reach']) for r in pv)*100,2) if pv else None
    signals=creative_signals(live)
    lcr=round(sum(_num(r['link_clicks']) for r in lc)/sum(_num(r['profile_visits']) for r in lc)*100,2) if lc else None
    den=sum(_num(r['reach']) for r in scored)
    num=sum(_num(r['reach'])*_num(r['us_pct'])/100 for r in scored)
    published=sorted(str(r['published_at']) for r in rows if r.get('published_at'))
    decision=(read.get('decision') or {})
    ov=read.get('override') or {}
    usr_calc=round(num/den*100,2) if den else None
    ov_usr,ov_reach,ov_pvr=_num(ov.get('usr')),_num(ov.get('combined_reach')),_num(ov.get('pvr'))
    return {'usr':ov_usr if ov_usr is not None else usr_calc,'usr_computed':usr_calc,'usr_numerator':round(num,2),'usr_denominator':round(den,2),
            'combined_reach':ov_reach if ov_reach is not None else round(combined,2),'reach_computed':round(combined,2),
            'override':({'usr':ov_usr,'combined_reach':ov_reach,'pvr':ov_pvr,'basis':ov.get('basis'),'at':ov.get('at')} if ov else None),'rows':len(rows),'rows_with_reach':len(with_reach),'rows_scored':len(scored),
            'missing_us':[r.get('n') for r in live if _posted(r) and _num(r.get('us_pct')) is None and not _not_measurable(r) and r not in low],
            'low_views':[r.get('n') for r in low],'min_views':min_views,
            'counting_reels':(len([r for r in counting if _num(r.get('views')) is not None]) if q else None),
            'missing_views':([r.get('n') for r in counting if _num(r.get('views')) is None] if q else []),
            'not_measurable_us':[r.get('n') for r in live if _not_measurable(r)],
            'missing_reach':[r.get('n') for r in live if _posted(r) and _num(r.get('reach')) is None],
            'scheduled':[r.get('n') for r in scheduled],'rows_posted':len(live)-len(scheduled),
            'removed':[r.get('n') for r in rows if r.get('status')=='removed'],
            **_needs(camp,live),
            'rows_absent':max(0,size-len(rows)),
            'unmapped_readings':len(read.get('unmapped_readings') or []),
            'first_published_at':published[0] if published else None,
            'signals':signals,
            'usr_target':target,'reach_floor':floor,'sample_size':size,
            'decision':decision.get('value'),'decision_basis':decision.get('basis'),'decision_at':decision.get('at'),
            'recorded_at':read.get('recorded_at'),'source':read.get('source'),
            'totals':totals,'pvr':ov_pvr if ov_pvr is not None else pvr,'pvr_computed':pvr,'pvr_reels':len(pv),
            'link_click_rate':lcr,'link_click_reels':len(lc)}


def _override_note(ov):
    bits=[x for x in ((f"organic US {ov['usr']:g}%" if ov.get('usr') is not None else ''),
                      (f"combined reach {ov['combined_reach']:,.0f}" if ov.get('combined_reach') is not None else ''),
                      (f"PVR {ov['pvr']:g}%" if ov.get('pvr') is not None else '')) if x]
    return (' Owner-edited: '+', '.join(bits)+(f" ({ov['basis']})" if ov.get('basis') else '')+'.') if bits else ''


def _read_decision(camp,s):
    """Gate from a structured read: an owner decision wins; otherwise score the complete sample."""
    ov=s.get('override') or {}
    usr_ov,reach_ov=ov.get('usr') is not None,ov.get('combined_reach') is not None  # owner-edited numbers stand for the sample
    complete=s['rows_scored']>=s['sample_size'] or usr_ov
    q=s.get('min_views') is not None   # v180: qualification read: no reach floor, LOW_VIEWS Reels do not count
    reach_ok=True if q or s.get('reach_floor') is None else s['combined_reach']>=s['reach_floor']
    measured=complete and reach_ok and s['usr'] is not None and s['usr']>=s['usr_target']
    missing=[]
    nums=lambda ns:', '.join(f"#{n}" for n in ns)
    need_reach=bool(s['missing_reach']) and not reach_ov
    need_us=not usr_ov and bool(s['missing_us'] or s['rows_absent'] or s['unmapped_readings'])
    if need_reach:missing.append(f"reach for Reels {nums(s['missing_reach'])} (Zernio)")
    low=s.get('low_views') or [];mv=s.get('missing_views') or []
    if q and mv:missing.append(f"views for Reels {nums(mv)} (Zernio)")
    # v180: Reels that can still count = counted with >= 100 views + views unread + scheduled + not yet in the read
    could_count=(s.get('counting_reels') or 0)+len(mv)+len(s.get('scheduled') or [])+s['rows_absent'] if q else None
    too_few=bool(q and not usr_ov and could_count<s['sample_size'])
    sched=s.get('scheduled') or []
    if sched:missing.append(f"Reels {nums(sched)} scheduled, not posted yet ({s.get('rows_posted',0)} of {s['sample_size']} posted)")
    if not usr_ov:
        if s['rows_absent']:missing.append(f"{s['rows_absent']} of {s['sample_size']} Reels not in the read yet")
        if s['unmapped_readings']:missing.append(f"{s['unmapped_readings']} owner readings not yet tied to a post")
        if s['missing_us']:missing.append(f"organic-US % for Reels {nums(s['missing_us'])} (Insights, by hand)")
        if s['removed']:missing.append(f"Reels {nums(s['removed'])} removed from Instagram: "
                                       f"{s['sample_size']-len(s['removed'])} of {s['sample_size']} valid Reels at most")
    if complete and not reach_ok:missing.append(f"combined reach {s['combined_reach']:,.0f} of {s['reach_floor']:,.0f}")
    if too_few:missing.append(f"{s['sample_size']-could_count} more Reel{'s' if s['sample_size']-could_count!=1 else ''} with 100+ views "
                              f"(Reels {nums(low)} under 100 views: LOW_VIEWS, not counted)" if low else
                              f"{s['sample_size']-could_count} more Reels with 100+ views")
    # Owner 2026-10-25 (guide): decide READ_AGE_HOURS (48 h since 2026-10-26) after the actual LAST Reel, and only the owner qualifies.
    pubs=[r.get('published_at') for r in ((camp.get('qualification_read') or {}).get('rows') or [])
          if r.get('status')!='removed' and r.get('published_at')]
    ages=[a for a in (_hours_since(p) for p in pubs) if a is not None]
    last_age=min(ages) if ages else None
    aged=bool(ages) and not s['rows_absent'] and not sched and last_age>=READ_AGE_HOURS  # v174: the LAST Reel must be posted
    if complete and reach_ok and not aged and not usr_ov:
        missing.append(f'the {READ_AGE_HOURS}-hour read after the last Reel'+(f' (it is {last_age:.0f} h old)' if last_age is not None else ''))
    dec=s['decision']
    if dec=='QUALIFY':
        gate,result,action='PASS','QUALIFIED' if measured else 'QUALIFIED_BY_OWNER','ASSIGN_TESTER_ROLE'
    elif dec=='REPLACE':
        gate,result,action='BELOW_TARGET','REPLACE','REPLACE_ACCOUNT'
    elif dec=='V2':
        gate,result,action='BELOW_TARGET','V1_BELOW_TARGET','RUN_US_SIGNAL_V2'
    elif too_few:
        # v180 (owner 2026-10-26): too few Reels with 100+ views can count: post more or review the account (never wait for reach)
        gate,result,action='WAIT',None,'POST_MORE_OR_REVIEW_ACCOUNT'
    elif complete and reach_ok and not aged and not usr_ov:
        gate,result,action='WAIT',None,'AWAIT_READ_AGE'
    elif complete and reach_ok and measured:  # passing read: the owner records QUALIFY (never automatic)
        gate,result,action='OWNER_REVIEW_REQUIRED','QUALIFY_READY','OWNER_REVIEW_REQUIRED'
    elif complete and reach_ok:
        gate='PASS' if measured else 'BELOW_TARGET'
        result='QUALIFIED' if measured else 'V1_BELOW_TARGET'
        action=('ASSIGN_TESTER_ROLE' if measured else
                'OWNER_REVIEW_REQUIRED' if TD.of(camp) else 'RUN_US_SIGNAL_V2_OR_REPLACE')  # designed tests: owner decides, no automatic replacement
    else:
        gate,result='WAIT',None
        if not q and not need_reach and not sched and not s['rows_absent'] and not reach_ov and s['combined_reach']<s['reach_floor']:
            action='AWAIT_REACH'  # v179b: every Reel posted with its reach and still under the floor: US% cannot change it
        elif need_reach or need_us or (q and mv):action='ENTER_MISSING_READINGS'
        elif sched:action='AWAIT_READ_AGE'  # v174: scheduled Reels still to publish; the read is READ_AGE_HOURS after the last one
        elif s['removed'] and not usr_ov:action='DECIDE_SHORT_SAMPLE'  # everything else is read; the owner decides on the short sample
        else:action='POST_MORE_OR_REVIEW_ACCOUNT' if q else 'AWAIT_REACH'
    if q:
        reason=(f"Read {s['rows_scored']}/{s['sample_size']} Reels scored (each needs 100+ views to count"
                +(f"; Reels {nums(low)} under 100 views are LOW_VIEWS, not counted" if low else '')+"): organic US "
                +(f"{s['usr']:.1f}%" if s['usr'] is not None else 'not scored')
                +f" (target {s['usr_target']:g}%), combined reach {s['combined_reach']:,.0f} (evidence; no reach floor in Qualification)."
                +(f" Only {could_count} of {s['sample_size']} Reels can count: post more Reels or review the account." if too_few else ''))
    else:
        reason=(f"Read {s['rows_scored']}/{s['sample_size']} Reels scored: organic US "
            +(f"{s['usr']:.1f}%" if s['usr'] is not None else 'not scored')
            +f" (target {s['usr_target']:g}%), combined reach {s['combined_reach']:,.0f} (floor {s['reach_floor']:,.0f}).")
    reason=(reason
            +(f" Owner decision: {dec}." if dec else '')+_override_note(ov))
    return {'schema_version':'operator-qualification-read.v1','stage':'account_qualification',
            'gate_status':gate,'evidence_result':result,'evidence_status':'SCORED' if gate!='WAIT' else 'UNSCORED',
            'next_action':action,'reason':reason,'missing':missing,
            'measurements':{'usr':s['usr'],'usr_numerator':s['usr_numerator'],'usr_denominator':s['usr_denominator'],
                            'combined_reach':s['combined_reach'],'reels':s['rows_with_reach'],'scored_reels':s['rows_scored'],
                            'published_posts':s['rows_with_reach'],'first_published_at':s['first_published_at'],
                            'low_views':low,'counting_reels':s.get('counting_reels')},
            'required':({'usr':s['usr_target'],'min_views_per_reel':s['min_views'],'reels':s['sample_size']} if q else
                        {'usr':s['usr_target'],'combined_reach':s['reach_floor'],'reels':s['sample_size']}),
            'read':s,'permitted_actions':[action],'prohibited_actions':['AUTO_CANONICAL_QUALIFY','PRODUCTION_PASS'],
            'protected_production':False}


def save_read(test_id,payload,*,expected_campaign=None):
    """Store one structured qualification read on its Test (POST /api/qualification-read). Replaces the current read;
    the previous one is kept in qualification_read_history. Returns the new gate decision."""
    camp=_current_test(test_id,expected_campaign)
    if not isinstance(payload,dict):raise ValueError('read must be an object')
    rows_in=payload.get('rows') or []
    if not isinstance(rows_in,list) or len(rows_in)>40:raise ValueError('rows must be a list of at most 40 Reels')
    _validate_read_accounts(camp,rows_in)
    rows=[]
    for i,r in enumerate(rows_in,1):
        if not isinstance(r,dict):raise ValueError(f'row {i} must be an object')
        row={'n':int(_num(r.get('n')) or i)}
        for k in ('post_id','reel_url','published_at','mapping','note','zernio_account_id','zernio_updated_at',
                  'scheduled_for','locked_at','caption','desire')+READ_IDS:
            if r.get(k) not in (None,''):row[k]=str(r[k])[:300]
        for k in READ_MEDIA:
            if str(r.get(k) or '').startswith('https://'):row[k]=str(r[k])[:1500]
        for k in READ_PCTS+READ_EXTRA:
            v=_num(r.get(k))
            if v is None:continue
            if v<0 or (k in READ_PCTS and v>100):raise ValueError(f'Reel #{row["n"]}: {k.replace("_"," ")} is out of range')
            row[k]=v
        if r.get('status') not in (None,''):
            if r['status']!='removed':raise ValueError(f'Reel #{row["n"]}: status can only be "removed"')
            row['status']='removed'
        for k in READ_COUNTS:
            v=_num(r.get(k))
            if v is not None:
                if v<0:raise ValueError(f'Reel #{row["n"]}: {k.replace("_"," ")} must be 0 or more')
                row[k]=v
        us=_num(r.get('us_pct'))
        if us is not None:
            if not 0<=us<=100:raise ValueError(f'Reel #{row["n"]}: US % must be between 0 and 100')
            row['us_pct']=us
        for k in READ_SPLITS:
            if not isinstance(r.get(k),dict):continue
            split={}
            for b,v in list(r[k].items())[:16]:
                v=_num(v)
                if v is None or not str(b).strip():continue
                if not 0<=v<=100:raise ValueError(f'Reel #{row["n"]}: {dict(geo="country",age="age",gender="gender")[k]} "{b}" must be between 0 and 100')
                split[str(b).strip()[:40]]=v
            if split:row[k]=split
        if 'us_pct' not in row:  # the US share of the Insights "top countries" split is the organic-US reading
            us=next((v for b,v in (row.get('geo') or {}).items() if b.lower() in US_KEYS),None)
            if us is not None:row['us_pct']=us
        if any(x['n']==row['n'] for x in rows):raise ValueError(f"Reel #{row['n']} appears twice")
        rows.append(row)
    pol=payload.get('policy') or {};policy={}
    for k,lo,hi in (('usr_target',0,100),('reach_floor',0,10_000_000),('sample_size',1,40)):
        v=_num(pol.get(k))
        if v is not None:
            if not lo<=v<=hi:raise ValueError(f'policy.{k} is out of range')
            policy[k]=int(v) if k=='sample_size' else v
    if pol.get('basis'):policy['basis']=str(pol['basis'])[:300]
    dec=payload.get('decision') or {};decision=None
    if dec.get('value'):
        val=str(dec['value']).upper()
        allowed=STAGE_DECISIONS.get(camp.get('ofm_stage'),OTHER_DECISIONS)
        if val not in allowed:raise ValueError('decision must be '+', '.join(allowed))
        decision={'value':val,'by':str(dec.get('by') or 'owner')[:60],'at':str(dec.get('at') or U.stamp())[:40],
                  'basis':str(dec.get('basis') or '')[:500]}
    unmapped=[x for x in (payload.get('unmapped_readings') or []) if isinstance(x,dict) and len(json.dumps(x))<4000][:40]
    ovp=payload.get('override') or {};override={}
    for k,hi,name in (('usr',100,'organic US %'),('combined_reach',1e9,'combined reach'),('pvr',100,'PVR %')):
        v=_num(ovp.get(k))
        if v is None:continue
        if not 0<=v<=hi:raise ValueError(f'edited {name} is out of range')
        override[k]=v
    if override:override.update(basis=str(ovp.get('basis') or '').strip()[:300],by=str(ovp.get('by') or 'owner')[:60],
                                at=str(ovp.get('at') or U.stamp())[:40])
    prev=camp.get('qualification_read') or {}
    read={'version':int(prev.get('version') or 0)+1,'recorded_at':U.stamp(),'source':str(payload.get('source') or 'manual')[:300],
          'rows':rows,'policy':policy,'decision':decision,'unmapped_readings':unmapped,'override':override or None}
    history=list(camp.get('qualification_read_history') or [])
    if prev:history.append(prev)
    # Provider reads happen outside this lock. Recheck before the atomic write so an
    # archive/account change (or a newer owner reading) cannot accept stale rows.
    with S.campaigns_lock():
        _current_test(test_id,camp)
        S.upsert_campaign({**camp,'qualification_read':read,'qualification_read_history':history[-20:],'updated':U.stamp()})
    camp={**camp,'qualification_read':read}
    if camp.get('ofm_stage')=='account_qualification':return qualification_test_decision(camp)
    try:from . import funnels as F
    except ImportError:import funnels as F
    return F.evaluate_campaign(camp)


def _reel_test(test_id):
    """Manual Reel entry, edited numbers and owner decisions apply to every Reel test (any stage), not funnel tests."""
    camp=S.get_campaign(test_id)
    if not camp:raise ValueError('test not found')
    if camp.get('archived'):raise ValueError('restore this test before changing its Reel readings')
    if camp.get('evidence_domain') not in (None,'reel'):raise ValueError('only Reel tests take Reel readings')
    return camp


def _current_test(test_id,expected=None):
    camp=_reel_test(test_id)
    if expected is not None and camp!=expected:
        raise ValueError('test changed while readings were being prepared; reload before trying again')
    return camp


def _validate_read_accounts(camp,rows):
    """Provider-linked rows must belong to the declared account. Manual rows need no provider ID."""
    account_ids={str(row.get('zernio_account_id')).strip() for row in rows
                 if isinstance(row,dict) and row.get('zernio_account_id') not in (None,'')}
    if not account_ids:return
    try:from . import funnels as F
    except ImportError:import funnels as F
    expected=str((F.profile(camp.get('profile_id')) or {}).get('zernio_account_id') or '').strip()
    if not expected or account_ids!={expected}:
        raise ValueError('Reel provider account does not match this test account; no readings changed')


def set_override(test_id,override):
    """Owner-edited headline numbers for exceptions (the Tests page "Edit numbers" link): {usr, combined_reach, pvr,
    basis}, or None to go back to what the Reels add up to. Edited values are scored; the computed ones stay visible."""
    camp=_reel_test(test_id)
    payload=_read_payload(camp,copy.deepcopy((camp.get('qualification_read') or {}).get('rows') or []),'numbers edited on the Tests page')
    payload['override']=override if isinstance(override,dict) else None
    return save_read(test_id,payload,expected_campaign=camp)


def stage_inputs(camp):
    """For a Stage A or later test with a read: the evaluator inputs its Reels add up to (iterative_ofm reel_variants,
    sample and batch USR/PVR counts), with owner-edited numbers on top. None for qualification or no read."""
    read=camp.get('qualification_read') or {}
    if not read or camp.get('ofm_stage')=='account_qualification':return None
    live=[r for r in read.get('rows') or [] if r.get('status')!='removed']
    scheduled=[r for r in live if not _posted(r)]  # v174: scheduled rows are not posted Reels: not counted, not scored
    live=[r for r in live if _posted(r)]
    variants=[]
    for r in live:
        reach=_num(r.get('reach'));us=_num(r.get('us_pct'))
        v={'id':r.get('rv_id') or f"#{r.get('n')}",'execution_concept_id':r.get('ec_id') or '','views':_num(r.get('views')),
           'valid':True,  # an entered, not-removed Reel is valid data; removed Reels are left out above
           'accounts_reached':reach,'three_second_watch_pct':_num(r.get('three_second_watch_pct')),'skip_pct':_num(r.get('skip_pct')),
           'usr_numerator':round(reach*us/100,4) if reach is not None and us is not None else None,
           'usr_denominator':reach if us is not None else None,
           'pvr_numerator':_num(r.get('profile_visits')),'pvr_denominator':reach if _num(r.get('profile_visits')) is not None else None,
           'saves':_num(r.get('saves')),'sends':_num(r.get('shares')),'avg_watch_seconds':_num(r.get('avg_watch_seconds'))}
        variants.append({k:x for k,x in v.items() if x is not None})
    s=read_summary(camp) or {}
    metrics={}
    if s.get('usr_denominator'):metrics.update(usr_numerator=s['usr_numerator'],usr_denominator=s['usr_denominator'],usr_source='owner read')
    tot=s.get('totals') or {}
    if tot.get('profile_visits') is not None and s.get('pvr_computed') is not None:
        pv=[r for r in live if _num(r.get('profile_visits')) is not None and _num(r.get('reach'))]
        metrics.update(pvr_numerator=sum(_num(r['profile_visits']) for r in pv),pvr_denominator=sum(_num(r['reach']) for r in pv))
    ov=s.get('override') or {}
    # An edited batch % keeps its raw counts consistent (the evaluator rejects a % that disagrees with its counts);
    # each EC is still scored from its own Reels, so an exception on a later stage is the owner's PASS decision.
    if ov.get('usr') is not None and metrics.get('usr_denominator'):
        metrics.update(usr=ov['usr'],usr_numerator=round(ov['usr']/100*metrics['usr_denominator'],4))
    if ov.get('pvr') is not None and metrics.get('pvr_denominator'):
        metrics.update(pvr=ov['pvr'],pvr_numerator=round(ov['pvr']/100*metrics['pvr_denominator'],4))
    sample={'reels':len(live),'scheduled':len(scheduled),
            'sample_complete':len(live)>=TD.reels(camp) and all(_num(r.get('views')) is not None and _num(r.get('reach')) is not None for r in live)}
    if s.get('combined_reach') is not None:sample['combined_reach']=s['combined_reach']
    if s.get('equal_age'):sample['equal_age_complete']=True  # every Zernio Reel frozen at READ_AGE_HOURS (typed-in Reels count as read)
    return {'reel_variants':variants,'metrics':metrics,'sample':sample}


def apply_owner_decision(camp,result):
    """An owner decision on a Stage A or later test overrides the evaluator's gate (exceptions without the KPIs).
    PASS takes the stage's own pass result (Stage A: A_PASS, so Production can start from it); FAIL keeps the
    evaluator's repair path when it has one."""
    dec=((camp.get('qualification_read') or {}).get('decision') or {})
    value=dec.get('value')
    if not value or camp.get('ofm_stage')=='account_qualification' or not isinstance(result,dict):return result
    stage=camp.get('ofm_stage') or ''
    out=dict(result);note=f"Owner decision: {value}"+(f" ({dec['basis']})" if dec.get('basis') else '')+'.'
    if value in ('PASS','A_PASS_PENDING_PVR'):
        ev,act=STAGE_PASS.get(stage,('OWNER_PASS','PRODUCE_FRESH_ECS'))
        out.update(gate_status='PASS',evidence_result=ev,evidence_status='SCORED',next_action=act,permitted_actions=[act])
        if value=='A_PASS_PENDING_PVR':  # the cluster passes; PVR does not: Production starts, PVR is fixed in Stage B
            out.update(pvr_pending=True,evidence_note='A_PASS_PENDING_PVR')
            note+=' PVR is not passed: Production starts and PVR is fixed in Stage B.'
    else:
        failing=str(result.get('gate_status') or '').upper() in ('BELOW_TARGET','FAIL')
        out.update(gate_status='BELOW_TARGET',evidence_status='SCORED',
                   evidence_result=result.get('evidence_result') if failing else f'{stage.upper()}_BELOW_BY_OWNER',
                   next_action=result.get('next_action') if failing else 'OWNER_REVIEW_REQUIRED')
    out['owner_decision']={'value':value,'by':dec.get('by'),'at':dec.get('at'),'basis':dec.get('basis')}
    out['reason']=note+' '+str(result.get('reason') or '')
    return out


def _read_payload(camp,rows,via='Reels entered in the dashboard form'):
    read=camp.get('qualification_read') or {}
    P=QUALIFICATION_POLICY
    src=str(read.get('source') or 'manual')
    if via not in src:src+='; '+via
    return {'source':src,'rows':sorted(rows,key=lambda r:int(_num(r.get('n')) or 0)),
            'policy':read.get('policy') or {**{k:P[k] for k in ('usr_target','basis')},'sample_size':TD.reels(camp,P['sample_size'])},
            'decision':read.get('decision'),'unmapped_readings':read.get('unmapped_readings') or [],
            'override':read.get('override')}


def save_row(test_id,row):
    """Add or edit one Reel in a test's read (POST /api/qualification-read/row; the Tests page form). The Reel is found by
    its number n, else its post_id or reel_url; fields sent empty are cleared, fields not sent are kept. Re-scores the test."""
    camp=_reel_test(test_id)
    if not isinstance(row,dict):raise ValueError('row must be an object')
    row=dict(row);match=_num(row.pop('match_n',None))
    rows=copy.deepcopy((camp.get('qualification_read') or {}).get('rows') or [])
    n=_num(row.get('n'));idx=None
    if match is not None:idx=next((i for i,r in enumerate(rows) if r.get('n')==int(match)),None)
    if idx is None and n is not None:idx=next((i for i,r in enumerate(rows) if r.get('n')==int(n)),None)
    for k in ('post_id','reel_url'):
        if idx is None and row.get(k):idx=next((i for i,r in enumerate(rows) if r.get(k)==row[k]),None)
    merged=dict(rows[idx]) if idx is not None else {}
    for k,v in row.items():
        if v is None or v=='' or v=={}:merged.pop(k,None)
        else:merged[k]=v
    if idx is None:
        merged['n']=int(n) if n is not None else max([int(_num(r.get('n')) or 0) for r in rows]+[0])+1
        rows.append(merged)
    else:
        rows[idx]=merged
    return save_read(test_id,_read_payload(camp,rows),expected_campaign=camp)


def set_decision(test_id,value,basis=''):
    """The owner's call on a qualification test (the Tests page buttons): QUALIFY, V2 or REPLACE, or None to clear it.
    It overrides the KPI score (QUALIFY below target = QUALIFIED_BY_OWNER), so exceptions need no fake numbers."""
    camp=_reel_test(test_id)
    value=str(value or '').upper() or None
    payload=_read_payload(camp,copy.deepcopy((camp.get('qualification_read') or {}).get('rows') or []),
                          'owner decision on the Tests page' if value else 'owner decision cleared on the Tests page')
    payload['decision']={'value':value,'by':'owner','basis':str(basis or '').strip()[:500] or 'owner decision on the Tests page'} if value else None
    return save_read(test_id,payload,expected_campaign=camp)


# Zernio metric -> read field. "positive" fields come through only when Zernio has a number above 0: it reports 0 for
# profile visits / link clicks when Instagram gives none, and a fake 0 would drag PVR down.
ZERNIO_FIELDS=(('views','views',False),('reach','reach',False),('likes','likes',False),('comments','comments',False),
               ('shares','shares',False),('saves','saves',False),('follows','follows',True),
               ('profile_visits','profileViews',True),('link_clicks','websiteClicks',True),('replays','replays',False))


def zernio_row(post):
    """The fields Zernio reports for one Reel (zernio_insights post), as read-row fields. Organic US, demographics,
    3-second watch and anything Zernio lacks stay for the owner."""
    m=post.get('metrics') or {}
    row={'post_id':post.get('late_post_id') or post.get('id'),'reel_url':post.get('url'),'published_at':post.get('published_at'),
         'zernio_updated_at':m.get('lastUpdated'),'thumbnail_url':post.get('thumbnail_url'),'media_url':post.get('media_url'),
         'caption':(post.get('caption') or '')[:200]}
    for k,src,positive in ZERNIO_FIELDS:
        v=_num(m.get(src))
        if v is None or (positive and v<=0):continue
        row[k]=v
    w=_num(m.get('igReelsAvgWatchTime'))
    if w:row['avg_watch_seconds']=round(w/1000,2)  # Zernio reports milliseconds
    sk=_num(m.get('reelsSkipRate'))
    if sk is not None and 0<=sk<=100:row['skip_pct']=sk
    return {k:v for k,v in row.items() if v not in (None,'')}


def _canon(url):
    m=__import__('re').search(r'instagram\.com/(?:reel|p)/([A-Za-z0-9_-]+)',str(url or ''))
    return m.group(1) if m else None


def _post_index(posts):
    """Zernio posts by every id a row may carry: the scheduled post id, the analytics id, and the Reel's link code."""
    idx={}
    for p in posts:
        for k in (p.get('id'),p.get('late_post_id'),_canon(p.get('url'))):
            if k:idx.setdefault(str(k),p)
    return idx


def _find_post(idx,row):
    return idx.get(str(row.get('post_id') or ''))or idx.get(str(_canon(row.get('reel_url')) or '-'))


def assign_posts(test_id,profile_id,post_ids):
    """Add Zernio Reels to a test's read (the Tests page picker). A Reel already in the read (same post or link) gets
    its Zernio numbers refreshed; everything the owner typed stays. One save, one history entry."""
    camp=_reel_test(test_id)
    declared=str(camp.get('profile_id') or '').strip()
    requested=str(profile_id or declared).strip()
    if not declared or requested!=declared:
        raise ValueError('select the account declared on this test before assigning Reels')
    if not post_ids:raise ValueError('pick at least one Reel')
    import zernio_insights as Z
    cand=Z.test_candidates(declared)
    by_id=_post_index(cand['posts'])
    rows=copy.deepcopy((camp.get('qualification_read') or {}).get('rows') or [])
    added=updated=planned=0
    for ref in post_ids:
        ref=ref if isinstance(ref,dict) else {'post_id':ref}
        pid=str(ref.get('post_id') or '').strip()
        if not pid:raise ValueError('each Reel needs its Zernio post id')
        extra={k:str(ref[k])[:80] for k in READ_IDS if ref.get(k)}
        post=by_id.get(pid)
        if post:z={**zernio_row(post),'zernio_account_id':cand['account_id'],**extra}
        else:  # scheduled, not published yet: keep it as a planned row; the poll fills it once it is live
            info=_provider_get('/posts/'+pid)
            info=info.get('post') if isinstance(info.get('post'),dict) else info
            if not isinstance(info,dict) or not (info.get('_id') or info.get('id')):raise ValueError(f'Zernio has no post {pid}')
            matches=[p for p in info.get('platforms') or [] if p.get('platform')=='instagram'
                     and _account_id(p.get('accountId'))==str(cand.get('account_id') or '')]
            if len(matches)!=1:raise ValueError('scheduled Reel provider account does not match this test account')
            z={'post_id':pid,'zernio_account_id':cand['account_id'],'scheduled_for':info.get('scheduledFor'),**extra}
            planned+=1
        keys={pid,z.get('post_id'),(post or {}).get('id'),(post or {}).get('late_post_id')}-{None}
        idx=next((i for i,r in enumerate(rows) if r.get('post_id') in keys or
                  (_canon(z.get('reel_url')) and _canon(r.get('reel_url'))==_canon(z.get('reel_url')))),None)
        if idx is None:
            n=int(_num(ref.get('n')) or 0) or max([int(_num(r.get('n')) or 0) for r in rows]+[0])+1
            if any(r.get('n')==n for r in rows):raise ValueError(f'Reel #{n} is already in this test')
            rows.append({'n':n,**z,'mapping':'assigned from Zernio' if post else 'pre-assigned before publication'})
            added+=1
        else:
            rows[idx]={**rows[idx],**z};updated+=1
    d=save_read(test_id,_read_payload(camp,rows,'Reels assigned from Zernio'),expected_campaign=camp)
    return {'added':added,'updated':updated,'planned':planned,'decision':d}


def sync_from_zernio(test_id):
    """Refresh the Zernio numbers of every Reel in a test's read that came from Zernio (has a post id). Typed-in
    fields (organic US, demographics, notes) stay; removed Reels are skipped."""
    camp=_reel_test(test_id)
    rows=copy.deepcopy((camp.get('qualification_read') or {}).get('rows') or [])
    _validate_read_accounts(camp,rows)
    import funnels
    import zernio_insights as Z
    by_acct={p.get('zernio_account_id'):p['id'] for p in funnels.profiles(include_archived=True) if p.get('zernio_account_id')}
    wanted={r.get('zernio_account_id') or (funnels.profile(camp.get('profile_id')) or {}).get('zernio_account_id')
            for r in rows if r.get('post_id')}
    found_posts=[]
    for acct in wanted:
        if acct in by_acct:
            try:found_posts+=Z.test_candidates(by_acct[acct],days=180,fresh=True)['posts']
            except ValueError:continue
    posts=_post_index(found_posts)
    before=json.dumps(rows,sort_keys=True);found=frozen=0;ra=read_age_for(camp)
    for i,r in enumerate(rows):
        post=_find_post(posts,r)
        if not post or r.get('status')=='removed':continue
        found+=1
        if r.get('locked_at'):frozen+=1;continue
        z=zernio_row(post);age=_hours_since(z.get('published_at') or r.get('published_at'))
        if age is not None and age>=ra+1 and _num(r.get('reach')) is not None:
            # Already past the read age with numbers: keep them (they were read at or before the last hourly poll) and freeze.
            rows[i]={**r,**{k:v for k,v in z.items() if k not in READ_COUNTS+READ_PCTS+READ_EXTRA},
                     'locked_at':U.stamp()}
        else:
            rows[i]={**r,**z}
            if age is not None and age>=ra:rows[i].update(locked_at=U.stamp(),read_age_hours=round(age,1))
    if not found:raise ValueError("Zernio has none of this test's Reels (no Zernio posts, or the account is not connected)")
    if json.dumps(rows,sort_keys=True)==before:
        _current_test(test_id,camp)
        return {'updated':0,'found':found,'frozen':frozen,'changed':False,'decision':qualification_test_decision(camp)
                if camp.get('ofm_stage')=='account_qualification' else None}
    d=save_read(test_id,_read_payload(camp,rows,'numbers polled from Zernio'),expected_campaign=camp)
    return {'updated':found-frozen,'found':found,'frozen':frozen,'changed':True,'decision':d}


def delete_row(test_id,n):
    """Remove one Reel from a test's read by its number (the previous read stays in qualification_read_history)."""
    camp=_reel_test(test_id)
    if not camp.get('qualification_read'):raise ValueError('this test has no read')
    rows=[r for r in camp['qualification_read'].get('rows') or [] if r.get('n')!=int(_num(n) or -1)]
    if len(rows)==len(camp['qualification_read'].get('rows') or []):raise ValueError(f'Reel #{n} is not in the read')
    return save_read(test_id,_read_payload(camp,rows),expected_campaign=camp)


def qualification_test_decision(camp):
    s=read_summary(camp)
    if s is not None:return _read_decision(camp,s)
    gone=camp.get('provider_account') or {}
    if gone.get('zernio')=='not_found':
        # Zernio no longer has the account, so its posts can never be read (refresh refuses the changed mapping).
        return {'schema_version':'operator-qualification-read.v1','stage':'account_qualification','gate_status':'WAIT',
                'evidence_result':None,'evidence_status':'UNSCORED','next_action':'RECONNECT_OR_RETIRE',
                'reason':f"Zernio returned 'Account not found' for this account (checked {gone.get('checked_at') or 'recently'}). "
                         'Reconnect it in Zernio, or retire the test (owner call; incomplete data is inconclusive).',
                'missing':['the account is gone from Zernio'],'measurements':{},'required':{},
                'permitted_actions':['RECONNECT_OR_RETIRE'],'prohibited_actions':['AUTO_CANONICAL_QUALIFY','PRODUCTION_PASS'],
                'protected_production':False}
    tracking=qualification_test_view(camp)
    action='REVIEW_PUBLICATION_CLOCK' if tracking.get('clock_conflict') else 'AWAIT_ACTUAL_PUBLICATION' if not tracking.get('first_published_at') else 'COLLECT_POST_LEVEL_REACHED_GEOGRAPHY_AND_DECLARE_CUSTOM_READ_POLICY'
    return {'schema_version':'operator-qualification-rotation.v1','stage':'account_qualification',
            'gate_status':'WAIT' if tracking['status']=='PRELAUNCH_SCHEDULED' else 'UNSCORED',
            'evidence_result':None,'evidence_status':'UNSCORED','next_action':action,
            'reason':'Declared operator rotation: nine distinct ECs per account, not canonical 3 EC x 3 RV. Scheduled membership is preparation; actual publication starts metric age. Custom evaluation/read policy remains undeclared.',
            'missing':['actual publication' if not tracking.get('first_published_at') else 'valid equal-age post-level reached-audience geography','declared custom qualification evaluation/read policy'],
            'measurements':{'scheduled_posts':tracking.get('scheduled',0),'published_posts':tracking.get('published',0),'usr':None},
            'required':{},'permitted_actions':[action,'READ_PROVIDER_STATUS'],
            'prohibited_actions':['AUTO_CANONICAL_QUALIFY','PRODUCTION_PASS'],'protected_production':False}


def reconcile_qualification_tests(batch_id,reference_id):
    """Explicit operator enrollment, separate from generic next-N enrollment."""
    try:from . import funnels as F
    except ImportError:import funnels as F
    batch=next((b for b in U.read().get(KEY,[]) if b['batch_id']==batch_id),None)
    if not batch or batch.get('standard_qualification_matrix') is not False:raise ValueError('explicit custom scheduled batch required')
    reference=S.get_campaign(reference_id)
    if not reference or reference.get('ofm_stage')!='account_qualification':raise ValueError('qualification reference Test required')
    groups={pid:[p for p in batch['posts'] if p['profile_id']==pid] for pid in sorted({p['profile_id'] for p in batch['posts']})}
    existing=S.get_campaigns();planned=[]
    if any(p.get('test_id') and not any(c.get('id')==p['test_id'] and (c.get('qualification_schedule') or {}).get('batch_id')==batch_id for c in existing) for p in batch['posts']):
        raise U.Conflict('scheduled post already belongs to another Test')
    for pid,posts in groups.items():
        if not F.profile(pid) or len(posts)!=9 or len({p['ec'] for p in posts})!=9:raise ValueError('account must have its exact nine distinct EC posts')
        matches=[c for c in existing if c.get('profile_id')==pid and (c.get('qualification_schedule') or {}).get('batch_id')==batch_id]
        if len(matches)>1:raise U.Conflict('duplicate custom Test requires review')
        camp=matches[0] if matches else None
        if not camp and pid==reference.get('profile_id'):
            if reference.get('archived') or reference.get('ofm_metrics') or reference.get('final_read_at') or any(v.get('reels') or v.get('metrics') for v in reference.get('variants',[])) or (reference.get('qualification_window') or {}).get('day1'):
                raise U.Conflict('reference has history or an active clock; do not overwrite it')
            camp=reference
        if camp and camp.get('qualification_schedule'):
            if set(camp['qualification_schedule'].get('post_ids',[]))!={p['post_id'] for p in posts}:raise U.Conflict('existing Test membership differs')
        planned.append((pid,posts,camp))
    results=[]
    for pid,posts,camp in planned:
        created=camp is None
        if created:
            fields=('icp','position','brand_core','face','relationship_role','strategy_cluster','format','account_role','variables','constants')
            camp=F.create_campaign({**{k:copy.deepcopy(reference.get(k)) for k in fields},
                'name':'@'+posts[0]['account']+' - Account qualification - approved nine-EC rotation',
                'profile_id':pid,'mode':'scheduled_posts','ofm_stage':'account_qualification','evidence_domain':'reel',
                'target_reel_count':9,'test_timezone':batch['test_calendar_timezone'],
                'qualification_rules_version':'operator-qualification-rotation.v1'})
        if not camp.get('qualification_schedule'):
            camp=copy.deepcopy(camp)
            camp['qualification_schedule']={'batch_id':batch_id,'design':batch['design'],'standard_qualification_matrix':False,
                'post_ids':[p['post_id'] for p in sorted(posts,key=lambda p:p['scheduled_for'])],
                'authorization':copy.deepcopy(batch['authorization']),'test_creation_authorization':'explicit operator request to create Tests for all five accounts',
                'reference_test_id':reference_id,'first_published_at':None,'read_age_policy':None,
                'usr_thesis_version':None,'variable_package_status':'exact produced media hashes frozen; source/asset/thesis versions remain pending',
                'linked_at':U.stamp(),'reference_recipe':{k:copy.deepcopy(reference.get(k)) for k in ('strategy_cluster','format','brand_core')}}
            camp['mode']='scheduled_posts'
            camp['qualification_rules_version']='operator-qualification-rotation.v1'
            camp['test_timezone']=batch['test_calendar_timezone']
            camp['updated']=U.stamp();S.upsert_campaign(camp)
        results.append({'test_id':camp['id'],'profile_id':pid,'account':posts[0]['account'],'posts':len(posts),'created':created})
    # Freeze Test links beside the exact provider mappings. No canonical EC/lineage is invented.
    mapping={r['profile_id']:r['test_id'] for r in results}
    with U.transaction() as data:
        saved=next(b for b in data[KEY] if b['batch_id']==batch_id)
        for row in saved['posts']:
            if row.get('test_id') not in (None,mapping[row['profile_id']]):raise U.Conflict('scheduled post already belongs to another Test')
            row['test_id']=mapping[row['profile_id']]
        saved['qualification_tests']=mapping
    return {'batch_id':batch_id,'tests':results,'created':sum(r['created'] for r in results),'reconciled':sum(not r['created'] for r in results),'linked_posts':sum(r['posts'] for r in results)}
