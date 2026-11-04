"""Run saved Playwright CLI checks against the isolated bridge editor and keep concise receipts."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
CLI = Path(r"C:\Users\Administrator\AppData\Local\npm-cache\_npx\31e32ef8478fbf80\node_modules\@playwright\cli\playwright-cli.js")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def main():
    parser=argparse.ArgumentParser();parser.add_argument("name");parser.add_argument("--origin",required=True);parser.add_argument("--session",default="bridge-parity");parser.add_argument("--reset",action="store_true")
    args=parser.parse_args()
    if not args.origin.startswith("http://127.0.0.1:"):
        raise SystemExit("Use an isolated loopback preview")
    with urllib.request.urlopen(args.origin+"/api/bridge/status") as response:
        assert json.load(response).get("preview") is True
    command=["node",str(CLI),"-s="+args.session]
    if args.reset:
        urllib.request.urlopen(urllib.request.Request(args.origin+"/__preview/reset",method="POST")).close()
        subprocess.run(command+["reload"],cwd=ROOT,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=40,check=True)
    run=subprocess.run(command+["run-code","--filename","scripts/"+args.name+".js"],cwd=ROOT,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=180)
    output=run.stdout+run.stderr
    target=ROOT/"output/bridge-editor";target.mkdir(parents=True,exist_ok=True)
    (target/(args.name+".log")).write_text(output,encoding="utf-8")
    if run.returncode or "### Error" in output or "### Result\n" not in output:
        print(output[:2200]);raise SystemExit(1)
    result=json.loads(output.split("### Result\n",1)[1].split("\n###",1)[0].strip())
    (target/(args.name+".json")).write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"suite":args.name,"passed":result.get("passed"),"receipt":str(target/(args.name+".json"))}))

if __name__=="__main__":
    main()
