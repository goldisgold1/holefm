"""
Portable VPS connector (core/vps.py).

The VPS connection lives in the PROJECT (config.json `vps` block + the key in gitignored `secrets/`), not
in machine config or an assistant's memory — so copying this folder to ANY PC (the operator's, a
girlfriend's, a fresh box) means it instantly knows the VPS with zero re-setup.

Key portability tricks:
  - The key path in config is RELATIVE (`secrets/openclaw_nerve_vps`); we resolve it against the project
    root, so absolute Windows paths never travel. Falls back to `~/.ssh/<name>` if secrets/ is absent.
  - We fix the key's permissions per-OS before every use (Windows `icacls`, POSIX `chmod 600`) — OpenSSH
    refuses a world-readable key, and a copied file inherits loose ACLs.

CLI:
  python -m core.vps test              # connect + print host info
  python -m core.vps ssh "<command>"   # run a remote command
  python -m core.vps deploy            # rsync this project to the VPS remote_dir
"""
from __future__ import annotations
import os, subprocess, sys, getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import config_loader as C

# Windows: NEVER flash a console for child processes (ssh/tar/rsync/icacls). The syncd daemon spawns
# these every ~20s — without CREATE_NO_WINDOW each spawn pops a visible terminal (operator: "really
# freakin annoying"). Every spawn in this module goes through these windowless wrappers.
_NOWIN = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW


def _sprun(argv, **kw):
    kw.setdefault("creationflags", _NOWIN)
    return subprocess.run(argv, **kw)


def _spopen(argv, **kw):
    kw.setdefault("creationflags", _NOWIN)
    return subprocess.Popen(argv, **kw)


def cfg() -> dict:
    return C.get("vps", {}) or {}


def key_path() -> Path | None:
    """Resolve the SSH key portably: project-relative (secrets/) first, then absolute, then ~/.ssh/<name>."""
    k = cfg().get("key", "")
    if not k:
        return None
    for cand in (ROOT / k, Path(k), Path.home() / ".ssh" / Path(k).name):
        try:
            if cand and cand.exists():
                return cand.resolve()
        except Exception:
            pass
    return None


def _secure_key(kp: Path):
    """OpenSSH refuses a key others can read. Lock it to the current user per-OS (idempotent)."""
    try:
        if os.name == "nt":
            user = os.environ.get("USERNAME") or getpass.getuser()
            _sprun(["icacls", str(kp), "/inheritance:r", "/grant:r", f"{user}:R"],
                           capture_output=True, text=True)
        else:
            os.chmod(kp, 0o600)
    except Exception:
        pass


def _argv(remote_cmd: str | None = None) -> list[str]:
    c = cfg()
    kp = key_path()
    if not kp:
        raise RuntimeError(f"VPS key not found. Put it at {ROOT / c.get('key', 'secrets/<key>')} "
                           f"or ~/.ssh/{Path(c.get('key', 'key')).name}")
    _secure_key(kp)
    argv = ["ssh", "-i", str(kp), "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=15",
            f"{c.get('user', 'root')}@{c['host']}"]
    if remote_cmd:
        argv.append(remote_cmd)
    return argv


