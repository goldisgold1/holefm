import argparse
import json
import logging
import os
import sys
import time
import traceback


VOCAL_MODEL = "MDX23C-8KFFT-InstVoc_HQ.ckpt"
DEREVERB_MODEL = "UVR-DeEcho-DeReverb.pth"


def emit(event, **payload):
    message = {"event": event, "at": time.time(), **payload}
    print(json.dumps(message, ensure_ascii=False), flush=True)


def resolve_output_path(output_dir, file_path):
    clean = str(file_path or "")
    if not clean:
        return ""
    if os.path.isabs(clean):
        return clean
    return os.path.abspath(os.path.join(output_dir, clean))


def pick_vocal_stem(output_files, output_dir):
    for file_path in output_files or []:
        resolved = resolve_output_path(output_dir, file_path)
        name = os.path.basename(resolved).lower()
        if "vocal" in name and os.path.exists(resolved):
            return resolved
    for file_path in output_files or []:
        resolved = resolve_output_path(output_dir, file_path)
        if os.path.exists(resolved):
            return resolved
    return ""


def normalize_outputs(output_dir, output_files):
    normalized = []
    for file_path in output_files or []:
        clean_path = resolve_output_path(output_dir, file_path)
        normalized.append({
            "path": clean_path,
            "filename": os.path.basename(clean_path),
            "size": os.path.getsize(clean_path) if os.path.exists(clean_path) else 0,
            "url": ""
        })
    return normalized


def main():
    parser = argparse.ArgumentParser(description="Hole A.I audio isolation runner")
    parser.add_argument("--input", required=True, help="Input audio/video path")
    parser.add_argument("--output-dir", required=True, help="Output folder")
    parser.add_argument("--format", default="MP3", help="Output format, e.g. MP3/WAV/FLAC")
    parser.add_argument("--model", default=VOCAL_MODEL, help="Vocal/instrumental model filename")
    parser.add_argument("--dereverb-model", default=DEREVERB_MODEL, help="De-reverb model filename")
    parser.add_argument("--dereverb", action="store_true", help="Run second pass to reduce echo/reverb")
    parser.add_argument("--vocals-only", action="store_true", help="Only write the vocal stem on the first pass")
    parser.add_argument("--model-dir", default="", help="Model cache folder")
    args = parser.parse_args()

    input_path = os.path.abspath(args.input)
    output_dir = os.path.abspath(args.output_dir)
    output_format = str(args.format or "MP3").upper()
    model_dir = os.path.abspath(args.model_dir) if args.model_dir else ""

    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input audio does not exist: {input_path}")
    os.makedirs(output_dir, exist_ok=True)
    if model_dir:
        os.makedirs(model_dir, exist_ok=True)

    emit("starting", input=input_path, outputDir=output_dir, format=output_format)

    from audio_separator.separator import Separator

    separator_kwargs = {
        "output_dir": output_dir,
        "output_format": output_format,
        "log_level": logging.INFO,
    }
    if model_dir:
        separator_kwargs["model_file_dir"] = model_dir
    if args.vocals_only:
        separator_kwargs["output_single_stem"] = "Vocals"

    emit("loading_model", model=args.model)
    separator = Separator(**separator_kwargs)
    separator.load_model(model_filename=args.model)

    emit("separating", model=args.model)
    first_pass_files = separator.separate(input_path)
    vocal_stem_path = pick_vocal_stem(first_pass_files, output_dir)
    emit("first_pass_complete", files=normalize_outputs(output_dir, first_pass_files), vocalStemPath=vocal_stem_path)

    dereverb_files = []
    dry_vocal_path = ""
    if args.dereverb:
        if not vocal_stem_path:
            raise RuntimeError("First pass did not produce a vocal stem for de-reverb.")
        dereverb_dir = os.path.join(output_dir, "dereverb")
        os.makedirs(dereverb_dir, exist_ok=True)
        dereverb_kwargs = {
            "output_dir": dereverb_dir,
            "output_format": output_format,
            "log_level": logging.INFO,
            "output_single_stem": "No Reverb",
        }
        if model_dir:
            dereverb_kwargs["model_file_dir"] = model_dir
        emit("loading_model", model=args.dereverb_model)
        dereverb_separator = Separator(**dereverb_kwargs)
        dereverb_separator.load_model(model_filename=args.dereverb_model)
        emit("dereverb", model=args.dereverb_model, input=vocal_stem_path)
        dereverb_files = dereverb_separator.separate(vocal_stem_path)
        dry_vocal_path = pick_vocal_stem(dereverb_files, dereverb_dir) or (resolve_output_path(dereverb_dir, dereverb_files[0]) if dereverb_files else "")
        emit("dereverb_complete", files=normalize_outputs(dereverb_dir, dereverb_files), dryVocalPath=dry_vocal_path)

    final_payload = {
        "ok": True,
        "inputPath": input_path,
        "outputDir": output_dir,
        "model": args.model,
        "dereverbModel": args.dereverb_model if args.dereverb else "",
        "vocalStemPath": os.path.abspath(vocal_stem_path) if vocal_stem_path else "",
        "dryVocalPath": os.path.abspath(dry_vocal_path) if dry_vocal_path else "",
        "files": normalize_outputs(output_dir, first_pass_files) + normalize_outputs(os.path.join(output_dir, "dereverb"), dereverb_files),
    }
    emit("complete", **final_payload)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        emit("error", message=str(exc), traceback=traceback.format_exc())
        sys.exit(1)
