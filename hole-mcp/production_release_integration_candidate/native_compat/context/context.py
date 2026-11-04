"""Exact frozen bounded _run derivative with versioned local worker paths."""
from production_studio_native_context_candidate.context import *
from production_studio_native_context_candidate.context import FixedNativeContextPort as FrozenPort,ContextPins as FrozenPins
HERE=Path(__file__).resolve().parent
WORK=HERE.parents[2]
NATIVE=tuple(json.loads((HERE.parent/'profile.json').read_text())['native_source'])
SOURCE_NAMES=(*NATIVE,'context/native_context.mjs','context/worker.mjs','context/context.py','context/child_exec.py','planner/planner.mjs','planner/source-manifest.json')
class ContextPins(FrozenPins):
    def __init__(self,native_root,expected):
        self.native_root=Path(native_root).absolute();self.expected=dict(expected)
        if set(self.expected)!=set(SOURCE_NAMES):raise StudioError('exact_versioned_context_source_pins_required')
        native=json.loads((HERE.parent/'profile.json').read_text())['native_source']
        if any(self.expected[name]!=want for name,want in native.items()):raise StudioError('explicit_native_writer_profile_required')
    def __call__(self):
        for name,want in self.expected.items():
            path=HERE/name[8:] if name.startswith('context/') else WORK/'production_studio_recipe_candidate'/name[8:] if name.startswith('planner/') else self.native_root/name
            if hashlib.sha256(safe(path).read_bytes()).hexdigest()!=want:raise StudioError('native_context_source_changed')
        return digest(self.expected)
class FixedNativeContextPort(FrozenPort):
    def _run(self,p,action,request):
        capture=action=="capture_catalog";self.owner(p,capture=capture)
        if capture and self.reuse is not True:raise StudioError("existing_owner_catalog_key_reuse_not_activated")
        configuration={"schema":"native-studio-context-request.v1","native_root":str(self.pins.native_root),"native_data":str(self.data),"native_user_id":p.subject[5:],"pins":self.pins.expected,"action":action,"request":request,"existing_owner_key_reuse":capture}
        env={k:v for k,v in os.environ.items() if k.upper() in {"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","LANG","LC_ALL"}}
        command=[str(self.node),"--experimental-transform-types",str(HERE/"worker.mjs")]
        if sys.platform=="linux":
            command=[sys.executable,"-I","-B",str(HERE/"child_exec.py"),str(os.getpid()),str(self.node),str(HERE/"worker.mjs")]
        with self.admission():
            self.owner(p,capture=capture)
            if not self.held():raise StudioError("shared_native_context_admission_missing")
            child=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env)
            messages=queue.Queue(maxsize=4);stopped=threading.Event()
            def reader():
                try:
                    while not stopped.is_set():
                        line=child.stdout.readline(17000001)
                        while not stopped.is_set():
                            try:messages.put(line,timeout=.1);break
                            except queue.Full:pass
                        if not line or len(line)>17000000:return
                except Exception:pass
            thread=threading.Thread(target=reader,daemon=True);thread.start();deadline=time.monotonic()+self.timeout;events=0
            try:
                child.stdin.write(canonical(configuration).encode()+b"\n");child.stdin.flush()
                while True:
                    remaining=deadline-time.monotonic()
                    if remaining<=0:raise StudioError("native_catalog_capture_uncertain" if capture else "native_saved_context_timeout")
                    try:line=messages.get(timeout=min(remaining,.5))
                    except queue.Empty:
                        if child.poll()is not None:raise StudioError("native_context_reply_lost")
                        continue
                    if not line or len(line)>17000000:raise StudioError("native_context_reply_lost")
                    value=json.loads(line);events+=1
                    if events>16:raise StudioError("native_context_protocol_bound")
                    if value.get("op")=="complete":
                        if set(value)!={"op","result"}:raise StudioError("native_context_protocol_invalid")
                        self.owner(p,capture=capture);self.pins();return value["result"]
                    if not capture or set(value)!={"id","op","native_user_id"} or value["op"]!="current_catalog_proof" or value["native_user_id"]!=p.subject[5:] or type(value["id"])is not int or value["id"]!=events:raise StudioError("native_context_protocol_invalid")
                    self.owner(p,capture=True)
                    if not self.held():raise StudioError("shared_native_context_admission_missing")
                    child.stdin.write(canonical({"id":value["id"],"ok":True,"data":{"schema":"current-studio-catalog-proof.v1","native_user_id":p.subject[5:],"current":True}}).encode()+b"\n");child.stdin.flush()
            finally:
                stopped.set()
                if child.poll()is None:child.kill()
                try:child.wait(timeout=3)
                except Exception:pass
                thread.join(timeout=.5)
                for stream in (child.stdin,child.stdout):stream.close()
