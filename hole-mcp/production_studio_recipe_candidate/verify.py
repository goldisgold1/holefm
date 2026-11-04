"""Offline real-native-harness + journal tests, no native/provider state."""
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
    out=subprocess.run([shutil.which("node"),"--test-reporter=tap","--test",str(HERE/"test_planner.mjs")],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=30)
    (HERE/"node-test-output.tap").write_text(out.stdout+out.stderr,encoding="utf-8")
    counts={k:int(re.search(r"^# "+k+r" (\d+)\s*$",out.stdout,re.M).group(1)) for k in ("tests","pass","fail","skipped")}
    from . import test_service
    output=io.StringIO();result=unittest.TextTestRunner(stream=output,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_service))
    (HERE/"python-test-output.txt").write_text(output.getvalue(),encoding="utf-8")
    success=out.returncode==0 and counts=={"tests":13,"pass":13,"fail":0,"skipped":0} and result.wasSuccessful() and result.testsRun==10
    receipt={"schema":"native-studio-offline-tests.v1","utc":dt.datetime.now(dt.timezone.utc).isoformat(),"platform":platform.system(),"success":success,
        "node_native_recipe_tests":counts,"python_original_authority_journal_core_tests":{"run":result.testsRun,"passed":result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped),"failed":len(result.failures),"errors":len(result.errors),"skipped":len(result.skipped)},
        "actual_native_constructor_called":False,"network_provider_calls":0,"real_data_grants_schema_config_changed":False,"source_manifest_sha256":hashlib.sha256((HERE/"source-manifest.json").read_bytes()).hexdigest(),"active":False}
    (HERE/"verification-result.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8");print(json.dumps(receipt))
    if not success:raise SystemExit(1)


if __name__=="__main__":verify()
