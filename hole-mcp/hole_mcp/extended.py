"""Additional domains under development; disabled in the approved read slice.

Each operation is fixed and named, with its own schema/scope. There is no generic
HTTP/RPC route, SQL, shell, filesystem, credential or tenant operation.
"""
from .catalog import obj,ID,DATE,LIMIT,OFFSET,REVISION

REQUEST={"type":"string","minLength":1,"maxLength":120,"pattern":r"^[A-Za-z0-9_.:-]+$"}
REASON={"type":"string","minLength":1,"maxLength":500}
EDIT={"expected_revision":REVISION,"request_id":REQUEST,"reason":REASON}
EDIT_REQUIRED=["expected_revision","request_id","reason"]

READS={
 "self_task_create_context":("self.read","Read the personal task creation revision, native required fields and optional existing personal-project context. Recheck this revision before creating a task; this read creates no task, session or sync."),
 "marketing_business_widgets":("marketing.insights.read","Read canonical business widgets, production monitoring and cached funnel observations without a provider refresh."),
 "marketing_production_health":("marketing.insights.read","Read the current Production policy and monitoring projection; never approve policy or change an account role."),
 "marketing_funnel_cached":("marketing.insights.read","Read saved funnel-period observations (periods 7 / 30 / all) per account with gaps and metric provenance (sources): link_taps = Instagram account insights website_clicks (bio link taps) via Zernio, never bridge or link-page clicks; profile_visits = Production Insights readings. A missing value or cache stays unknown (null), never 0."),
 "marketing_carousel_qualification":("marketing.insights.read","Read the Carousel test workflow, for one account (profile_id) or all: saved test posts, comparisons, the automatic qualification result, production pass, formal pilot and workflow steps. Read only; no provider refresh."),
 "marketing_test_design":("marketing.insights.read","Read the current Test design setting: ECs x RVs per stage and how many RVs must pass for a strong EC. New Tests copy it when created; a launched Test keeps its own design (marketing_test_detail returns it)."),
 "self_priority_day_history":("self.read","Read saved Priority Day logs (the day's chosen priorities and how they went), newest first, paged. Read only; no Calendar refresh."),
 "marketing_storyboards":("marketing.library.read","Read saved storyboard packages (panels, identity references, continuity locks, image prompt and output), paged; or one package with package_id. Read only; no generation."),
 "marketing_polaris_cached":("marketing.insights.read","Read cached Polaris cohort observations. Maturity, views and attribution remain distinct; no subscriber/provider refresh."),
 "marketing_production_factory":("marketing.insights.read","Read the Production factory: each account's factory (mode, health, weekly plan, aggregate, content rule, clusters, content and funnel tests), the generation queue with its latest plan, and the production route matrix with its audit. Read only; nothing is queued, generated or changed."),
 "marketing_research_workspace":("marketing.library.read","Read staged research creators, saved schedules and review status. Does not scrape, analyze or queue work."),
 "marketing_competitor_dossier":("marketing.library.read","Read one saved competitor dossier and existing evidence (creator, card, research_row, profile_grid, recent_reels, outlier_reels, clusters, sample). Fits one result: inline images (data:image) are left out, clusters come compact (source_reel_ids and the brief test_brief; full detail with marketing_cluster_edit_context) and any other part over 30 KB is a {_omitted_bytes, _read_with_path} stub: read it with path (e.g. outlier_reels.0) and, for long text, offset. Does not scrape or run a model."),
 "marketing_clusters":('marketing.library.read','Read the saved verticals and their current deterministic dataset in compact form: each vertical with its source Reel IDs and test brief summary, and source Reels without bulky evidence. Full detail for one vertical or source Reel: marketing_vertical_edit_context (same as marketing_cluster_edit_context). No model or media generation. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_verticals (same tool; both names work).'),
 "marketing_verticals":('marketing.library.read','Read the saved verticals and their current deterministic dataset in compact form: each vertical with its source Reel IDs and test brief summary, and source Reels without bulky evidence. Full detail for one vertical or source Reel: marketing_vertical_edit_context (same as marketing_cluster_edit_context). No model or media generation. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_clusters (the older name, still works).'),  # v267 alias
 "marketing_parent_cards":("marketing.library.read","Read the current ICP, Position and Brand Core cards. Does not edit, lock or create versions."),
 "marketing_reel_cards":("marketing.library.read","Read bounded saved Execution Concept/Reel cards, including archived/trash views only when explicitly selected. test_id filters to one Test. Each card: id, title, status, lifecycle (draft / approved / produced / published), stage, strategy_cluster, profile_id, test_ids (list of the Tests it belongs to; there is no single test_id field), produced_count (finished RVs), qa_passed_count (RVs that passed QA), published_count / published_variant_count, generated_count, variant_count / required_variant_count, test_linked_variant_count, revision, updated_at; counts = totals per lifecycle. Does not generate or publish."),
 "marketing_reel_card_detail":("marketing.library.read","Read one saved Reel/Execution Concept card and its revision/evidence context. No model calls or asset generation. A card larger than one result comes back compact: parts over 30 KB show {_omitted_bytes, _read_with_path}; read each with path (dot path, e.g. workspace.creative_versions.3); long text pages with offset. Edit with its revision."),
 "marketing_test_management_detail":("marketing.tests.read","Read one Test's management revision, recoverable archive state and existing account-reassignment constraints."),
 "marketing_test_archive_list":("marketing.tests.read","Read archived Test metadata without restoring, rescoring or polling it."),
 "self_workspace_records":("self.workspace.read","Read records of an existing database in the authenticated person's workspace, through its canonical schema/formula projection. Database selection cannot address a system/secret table or another account."),
 "self_pages":("self.workspace.read","Read the authenticated person's saved workspace pages. No exports, filesystem paths or external document access."),
 "self_page_blocks":("self.workspace.read","Read bounded saved blocks of one existing page in the authenticated person's workspace."),
 "self_trash":("self.workspace.read","Read recoverable workspace trash belonging to this authenticated account without restoring or deleting it."),
 "self_habits":("self.health.read","Read saved habits and their manual logs. Does not create today's workflow or award progress."),
 "self_morning":("self.health.read","Read saved morning routine items or logs without initializing a daily routine."),
 "self_sleep":("self.health.read","Read saved sleep observations without recomputing rewards or penalties."),
 "self_focus_history":("self.tracking.read","Read saved focus sessions or segments without checkpointing, stopping or completing a session."),
 "self_activity_history":("self.tracking.read","Read saved activity segments or review items; never change tracking settings, GOD MODE or device controls."),
 "self_metric_observations":("self.progress.read","Read bounded saved metric observations with their original dates and unknown values; no recalculation."),
 "self_progress_history":("self.progress.read","Read saved rewards, character state or weekly performance results without awarding, claiming or resetting anything."),
 "self_beliefs":("self.progress.read","Read saved belief maps, evidence or experiments belonging to this authenticated account."),
 "self_resistance_history":("self.progress.read","Read saved resistance, recovery or identity-vote logs without changing rewards or session state."),
 "self_workspace_automations":("self.workspace.read","Read saved automation definitions or run records. Does not execute or schedule an automation."),
 "chatting_fans":("chatting.crm.read","Read a saved, scoped fan-center projection for one permitted creator. No live inbox or provider sync."),
 "chatting_fan_dossier":("chatting.crm.read","Read the canonical saved fan dossier for one permitted creator/fan; current fan permissions are rechecked."),
 "chatting_creator_profile":("chatting.settings.read","Read safe saved persona/today/life/texting settings for one permitted creator. Credentials and live-send/provider controls are excluded."),
 "chatting_team":("chatting.team.read","Read current safe team-member fields and creator assignments only if current employee-management permissions allow it."),
 "chatting_saved_analytics":("chatting.analytics.read","Read bounded local job/outcome analytics metadata for a permitted creator, without provider sync or AI evaluation."),
}

