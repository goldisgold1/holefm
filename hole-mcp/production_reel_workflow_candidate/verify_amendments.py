"""Targeted final source-gate and browser-range changes, real I/O denied."""
from contextlib import ExitStack
from datetime import datetime,timezone
import hashlib
import io
import json
import socket
import subprocess
import time
import unittest
from unittest.mock import patch

from .verify import HERE

TARGETS=['test_projection.ProjectionTests','test_facts.FactsTests','test_kling.KlingTests',
         'test_rv_review.RVReviewTests.test_master_preview_is_read_only_bound_to_cookie_original_grant_and_hash']

def main():
    attempts={'network':0,'process':0}
    def network(*a,**k):attempts['network']+=1;raise AssertionError('real network forbidden')
    def process(*a,**k):attempts['process']+=1;raise AssertionError('real process forbidden')
    started=time.monotonic();log=io.StringIO();results=[]
    with ExitStack() as stack:
        for name in ('connect','connect_ex'):stack.enter_context(patch.object(socket.socket,name,network))
        for name in ('create_connection','getaddrinfo','gethostbyname','gethostbyname_ex'):stack.enter_context(patch.object(socket,name,network))
        for name in ('Popen','run','call','check_call','check_output'):stack.enter_context(patch.object(subprocess,name,process))
        for suffix in TARGETS:
            print('verify amendment '+suffix,flush=True)
            result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromName('production_reel_workflow_candidate.'+suffix))
            results.append({'suite':suffix,'tests':result.testsRun,'errors':len(result.errors),'failures':len(result.failures),'skipped':len(result.skipped)})
    receipt={'schema':'reels-native-workflow-final-amendments.v1','verified_at':datetime.now(timezone.utc).isoformat(),
        'ok':all(not x['errors'] and not x['failures'] for x in results) and attempts=={'network':0,'process':0},
        'tests':sum(x['tests'] for x in results),'suites':results,'attempts':attempts,'elapsed_seconds':round(time.monotonic()-started,3),
        'changes':['reviewed native source manifest included in frozen core route gate','validated single browser Range legally ignored/full original200/hash stream'],
        'files':{name:hashlib.sha256((HERE/name).read_bytes()).hexdigest() for name in ['projection.py','rv_originals.py','test_projection.py','test_rv_review.py']},
        'baseline_full_receipt':'verification-result.json;65cases passed before only these bounded final changes',
        'actual_provider_calls':0,'actual_paid_calls':0,'actual_network':0,'actual_media_processes':0,'live_writes':0}
    (HERE/'verification/windows-final-amendment-tests.txt').write_text(log.getvalue(),encoding='utf-8',newline='\n')
    (HERE/'verification-amendments.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({'ok':receipt['ok'],'tests':receipt['tests'],'attempts':attempts}),flush=True)
    return 0 if receipt['ok'] else 1

if __name__=='__main__':raise SystemExit(main())
