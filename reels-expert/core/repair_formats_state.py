"""Stream-repair an oversized state/formats.json without loading it into memory.

The historical sync fallback used Python object identity for examples without a URL, so every
round-trip doubled those records. This tool collapses URL duplicates globally and legacy URL-less
duplicates by a stable content fingerprint. It writes and validates a compact replacement first.

Requires the maintenance-only ``ijson`` package:
    python -m pip install ijson

Usage:
    python -m core.repair_formats_state state/formats.json
    python -m core.repair_formats_state state/formats.json --replace
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sync import _example_key, _merge_example


def repair(source: Path, output: Path, *, progress_every: int = 100_000) -> dict:
    try:
        import ijson
        from ijson.common import ObjectBuilder
    except ImportError as exc:
        raise RuntimeError("Install the maintenance parser first: python -m pip install ijson") from exc

    top = {
        "_comment": "The accumulated format taxonomy - repaired streaming dedupe.",
        "version": 1,
        "formats": [],
    }
    metas: dict[str, dict] = {}
    winners: dict[str, dict] = {}
    owners: dict[str, str] = {}
    current_id = ""
    format_builder = None
    example_builder = None
    parsed = duplicates = 0
    example_prefix = "formats.item.outlier_examples.item"

    with source.open("rb") as stream:
        for prefix, event, value in ijson.parse(stream, use_float=True):
            if prefix == "_comment" and event == "string":
                top["_comment"] = value
                continue
            if prefix == "version" and event == "number":
                top["version"] = int(value)
                continue

            if prefix.startswith(example_prefix):
                if prefix == example_prefix and event == "start_map":
                    example_builder = ObjectBuilder()
                if example_builder is not None:
                    example_builder.event(event, value)
                if prefix == example_prefix and event == "end_map":
                    example = dict(example_builder.value)
                    example_builder = None
                    parsed += 1
                    key = _example_key(example)
                    if key in winners:
                        winners[key] = _merge_example(example, winners[key])
                        duplicates += 1
                    else:
                        winners[key] = example
                        owners[key] = current_id or "uncategorized"
                    if progress_every and parsed % progress_every == 0:
                        print(
                            f"parsed {parsed:,} examples; {len(winners):,} unique; "
                            f"{duplicates:,} duplicates",
                            flush=True,
                        )
                continue

            if prefix.startswith("formats.item.outlier_examples"):
                continue

            if prefix == "formats.item" and event == "start_map":
                format_builder = ObjectBuilder()
                format_builder.event(event, value)
                current_id = ""
                continue
            if prefix == "formats.item.id" and event == "string":
                current_id = str(value)
            if prefix == "formats.item" and event == "map_key" and value == "outlier_examples":
                # Preserve the field in the metadata builder without feeding the enormous real array.
                format_builder.event("map_key", "outlier_examples")
                format_builder.event("start_array", None)
                format_builder.event("end_array", None)
                continue
            if prefix == "formats.item" and event == "end_map":
                format_builder.event(event, value)
                meta = dict(format_builder.value)
                format_builder = None
                fid = str(meta.get("id") or current_id or f"recovered-{len(metas) + 1}")
                meta["id"] = fid
                meta["outlier_examples"] = []
                if fid in metas:
                    seen = set(metas[fid].get("seen_on", []) or [])
                    seen.update(meta.get("seen_on", []) or [])
                    metas[fid].update({k: v for k, v in meta.items() if v not in (None, "", [], {})})
                    metas[fid]["seen_on"] = sorted(seen)
                else:
                    metas[fid] = meta
                current_id = ""
                continue
            if format_builder is not None:
                format_builder.event(event, value)

    for key, example in winners.items():
        owner = owners[key]
        if owner not in metas:
            metas[owner] = {
                "id": owner,
                "name": "Uncategorized" if owner == "uncategorized" else owner.replace("-", " "),
                "outlier_examples": [],
                "seen_on": [],
            }
        metas[owner].setdefault("outlier_examples", []).append(example)

    for meta in metas.values():
        handles = {
            str(e.get("handle"))
            for e in meta.get("outlier_examples", [])
            if e.get("handle")
        }
        meta["seen_on"] = sorted(set(meta.get("seen_on", []) or []) | handles)
        meta["outlier_examples"].sort(
            key=lambda e: (str(e.get("when") or ""), str(e.get("url") or "")),
            reverse=True,
        )
    top["formats"] = [metas[fid] for fid in sorted(metas)]

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(top, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    with output.open("r", encoding="utf-8") as fh:
        checked = json.load(fh)
    final_examples = sum(len(f.get("outlier_examples", [])) for f in checked.get("formats", []))
    if final_examples != len(winners):
        raise RuntimeError(f"validation mismatch: wrote {final_examples}, expected {len(winners)}")
    return {
        "parsed": parsed,
        "unique": len(winners),
        "duplicates_removed": duplicates,
        "formats": len(checked.get("formats", [])),
        "bytes_before": source.stat().st_size,
        "bytes_after": output.stat().st_size,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    source = args.source.resolve()
    if not source.is_file():
        raise SystemExit(f"not found: {source}")
    output = (args.output or source.with_name(source.stem + ".repaired.json")).resolve()
    if output == source:
        raise SystemExit("output must differ from source")
    result = repair(source, output)
    print(json.dumps(result, indent=2))
    if args.replace:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = source.with_name(f"{source.stem}.corrupt-{stamp}{source.suffix}")
        os.replace(source, backup)
        os.replace(output, source)
        print(f"replacement complete; original preserved at {backup}")
    else:
        print(f"validated repair ready at {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