# v267 (verticals-1130): read aliases -> the read they run (same handler, same schema)
READ_ALIASES={'marketing_verticals': 'marketing_clusters'}  # alias -> old read

WRITES={
 "self_task_create":"self.tasks.write",
 "self_task_update":"self.tasks.write",
 "self_task_schedule":"self.tasks.write",
 "self_task_archive":"self.tasks.write",
 "marketing_task_create":"marketing.tasks.write",
 "marketing_task_status":"marketing.tasks.write",
 "marketing_account_check_record":"marketing.accounts.write",
 "marketing_account_enroll_fresh":"marketing.accounts.write",
 "marketing_test_plan_update":"marketing.tests.write",
 "marketing_test_archive":"marketing.tests.write",
 "marketing_test_restore":"marketing.tests.write",
}


def install(c):
    paging={"limit":LIMIT,"offset":OFFSET}
    for name,(scope,description) in READS.items():
        props=dict(paging);required=[]
        if name=='self_task_create_context':props={'project_id':ID}
        if name in {"marketing_test_management_detail"}:props["test_id"]=ID;required=["test_id"]
        if name=="marketing_competitor_dossier":props["handle"]={"type":"string","pattern":r"^@?[A-Za-z0-9_.]{1,60}$"};props["path"]={"type":"string","minLength":1,"maxLength":200};props["offset"]={"type":"integer","minimum":0};required=["handle"]
        if name=="marketing_reel_cards":props["view"]={"enum":["active","archived","trash"],"default":"active"};props["test_id"]=ID
        if name=="marketing_reel_card_detail":props["card_id"]=ID;required=["card_id"];props["path"]={"type":"string","minLength":1,"maxLength":200,"pattern":r"^[A-Za-z0-9_.-]{1,200}$"}
        if name=="marketing_carousel_qualification":props["profile_id"]=ID
        if name=="marketing_storyboards":props["package_id"]=ID
        if name=="marketing_production_factory":props["profile_id"]=ID
        if name=="marketing_polaris_cached":props["window"]={"enum":["14","30","all"],"default":"30"}
        if name=="self_workspace_records":props["database_id"]=ID;required=["database_id"]
        if name=="self_page_blocks":props["page_id"]=ID;required=["page_id"]
        views={"self_habits":["habits","logs"],"self_morning":["items","logs"],"self_sleep":["logs"],
               "self_focus_history":["sessions","segments"],"self_activity_history":["segments","review_items"],
               "self_progress_history":["rewards","character_state","weekly_results"],"self_beliefs":["maps","evidence","experiments"],
               "self_resistance_history":["resistance","recovery","identity_votes"],"self_priority_day_history":["days"],"self_workspace_automations":["definitions","runs"]}
        if name in views:props["view"]={"enum":views[name],"default":views[name][0]}
        if name.startswith("chatting_") and name!="chatting_team":props["creator_id"]=ID;required.append("creator_id")
        if name=="chatting_fan_dossier":props["fan_id"]=ID;required.append("fan_id")
        if name=="chatting_creator_profile":props["view"]={"enum":["persona","today","life","texting"],"default":"persona"}
        c.add(name,description,obj(props,required),scope,lambda p,a,name=READ_ALIASES.get(name,name):c.backend.extended_read(name,p,a))
    taskfields={"title":{"type":"string","minLength":1,"maxLength":300},"details":{"type":"string","maxLength":10000},
                "scheduled_date":{"anyOf":[DATE,{"type":"null"}]},"links":obj({"profile_id":ID,"test_id":ID,"ec_id":ID,"ec_ids":{"type":"array","items":ID,"maxItems":30}})}
    schemas={
      "self_task_create":obj({**EDIT,"title":{"type":"string","minLength":1,"maxLength":300},"notes":{"type":"string","maxLength":10000},"priority":{"enum":["mit","secondary","delegate"]},"project_id":ID,"estimateMinutes":{"type":"integer","minimum":1,"maximum":1440},"successCondition":{"type":"string","maxLength":10000},"taskType":{"enum":["Deep Work","Output","Maintenance","Admin","Routine"]},"deadline":{"anyOf":[DATE,{"type":"null"}]},"plannedWeekStart":{"anyOf":[DATE,{"type":"null"}]}},EDIT_REQUIRED+["title"]),
      "self_task_update":obj({**EDIT,"task_id":ID,"patch":{**obj({"title":{"type":"string","minLength":1,"maxLength":300},"notes":{"type":"string","maxLength":10000},"priority":{"enum":["mit","secondary","delegate"]},"status":{"enum":["Backlog","Active","Scheduled","Doing","Done","Paused"]},"deadline":{"anyOf":[DATE,{"type":"null"}]},"plannedWeekStart":{"anyOf":[DATE,{"type":"null"}]},"estimateMinutes":{"type":"integer","minimum":1,"maximum":1440}}),"minProperties":1}},EDIT_REQUIRED+["task_id","patch"]),
      "self_task_schedule":{**obj({**EDIT,"task_id":ID,"planned_date":{"anyOf":[DATE,{"type":"null"}]},"planned_week_start":{"anyOf":[DATE,{"type":"null"}]}},EDIT_REQUIRED+["task_id"]),"anyOf":[{"required":["planned_date"]},{"required":["planned_week_start"]}]},
      "self_task_archive":obj({**EDIT,"task_id":ID},EDIT_REQUIRED+["task_id"]),
      "marketing_task_create":obj({**EDIT,**taskfields,"owner":{"type":"string","enum":["chief","strategist","producer","publisher","analyst","growth","ceo","coo"]},"kind":{"enum":["custom","account_setup","qualification_prep","source_research","usr_thesis","ec_writing","ec_approval","reel_review","weekly_review","next_week_planning"]}},EDIT_REQUIRED+["title","kind"]),
      "marketing_task_status":obj({**EDIT,"task_id":ID,"status":{"enum":["planned","in_progress","blocked","waiting","done","cancelled"]},"done_evidence":{"type":"string","maxLength":4000}},EDIT_REQUIRED+["task_id","status"]),
      "marketing_account_check_record":obj({**EDIT,"account_id":ID,"check_id":{"enum":["identity_verified","email_verified","authenticator_2fa","brand_profile","tracked_destination","account_status","insights_ready","tracking_ready","existing_inputs","cluster_format","qualification_matrix","schedule_read_ages"]},"confirmed":{"type":"boolean"},"evidence":{"type":"string","minLength":1,"maxLength":2000}},EDIT_REQUIRED+["account_id","check_id","confirmed","evidence"]),
      "marketing_account_enroll_fresh":obj({**EDIT,"account_id":ID},EDIT_REQUIRED+["account_id"]),
      "marketing_test_plan_update":obj({**EDIT,"test_id":ID,"patch":{**obj({"planned_start":{"anyOf":[DATE,{"type":"null"}]},"workflow_status":{"enum":["auto","preparing","ready_for_launch","in_progress"]}}),"minProperties":1}},EDIT_REQUIRED+["test_id","patch"]),
      "marketing_test_archive":obj({**EDIT,"test_id":ID},EDIT_REQUIRED+["test_id"]),
      "marketing_test_restore":obj({**EDIT,"test_id":ID},EDIT_REQUIRED+["test_id"]),
    }
    for name,scope in WRITES.items():
        if name.startswith("self_"):
            action={'self_task_create':'creation','self_task_update':'edit','self_task_schedule':'schedule','self_task_archive':'recoverable archive'}[name]
            calendar=(" Local War Map planning only: planned_date updates the native due date, planned_week_start updates its existing planned-week field. Null explicitly clears a field. Calendar start/end and sync state stay unchanged; this does not create a time block or Calendar event." if name=='self_task_schedule' else " Calendar-changing edits and linked/scheduled archives require the native app flow and are unavailable here.")
            c.add(name,"Apply an explicitly authorized personal Self task "+action+" in the authenticated person's existing workspace. Atomic current-revision, idempotency and audit checks preserve manual fields. Creation requires self_task_create_context's revision. Rejects shared Company and Marketing-managed tasks. Native completion rules may adjust only this person's saved progress."+calendar+" No device-control or hard-delete action.",schemas[name],scope,
                  lambda p,a,name=name:c.backend.extended_write(name,p,a),read_only=False,destructive=name!='self_task_create')
            continue
        c.add(name,("Create one Marketing Weekly task card. Grok bots create cards automatically (no approval needed): a handoff, a Needs Vincent card, a Blocked report. owner = the bot that does the work (chief, strategist, producer, publisher, analyst, growth) or, for a new card only, a person: ceo = Vincent, coo = Elle (COO); without owner the card is yours. Existing cards are never re-assigned here. expected_revision = the board revision from marketing_weekly_tasks (with or without include_done it is the same); a stale revision is refused with revision_conflict: re-read the board and retry once. Atomic idempotency/history contract; does not send or publish." if name=="marketing_task_create" else "Apply only the explicitly requested "+name.replace("marketing_","").replace("_"," ")+" through the native atomic revision/idempotency/history contract. Does not send, publish, refresh providers or change evidence scoring. Current ownership/role is enforced and application write activation is required."),schemas[name],scope,
              lambda p,a,name=name:c.backend.extended_write(name,p,a),read_only=False,destructive=name not in {'marketing_test_restore','marketing_task_create'})