def run(remote_cmd: str, timeout: int = 120) -> subprocess.CompletedProcess:
    """Run a command on the VPS. Returns the CompletedProcess (stdout/stderr/returncode)."""
    return _sprun(_argv(remote_cmd), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def test() -> bool:
    c = cfg()
    if not c.get("host"):
        print("No vps config. Set the `vps` block in config.json."); return False
    print(f"→ {c.get('name', 'vps')}  {c.get('user')}@{c['host']}  (key: {key_path()})")
    try:
        r = run("echo CONNECTED $(hostname) · $(uptime -p) · adspower:$(curl -s -m4 "
                + c.get("adspower_api", "http://127.0.0.1:50325") + "/status | head -c40)")
        print(r.stdout.strip() or r.stderr.strip())
        return r.returncode == 0
    except Exception as e:
        print(f"connect failed: {e}"); return False


def deploy(exclude: list[str] | None = None) -> subprocess.CompletedProcess:
    """PUSH this folder's code/skill/config UP to the VPS remote_dir (over the same key). KEEPS .env +
    secrets/ so the factory runs there, but EXCLUDES per-machine files (.venv, local.config.json) so a
    Windows push never breaks the Linux VPS. NO --delete (would nuke VPS-only files like assets/identity
    + VPS-produced state). rsync if present, else tar-over-ssh (both merge). Reverse of pull()."""
    c = cfg()
    kp = key_path()
    _secure_key(kp)
    host = f"{c.get('user','root')}@{c['host']}"
    rdir = c.get("remote_dir", "/root/reels-expert")
    ex = exclude or ["__pycache__", "*.pyc", ".git", ".venv", "outputs", "competitors", "recovery", "uploads",
                     # STATE never travels with CODE (audit: deploy pushed local state/*.json over the VPS's
                     # on every code push, and pull did the reverse — silently clobbering the shared brain).
                     # State moves ONLY via the union merge (core/sync.py). pull_state stays the explicit hatch.
                     "state",
                     "reports", "node_modules", "local.config.json",
                     # Per-machine secrets: never push the Windows .env over the VPS copy; doing so would
                     # wipe server-only keys. Keep existing environment keys unless explicitly removed.
                     ".env", "secrets"]
    if _have("rsync"):
        print(f"-> rsync -> {host}:{rdir}")
        ssh_e = f'ssh -i "{kp}" -o StrictHostKeyChecking=accept-new'
        argv = ["rsync", "-az", "-e", ssh_e]
        for e in ex:
            argv += ["--exclude", e]
        argv += [str(ROOT).replace("\\", "/") + "/", f"{host}:{rdir}/"]
        return _sprun(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    print(f"-> tar over ssh -> {host}:{rdir}")
    exargs = []
    for e in ex:
        exargs += ["--exclude", e]
    tar_local = _spopen(["tar", "czf", "-", "-C", str(ROOT).replace("\\", "/"), *exargs, "."],
                                 stdout=subprocess.PIPE)
    ssh_argv = ["ssh", "-i", str(kp), "-o", "StrictHostKeyChecking=accept-new", host,
                f"mkdir -p {rdir} && tar xzf - -C {rdir}"]
    r = _sprun(ssh_argv, stdin=tar_local.stdout, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    tar_local.wait()
    return r


def pull_state() -> subprocess.CompletedProcess:
    """Pull the VPS's canonical state/ (the single source of truth: scans, campaigns, funnel, autopilot,
    telegram subscribers) DOWN to this machine — so a handed-off folder / second PC picks up exactly where
    the factory is right now. Re-run any time to refresh. rsync if available, else scp -r."""
    c = cfg()
    kp = key_path()
    _secure_key(kp)
    (ROOT / "state").mkdir(exist_ok=True)
    # SAFETY SNAPSHOT (audit): this is the one call that intentionally overwrites local state wholesale —
    # keep a timestamped copy of the json stores so a bad pull is always reversible.
    try:
        import shutil as _sh, time as _t
        bdir = ROOT / f"state_backup_{_t.strftime('%Y%m%d_%H%M%S')}"
        bdir.mkdir(exist_ok=True)
        for f in (ROOT / "state").glob("*.json"):
            _sh.copy2(f, bdir / f.name)
        print(f"   (state snapshot -> {bdir.name})")
    except Exception:
        pass
    host = f"{c.get('user','root')}@{c['host']}"
    rdir = c.get("remote_dir", "/root/reels-expert")
    if _have("rsync"):
        print("<- pulling VPS state -> local (rsync)")
        ssh_e = f'ssh -i "{kp}" -o StrictHostKeyChecking=accept-new'
        return _sprun(["rsync", "-az", "-e", ssh_e, f"{host}:{rdir}/state/",
                               str(ROOT / "state").replace("\\", "/") + "/"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    # tar-over-ssh: streams state/ and extracts it into ROOT, MERGING (no nesting). `tar` ships on Win10+/git-bash.
    print("<- pulling VPS state -> local (tar over ssh)")
    ssh_argv = ["ssh", "-i", str(kp), "-o", "StrictHostKeyChecking=accept-new", host, f"tar czf - -C {rdir} state"]
    p1 = _spopen(ssh_argv, stdout=subprocess.PIPE)
    r = _sprun(["tar", "xzf", "-", "-C", str(ROOT).replace("\\", "/")], stdin=p1.stdout,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    p1.wait()
    return r


def fetch_state(dest_dir) -> subprocess.CompletedProcess:
    """Download the VPS's state/ into dest_dir/state (a TEMP dir — never touches local state/). The
    two-way merge (core/sync.py) reads this, unions it with local, and writes the result back. tar over
    ssh so it works with only OpenSSH + tar (no rsync needed)."""
    c = cfg()
    kp = key_path()
    _secure_key(kp)
    dest = Path(str(dest_dir))
    dest.mkdir(parents=True, exist_ok=True)
    host = f"{c.get('user','root')}@{c['host']}"
    rdir = c.get("remote_dir", "/root/reels-expert")
    if _have("rsync"):
        (dest / "state").mkdir(exist_ok=True)
        ssh_e = f'ssh -i "{kp}" -o StrictHostKeyChecking=accept-new'
        return _sprun(["rsync", "-az", "-e", ssh_e, f"{host}:{rdir}/state/",
                               str(dest / "state").replace("\\", "/") + "/"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    ssh_argv = ["ssh", "-i", str(kp), "-o", "StrictHostKeyChecking=accept-new", host, f"tar czf - -C {rdir} state"]
    p1 = _spopen(ssh_argv, stdout=subprocess.PIPE)
    r = _sprun(["tar", "xzf", "-", "-C", str(dest).replace("\\", "/")], stdin=p1.stdout,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    p1.wait()
    return r


def push_state(exclude: list[str] | None = None) -> subprocess.CompletedProcess:
    """Push local state/ (already MERGED with the VPS by core/sync.py) UP to the VPS, replacing the
    shared brain with the union. Includes daily/insights/funnel_series (deploy() excludes those). Merge
    extract — never --delete. Only call this AFTER a fetch+merge, so it can't clobber remote-only work.
    `exclude` (paths relative to the project root, e.g. 'state/funnel.json' or 'state/daily') is withheld
    from the push — the GF machine uses this to never overwrite the operator-owned funnel/revenue stats."""
    c = cfg()
    kp = key_path()
    _secure_key(kp)
    host = f"{c.get('user','root')}@{c['host']}"
    rdir = c.get("remote_dir", "/root/reels-expert")
    ex = [e.replace("\\", "/") for e in (exclude or [])]
    if not (ROOT / "state").exists():
        raise RuntimeError("no local state/ to push")
    if _have("rsync"):
        ssh_e = f'ssh -i "{kp}" -o StrictHostKeyChecking=accept-new'
        argv = ["rsync", "-az", "-e", ssh_e]
        for e in ex:                                   # rsync excludes are relative to the source root
            argv += ["--exclude", e[len("state/"):] if e.startswith("state/") else e]
        argv += [str(ROOT / "state").replace("\\", "/") + "/", f"{host}:{rdir}/state/"]
        return _sprun(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    tar_ex = []
    for e in ex:                                       # tar excludes are relative to -C (the project root)
        tar_ex += ["--exclude", e]
    tar_local = _spopen(["tar", "czf", "-", "-C", str(ROOT).replace("\\", "/"), *tar_ex, "state"],
                                 stdout=subprocess.PIPE)
    ssh_argv = ["ssh", "-i", str(kp), "-o", "StrictHostKeyChecking=accept-new", host,
                f"mkdir -p {rdir} && tar xzf - -C {rdir}"]
    r = _sprun(ssh_argv, stdin=tar_local.stdout, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    tar_local.wait()
    return r


def read_synctoken() -> str:
    """Read the shared change-token from the VPS (`<remote_dir>/.synctoken`). Bumped on every push; the
    syncd daemon polls it cheaply to know when the OTHER machine changed something. '' if not set yet."""
    c = cfg()
    rdir = c.get("remote_dir", "/root/reels-expert")
    r = run(f"cat {rdir}/.synctoken 2>/dev/null || true", timeout=25)
    return (r.stdout or "").strip()


def write_synctoken(tok: str) -> bool:
    """Announce a push by bumping the shared change-token. Lives at the repo ROOT (NOT under state/) so a
    state push never overwrites it."""
    c = cfg()
    rdir = c.get("remote_dir", "/root/reels-expert")
    # keep '|' (the state|frames separator); everything is single-quoted for the shell so this is safe
    safe = "".join(ch for ch in str(tok) if ch.isalnum() or ch in "-_.|")[:80]
    r = run(f"printf '%s' '{safe}' > {rdir}/.synctoken", timeout=25)
    return r.returncode == 0


def fetch_frames(dest_dir) -> subprocess.CompletedProcess:
    """Download the VPS's competitor FRAMES (competitors/*/frames/*.jpg — the hero faces + reel posters
    that make the dashboard visual) into dest_dir/competitors. Excludes the big videos. Small (~jpgs)."""
    c = cfg(); kp = key_path(); _secure_key(kp)
    dest = Path(str(dest_dir)); dest.mkdir(parents=True, exist_ok=True)
    host = f"{c.get('user','root')}@{c['host']}"; rdir = c.get("remote_dir", "/root/reels-expert")
    # tar competitors/ on the remote, dropping videos; if there's no competitors dir yet, tar exits
    # non-zero harmlessly — the caller treats an empty fetch as "nothing to merge".
    ssh_argv = ["ssh", "-i", str(kp), "-o", "StrictHostKeyChecking=accept-new", host,
                f"cd {rdir} && ([ -d competitors ] && tar czf - --exclude='*/videos' competitors || true)"]
    p1 = _spopen(ssh_argv, stdout=subprocess.PIPE)
    r = _sprun(["tar", "xzf", "-", "-C", str(dest).replace("\\", "/")], stdin=p1.stdout,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    p1.wait()
    return r


def push_frames() -> subprocess.CompletedProcess:
    """Push local competitor FRAMES up to the VPS (competitors/*/frames), excluding the big videos.
    Merge extract — never --delete. So whoever scanned an account, the other gets its faces on sync."""
    c = cfg(); kp = key_path(); _secure_key(kp)
    host = f"{c.get('user','root')}@{c['host']}"; rdir = c.get("remote_dir", "/root/reels-expert")
    if not (ROOT / "competitors").exists():
        class _Skip:  # nothing to push
            returncode = 0; stdout = ""; stderr = ""
        return _Skip()
    tar_local = _spopen(["tar", "czf", "-", "-C", str(ROOT).replace("\\", "/"),
                                  "--exclude=*/videos", "competitors"], stdout=subprocess.PIPE)
    ssh_argv = ["ssh", "-i", str(kp), "-o", "StrictHostKeyChecking=accept-new", host,
                f"mkdir -p {rdir} && tar xzf - -C {rdir}"]
    r = _sprun(ssh_argv, stdin=tar_local.stdout, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    tar_local.wait()
    return r


def pull(exclude: list[str] | None = None) -> subprocess.CompletedProcess:
    """Sync this folder from the VPS: pull code + native Codex resources + config.json
    DOWN, so a 2nd PC / the girlfriend stays current. Excludes machine-specific + secret files
    (.venv, local.config.json, .env, secrets/) AND state/ — state moves ONLY via the union merge
    (core/sync.py); a raw pull used to overwrite newer local state wholesale (audit-verified clobber).
    Flow: the operator edits + `deploy`s to the VPS; everyone else `pull`s; data flows via /sync."""
    c = cfg()
    kp = key_path()
    _secure_key(kp)
    host = f"{c.get('user','root')}@{c['host']}"
    rdir = c.get("remote_dir", "/root/reels-expert")
    ex = exclude or [".venv", "__pycache__", "*.pyc", "node_modules", "outputs", ".git",
                     "local.config.json", ".env", "secrets", "state"]
    if _have("rsync"):
        print("<- pulling code + skill + state from VPS (rsync)")
        ssh_e = f'ssh -i "{kp}" -o StrictHostKeyChecking=accept-new'
        argv = ["rsync", "-az", "-e", ssh_e]           # NO --delete: never removes local-only files
        for e in ex:
            argv += ["--exclude", e]
        argv += [f"{host}:{rdir}/", str(ROOT).replace("\\", "/") + "/"]
        return _sprun(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    print("<- pulling code + skill + state from VPS (tar over ssh)")
    exflags = " ".join(f"--exclude='{e}'" for e in ex)
    ssh_argv = ["ssh", "-i", str(kp), "-o", "StrictHostKeyChecking=accept-new", host,
                f"tar czf - -C {rdir} {exflags} ."]
    p1 = _spopen(ssh_argv, stdout=subprocess.PIPE)
    r = _sprun(["tar", "xzf", "-", "-C", str(ROOT).replace("\\", "/")], stdin=p1.stdout,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    p1.wait()
    return r


def tunnel(local_port: int = 8765, remote_port: int = 8765):
    """Open an SSH tunnel to the SHARED VPS dashboard: http://localhost:<local_port> -> VPS:<remote_port>.
    Blocks (Ctrl-C to stop). Both the operator and the GF run this on their own machines and open the
    same localhost URL — one shared dashboard on the VPS, secure (SSH-encrypted, key auth), no public port."""
    c = cfg()
    kp = key_path()
    if not kp:
        print("VPS key not found."); return
    _secure_key(kp)
    argv = ["ssh", "-i", str(kp), "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ServerAliveInterval=15", "-o", "ExitOnForwardFailure=yes",
            "-N", "-L", f"{local_port}:localhost:{remote_port}", f"{c.get('user','root')}@{c['host']}"]
    print(f"Shared dashboard tunnel UP -> open  http://localhost:{local_port}   (Ctrl-C to stop)")
    try:
        _sprun(argv)
    except KeyboardInterrupt:
        print("\ntunnel closed.")


def _have(exe: str) -> bool:
    import shutil
    return shutil.which(exe) is not None


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "test":
        sys.exit(0 if test() else 1)
    if a[0] == "ssh" and len(a) > 1:
        r = run(" ".join(a[1:]), timeout=300)
        print(r.stdout, end="")
        if r.stderr:
            print(r.stderr, file=sys.stderr, end="")
        sys.exit(r.returncode)
    if a[0] == "deploy":
        r = deploy()
        print(r.stdout or r.stderr)
        sys.exit(r.returncode)
    if a[0] in ("pull-state", "pull_state"):
        r = pull_state()
        print(r.stdout or r.stderr or "state pulled")
        sys.exit(r.returncode)
    if a[0] == "pull":
        r = pull()
        print(r.stdout or r.stderr or "synced (code + skill + state) from VPS")
        sys.exit(r.returncode)
    if a[0] == "tunnel":
        tunnel()
        sys.exit(0)
    if a[0] == "sync":                       # two-way merge sync (delegates to core/sync.py)
        import sync as _sync
        res = _sync.sync(pull_only=("--pull" in a), dry=("--dry" in a))
        print(res)
        sys.exit(0 if res.get("ok") else 1)
    print(__doc__)
