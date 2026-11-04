"""Concrete current native owned-plan -> browser review -> frozen core bridge.

Projection is read-only preparation, never acceptance. It consumes only actual
native explicit first_frame/storyboard/ordered handoff mappings to owned bytes.
It never guesses an identity reference is an accepted master input.
"""
from dataclasses import dataclass
import copy

from generation_candidate.batch_mcp.validation import canonical, digest
from production_reel_workflow_candidate.contracts import require, identifier
from production_reel_workflow_candidate.compiler import CORE_ROUTES as PRIOR_CORE_ROUTES, MODELS
from .validation import SCHEMA, validate_snapshot
CORE_ROUTES = {**PRIOR_CORE_ROUTES, ("seedance2", "seedance_first_frame"): "seedance_first_frame"}
from production_reel_workflow_candidate.native_bridge import VerifiedVideoPlan


class NativeVideoProjectionV3:
    def __init__(self, owned_plans, contexts, resolver, admission, sources, *, pools, cost_caps, elements=None, enabled=False):
        self.owned, self.contexts, self.resolve, self.admission, self.sources = owned_plans, contexts, resolver, admission, sources
        self.pools, self.caps, self.enabled = pools, copy.deepcopy(cost_caps), enabled
        self.elements = elements

    def project_native_plan(self, incoming, native_plan_id):
        require(self.enabled is True, "native_video_projection_disabled")
        require(callable(self.admission), "shared_native_admission_required")
        identifier(native_plan_id)
        with self.admission():
            self.sources.check()
            p = self.resolve(incoming, frozenset({"production.read", "generation.read"}))
            require((p.tenant,p.subject)==(incoming.tenant,incoming.subject) and (p.tenant,p.owner,p.role)==("main","Vincent","owner"), "owned_native_generate_required")
            record = self.owned.current_owned(incoming, native_plan_id)
            require(record.get("schema")=="native-owned-production-plan.v1" and record.get("owner")=={"tenant":p.tenant,"subject":p.subject,"native_owner_id":"ceo"}, "current_owned_native_plan_required")
            native = record["native_plan"]
            require(native["id"]==native_plan_id and native["digest"]==digest(native["jobs"]) and record["native_plan_digest"]==digest(native), "owned_native_plan_changed")
            task = self.contexts.task_context(p,{"origin":"marketing","task_id":record["task"]["task_id"]})
            permitted_gaps={"native_plan_binding_missing","native_production_link_missing"}
            require(not [b for b in task.get("blockers",[]) if b["code"] not in permitted_gaps], "native_video_task_context_blocked")
            require(task["task_revision"]==record["task"]["task_revision"] and
                    task["canonical_origin"]["canonical_task_key"]==record["task"]["canonical_task_key"], "native_video_task_changed")
            ids=(task.get("linked_records") or {}).get("ids") or {}
            account_id,test_id=ids.get("profile_id"),ids.get("test_id")
            require(account_id and test_id, "native_video_account_test_binding_required")
            native_sources=self.contexts.sources
            test=native_sources.test(p,test_id);decision=test.get("evaluation") or {}
            require((test.get("test") or {}).get("profile_id")==account_id, "native_video_account_test_changed")
            permission=self.sources.get("core/business_state.py","creative_permission")(decision)
            require(permission.get("allowed") is True, "native_video_test_action_blocks_generation")
            stage=decision.get("stage")
            require(stage in {"account_qualification","stage_a","stage_b","stage_c1","stage_c2","usr_repair","pvr_repair","production"}, "native_video_stage_unresolved")
            linked=set(ids.get("ec_ids") or ([ids["ec_id"]] if ids.get("ec_id") else []))
            queue={r["queue_id"]:r for r in record["queue_items"]}
            jobs,bindings,creatives,episodes,routes,seen=[],[],[],[],[],set()
            mode=None
            for saved in native["jobs"]:
                qid=saved["id"];owned=queue.get(qid)
                require(owned is not None,"native_video_queue_binding_missing")
                item=owned["item"];ec_id=item.get("execution_concept_id")
                require(ec_id in linked and ec_id not in seen,"one_owned_provider_master_per_ec_required")
                seen.add(ec_id)
                card=native_sources.card(p,ec_id);work=(card or {}).get("workspace") or {}
                require(card and card.get("status")=="approved" and not work.get("archived_at") and not work.get("deleted_at"), "native_video_ec_not_approved")
                creative=native_sources.creative_digest(card)
                require(creative==work.get("creative_digest") and creative==owned["ec"].get("creative_digest") and
                        work.get("creative_revision")==owned["ec"].get("creative_revision"),"native_video_creative_changed")
                require(any(a.get("test_id")==test_id and a.get("profile_id")==account_id and a.get("creative_digest")==creative and
                            a.get("creative_revision")==work.get("creative_revision") for a in work.get("test_assignments",[])),"native_video_ec_test_assignment_changed")
                require(isinstance(card.get("episode_card"),dict) and card["episode_card"],"native_video_episode_missing")
                route=native_sources.route(item)
                require(route==saved.get("production_route") and not route.get("missing_inputs") and not route.get("warnings") and not route.get("route_audit") and
                        item.get("engine_policy")=="locked", "native_video_route_not_locked_ready")
                engine={"wan3":"wan3","seedance":"seedance2","kling_mc":"kling3_mc"}.get(route.get("engine"))
                core_route=CORE_ROUTES.get((engine,route.get("method")))
                require(core_route is not None,"native_route_needs_versioned_core_export")
                intent=saved.get("intent")
                require(intent==item.get("intent") and intent in {"direct_copy","reference_led","remix","original_creative","matched_retest"},"native_video_creative_mode_changed")
                require(mode is None or mode==intent,"one_native_creative_mode_per_plan_required");mode=intent
                require(stage not in {"account_qualification","stage_a"} or mode=="direct_copy","early_stage_owner_direct_copy_required")
                iterative=saved.get("iterative_context") or {}
                require((iterative.get("test_id"),iterative.get("stage"),iterative.get("execution_concept_id"),iterative.get("ofm_action"))==
                        (test_id,stage,ec_id,decision.get("next_action")),"native_video_saved_test_context_changed")
                assets=owned["assets"]
                def resolve_location(location, role):
                    found=[a for a in assets if a["location"]==location]
                    require(len(found)==1,"native_video_explicit_owned_input_missing")
                    a=found[0]
                    require(a.get("sha256") and a.get("bytes") and a.get("native_asset_id"),"native_video_original_input_hash_missing")
                    bindings.append({"job_key":"video-"+qid,"role":role,"native_asset_id":a["native_asset_id"],"sha256":a["sha256"],
                                     "mime":a["mime"],"bytes":a["bytes"],"native_record_digest":a["native_record_digest"],"original_role":a["role"]})
                    return {"role":role,"asset_id":"asset_"+a["sha256"],"sha256":a["sha256"]}
                raw_settings=saved.get("settings") or {}
                handoff=(saved.get("storyboard_plan") or {}).get("handoff") or {}
                element_receipt=None
                if core_route in {"wan_storyboard","seedance_storyboard"}:
                    require(handoff.get("ready_to_submit") is True and handoff.get("model")==MODELS[engine] and handoff.get("provider")=="kie", "saved_native_storyboard_handoff_required")
                    h=handoff["input"];roles=handoff.get("reference_roles") or []
                    require(not h.get("reference_video_urls") and not h.get("reference_audio_urls") and not h.get("first_frame_url") and
                            roles and roles[0].get("role")=="storyboard" and [r.get("url") for r in roles]==h.get("reference_image_urls") and
                            [r.get("index") for r in roles]==list(range(1,len(roles)+1)),"native_handoff_order_or_route_needs_versioned_export")
                    inputs=[resolve_location(r["url"],r["role"]) for r in roles]
                    settings_source=h;prompt=h.get("prompt")
                elif core_route in {"wan_one_take", "seedance_first_frame"}:
                    require(item.get("first_frame"),"native_video_explicit_first_frame_required")
                    inputs=[resolve_location(item["first_frame"],"first_frame")]
                    settings_source=raw_settings;prompt=saved.get("generation_prompt")
                else:
                    require(item.get("first_frame") and item.get("source_video"),"native_kling_explicit_frame_motion_required")
                    inputs=[resolve_location(item["first_frame"],"first_frame"),resolve_location(item["source_video"],"driving_video")]
                    require(self.elements is not None,"native_saved_element_verifier_required")
                    element_receipt=self.elements.current(incoming,record,qid)
                    require(element_receipt.frame_sha256==inputs[0]["sha256"] and element_receipt.source_sha256==inputs[1]["sha256"] and
                            element_receipt.model==MODELS[engine],"native_kling_element_original_binding_changed")
                    prompt="<<<"+element_receipt.element_id+">>>"
                    require(saved.get("generation_prompt") in {None,"",prompt},"native_kling_performance_prompt_not_authorized")
                    settings_source=raw_settings
                require(isinstance(prompt,str) and prompt and prompt==prompt.strip() and not saved.get("negative_prompt"),"native_video_exact_prompt_required")
                duration=settings_source.get("duration_seconds",settings_source.get("duration"))
                if core_route == "seedance_first_frame":
                    require(type(duration) is int and 4 <= duration <= 15, "native_seedance_first_frame_duration_required")
                require(type(duration) is int and 2<=duration<=30,"native_video_exact_duration_required")
                if engine=="kling3_mc":
                    require(settings_source.get("resolution")=="1080p","native_video_fixed_delivery_policy_required")
                    settings={"duration_seconds":duration,"resolution":"1080p","keep_original_sound":True,"motion_direction":"motion_direction",
                              "element_id":element_receipt.element_id,"bind_name":element_receipt.element_name,"output_count":1}
                    provider,pool,unit="kling","kling_video","credits_milli"
                else:
                    require(str(settings_source.get("resolution","")).lower()=="720p" and settings_source.get("aspect_ratio")=="9:16" and
                            settings_source.get("nsfw_checker",False) is False,"native_video_fixed_delivery_policy_required")
                    audio=settings_source.get("audio",True) if engine=="wan3" else settings_source.get("generate_audio",True)
                    require(type(audio) is bool,"native_video_exact_audio_setting_required")
                    settings={"duration_seconds":duration,"resolution":"720p","aspect_ratio":"9:16","audio_mode":"generate" if audio else "no_generation_audio",
                              "output_count":1,"reference_video_charge_approved":False}
                    provider,pool,unit="kie","kie_video","usd_micros"
                variants=[r.get("id") for r in card.get("variants",[])]
                require(len(variants)==3 and len(set(variants))==3 and item.get("reel_variant_id") in variants,"native_three_offline_rv_bindings_required")
                cap=self.caps.get((provider,core_route))
                require(isinstance(cap,dict) and set(cap)=={"pool","unit","maximum_cost","reference"} and cap["pool"]==pool and cap["unit"]==unit and
                        type(cap["maximum_cost"]) is int and cap["maximum_cost"]>0 and cap["reference"],"explicit_operator_video_cost_cap_required")
                required=self.sources.get("core/production_qa.py","required_checks")({"production_route":route,"intent":intent,"source_video":saved.get("source_video")})
                jobs.append({"key":"video-"+qid,"ec_id":ec_id,"stage":"video_master","route":core_route,"provider":provider,"pool":pool,"model":MODELS[engine],
                    "candidate":1,"prompt":prompt,"negative_prompt":"","settings":settings,
                    "inputs":inputs,"dependencies":[],"max_cost":cap["maximum_cost"],"unit":cap["unit"],"required_qa_locks":required,"reel_variant_ids":variants})
                creatives.append({"ec_id":ec_id,"digest":creative,"revision":work["creative_revision"]})
                episodes.append({"ec_id":ec_id,"digest":digest(card["episode_card"])})
                routes.append({"queue_id":qid,"route":route,"native_settings":raw_settings,"handoff_digest":digest(handoff),"cap_reference":cap["reference"],
                               "verified_element_reference":element_receipt.reference if element_receipt else None})
            require(jobs and len(jobs)<=128,"native_video_job_bound_required")
            gates={"ec_digest":digest(creatives),"episode_digest":digest(episodes),
                   "route_digest":digest({"native_routes":routes,"native_compiler_source":self.sources.digest,"export_contract":SCHEMA}),"assets_digest":digest(bindings),
                   "ofm_digest":digest({"decision":decision,"permission":permission}),"qa_profile_digest":digest([j["required_qa_locks"] for j in jobs])}
            details={"schema":"accepted-reels-video-plan.v3","native_plan_id":native_plan_id,"native_plan_snapshot_digest":record["native_plan_digest"],
                     "workflow":{"stage":stage,"creative_mode":mode,"pack_kind":"approved_assets","experiment_decision_owner":"human",
                         "allowed_native_action":"generate_approved_assets","account_id":account_id,"test_id":test_id},"gates":gates,"jobs":jobs,
                     "input_bindings":bindings,"native_routes":routes,"source_manifest_digest":self.sources.digest}
            # Review displays only exact bound fields, never native private paths/URLs.
            require(len(canonical(details))<=160000,"native_video_review_size_or_private_fields")
            return details


class BrowserVideoEvidenceV3:
    def __init__(self, reviews, projection): self.reviews,self.projection=reviews,projection
    def read(self,p,record):
        target={"native_plan_id":record["native_plan"]["id"]}
        receipt=self.reviews.require_current(p,"accept_workflow_plan",target)
        require(isinstance(receipt,dict) and set(receipt)=={"reference","proposal_digest","expires_at","proposal"} and receipt["reference"],"current_browser_video_acceptance_required")
        proposal=receipt["proposal"]
        require(digest(proposal)==receipt["proposal_digest"] and proposal.get("target")==target,"browser_video_proposal_identity_changed")
        fresh=self.projection.project_native_plan(p,target["native_plan_id"])
        require(proposal.get("details")==fresh and fresh["native_plan_snapshot_digest"]==record["native_plan_digest"],"browser_video_native_source_changed")
        return VerifiedVideoPlan(p.tenant,p.subject,record["native_plan_digest"],fresh["workflow"],fresh["gates"],tuple(fresh["jobs"]),receipt["reference"])
