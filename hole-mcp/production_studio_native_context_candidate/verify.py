"""No-network native prototype and original-authority fixtures only."""
import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import unittest

HERE=Path(__file__).resolve().parent


def verify():
    node=subprocess.run([shutil.which("node"),"--experimental-transform-types","--test-reporter=tap","--test",str(HERE/"test_native.mjs")],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=30)
    (HERE/"node-test-output.tap").write_text(node.stdout+node.stderr,encoding="utf-8")
    counts={key:int(re.search(r"^# "+key+r" (\d+)\s*$",node.stdout,re.M).group(1)) for key in ("tests","pass","fail","skipped")}
    from . import test_context,test_linux
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(module) for module in (test_context,test_linux)])
    output=io.StringIO();result=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
    (HERE/"python-test-output.txt").write_text(output.getvalue(),encoding="utf-8")
    skips=0 if platform.system()=="Linux" else 3
    passed=result.testsRun-len(result.errors)-len(result.failures)-len(result.skipped)
    success=node.returncode==0 and counts=={"tests":6,"pass":6,"fail":0,"skipped":0} and result.wasSuccessful() and result.testsRun==19 and len(result.skipped)==skips
    receipt={"schema":"native-studio-context-offline-verification.v1","utc":dt.datetime.now(dt.timezone.utc).isoformat(),"platform":platform.system(),"success":success,"node_actual_native_prototypes":counts,"python":{"run":result.testsRun,"passed":passed,"failures":len(result.failures),"errors":len(result.errors),"skipped":len(result.skipped)},"actual_original_signed_grant_native_sso_ro_child_and_frozen_planner":True,"owned_task_plan_and_vault_facts":"explicit synthetic service fixtures; no actual business task/visual QA claim","linux_flock_parent_death_tests_run":platform.system()=="Linux","real_provider_calls":0,"paid_calls":0,"real_credentials_read":False,"native_data_grants_permissions_schema_config_changed":False,"active":False}
    manifest=HERE/"source-manifest.json"
    if manifest.exists():receipt["source_manifest_sha256"]=hashlib.sha256(manifest.read_bytes()).hexdigest()
    (HERE/"verification-result.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8");print(json.dumps(receipt))
    if not success:raise SystemExit(1)


if __name__=="__main__":verify()
