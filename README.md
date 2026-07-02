# LoL Report Builder

A pipeline for pulling a League of Legends player's match history from the Riot API,
processing it into aggregate metrics, and generating rich player-analysis reports as
standalone **HTML** or **PDF**.

## Overview

The workflow has three stages:

1. **Fetch** — `Get_Player_Data.py` pulls recent matches for a player from the Riot API
   and writes a `<name>_processed_data.json` blob (compact per-game / per-event data).
2. **Analyze** — `reportgen/analyze.py` crunches the processed data into `artifacts.json`
   (summary metrics, distributions, rolling windows, identity tags, build signals, etc.).
   Feature toggles live in `settings.json` (comment-friendly JSON).
3. **Report** — generate the final report:
   - `lol_report.py` → single-file **HTML** report (charts embedded via matplotlib).
   - `deep_report.py` → comprehensive, role-adaptive **PDF** report.

`update_legends.py` refreshes `legend_items.json` / `legend_runes.json` (human-readable
mappings of item/rune IDs → names).

## Setup

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Unix:     source .venv/bin/activate
pip install -r requirements.txt
```

## Riot API key

`Get_Player_Data.py` reads your key from the `RIOT_API_KEY` environment variable —
**never commit your key**. Get a key from https://developer.riotgames.com.

```powershell
# PowerShell
$env:RIOT_API_KEY = "RGAPI-..."
```

```bash
# bash
export RIOT_API_KEY="RGAPI-..."
```

## Usage

```bash
# 1. Fetch match data (writes <name>_processed_data.json)
python Get_Player_Data.py

# 2. Analyze into artifacts.json
python reportgen/analyze.py --input WhiteCustard_processed_data.json --output artifacts.json

# 3a. HTML report
python lol_report.py \
    --artifacts artifacts.json \
    --data WhiteCustard_processed_data.json \
    --legend legend_items.json \
    --rune-legend legend_runes.json \
    --out Reports/WhiteCustard.html \
    --player "WhiteCustard"

# 3b. PDF report
python deep_report.py \
    --artifacts artifacts.json \
    --data WhiteCustard_processed_data.json \
    --out Reports/WhiteCustard_deep_report.pdf
```

On Windows you can use the convenience wrappers `run_report.bat` (PDF) and
`run_html_report.bat` (HTML), which set up the venv and run the pipeline.

## Notes

- Processed match-data files (`*_processed_data.json`) and generated reports
  (`Reports/`, `*.pdf`, `*.html`) are **git-ignored** — they're large and
  player-specific. Regenerate them from your own data.
- The report generators are schema-tolerant: they try multiple key paths and
  gracefully skip sections when data is missing.
- `reportgen/` contains an earlier standalone PDF generator (`generate_report.py`)
  kept for reference; see `reportgen/README.md`.

## Requirements

- Python 3.10+
- `reportlab`, `pydantic`, `requests`, `matplotlib` (see `requirements.txt`)
