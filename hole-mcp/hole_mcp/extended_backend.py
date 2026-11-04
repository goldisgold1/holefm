"""Fixed extended-domain dispatch; no caller-controlled module or endpoint."""
from .security import Fault
from .mutation_result import project as mutation_result
from .task_origin import task_origin
from .test_origin import test_origin


# owner 2026-10-22 (v147): a Reel/EC card can be larger than one tool result (its version history). Over the cap the card
# comes back compact: any part over 30 KB is replaced by {_omitted_bytes, _read_with_path}; path= reads one part.
_CARD_MAX, _CARD_PART, _TEXT_PAGE = 200000, 30000, 150000


def _jsize(v):
    import json as _json
    return len(_json.dumps(v, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8"))


def _card_stub(v, prefix, limit):
    if isinstance(v, dict):
        return {k: _card_part(x, prefix + "." + str(k) if prefix else str(k), limit) for k, x in v.items()}
    if isinstance(v, list):
        return [_card_part(x, prefix + "." + str(i) if prefix else str(i), limit) for i, x in enumerate(v)]
    return v


def _card_part(x, path, limit):
    size = _jsize(x)
    if size <= limit:
        return x
    if isinstance(x, (dict, list)) and len(x) <= 200:
        inner = _card_stub(x, path, limit)
        if _jsize(inner) <= limit * 4:
            return inner
    return {"_omitted_bytes": size, "_read_with_path": path}


def _card_view(card, a):
    rev = (card.get("workspace") or {}).get("revision")
    head = {"card_id": card.get("id"), "revision": rev}
    path = a.get("path")
    if not path:
        size = _jsize(card)
        if size <= _CARD_MAX:
            return {"card": card}
        compact = _card_stub(card, "", _CARD_PART)
        if _jsize(compact) > _CARD_MAX:
            compact = {k: (x if _jsize(x) <= _CARD_PART else {"_omitted_bytes": _jsize(x), "_read_with_path": k}) for k, x in card.items()}
        return {"card": compact, **head, "compact": True, "bytes": size,
                "note": "This card is larger than one tool result. Parts over 30 KB are shown as {_omitted_bytes, _read_with_path}:"
                        " read each with path (e.g. workspace.creative_versions.3). Edit with marketing_reel_card_save and this revision;"
                        " never send a stub back as content."}
    node = card
    for part in str(path).split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.lstrip("-").isdigit() and -len(node) <= int(part) < len(node):
            node = node[int(part)]
        else:
            raise Fault("not_found", "No such part of this card: " + str(path), 404)
    size = _jsize(node)
    if isinstance(node, str) and size > _CARD_MAX:
        off = int(a.get("offset") or 0)
        end = off + _TEXT_PAGE
        return {**head, "path": path, "value": node[off:end], "bytes": size, "offset": off,
                "next_offset": end if end < len(node) else None, "length": len(node)}
    if size > _CARD_MAX:
        return {**head, "path": path, "value": _card_stub(node, str(path), _CARD_PART), "bytes": size, "compact": True,
                "note": "Still larger than one result: read the omitted parts with their _read_with_path."}
    return {**head, "path": path, "value": node, "bytes": size}


def _dossier_view(d, a):
    """v163 (owner 2026-10-25): a dossier fits one result. Inline images are left out (view them on the Research page),
    clusters are compact like marketing_clusters, outlier/recent Reels drop the heavy review blobs; anything still over
    30 KB is a {_omitted_bytes, _read_with_path} stub read with path= (and offset= for long text)."""
    if not isinstance(d, dict):
        return d
    if a.get("path"):
        out = _card_view(d, a)
        out.pop("card_id", None); out.pop("revision", None)
        return out
    size = _jsize(d)
    if size <= _CARD_MAX:
        return d

    def noimg(x, path):
        if isinstance(x, dict):
            return {k: noimg(v, path + "." + str(k) if path else str(k)) for k, v in x.items()}
        if isinstance(x, list):
            return [noimg(v, path + "." + str(i) if path else str(i)) for i, v in enumerate(x)]
        if isinstance(x, str) and x.startswith("data:image") and len(x) > 2000:
            return {"_omitted_bytes": len(x), "_inline_image": True, "_read_with_path": path}
        return x
    out = noimg(d, "")
    heavy = {"cloud_source_review", "source_format_resolution", "source_evidence_history", "source_evidence_continuation",
             "source_preparation", "source_field_evidence", "transcript_text", "contact_sheet", "reel_intelligence"}
    brief = ("id", "version", "status", "label", "primary_role", "intended_viral_mechanism", "evidence_status")

    def cluster(c):
        if not isinstance(c, dict):
            return c
        o = {k: v for k, v in c.items() if k not in ("source_reels", "test_brief", "example_reels")}
        o["source_reel_ids"] = [r.get("content_id") for r in c.get("source_reels") or [] if isinstance(r, dict)]
        o["source_reel_count"] = len(c.get("source_reels") or [])
        o["example_reel_ids"] = [r.get("content_id") if isinstance(r, dict) else r for r in c.get("example_reels") or []]
        tb = c.get("test_brief")
        o["test_brief"] = {k: tb.get(k) for k in brief} if isinstance(tb, dict) else tb
        return o
    if isinstance(out.get("clusters"), list):
        out["clusters"] = [cluster(c) for c in out["clusters"]]
    for k in ("outlier_reels", "recent_reels"):
        if isinstance(out.get(k), list):
            out[k] = [{kk: (vv if kk not in heavy else {"_omitted_bytes": _jsize(vv), "_read_with_path": f"{k}.{i}.{kk}"})
                       for kk, vv in r.items()} if isinstance(r, dict) else r for i, r in enumerate(out[k])]
    if _jsize(out) > _CARD_MAX:
        out = _card_stub(out, "", _CARD_PART)
    if _jsize(out) > _CARD_MAX:
        out = {k: (x if _jsize(x) <= _CARD_PART else {"_omitted_bytes": _jsize(x), "_read_with_path": k}) for k, x in out.items()}
    out["_compact"] = {"bytes": size, "note": "Larger than one result: inline images left out, clusters compact (full cluster:"
                       " marketing_cluster_edit_context), other big parts are {_omitted_bytes, _read_with_path} stubs: read one"
                       " with path (and offset for long text)."}
    return out


class ExtendedBackend:
    def _extended_allowed(self,name,p,write=False):
        from .extended import READS,WRITES
        known=WRITES if write else READS
        if name not in known or not self.config.get("enable_extended_catalog",False):
            raise Fault("capability_unavailable","This additional tool has not been enabled",403)
        if write and not self.config.get("enable_self_mutations" if name.startswith("self_") else "enable_marketing_mutations",False):
            raise Fault("activation_required","Application write access is not activated",403)
        if name.startswith("marketing_"):
            self._market(p)
        if write and name in {"marketing_test_plan_update","marketing_test_archive","marketing_test_restore","marketing_account_check_record","marketing_account_enroll_fresh"} and p.role!="owner":
            raise Fault("forbidden","Only the existing agency owner can make this change",403)

    def extended_read(self,name,p,a):
        self._extended_allowed(name,p)
        if name=='self_task_create_context':return self.node.call('self.task_create_context',p,a)
        if name.startswith("self_") or name.startswith("chatting_"):
            return self.node.call("extended."+name,p,a)
        try:
            with self._read_context():
                if name=="marketing_business_widgets":
                    raw=self._m("business_view").build()
                    return {k:self._page(v,a) if isinstance(v,list) else v for k,v in raw.items()}
                if name=="marketing_production_health":
                    raw=self._m("production_health").build()
                    return {k:self._page(v,a) if isinstance(v,list) else v for k,v in raw.items()}
                if name=="marketing_funnel_cached":
                    mod=self._m("funnel_period")
                    return {"periods":{key:mod.cached(key) for key in mod.PERIODS},"_freshness":{"provider_observed_at":None,"source":"existing period caches only"}}
                if name=="marketing_carousel_qualification":
                    raw=self._m("carousel_qualification").dataset(a.get("profile_id"))
                    return {k:self._page(v,a) if isinstance(v,list) else v for k,v in raw.items()}
                if name=="marketing_storyboards":
                    mod=self._m("storyboard_pipeline")
                    if a.get("package_id"):
                        package=mod.get_package(a["package_id"])
                        if package is None:raise Fault("not_found","Storyboard package not found",404)
                        return {"package":package}
                    return {"packages":self._page(mod.list_packages(),a)}
                if name=="marketing_test_design":
                    return self._m("test_design").get()
                if name=="marketing_polaris_cached":
                    data=self._m("polaris").cached(a.get("window","30"))
                    return {"observation":data,"cache_available":data is not None}
                if name=="marketing_production_factory":
                    accounts=self._m("control_center").build().get("accounts") or []
                    if a.get("profile_id"):accounts=[x for x in accounts if (x.get("profile_id") or x.get("id"))==a["profile_id"]]
                    def fac(x):
                        f=dict(x.get("factory") or {})
                        for k in ("content_tests","funnel_tests"):
                            if isinstance(f.get(k),list):f[k]=self._page(f[k],a)
                        if isinstance(f.get("plan"),dict):  # v210: expected_revision for marketing_production_factory_update
                            import hashlib as _h,json as _j
                            f["plan_revision"]=_h.sha256(_j.dumps(f["plan"],sort_keys=True,separators=(",",":"),ensure_ascii=False,default=str).encode()).hexdigest()
                        self._m("production_override").annotate_factory(f,x.get("profile_id") or x.get("id"))  # v212: owner_override flag per cluster
                        return {"profile_id":x.get("profile_id") or x.get("id"),"label":x.get("label") or x.get("name"),"factory":f}
                    S=self._m("state");GQ=self._m("genqueue");PR=self._m("production_router")
                    q=S.get_gen_queue()
                    return {"accounts":[fac(x) for x in accounts],"gen_queue":{"items":self._page(q if isinstance(q,list) else [],a),"latest_plan":GQ.latest_plan()},
                            "routes":{"matrix":PR.explain_matrix(),"audit":PR.audit_registry()}}
                if name=="marketing_research_workspace":
                    raw=self._m("research_workspace").snapshot()
                    return {k:self._page(v,a) if isinstance(v,list) else v for k,v in raw.items()}
                if name=="marketing_competitor_dossier":
                    return _dossier_view(self._m("research_workspace").creator_dossier(a["handle"]),a)
                if name=="marketing_clusters":
                    # 2026-10-19: compact list. Full cluster rows carry every source Reel and the whole test brief (up to
                    # ~270 KB each), which overflowed the result bound at any page size. Detail: marketing_cluster_edit_context.
                    data=self._m("cluster_intelligence").dataset()
                    brief=("id","version","status","label","primary_role","intended_viral_mechanism","evidence_status")
                    heavy={"cloud_source_review","source_format_resolution","source_evidence_history","source_evidence_continuation",
                           "source_preparation","source_field_evidence","transcript_text","contact_sheet","reel_intelligence"}
                    def cluster(c):
                        out={k:v for k,v in c.items() if k not in ("source_reels","test_brief","example_reels")}
                        out["source_reel_ids"]=[r.get("content_id") for r in c.get("source_reels") or [] if isinstance(r,dict)]
                        out["source_reel_count"]=len(c.get("source_reels") or [])
                        out["example_reel_ids"]=[r.get("content_id") if isinstance(r,dict) else r for r in c.get("example_reels") or []]
                        tb=c.get("test_brief");out["test_brief"]={k:tb.get(k) for k in brief} if isinstance(tb,dict) else tb
                        return out
                    reels=self._page([{k:v for k,v in r.items() if k not in heavy} for r in data.get("reels",[])],a)
                    clusters=self._page([cluster(c) for c in data.get("clusters",[])],a)
                    import json as _json
                    while reels["items"] and len(_json.dumps({"c":clusters,"r":reels},default=str))>200000:
                        reels["items"]=reels["items"][:len(reels["items"])//2]
                        nxt=reels["offset"]+len(reels["items"]);reels["next_offset"]=nxt if nxt<reels["total"] else None
                    return {"clusters":clusters,
                            "reels":reels,
                            **{k:data.get(k) for k in ("target","boundaries","coverage","evidence_date")},
                            "detail":"One cluster's full source Reels and test brief, or one source Reel: marketing_cluster_edit_context"}
                if name=="marketing_parent_cards":
                    state=self._m("state").get_business_state()
                    return self._m("parent_cards").view((state.get("active_icp")or{}).get("id"),(state.get("active_position")or{}).get("id"),(state.get("active_brand_core")or{}).get("id"))
                if name=="marketing_reel_cards":
                    # Native pagination is page-based. Read just enough bounded
                    # rows to honor this tool's offset, without changing records.
                    limit=a.get("limit",20);offset=a.get("offset",0)
                    mod=self._m('reel_workspace');start=offset//limit;within=offset%limit
                    data=mod.query_cards(view=a.get('view','active'),test_id=a.get('test_id',''),page=start+1,limit=limit)
                    rows=data['cards'][within:]
                    if within and len(rows)<limit and data.get('has_more'):
                        rows+=mod.query_cards(view=a.get('view','active'),test_id=a.get('test_id',''),page=start+2,limit=limit)['cards'][:limit-len(rows)]
                    return {'cards':rows,'total':data['total'],'offset':offset,'next_offset':offset+len(rows) if offset+len(rows)<data['total'] else None,'counts':data.get('counts',{})}
                if name=="marketing_reel_card_detail":
                    card=self._m("reel_workspace").get_card(a["card_id"])
                    if card is None:raise Fault("not_found","Card not found in this workspace",404)
                    return _card_view(card,a)
                if name=="marketing_test_management_detail":
                    return self._m("test_management").view(a["test_id"])
                if name=="marketing_test_archive_list":
                    raw=self._m("test_management").list_archived()
                    return {k:self._page(v,a) if isinstance(v,list) else v for k,v in raw.items()}
        except Fault:
            raise
        except ValueError as exc:
            raise Fault(getattr(exc,"code","invalid_read"),"The current domain rejected this read",getattr(exc,"status",400)) from None
        raise Fault("unknown_tool","Unsupported extended read",404)

    def _owned_task(self,p,task_id):
        if not p.task_owner_id:
            raise Fault("activation_required","An approved subject-to-task-owner binding is required",403)
        detail=self.marketing_task_detail(p,{"task_id":task_id})
        # v187 owner 2026-10-26 (X2): the owner identity (ceo = Vincent) may change any card
        if (detail.get("task")or{}).get("owner")!=p.task_owner_id and not (p.tenant=="main" and p.role=="owner" and p.task_owner_id=="ceo"):
            raise Fault("forbidden","Another person's task cannot be changed",403)

    def extended_write(self,name,p,a):
        self._extended_allowed(name,p,write=True)
        if self.write_client:return self.write_client.call(name,a)
        if name.startswith("self_"):
            if not self.writer or not p.self_account_id:
                raise Fault("activation_required","Self task writes have not been activated",403)
            return self.writer.call({'self_task_create':'self.task_create','self_task_update':'self.task_update','self_task_schedule':'self.task_schedule','self_task_archive':'self.task_archive'}[name],p,a)
        edit={k:a[k] for k in ("expected_revision","request_id","reason")}
        try:
            if name in {"marketing_task_create","marketing_task_status"}:
                if not p.task_owner_id:
                    raise Fault("activation_required","An approved subject-to-task-owner binding is required",403)
                if name=="marketing_task_create":
                    patch={k:v for k,v in a.items() if k not in edit and k!="owner"}
                    # owner 2026-10-25: a Grok bot hands a card to another bot; anything else stays the caller's own card
                    # v162: a new card may also go to a person (ceo = Vincent, coo = Elle); create only, never a re-assignment
                    patch["owner"]=a["owner"] if a.get("owner") in ("chief","strategist","producer","publisher","analyst","growth","ceo","coo") else p.task_owner_id
                    action="create";task_id=None
                else:
                    self._owned_task(p,a["task_id"])
                    patch={k:a[k] for k in ("status","done_evidence") if k in a}
                    action="status";task_id=a["task_id"]
                    # v201 (task_v201 D): the owner identity (the Chief of Staff's connection) closes any card with
                    # evidence; the checks still open are ticked on close and named in the evidence
                    if patch.get("status")=="done" and p.tenant=="main" and p.role=="owner" and p.task_owner_id=="ceo":
                        row=(self.marketing_task_detail(p,{"task_id":a["task_id"]}).get("task") or {})
                        ev=str(patch.get("done_evidence") or row.get("done_evidence") or "")
                        left=[c["text"] for c in row.get("done_checks") or [] if not c.get("done")]
                        if left and ev.strip():
                            patch["done_checks"]=[{"text":c["text"],"done":True} for c in row.get("done_checks") or []]
                            patch["done_evidence"]=(ev+"\n[v201: closed with evidence by the owner identity; checks ticked on close: "+"; ".join(left)+"]")[-8000:]
                with self._m("state").campaigns_lock():
                    planner=self._m('work_planning')
                    with task_origin(planner,p,a):result=planner.apply(action,task_id=task_id,patch=patch,**edit)
            elif name in {"marketing_account_check_record","marketing_account_enroll_fresh"}:
                enroll=name=="marketing_account_enroll_fresh"
                patch={} if enroll else {"checks":{a["check_id"]:{"confirmed":a["confirmed"],"evidence":a["evidence"]}}}
                result=self._m("fresh_accounts").apply(a["account_id"],"enroll" if enroll else "update",patch=patch,**edit)
            elif name in {"marketing_test_plan_update","marketing_test_archive","marketing_test_restore"}:
                action={"marketing_test_plan_update":"update","marketing_test_archive":"archive","marketing_test_restore":"restore"}[name]
                state=self._m('state');manager=self._m('test_management')
                with state.campaigns_lock():
                    with test_origin(state,p,a):saved=manager.apply(a["test_id"],action,patch=a.get("patch",{}),**edit)
                    # The native context manager commits after forming its result.
                    # Re-read inside the same lock so the revision includes the stamp.
                    result={**manager.view(a['test_id']),'replayed':saved.get('replayed',False)}
            else:
                raise Fault("unknown_tool","Unsupported write",404)
            with self.cache_lock:self.cache.clear()
            return mutation_result(result,'task' if name.startswith('marketing_task_') else 'test' if name.startswith('marketing_test_') else 'account')
        except Fault:
            raise
        except ValueError as exc:
            code=getattr(exc,"code","invalid_edit")
            if code=="revision_conflict":
                raise Fault(code,"Stale revision: re-read the board (marketing_weekly_tasks or marketing_task_detail) and retry once with its revision",getattr(exc,"status",409)) from None
            if name.startswith("marketing_task_") and str(exc).strip():
                raise Fault(code,"The canonical backend rejected this change: "+str(exc).strip()[:300],getattr(exc,"status",400)) from None
            raise Fault(code,"The canonical backend rejected this change",getattr(exc,"status",400)) from None
