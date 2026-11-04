"""Local synthetic native authority/browser tests; no live server operations."""
import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import platform
import unittest

HERE=Path(__file__).resolve().parent


def verify():
    from . import test_review
    output=io.StringIO();result=unittest.TextTestRunner(stream=output,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_review))
    (HERE/"test-output.txt").write_text(output.getvalue(),encoding="utf-8")
    receipt={"schema":"workflow-browser-review-offline-tests.v1","utc":dt.datetime.now(dt.timezone.utc).isoformat(),"platform":platform.system(),"success":result.wasSuccessful() and result.testsRun==16,"tests":result.testsRun,"passed":result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped),"failures":len(result.failures),"errors":len(result.errors),"skips":len(result.skipped),"signed_original_grant_native_sso_and_frozen_browser_flow":True,"vault_bytes_probe_and_inspection":"explicit synthetic fixtures; no actual human/visual/native vault QA claim","linux_kernel_fence_evidence":False,"network_provider_calls":0,"live_native_data_credentials_grants_schema_config_changed":False,"active":False}
    (HERE/"verification-result.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8");print(json.dumps(receipt))
    if not receipt["success"]:raise SystemExit(1)


if __name__=="__main__":verify()
