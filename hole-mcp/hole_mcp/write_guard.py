"""Defense in depth for fixed native Marketing operations, inside a private worker."""
from contextlib import contextmanager
from contextvars import ContextVar
import os,sys
from pathlib import Path
from urllib.parse import urlsplit
from .atomic_metadata import preserve_atomic_metadata

_context=ContextVar('hole_mcp_native_write_guard',default=None)
_installed=False
_replace=os.replace
STORES=frozenset({'work_planning.json','accounts.json','campaigns.json','goals.json'})
EXACT_TEMPS=frozenset({'goals.tmp'})  # core/goals.py _save
LOCKS=frozenset({'.work_planning.lock','.campaigns.lock'})
PREFIXES=('.work-planning-','.accounts-','.campaigns-')
# 2026-10-18 owner-approved per-tool grants: active only inside extra_grant(name) for that one tool call.
_grants=ContextVar('hole_mcp_native_write_grants',default=frozenset())
GRANT_FILES={'clusters':('cluster_intelligence',frozenset({'overrides.json','events.jsonl'}),frozenset({'overrides.json.tmp'})),
             'parent_cards':('',frozenset({'parent_cards.json'}),frozenset({'parent_cards.json.tmp'})),
             'business_state':('',frozenset({'business_state.json'}),frozenset()),
             'carousel':('',frozenset({'usr_workflow.json','usr_workflow.lock'}),frozenset({'usr_*'})),
             'carousel_clusters':('',frozenset({'carousel_intelligence.json'}),frozenset()),
             'usr':('',frozenset({'usr_workflow.json','usr_workflow.lock'}),frozenset({'usr_*'})),
             'usr_library':('',frozenset({'usr_library.json','.usr_library.lock'}),frozenset({'.usr_library-*'})),
             'imported_posts':('',frozenset({'imported_posts.json','.imported_posts.lock'}),frozenset({'.imported_posts-*'})),
             'test_design':('',frozenset({'test_design.json'}),frozenset({'.test_design.*'})),
             'fb_feed':('',frozenset({'fb_feed.json','.fb_feed.lock'}),frozenset({'.fb_feed-*'})),
             'story_images':('',frozenset({'story_images.json','.story_images.lock'}),frozenset({'.story_images-*'})),
             'warmup':('',frozenset({'warmup.json'}),frozenset({'.warmup-*'})),
             'qual_bank':('',frozenset({'qual_bank.json'}),frozenset({'.qual_bank-*'})),
             'reel_archive':('',frozenset({'reel_archive.json'}),frozenset({'.reel_archive-*'})),
             'story_inspo':('',frozenset({'story_inspo.json','.story_inspo.lock'}),frozenset({'.story_inspo-*'})),
             'production_factory':('',frozenset({'production_factory.json'}),frozenset({'.production_factory.json.*'})),
             'production_override':('',frozenset({'production_owner_overrides.json','.production_owner_overrides.lock','production_factory.json'}),frozenset({'.production_owner_overrides-*','.production_factory.json.*'})),  # v212 (+ campaigns.json, a base store)
             'usr_cleanup':('',frozenset({'usr_workflow.json','usr_workflow.lock','usr_library.json','.usr_library.lock','usr_unbind_log.jsonl','episode_cards.json','.episode_cards.lock','reel_lineage.json'}),frozenset({'usr_*','.usr_library-*','episode_cards_*'})),  # v212
             'reel_factory':('',frozenset({'reel_briefs.json','.reel_briefs.lock','look_library.json','.look_library.lock','reel_factory.json','.reel_factory.lock'}),frozenset({'.reel_briefs-*','.look_library-*','.reel_factory-*'})),  # v220
             'market_desire':('',frozenset({'market_desire.json','.market_desire.lock'}),frozenset({'.market_desire-*'})),  # v224
             'pattern_batch':('',frozenset({'pattern_batches.json','.pattern_batches.lock','source_video_fit.json','.source_video_fit.lock','.source_video_fit.store.lock','source_clusters.json','source_clusters.log','.source_clusters.lock','bank_actions.json','.bank_actions.lock'}),frozenset({'.pattern_batches-*','.source_video_fit-*','.source_clusters-*','.bank_actions-*'})),  # v266 upbank-1125 weekly pattern batch save
             'market_card_v2':('',frozenset({'market_desire.json','.market_desire.lock','label_priority.json','.label_priority.lock','positioning_values.json','.positioning_values.lock','positioning_codebook.json'}),frozenset({'.market_desire-*','label_priority.tmp','.positioning_values-*','.positioning_codebook-*'})),  # v265 poscards-1122: card v2 + its value proposal + outside-pattern label queue
             'labels':('',frozenset({'label_shadow.json','.label_shadow.lock','label_queue.json','.label_queue.lock','label_new_desires.json','.label_new_desires.lock','reel_labels.json','.reel_labels.lock'}),frozenset({'.label_shadow.json*','.label_queue.json*','.label_new_desires.json*','.reel_labels.json*'})),  # v279 labeller-1202: shadow store, its queue, new-desire inbox; reel_labels.json only after the labeller_live cut-over
             'reel_verdicts':('',frozenset({'reel_verdicts.jsonl','.reel_verdicts.lock'}),frozenset()),   # v279 checklist-1203 shadow verdicts (append only)
             'story_picks':('',frozenset({'story_picks.json','.story_picks.lock','story_inspo.json','.story_inspo.lock'}),frozenset({'.story_picks.*','.story_inspo-*'})),  # v280 storycar-1203 Story Picker: its picks store + the Story input record (story_inspo items[id].sent)
             'positioning_values':('',frozenset({'positioning_values.json','.positioning_values.lock','positioning_codebook.json'}),frozenset({'.positioning_values-*','.positioning_codebook-*'})),  # v265 second blind read (an added value writes the codebook)
             'positioning_gold':('',frozenset({'positioning_gold.json','positioning_gold.json.lock'}),frozenset({'positioning_gold.json.tmp'})),  # v265 gold blind read
             'usr_frame':('',frozenset({'usr_frame.json','.usr_frame.lock','usr_frame_kick.json','usr_lessons.json','.usr_lessons.lock'}),frozenset({'.usr_frame-*','.usr_frame_kick-*','.usr_lessons-*'})),  # v213
             'reel_observations':('',frozenset({'reel_observations.json','.reel_observations.lock','source_video_fit.json','.source_video_fit.lock','.source_video_fit.store.lock'}),frozenset({'.reel_observations-*','.source_video_fit-*'})),  # v203: v201 analysis_save also records state/source_video_fit.json
             'reel_observation_requests':('',frozenset({'reel_observation_requests.json','.reel_observations.lock'}),frozenset({'reel_observation_requests.json.tmp'})),
             'funnel':('',frozenset({'funnel.json'}),frozenset()),
             'test_learnings':('',frozenset({'test_learnings.json'}),frozenset({'test_learnings.json.tmp'})),
             'autopilot_inbox':('',frozenset({'autopilot_inbox.json'}),frozenset({'autopilot_inbox.json.tmp'})),
             'ops':('',frozenset({'problems.json','.problems.lock','auto_triage_audit.jsonl','ops_state.json','.ops_state.lock','routine_schedules.json','wake_items.json','.wake_items.lock'}),frozenset({'problems.json.tmp','ops_state.json.tmp','routine_schedules.json.tmp','wake_items.json.tmp'})),  # v230
             'funnel_tests':('',frozenset({'funnel_tests.json'}),frozenset({'funnel_tests.json.tmp'})),
             'stories':('',frozenset({'story_reads.json','story_bank.json','bonus_posts.json'}),frozenset({'.story_reads.*','.story_bank.*','.bonus_posts.*'})),
             'test_timeline':('',frozenset({'test_timeline.json'}),frozenset({'.test_timeline.*'})),
             'test_cards':('',frozenset({'cluster_choices.json','auto_tests.json'}),frozenset({'.cluster_choices.*','auto_tests.tmp'})),
             'assignments':('',frozenset({'assignments.json'}),frozenset({'.assignments.*'})),
             'reel_posts':('',frozenset({'reel_posts.json'}),frozenset({'.reel_posts.*'})),
             'carousel_posts':('',frozenset({'carousel_posts.json'}),frozenset({'.carousel_posts-*'})),  # v221
             'stacked_links':('',frozenset({'stacked_links.json'}),frozenset({'.stacked_links.*'})),
             'today_tasks':('',frozenset({'marketing_tasks.json'}),frozenset({'marketing_tasks.tmp'})),
             'mcp_jobs':('',frozenset({'mcp_jobs.json'}),frozenset({'.mcp_jobs.*'})),
             'media_keep':('',frozenset({'media_keep.json'}),frozenset({'.media_keep.*'})),
             'funnel_series':('funnel_series',frozenset({'*.jsonl'}),frozenset()),
             'research':('',frozenset({'research_workspace.json'}),frozenset({'research_workspace.tmp'})),
             'reel_workspace':('',frozenset({'episode_cards.json','.episode_cards.lock','reel_lineage.json','usr_workflow.json','usr_workflow.lock'}),frozenset({'episode_cards_*','usr_*'}))}
