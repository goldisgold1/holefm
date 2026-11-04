"""Repeatable zero-network/zero-process source-only workflow verification."""
from contextlib import ExitStack
from datetime import datetime,timezone
import hashlib
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
CORE_SHA="12cfb31214afc0f1cf9c99543b4034e7c08a11fd85cd5f774be320f902a5f614"
SUITES=["test_workflow.WorkflowTests","test_projection.ProjectionTests","test_kling.KlingTests","test_kie.KieTests",
        "test_facts.FactsTests","test_tools.ToolTests","test_rv_review.RVReviewTests","test_release.ReleaseTests"]


def main():
    assert hashlib.sha256((ROOT/'generation_candidate/contract.json').read_bytes()).hexdigest()==CORE_SHA
    output=HERE/'verification';output.mkdir(exist_ok=True)
    attempted={"network":0,"process":0}
    def network(*_a,**_k):attempted['network']+=1;raise AssertionError('real network forbidden in source-only verification')
    def process(*_a,**_k):attempted['process']+=1;raise AssertionError('real child process forbidden in source-only verification')
    started=time.monotonic();reports=[];log=io.StringIO()
    with ExitStack() as stack:
        for name in ('connect','connect_ex'):stack.enter_context(patch.object(socket.socket,name,network))
        for name in ('create_connection','getaddrinfo','gethostbyname','gethostbyname_ex'):stack.enter_context(patch.object(socket,name,network))
        for name in ('Popen','run','call','check_call','check_output'):stack.enter_context(patch.object(subprocess,name,process))
        for suffix in SUITES:
            print('verify '+suffix,flush=True)
            suite=unittest.defaultTestLoader.loadTestsFromName('production_reel_workflow_candidate.'+suffix)
            before=time.monotonic();result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
            reports.append({"suite":suffix,"tests":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),
                "skipped":[{"test":str(test),"reason":reason} for test,reason in result.skipped],"seconds":round(time.monotonic()-before,3)})
    ok=all(not r['errors'] and not r['failures'] for r in reports) and attempted=={'network':0,'process':0}
    (output/'windows-offline-tests.txt').write_text(log.getvalue(),encoding='utf-8',newline='\n')
    evidence={"schema":"reels-native-workflow-verification.v1","verified_at":datetime.now(timezone.utc).isoformat(),"platform":sys.platform,
        "ok":ok,"tests":sum(r['tests'] for r in reports),"failures":sum(r['failures'] for r in reports),"errors":sum(r['errors'] for r in reports),
        "skipped":sum(len(r['skipped']) for r in reports),"elapsed_seconds":round(time.monotonic()-started,3),"suites":reports,
        "real_network_attempts":attempted['network'],"real_child_process_attempts":attempted['process'],"actual_provider_calls":0,"actual_paid_calls":0,
        "actual_spend":0,"live_writes":0,"new_grants_or_credentials":0,"registered_or_deployed":False,
        "original_core16_sha256":CORE_SHA,"core16_unchanged":True,
        "contract_sha256":hashlib.sha256((HERE/'contract.json').read_bytes()).hexdigest(),
        "native_source_manifest_sha256":hashlib.sha256((HERE/'native-source-manifest.json').read_bytes()).hexdigest(),
        "fixture_limits":["video bytes/probes/render transport synthetic; no visual/audio quality claimed","original JWT/SSO/grants/nonce/CSRF/immutable decision/native scoring/core release executed",
            "actual PIL input decode; native Kie methods/Kling parsers with explicit injected transports","all budget amounts fixture reservations, never spend",
            "no production latency/Linux admission/large-media/live source/account proof","four older desktop Marketing pins retained pending root semantic rebase"],
        "release_evidence":"two generic final-browser/core cases: exact pack/original previews -> current receipt -> frozen batch release; revoked edit invalidates receipt; no publication",
        "frozen_edits":False}
    (HERE/'verification-result.json').write_text(json.dumps(evidence,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({"ok":ok,"tests":evidence['tests'],"skipped":evidence['skipped'],"elapsed_seconds":evidence['elapsed_seconds'],"attempted":attempted}),flush=True)
    return 0 if ok else 1

if __name__=='__main__':raise SystemExit(main())
