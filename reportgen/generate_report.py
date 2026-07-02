from __future__ import annotations

import argparse
import sys

from reportgen import load_inputs
from reportgen.pipeline import generate_pdf_report

def main():
    ap = argparse.ArgumentParser(description="Generate a LoL PDF report from processed JSON outputs.")
    ap.add_argument("--processed-report", required=True, help="Path to processed_report.json")
    ap.add_argument("--processed-data", required=True, help="Path to processed_data.json")
    ap.add_argument("--legend", default=None, help="Path to legend.txt (optional)")
    ap.add_argument("--focus-player", default=None, help="Override focus player (optional)")
    ap.add_argument("--out", required=True, help="Output PDF path")
    ap.add_argument("--window-size", type=int, default=10, help="Games per trend window (default 10)")
    args = ap.parse_args()

    inputs = load_inputs(
        processed_report_path=args.processed_report,
        processed_data_path=args.processed_data,
        legend_path=args.legend,
        focus_player=args.focus_player,
    )

    out = generate_pdf_report(inputs, out_path=args.out, window_size=args.window_size)
    print(f"Wrote: {out}")

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", e, file=sys.stderr)
        raise