BRIDGE_WRITES={'bridge_config':('PUT','/api/config')}

@contextmanager
def extra_grant(name):
    if name not in GRANT_FILES and name not in BRIDGE_WRITES:raise PermissionError('Unknown write grant')
    token=_grants.set(_grants.get()|{name})
    try:yield
    finally:_grants.reset(token)

def granted(name):return name in _grants.get()

def _granted_file(path,root,temporary_only):
    for name in _grants.get():
        spec=GRANT_FILES.get(name)
        if spec and path.parent==(root/spec[0] if spec[0] else root):
            temp=path.name in spec[2] or any(t.endswith('*') and path.name.startswith(t[:-1]) and path.name.endswith('.tmp') for t in spec[2])
            named=path.name in spec[1] or (name=='funnel_series' and path.suffix=='.jsonl' and '*.jsonl' in spec[1])
            if temp or (not temporary_only and named):return True
    return False

def _store(path,root):
    return (path.name in STORES and path.parent==root) or _granted_file(path,root,False) and path.name.endswith('.json')

def _path(value):
    if isinstance(value,int):return Path(os.readlink('/proc/self/fd/'+str(value))).resolve()
    return Path(value).resolve()

def _allowed(value,root,*,temporary_only=False):
    try:path=_path(value)
    except (OSError,TypeError,ValueError):return False
    if _granted_file(path,root,temporary_only):return True
    if path.parent!=root:return path==root and not temporary_only
    temp=(path.name.startswith(PREFIXES) and path.name.endswith('.tmp')) or path.name in EXACT_TEMPS
    return temp if temporary_only else temp or path.name in STORES or path.name in LOCKS

