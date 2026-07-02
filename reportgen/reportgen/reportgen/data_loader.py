from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from .utils import first_present, safe_get

@dataclass
class Inputs:
    processed_report: Dict[str, Any]
    processed_data: Dict[str, Any]
    legend_text: str
    focus_player: Optional[str]

def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))

def _read_text(path: Optional[Path]) -> str:
    if not path:
        return ""
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")

def _infer_focus_player(processed_data: Dict[str, Any]) -> Optional[str]:
    # Try common paths for match list
    matches = first_present(processed_data, [
        ("matches",),
        ("games",),
        ("match_history",),
        ("data", "matches"),
        ("data", "games"),
    ], default=[])

    if not isinstance(matches, list) or not matches:
        return None

    # Collect participant names across games
    counts: Dict[str, int] = {}
    for m in matches:
        participants = first_present(m, [
            ("participants",),
            ("players",),
            ("info", "participants"),
        ], default=[])
        if not isinstance(participants, list):
            continue
        names = []
        for p in participants:
            name = first_present(p, [
                ("riotIdGameName",),
                ("summonerName",),
                ("name",),
                ("player_name",),
            ], default=None)
            tag = first_present(p, [
                ("riotIdTagline",),
                ("tagline",),
                ("player_tag",),
            ], default=None)
            if name and tag:
                names.append(f"{name}#{tag}")
            elif name:
                names.append(str(name))
        for n in set(names):
            counts[n] = counts.get(n, 0) + 1

    if not counts:
        return None

    # Pick name present in most games; tie-break by alphabetical for determinism
    best = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return best

def load_inputs(processed_report_path: str, processed_data_path: str, legend_path: Optional[str] = None, focus_player: Optional[str] = None) -> Inputs:
    pr = _read_json(Path(processed_report_path))
    pd = _read_json(Path(processed_data_path))
    legend_text = _read_text(Path(legend_path)) if legend_path else ""

    inferred = focus_player or first_present(pr, [
        ("focus_player",),
        ("focusPlayer",),
        ("meta", "focus_player"),
        ("meta", "focusPlayer"),
    ], default=None)

    if not inferred:
        inferred = _infer_focus_player(pd)

    return Inputs(processed_report=pr, processed_data=pd, legend_text=legend_text, focus_player=inferred)
