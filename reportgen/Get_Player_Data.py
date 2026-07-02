import sys
import traceback
from datetime import datetime
from pathlib import Path

def crash_logger(exc_type, exc_value, exc_tb):
    log_dir = Path(__file__).resolve().parent
    log_file = log_dir / "crash.log"

    with open(log_file, "a", encoding="utf-8") as f:
        f.write("\n" + "=" * 80 + "\n")
        f.write(f"Crash time: {datetime.now()}\n\n")
        traceback.print_exception(exc_type, exc_value, exc_tb, file=f)

    print(f"\n❌ Script crashed. Crash log written to: {log_file}")
    input("Press Enter to exit...")

sys.excepthook = crash_logger

import os
import json
import time
import uuid
import requests




api = os.environ.get("RIOT_API_KEY", "")


username = "WhiteCustard"
tagline = "fart"

REGION = "americas"
API_KEY = api


if not API_KEY:
    raise RuntimeError('Missing RIOT_API_KEY env var. PowerShell: $env:RIOT_API_KEY="RGAPI-..."')

match_count = 90

custom_headers = {
    "User-Agent": "Mozilla/5.0",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Charset": "application/x-www-form-urlencoded; charset=UTF-8",
    "Origin": "https://developer.riotgames.com",
    "X-Riot-Token": API_KEY
}

# ----------------------------
# Main fetch flow
# ----------------------------

puuid_url = f"https://{REGION}.api.riotgames.com/riot/account/v1/accounts/by-riot-id/{username}/{tagline}"
resp = requests.get(puuid_url, headers=custom_headers)
resp.raise_for_status()
acct = resp.json()
puuid = acct["puuid"]

match_ids_url = (
    f"https://{REGION}.api.riotgames.com/lol/match/v5/matches/by-puuid/{puuid}/ids"
    f"?type=ranked&start=0&count={match_count}"
)
match_ids_resp = requests.get(match_ids_url, headers=custom_headers)
match_ids_resp.raise_for_status()
match_ids = match_ids_resp.json()

out_matches = {}

for match_id in match_ids:
    tl_url = f"https://{REGION}.api.riotgames.com/lol/match/v5/matches/{match_id}/timeline"
    tl_resp = requests.get(tl_url, headers=custom_headers)
    tl_resp.raise_for_status()
    tl = tl_resp.json()

    mi_url = f"https://{REGION}.api.riotgames.com/lol/match/v5/matches/{match_id}"
    mi_resp = requests.get(mi_url, headers=custom_headers)
    mi_resp.raise_for_status()
    mi = mi_resp.json()

    out_matches[match_id] = {"match_info": mi, "match_timeline": tl}
    print(f"{match_id} processed.")
    time.sleep(3.0)

script_dir = os.path.dirname(os.path.abspath(__file__))
file_path = os.path.join(script_dir, f"{username}_processed_data.json")
report_file_path = os.path.join(script_dir, f"{username}_processed_report.json")

# write raw fetched data
with open(file_path, "w", encoding="utf-8") as f:
    json.dump(out_matches, f, ensure_ascii=False, indent=2)

print(f"Wrote: {file_path}")

# placeholder report until you compute one
with open(report_file_path, "w", encoding="utf-8") as g:
    json.dump({}, g, ensure_ascii=False, indent=2)

print(f"Wrote: {report_file_path}")
