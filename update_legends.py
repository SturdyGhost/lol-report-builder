from __future__ import annotations

import json
from pathlib import Path
import requests

DD_VERSIONS_URL = "https://ddragon.leagueoflegends.com/api/versions.json"
DD_ITEM_URL = "https://ddragon.leagueoflegends.com/cdn/{version}/data/en_US/item.json"
DD_RUNES_URL = "https://ddragon.leagueoflegends.com/cdn/{version}/data/en_US/runesReforged.json"

def main() -> None:
    root = Path(__file__).parent.resolve()

    versions = requests.get(DD_VERSIONS_URL, timeout=30).json()
    version = versions[0]

    item_json = requests.get(DD_ITEM_URL.format(version=version), timeout=30).json()
    runes_json = requests.get(DD_RUNES_URL.format(version=version), timeout=30).json()

    items = {}
    for item_id, obj in item_json.get("data", {}).items():
        try:
            items[int(item_id)] = obj.get("name", "")
        except Exception:
            continue

    runes = {}
    for tree in runes_json:
        runes[int(tree["id"])] = tree.get("name", "")
        for slot in tree.get("slots", []):
            for r in slot.get("runes", []):
                runes[int(r["id"])] = r.get("name", "")

    (root / "legend_items.json").write_text(
        json.dumps({"ddragon_version": version, "items": items}, ensure_ascii=False, sort_keys=True, indent=2),
        encoding="utf-8",
    )
    (root / "legend_runes.json").write_text(
        json.dumps({"ddragon_version": version, "runes": runes}, ensure_ascii=False, sort_keys=True, indent=2),
        encoding="utf-8",
    )

    print(f"Wrote legend_items.json and legend_runes.json (Data Dragon {version})")

if __name__ == "__main__":
    main()
