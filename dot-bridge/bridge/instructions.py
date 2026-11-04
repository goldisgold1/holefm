"""Reread and pin the instructions a job depends on, on the PC that runs it.

A job stops (never guesses) when a required file is missing, differs from the version dot
approved, links a missing reference, or is a reconstructed substitute rather than the original.
"""
import hashlib
import re
from pathlib import Path

from . import contract

# Labels the skill-port draft puts on reconstructed files. They are not original instructions.
SUBSTITUTE_MARKERS = re.compile(r"derived port reference|reconstructed substitute|missing-original adapter|unavailable original", re.I)
LINK = re.compile(r"\]\((references/[^)#\s]+\.md)\)")
METHODOLOGY_FILES = {"iterative": "methodology/iterative-ofm.md", "20k": "methodology/20k-new.md"}
REVISION_LINE = re.compile(r"^revision_id:\s*(\S+)\s*$", re.M)
TAB_LINE = re.compile(r"^tab_id:\s*(\S+)\s*$", re.M)
PDF_LINE = re.compile(r"^pdf:\s*(\S+)\s*$", re.M)
PDF_SHA_LINE = re.compile(r"^pdf_sha256:\s*([0-9a-f]{64})\s*$", re.M)


class InstructionStop(Exception):
    def __init__(self, code, details):
        super().__init__(f"{code}: {details}")
        self.code = code
        self.details = details


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pin(project_root, job, report_all=False):
    """Return the exact versions used, or raise InstructionStop."""
    root = Path(project_root)
    expected = {f["path"]: f.get("sha256") for f in job["instructions"]["files"]}
    used, missing, conflicts, substitutes = [], [], [], []

    to_read = list(contract.required_instructions(job["workstream"]))
    to_read += [p for p in expected if p not in to_read]
    seen = set()
    while to_read:
        rel = to_read.pop(0)
        if rel in seen:
            continue
        seen.add(rel)
        path = root / rel
        if not path.is_file():
            missing.append(rel)
            continue
        digest = _sha(path)
        if expected.get(rel) and expected[rel] != digest:
            conflicts.append({"path": rel, "approved": expected[rel], "on_pc": digest})
        text = path.read_text(encoding="utf-8", errors="replace")
        if SUBSTITUTE_MARKERS.search(text):
            substitutes.append(rel)
        used.append({"path": rel, "sha256": digest})
        if rel.endswith("SKILL.md") or "/references/" in rel:
            base = rel.rsplit("/", 1)[0] if rel.endswith("SKILL.md") else rel.split("/references/")[0]
            to_read += [f"{base}/{link}" for link in LINK.findall(text)]

    meth = job["instructions"]["methodology"]
    methodology = {}
    for key, rel in METHODOLOGY_FILES.items():
        path = root / rel
        if not path.is_file():
            missing.append(rel)
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rev, tab = REVISION_LINE.search(text), TAB_LINE.search(text)
        if not rev or not tab or tab.group(1) != contract.METHODOLOGY_TABS[key]:
            conflicts.append({"path": rel, "problem": "snapshot header lacks the pinned tab/revision"})
        elif rev.group(1) != meth["revision_id"]:
            conflicts.append({"path": rel, "approved": meth["revision_id"], "on_pc": rev.group(1)})
        entry = {"path": rel, "sha256": _sha(path), "tab_id": tab and tab.group(1),
                 "revision_id": rev and rev.group(1)}
        pdf, pdf_sha = PDF_LINE.search(text), PDF_SHA_LINE.search(text)
        if pdf:
            # The PDF carries the pictures/charts; it must exist and match the pinned hash.
            pdf_path = root / pdf.group(1)
            if not pdf_path.is_file():
                missing.append(pdf.group(1))
            elif not pdf_sha or _sha(pdf_path) != pdf_sha.group(1):
                conflicts.append({"path": pdf.group(1), "problem": "PDF missing its hash or changed since it was pinned"})
            else:
                entry["pdf"] = {"path": pdf.group(1), "sha256": pdf_sha.group(1)}
        methodology[key] = entry

    problems = {"instructions_missing": missing, "instructions_conflict": conflicts,
                "instructions_not_original": substitutes}
    if report_all:
        return {"versions": {"files": used, "methodology": methodology}, "problems": problems}
    if missing:
        raise InstructionStop("instructions_missing", missing)
    if conflicts:
        raise InstructionStop("instructions_conflict", conflicts)
    if substitutes:
        raise InstructionStop("instructions_not_original", substitutes)
    return {"files": used, "methodology": {"doc_id": meth["doc_id"], **methodology}}
