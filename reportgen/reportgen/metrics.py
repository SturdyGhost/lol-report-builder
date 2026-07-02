from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from .utils import first_present, safe_get

@dataclass
class GameRow:
    idx: int
    game_id: str
    win: Optional[bool]
    champion: Optional[str]
    role: Optional[str]
    cs: Optional[float]
    kills: Optional[float]
    deaths: Optional[float]
    assists: Optional[float]
    damage: Optional[float]
    gold: Optional[float]
    vision: Optional[float]
    obj_damage: Optional[float]
    duration_min: Optional[float]

def _extract_matches(processed_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    matches = first_present(processed_data, [
        ("matches",),
        ("games",),
        ("match_history",),
        ("data", "matches"),
        ("data", "games"),
    ], default=[])
    return matches if isinstance(matches, list) else []

def _find_focus_participant(match: Dict[str, Any], focus_player: Optional[str]) -> Optional[Dict[str, Any]]:
    participants = first_present(match, [
        ("participants",),
        ("players",),
        ("info", "participants"),
    ], default=[])
    if not isinstance(participants, list) or not participants:
        return None

    if not focus_player:
        return participants[0]

    # normalize match against possible "name#tag" or "name"
    for p in participants:
        name = first_present(p, [("riotIdGameName",), ("summonerName",), ("name",), ("player_name",)], default=None)
        tag = first_present(p, [("riotIdTagline",), ("tagline",), ("player_tag",)], default=None)
        full = f"{name}#{tag}" if name and tag else str(name) if name else None
        if full and full.lower() == focus_player.lower():
            return p
        if name and str(name).lower() == focus_player.lower():
            return p
    return None

def build_game_rows(processed_data: Dict[str, Any], focus_player: Optional[str]) -> List[GameRow]:
    matches = _extract_matches(processed_data)
    rows: List[GameRow] = []
    for i, m in enumerate(matches):
        game_id = str(first_present(m, [("gameId",), ("game_id",), ("id",), ("metadata", "matchId")], default=i))

        p = _find_focus_participant(m, focus_player)
        # some pipelines store already-focus-sliced stats at match root
        src = p or m

        win = first_present(src, [("win",), ("won",), ("is_win",)], default=None)
        if isinstance(win, str):
            win = True if win.lower() in ("true","1","yes","win") else False if win.lower() in ("false","0","no","loss") else None

        champ = first_present(src, [("championName",), ("champion",), ("champ",)], default=None)
        role  = first_present(src, [("teamPosition",), ("role",), ("lane",)], default=None)

        cs = first_present(src, [("totalMinionsKilled",), ("cs",), ("creepScore",)], default=None)
        kills = first_present(src, [("kills",),], default=None)
        deaths = first_present(src, [("deaths",),], default=None)
        assists = first_present(src, [("assists",),], default=None)

        damage = first_present(src, [
            ("totalDamageDealtToChampions",),
            ("damageToChampions",),
            ("dmg_to_champs",),
            ("damage",),
        ], default=None)

        gold = first_present(src, [("goldEarned",), ("gold",), ("gold_earned",)], default=None)
        vision = first_present(src, [("visionScore",), ("vision",)], default=None)

        obj_damage = first_present(src, [
            ("damageDealtToObjectives",),
            ("objectiveDamage",),
            ("obj_damage",),
        ], default=None)

        duration = first_present(m, [
            ("gameDuration",),
            ("duration",),
            ("info", "gameDuration"),
        ], default=None)
        duration_min = (float(duration) / 60.0) if isinstance(duration, (int, float)) else None

        rows.append(GameRow(
            idx=i, game_id=game_id, win=win, champion=champ, role=role,
            cs=_to_float(cs), kills=_to_float(kills), deaths=_to_float(deaths), assists=_to_float(assists),
            damage=_to_float(damage), gold=_to_float(gold), vision=_to_float(vision),
            obj_damage=_to_float(obj_damage), duration_min=duration_min
        ))
    return rows

def _to_float(x: Any) -> Optional[float]:
    try:
        if x is None:
            return None
        return float(x)
    except Exception:
        return None

def window(rows: List[GameRow], window_size: int = 10) -> List[List[GameRow]]:
    return [rows[i:i+window_size] for i in range(0, len(rows), window_size)]

def avg(vals: List[Optional[float]]) -> Optional[float]:
    xs = [v for v in vals if isinstance(v, (int, float))]
    if not xs:
        return None
    return sum(xs) / len(xs)

def winrate(rows: List[GameRow]) -> Optional[float]:
    xs = [r.win for r in rows if r.win is not None]
    if not xs:
        return None
    return sum(1 for w in xs if w) / len(xs)

def kda(rows: List[GameRow]) -> Optional[float]:
    k = avg([r.kills for r in rows])
    a = avg([r.assists for r in rows])
    d = avg([r.deaths for r in rows])
    if k is None and a is None and d is None:
        return None
    k = k or 0.0
    a = a or 0.0
    d = d or 0.0
    return (k + a) / max(1.0, d)

def build_window_series(rows: List[GameRow], window_size: int = 10) -> Dict[str, List[Optional[float]]]:
    ws = window(rows, window_size=window_size)
    series: Dict[str, List[Optional[float]]] = {
        "winrate": [],
        "cs": [],
        "kills": [],
        "deaths": [],
        "assists": [],
        "kda": [],
        "damage": [],
        "gold": [],
        "vision": [],
        "obj_damage": [],
        "duration_min": [],
    }
    for w in ws:
        series["winrate"].append(winrate(w))
        series["cs"].append(avg([r.cs for r in w]))
        series["kills"].append(avg([r.kills for r in w]))
        series["deaths"].append(avg([r.deaths for r in w]))
        series["assists"].append(avg([r.assists for r in w]))
        series["kda"].append(kda(w))
        series["damage"].append(avg([r.damage for r in w]))
        series["gold"].append(avg([r.gold for r in w]))
        series["vision"].append(avg([r.vision for r in w]))
        series["obj_damage"].append(avg([r.obj_damage for r in w]))
        series["duration_min"].append(avg([r.duration_min for r in w]))
    return series
