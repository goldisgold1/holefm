"""Task 16 (positioning cards plan, Nov 22): "Brand Core" is no longer a layer.

Vincent Nov 22: "lets remove the brandcore from our systems i think its dumb , recurring world are part of USR look stores
now anyway". The #brandcore page is now "Looks" (#looks; the old #brandcore hash redirects there; API path
/api/brand-store/v1 unchanged). state/look_library.json (the USR look store) and state/brand_cores.json (the BC-01 identity
lock the image steps use) stay. core/brand_assets.py is pinned and not touched. Every live rule whose text says "Brand Core"
has a pending re-proposal without it (applies in the Monday window). Read only: nothing is written."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import rules_of_record as RR  # noqa: E402

JS = ROOT / "dashboard/assets/hole/hf-brand.js"
CSS = ROOT / "dashboard/assets/hole/hf-brand.css"
FILES = [JS, CSS, ROOT / "core/brand_store.py", ROOT / "core/positioning_codebook.py", ROOT / "state/positioning_codebook.json"]
# Every playbook (Task 15, Nov 22: the last "Brand Core" lines in carousel_maker, growth, image_producer, producer, rosie
# now say "USR look store" or "BC-01 identity lock"); backups (*.bak-*) are not playbooks.
FILES += sorted(p for p in (ROOT / "state/playbooks").glob("*.md"))


def hits(p: Path) -> list:
    return [f"{p.name}:{i}" for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if "brand core" in line.lower()]


class NoBrandCore(unittest.TestCase):
    def test_no_brand_core_words(self):
        found = [h for p in FILES if p.exists() for h in hits(p)]
        self.assertEqual(found, [], "still says Brand Core")

    def test_nav_label_is_looks(self):
        js = JS.read_text(encoding="utf-8")
        self.assertIn("t.append('Looks')", js)
        self.assertIn("<h1>Looks</h1>", js)
        self.assertIn("'/api/brand-store/v1'", js, "API path stays")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_brandcore_hash_redirects_to_looks(self):
        stub = ("const noop=()=>{};global.window=global;global.location={hash:'#brandcore'};"
                "global.history={state:null,replaceState:noop};"
                "global.document={readyState:'loading',addEventListener:noop,getElementById:()=>null,querySelector:()=>null};"
                f"require({json.dumps(str(JS))});"
                "const R=window.hfBrand.route;"
                "console.log(JSON.stringify([R('#brandcore'),R('#brandcore/locations'),R('#looks'),R('#looks/us-items'),R('#usr')]));")
        out = subprocess.run(["node", "-e", stub], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(got, ["#looks/outfits", "#looks/locations", "#looks/outfits", "#looks/us-items", None])

    def test_stores_kept(self):
        lib = json.loads((ROOT / "state/look_library.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(lib["entries"]), 20, "look store lost entries (20 on Nov 22)")
        cores = json.loads((ROOT / "state/brand_cores.json").read_text(encoding="utf-8"))["cores"]
        self.assertEqual(len(cores), 1)
        self.assertEqual(cores[0].get("id"), "BC-01")

    def test_every_brand_core_rule_has_a_pending_rewrite(self):
        t = RR.load()
        rules = t["rules"] if isinstance(t["rules"], list) else [dict(r, id=k) for k, r in t["rules"].items()]
        live = sorted(r["id"] for r in rules if "brand core" in str(r.get("text") or "").lower())
        pend = {p["rule"]: p for p in t.get("pending") or []}
        missing = [rid for rid in live if rid not in pend or "brand core" in str(pend[rid].get("text") or "").lower()]
        self.assertEqual(missing, [], "rules still saying Brand Core with no pending rewrite")
        for p in t.get("pending") or []:
            self.assertNotIn("brand core", str(p.get("text") or "").lower(), p["rule"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
