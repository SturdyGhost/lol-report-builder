from __future__ import annotations

import argparse
import json
from pathlib import Path

from schema import Artifacts
from pdf_render import build_pdf

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="artifacts.json (relative to reportgen or absolute)")
    ap.add_argument("--output", required=True, help="report.pdf (relative to reportgen or absolute)")
    ap.add_argument("--processed", default=None, help="Optional processed_data.json for richer per-match walkthroughs")
    args = ap.parse_args()

    base = Path(__file__).parent.resolve()
    in_path = (base / args.input).resolve() if not Path(args.input).is_absolute() else Path(args.input).resolve()
    out_path = (base / args.output).resolve() if not Path(args.output).is_absolute() else Path(args.output).resolve()

    # Load raw artifacts.json. We validate a minimal schema, but render from the
    # raw dict to ensure newly-added fields are not dropped by model_dump.
    data = json.loads(in_path.read_text(encoding="utf-8"))
    Artifacts(**data)  # lightweight validation

    processed = None
    if args.processed:
        p_path = (base / args.processed).resolve() if not Path(args.processed).is_absolute() else Path(args.processed).resolve()
        processed = json.loads(p_path.read_text(encoding="utf-8"))
    else:
        # Auto-detect a *_processed_data.json in the same folder as artifacts.
        try:
            candidates = sorted([p for p in in_path.parent.glob("*_processed_data.json") if p.is_file()])
            if candidates:
                processed = json.loads(candidates[0].read_text(encoding="utf-8"))
        except Exception:
            processed = None

    build_pdf(str(out_path), data, processed_data=processed)
    print(f"Wrote PDF: {out_path}")

if __name__ == "__main__":
    main()
