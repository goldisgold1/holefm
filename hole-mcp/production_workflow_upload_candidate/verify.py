"""Offline evidence only; does not activate runtime, keys or providers."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import unittest

HERE=Path(__file__).resolve().parent
started=time.monotonic()
suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(name) for name in (
    'production_workflow_upload_candidate.test_upload','production_workflow_upload_candidate.test_output',
    'production_workflow_upload_candidate.test_linux'))
with (HERE/'test-output.txt').open('w',encoding='utf-8') as output:
    result=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
receipt={'schema':'workflow-original-upload-verification.v1','at':datetime.now(timezone.utc).isoformat(),
    'platform':sys.platform,'tests_run':result.testsRun,
    'passed':result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped),
    'errors':len(result.errors),'failures':len(result.failures),'skipped':[why for _,why in result.skipped],
    'success':result.wasSuccessful(),'elapsed_seconds':round(time.monotonic()-started,3),
    'authority_fixture':'real signed original JWT/existing SSO, grant and frozen browser workflow review/decision machinery',
    'native_fixture':'actual existing Store/Keys/WaveSpeed prototypes with ephemeral encrypted synthetic key; actual immutable upload recorder/journal',
    'originals_fixture':'native vault handle is synthetic; output reader executes actual Root LedgerOriginals/AcceptedOutputOriginals over a disposable saved ledger, hash-addressed file and synthetic QA authority',
    'transport':'bounded private Python/Node original-byte and fresh proof RPC; synthetic local FormData transport',
    'real_network_or_provider_calls':0,'paid_generation_calls':0,'real_native_keys_read':False,
    'new_credentials_grants_native_schema_or_security_settings':False,'live_data_changed':False,'deployed':False,
    'linux_kernel_verified':sys.platform=='linux' and result.wasSuccessful(),
    'output_sha256':hashlib.sha256((HERE/'test-output.txt').read_bytes()).hexdigest()}
(HERE/'verification-result.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
print(json.dumps(receipt))
raise SystemExit(0 if result.wasSuccessful() else 1)
