"""Offline named-class verification, with no duplicate imported test cases."""
from contextlib import ExitStack
from datetime import datetime,timezone
import hashlib
import io
import json
from pathlib import Path
import socket
import sys
import time
import unittest
import argparse
from unittest.mock import patch

HERE=Path(__file__).resolve().parent;WORK=HERE.parent
sys.path.insert(0,str(WORK/'full_shared_patch/connector'))
SUITES=(
 'test_engine.EngineTests','test_access.Tests','test_catalog.CatalogTests',
 'test_saved_reads.SavedReadTests','test_http.WorkflowHTTPTests','test_factory.FactoryPolicyTests',
 'test_assets_sources.AssetSourceTests','test_worker.WorkerTests',
 'test_native_identity.NativeIdentityTests',
 'test_source_guard.SourceGuardTests','test_source_guard.AssembledSourceTests',
 'test_composition.CompositionTests')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--without-full-flow',action='store_true')
    args=parser.parse_args()
    output=WORK/'production_validation';output.mkdir(exist_ok=True)
    started=time.monotonic();network_attempts=[];reports=[];log=io.StringIO();identities=set()
    def network(*_a,**_kw):network_attempts.append('blocked');raise AssertionError('Real network forbidden in offline workflow verification')
    with ExitStack() as stack:
        for name in ('connect','connect_ex'):stack.enter_context(patch.object(socket.socket,name,network))
        for name in ('create_connection','getaddrinfo','gethostbyname','gethostbyname_ex'):stack.enter_context(patch.object(socket,name,network))
        for suffix in SUITES:
            if args.without_full_flow and suffix=='test_composition.CompositionTests':continue
            full='production_workflow_gateway_candidate.'+suffix
            suite=unittest.defaultTestLoader.loadTestsFromName(full)
            def ids(s):
                for item in s:
                    if isinstance(item,unittest.TestSuite):yield from ids(item)
                    else:yield item.id()
            current=list(ids(suite))
            if len(current)!=len(set(current)) or identities.intersection(current):raise ValueError('Duplicate test identity')
            identities.update(current);before=time.monotonic()
            print('verify '+suffix,flush=True)
            result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
            reports.append({'suite':suffix,'tests':result.testsRun,
                'passed':result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped),
                'failures':len(result.failures),'errors':len(result.errors),'skips':[str(test) for test,_ in result.skipped],
                'seconds':round(time.monotonic()-before,3)})
    success=all(not r['failures'] and not r['errors'] for r in reports) and not network_attempts
    at=datetime.now(timezone.utc);stamp=at.strftime('%Y%m%d-%H%M%S')
    receipt={'schema':'whole-workflow-root-offline-verification.v1','at':at.isoformat(),'success':success,
        'tests':sum(r['tests'] for r in reports),'unique_test_identities':len(identities),
        'passed':sum(r['passed'] for r in reports),'skipped':sum(len(r['skips']) for r in reports),
        'seconds':round(time.monotonic()-started,3),'suites':reports,'platform':sys.platform,
        'real_network_attempts':len(network_attempts),'real_provider_calls':0,'real_paid_calls':0,
        'real_child_processes':'actual local Node, Python, ffmpeg/ffprobe; no provider CLI process',
        'full_studio_flow_executed':not args.without_full_flow,
        'full_studio_flow':'signed original request -> native saved Store/compiler -> browser creative/paid -> one synthetic dispatch -> collected original hash -> actual ffprobe -> browser QA -> release' if not args.without_full_flow else 'Separate observed full-flow receipt required',
        'fixture_boundaries':['owned native task/plan service and input streams','upload receipts','provider session/DNS/HTTPS','Windows admission lock'],
        'actual_reconciled_package_import_guard':True,'linux_verified':False,'registered':False,'deployed':False,
        'source_files':{p.relative_to(WORK).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(HERE.glob('*.py'))}}
    path=output/('workflow-local-final-'+stamp+'.json');path.write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    (output/('workflow-local-final-'+stamp+'.txt')).write_text(log.getvalue(),encoding='utf-8')
    print(json.dumps({'receipt':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'success':success,'tests':receipt['tests'],'passed':receipt['passed'],'skipped':receipt['skipped'],'seconds':receipt['seconds']}),flush=True)
    if not success:print(log.getvalue());return 1
    return 0

if __name__=='__main__':raise SystemExit(main())
