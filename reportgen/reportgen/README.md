# LoL Stats – reportgen

This folder contains the PDF report generator used by the Lol Stats project.

## What it does
Given:
- `processed_report.json` (summary metrics + derived signals)
- `processed_data.json` (per-game / per-event compact data)
- optional `legend.txt` (human readable mapping of abbreviations -> full names)

It generates a polished PDF report with:
- Expanded 10–15 category Report Card (50 = C anchor grading)
- Full identity tags list (with confidence + evidence)
- Build openers table with winrate and sample size
- Item/rune frequency + win-signal tables
- Windowed (every 10 games) trend summaries
- Line charts across windows (CS, K/D/A, damage, gold, etc.)

## Quick start

```bash
pip install -r requirements.txt
python generate_report.py \
  --processed-report path/to/processed_report.json \
  --processed-data   path/to/processed_data.json \
  --legend           path/to/legend.txt \
  --out              output_report.pdf
```

## Notes
- The generator is **schema-tolerant**. It tries multiple common key paths and will gracefully skip sections when data is missing.
- If focus player is not explicitly provided, it auto-detects the participant name that appears in the most games.

