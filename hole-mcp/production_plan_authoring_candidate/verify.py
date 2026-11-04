"""Disposable current-native fixtures; never starts the application or provider."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import unittest

HERE=Path(__file__).resolve().parent
started=time.monotonic()
with (HERE/'test-output.txt').open('w',encoding='utf-8') as output:
    result=unittest.TextTestRunner(stream=output,verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromName('production_plan_authoring_candidate.test_authoring'))
receipt={'schema':'native-plan-authoring-verification.v1','at':datetime.now(timezone.utc).isoformat(),
    'platform':sys.platform,'tests_run':result.testsRun,
    'passed':result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped),
    'failures':len(result.failures),'errors':len(result.errors),'skipped':[why for _,why in result.skipped],
    'success':result.wasSuccessful(),'elapsed_seconds':round(time.monotonic()-started,3),
    'native_domain_fixture':'actual current genqueue/state/reel_workspace/production_router functions in disposable copied root',
    'authority_fixture':'real signed RS256 original bearer and existing OAuth/SSO readers; Generate/task bridge adapter is synthetic',
    'native_application_or_linux_kernel_verified':False,
    'provider_calls':0,'network_attempted':False,'deployed':False,'new_credentials_or_security_settings':False,
    'output_sha256':hashlib.sha256((HERE/'test-output.txt').read_bytes()).hexdigest()}
(HERE/'verification-result.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
print(json.dumps(receipt))
raise SystemExit(0 if result.wasSuccessful() else 1)