def _audit(event,args):
    root=_context.get()
    if root is None:return
    if event=='urllib.Request':
        uri=urlsplit(args[0])
        write=any(granted(n) and (args[3],uri.path)==w for n,w in BRIDGE_WRITES.items())
        if (args[3]!='GET' and not write) or uri.scheme!='http' or uri.netloc!='127.0.0.1:8788' or uri.path not in {'/api/config','/api/stats'}:
            raise PermissionError('The write worker permits fixed local bridge reads only')
    if event=='socket.connect' and args[1]==('127.0.0.1',8788):return
    if event.startswith(('socket.connect','subprocess.Popen','os.system')):raise PermissionError('Provider, shell and process actions are outside this write grant')
    writing=event=='open' and ((isinstance(args[1],str) and any(c in args[1] for c in 'wax+')) or bool(args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)))
    if writing and not _allowed(args[0],root):raise PermissionError('Native write is outside its approved Marketing records')
    if event=='os.rename' and (not _allowed(args[0],root,temporary_only=True) or not _allowed(args[1],root)):
        raise PermissionError('Native replacement is outside its approved records')
    if event in {'os.remove','os.unlink'} and not _allowed(args[0],root,temporary_only=True):raise PermissionError('Record deletion is outside this write grant')
    if event in {'os.chown','os.chmod','os.setxattr','os.removexattr'} and not _allowed(args[0],root,temporary_only=True):raise PermissionError('Source permission changes are outside this write grant')
    if event=='os.mkdir' and _path(args[0])!=root and not (granted('clusters') and _path(args[0])==root/'cluster_intelligence'):raise PermissionError('Directory creation is outside this write grant')
    if event in {'os.rmdir','os.link','os.symlink'}:raise PermissionError('Filesystem management is outside this write grant')

def _preserving_replace(source,destination,*args,**kwargs):
    root=_context.get()
    if root is not None:
        if args or kwargs:raise PermissionError('Only canonical atomic replacement is supported')
        if not _allowed(source,root,temporary_only=True) or not _store(_path(destination),root):
            raise PermissionError('Native replacement is outside its approved records')
        preserve_atomic_metadata(destination,source)
        with open(source,'rb') as stream:os.fsync(stream.fileno())
    result=_replace(source,destination,*args,**kwargs)
    if root is not None:
        descriptor=os.open(_path(destination).parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(descriptor)
        finally:os.close(descriptor)
    return result

@contextmanager
def guarded_marketing_write(state_directory):
    global _installed
    root=Path(state_directory).resolve()
    if not root.is_dir():raise PermissionError('Existing Marketing state directory is required')
    if not _installed:
        sys.addaudithook(_audit);os.replace=_preserving_replace;_installed=True
    token=_context.set(root)
    try:yield
    finally:_context.reset(token)
