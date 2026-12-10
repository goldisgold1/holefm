# Reviewed Marketing source reconciliation — inactive

The operator supplied byte-exact source for four files at 2026-10-17 05:13:03 UTC.
All 22 checksums in that snapshot were verified, including the manifest, server
metadata, reviewed/PC copies and diffs. The four PC files still matched those
copies at reconciliation. All 107 files in the prior personal Marketing closure
were also checked against the current PC before creating this isolated copy.

The semantic union preserves two independently reviewed fixes:

- `business_view.py` is the exact server file, including its task/Test audit
  precedence and `calendar_policy` projection. Its SHA-256 is
  `5ee468449eef19aea5eb3beba9da1d5189b31d24af4d743d1f6c90018869bb87`.
- `goals.py`, `operating_state.py` and `work_planning.py` are exact current PC
  files. They distinguish one shared carousel preparation set from each
  account's placements and preserve manual edits, archive/closed state, owners,
  dates, history and publication counts. Their existing personal pins remain
  unchanged. The server snapshot has earlier versions of those three files.

`review.json` records all four server/current/merged hashes. `diffs/` contains
both server-to-merged and PC-to-merged diffs. `payload/marketing/core/` holds only
the four reviewed files. `native/core/` and `fixture_workspace/` are local source
and synthetic verification copies, never app-tree installation instructions.

The new explicit Marketing dictionary is `reviewed-marketing-pins.json`, SHA-256
`1b5b568da1b5a4b002fc71a2f91bb11028b69b561d849f0a265e430635bd86ce`.
It changes only `core/business_view.py` from the old personal pinset. This is an
explicit semantic review of known bytes; no live scan regenerates trusted pins.
The original frozen personal/binding/transport candidates and archives are intact.
The actual MCP package guard, paired main/discovery manifest, 21 native package
pins and 58 executable runtime pins remain byte-exact.

The source archive uses a separate `reconciliation/reviewed-marketing-pins.json`.
For a future approved personal runtime composition, the gateway and authorizer's
closed `personal_task_runtime.marketing_pins` dictionaries must use these reviewed
values. The old pin file is retained as an upstream historical artifact and is
not an alternative for this merged native source. Self worker code/native pins
retain their original source sets. No extra tool or OAuth scope is introduced.

`assemble_reconciled_personal_release.py` validates the reviewed archive, exact
current connector baseline and all 107 native source preconditions before it
creates a new inactive release. Four preconditions are exact server snapshot
hashes; the other 103 still require actual operator verification on the VPS.
It stages the four native payload files and new dictionary inside that release.
It does not install them into Marketing, change configuration/units/symlinks,
restart anything or activate tools. A changed current source stops assembly.

The exact shared-source overlap is `/home/admin/reels-expert/core/` plus the four
filenames above. Coordinate any installation of the three newer PC files with
the ongoing Marketing fixes and owner provisioner before touching that shared
tree or restarting its service. Do not propagate source to agencies, replace a
whole checkout, deploy the old PC `business_view.py`, or restart a concurrent
native service from this handoff. The server `business_view.py` already equals
the desired file and should remain byte-exact. Frontend deployment is outside
this four-file payload. Source/business records and grants are never rolled back.

Local evidence is in `verification.json` and the native regression receipt.
Windows fixture setup uses the installed genuine IANA timezone data and a local
temporary directory; neither substitutes a fake timezone nor edits native code.
Actual Linux UID/FD/kernel/sandbox/SQLite WAL checks, full live source parity and
registered new-tool calls remain mandatory. No network, provider call, native
file/config edit, persistent grant or service operation occurred here.
