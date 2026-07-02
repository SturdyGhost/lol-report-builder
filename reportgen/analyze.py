from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple, Optional
import math
import re

ROLE_ORDER = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY", "NONE"]

# ----------------------------
# Settings (user-tunable knobs)
# ----------------------------

DEFAULT_SETTINGS: Dict[str, Any] = {
    "enable": {
        "rolling_windows": True,
        "distributions": True,
        "focus_champion_breakdown": True,
        "objective_layer": True,
        "early_game_tempo": True,
        "gold_spend_patterns": True,
        "fight_presence_quality": True,
        "vision_effectiveness": True,
        "matchups_and_synergy": True,
        "context_and_quality": True,
        "tags": True,
    },

    # ----------------------------
    # Tagging system (Phase 1)
    # ----------------------------
    "tags": {
        # Global switches
        "enable_player_tags": True,
        "enable_game_tags": True,
        "enable_cluster_tags": True,
        "enable_event_tags": True,

        # Output size controls
        "max_player_tags": 20,
        "max_game_tags": 10,
        "max_cluster_tags": 8,
        "max_event_tags": 3,
        "include_per_game_tags_section": True,

        # Generic thresholds
        "worth_it_net_threshold": 1.0,
        "high_value_net_threshold": 3.0,
        "costly_win_deaths_gte": 2,

        # Game-flow thresholds (coarse, timeline-friendly)
        "kills_per_min_chaotic_gte": 0.9,
        "kills_per_min_low_lte": 0.45,
        "short_game_minutes_lte": 20,
        "long_game_minutes_gte": 32,

        # Player-style thresholds
        "one_trick_share_gte": 0.60,
        "two_trick_share_gte": 0.80,
        "high_variance_deaths_std_gte": 2.5,
        "high_variance_dpm_std_gte": 220.0,
        "gold_high_gpm_edge_gte": 20.0,
        "impact_low_dpm_edge_lte": -40.0,
        "vision_leader_edge_gte": 0.12,
        "vision_deficit_edge_lte": -0.12,

        # Cluster tagging knobs
        "objective_kinds": ["dragon", "riftHerald", "baron", "elder", "turret", "inhib"],
        "objective_fight_window_seconds": 30,
        "pre_objective_spawn_seconds": 25,
    },
    "rolling_windows": {
        "window_size": 5,
        "min_games": 20,
        "metrics": [
            "winrate", "kda", "kp", "cs", "gpm", "dpm", "vision", "dmg_to_objectives", "dmg_per_gold"
        ],
    },
    "distributions": {
        "percentiles": [10, 25, 50, 75, 90],
        "metrics": [
            "kills", "deaths", "assists", "kda", "kp", "cs", "gpm", "dpm", "vision", "dmg_to_objectives", "dmg_per_gold"
        ],
        "bad_game_thresholds": {
            "deaths_gte": 8,
            "cs_per_min_lt": 5.5,
            "kp_lt": 0.38,
            "vision_per_min_lt": 1.0,
        },
        "outliers": {"top_n": 5},
    },
    "focus_champion_breakdown": {
        "min_games": 3,
        "top_n": 12,
        "variants": {"top_items": 6, "top_runes": 6},
    },
    "objective_layer": {
        "time_metrics": ["earliestDragonTakedown", "earliestBaron", "earliestElderDragon"],
        "rate_metrics": [
            "dragonTakedowns", "baronTakedowns", "riftHeraldTakedowns", "epicMonsterSteals",
            "epicMonsterStolenWithoutSmite", "turretTakedowns", "inhibitorTakedowns"
        ],
    },
    "early_game_tempo": {
        "minutes": [10, 15],
        "cs_before_10_key": "jungleCsBefore10Minutes",
        "crab_key": "initialCrabCount",
    },
    "gold_spend_patterns": {
        "thresholds": [800, 1200, 1600],
        "min_window_seconds": 60,
        "frames_per_second_guess": 1.0,
    },
    "fight_presence_quality": {
        "cluster_gap_seconds": 8,
        "cluster_max_distance": 2200,
        "late_arrival_seconds": 8,
    },
    "fights": {
        "cluster_gap_seconds": 8,
        "cluster_max_distance": 2200,
        "late_arrival_seconds": 8,
        "pick_max_duration_seconds": 6,
        "gank_max_duration_seconds": 12,
        "enable_pick": True,
        "enable_gank": True,
        "worth_after_seconds": 30,
        "worth_weights": {
            "kill": 1.0,
            "dragon": 2.0,
            "riftHerald": 2.0,
            "baron": 4.0,
            "elder": 5.0,
            "turret": 1.5,
            "inhib": 2.0
        }
    },
    "vision_effectiveness": {
        "ward_radius": 900,
        "sighting_cooldown_seconds": 20,
        "default_ward_duration_seconds": 90,
        "ward_durations_seconds": {
            "YELLOW_TRINKET": 90,
            "SIGHT_WARD": 150,
            "CONTROL_WARD": 1000000
        },
        "top_n_wards": 10,
        "max_active_wards": 200
    },
    "matchups_and_synergy": {
        "min_games": 5,
        "top_n": 12,
        "roles": ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"],
    },
    "context_and_quality": {
        "remake_minutes": 7,
        "duration_buckets_minutes": [15, 20, 25, 30, 35, 40],
    },
}

def _load_json(path: Path) -> Any:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    txt = raw.decode("utf-8", errors="replace").strip()
    if not txt:
        raise ValueError(f"Input JSON is empty/whitespace: {path}")
    return json.loads(txt)


def _load_json_with_comments(path: Path) -> Any:
    """Load JSON allowing // line comments and /* block comments */.

    This is intended for settings.json so it can be fully self-documented.
    The implementation is a small preprocessor that strips comments before
    passing to json.loads.
    """
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    txt = raw.decode("utf-8", errors="replace")

    # Strip /* ... */ block comments
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.DOTALL)
    # Strip // ... line comments (but keep URLs like https:// by ignoring ://)
    txt = re.sub(r"(^|[^:])//.*?$", r"\1", txt, flags=re.MULTILINE)

    txt = txt.strip()
    if not txt:
        raise ValueError(f"Input JSON is empty/whitespace: {path}")
    return json.loads(txt)

def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge override into base (dicts only). Returns a new dict."""
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out

def _load_settings(path: Optional[Path]) -> Dict[str, Any]:
    if not path or not path.exists():
        return dict(DEFAULT_SETTINGS)
    try:
        # settings.json may contain comments for documentation.
        user = _load_json_with_comments(path)
        if not isinstance(user, dict):
            return dict(DEFAULT_SETTINGS)
        return _deep_merge(DEFAULT_SETTINGS, user)
    except Exception:
        return dict(DEFAULT_SETTINGS)

def _pct(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    xs = sorted(values)
    if len(xs) == 1:
        return float(xs[0])
    p = max(0.0, min(100.0, float(p)))
    k = (len(xs) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return float(xs[int(k)])
    d0 = xs[int(f)] * (c - k)
    d1 = xs[int(c)] * (k - f)
    return float(d0 + d1)

def _mean(values: List[float]) -> float:
    return sum(values) / len(values) if values else 0.0

def _std(values: List[float]) -> float:
    if len(values) < 2:
        return 0.0
    m = _mean(values)
    var = sum((x - m) ** 2 for x in values) / (len(values) - 1)
    return math.sqrt(var)

def _safe_int(x: Any, default: int = 0) -> int:
    try:
        return int(x)
    except Exception:
        return default

def _safe_float(x: Any, default: float = 0.0) -> float:
    try:
        return float(x)
    except Exception:
        return default

def _norm_role(p: dict) -> str:
    r = (p.get("teamPosition") or p.get("individualPosition") or "NONE") or "NONE"
    r = str(r).upper()
    if r in ("MIDDLE", "MID"):
        return "MIDDLE"
    if r in ("BOTTOM", "BOT"):
        return "BOTTOM"
    if r in ("SUPPORT", "UTILITY"):
        return "UTILITY"
    if r in ("TOP", "JUNGLE"):
        return r
    return "NONE"

def _match_duration_min(match_info: dict) -> float:
    info = match_info.get("info", {}) or {}
    dur_s = _safe_float(info.get("gameDuration") or info.get("gameLength") or 0.0)
    return dur_s / 60.0 if dur_s else 0.0

def _extract_build_orders(timeline: dict) -> Dict[int, List[int]]:
    orders: Dict[int, List[int]] = {}
    frames = timeline.get("info", {}).get("frames", []) or []
    for fr in frames:
        for ev in fr.get("events", []) or []:
            if ev.get("type") == "ITEM_PURCHASED":
                pid = _safe_int(ev.get("participantId"))
                item = _safe_int(ev.get("itemId"))
                if pid and item:
                    orders.setdefault(pid, []).append(item)
    return orders

def _iter_timeline_events(timeline: dict) -> List[dict]:
    """Flatten timeline events across frames."""
    events: List[dict] = []
    frames = timeline.get("info", {}).get("frames", []) or []
    for fr in frames:
        for ev in (fr.get("events", []) or []):
            if isinstance(ev, dict):
                events.append(ev)
    return events

def _participant_gold_series(timeline: dict, participant_id: int) -> List[Tuple[int, int]]:
    """Return (timestamp_ms, currentGold) series at each frame for participant."""
    series: List[Tuple[int, int]] = []
    frames = timeline.get("info", {}).get("frames", []) or []
    for fr in frames:
        ts = _safe_int(fr.get("timestamp"))
        pframes = fr.get("participantFrames") or {}
        pf = pframes.get(str(participant_id)) or pframes.get(participant_id) or {}
        if isinstance(pf, dict):
            cg = _safe_int(pf.get("currentGold"))
            series.append((ts, cg))
    return series

def _combat_clusters_from_timeline(
    timeline: dict,
    cfg: dict,
    pid_to_team: Dict[int, int],
    pid_to_role: Optional[Dict[int, str]] = None,
) -> List[dict]:
    """
    Cluster combat into "encounters" using CHAMPION_KILL anchors.

    IMPORTANT LIMITATION:
      Riot's match timeline does not include every auto/ability damage event; it includes discrete events
      like CHAMPION_KILL/WARD_PLACED/ITEM_PURCHASED/etc. Because of that, "trades" without takedowns
      cannot be detected reliably here. This function groups around takedown sequences and classifies them
      into pick / gank / fight / teamfight.

    cfg knobs (see settings.json):
      - cluster_gap_seconds (default 8)
      - cluster_max_distance (default 2200)
      - pick_max_duration_seconds (default 6)
      - gank_max_duration_seconds (default 12)
      - merge_gap_seconds (default 25)
      - merge_participant_overlap (default 0.4)
      - late_arrival_seconds (default 8)
      - enable_pick (default True)
      - enable_gank (default True)
    """
    pid_to_role = pid_to_role or {}

    kills = [e for e in _iter_timeline_events(timeline) if e.get("type") == "CHAMPION_KILL"]
    if not kills:
        return []

    kills.sort(key=lambda e: _safe_int(e.get("timestamp")))
    max_gap_ms = int(_safe_int(cfg.get("cluster_gap_seconds", 8), 8) * 1000)
    max_dist = _safe_float(cfg.get("cluster_max_distance", 2200.0))
    pick_max_ms = int(_safe_int(cfg.get("pick_max_duration_seconds", 6), 6) * 1000)
    gank_max_ms = int(_safe_int(cfg.get("gank_max_duration_seconds", 12), 12) * 1000)

    enable_pick = bool(cfg.get("enable_pick", True))
    enable_gank = bool(cfg.get("enable_gank", True))

    # Worth evaluation knobs
    worth_after_ms = int(_safe_int(cfg.get("worth_after_seconds", 30), 30) * 1000)
    weights = cfg.get("worth_weights") or {}

    # Pre-collect objective events for time-window analysis
    obj_events = [e for e in _iter_timeline_events(timeline) if e.get("type") in ("ELITE_MONSTER_KILL", "BUILDING_KILL")]
    obj_events.sort(key=lambda e: _safe_int(e.get("timestamp")))


    def _dist(a: dict, b: dict) -> float:
        pa = a.get("position") or {}
        pb = b.get("position") or {}
        ax, ay = _safe_float(pa.get("x")), _safe_float(pa.get("y"))
        bx, by = _safe_float(pb.get("x")), _safe_float(pb.get("y"))
        # If positions are missing, distance gating is ineffective; treat as 0 to rely on time clustering.
        if (ax == 0.0 and ay == 0.0) or (bx == 0.0 and by == 0.0):
            return 0.0
        return math.hypot(ax - bx, ay - by)

    clusters: List[List[dict]] = [[kills[0]]]
    for ev in kills[1:]:
        cur = clusters[-1]
        last = cur[-1]
        if (_safe_int(ev.get("timestamp")) - _safe_int(last.get("timestamp")) <= max_gap_ms) and (_dist(ev, last) <= max_dist):
            cur.append(ev)
        else:
            clusters.append([ev])

    # Optional merge pass: extended fights can have >cluster_gap_seconds between consecutive kills.
    # Merge adjacent clusters if they are close in time AND share many of the same participants.
    merge_gap_ms = int(_safe_int(cfg.get("merge_gap_seconds", 25), 25) * 1000)
    overlap_thr = _safe_float(cfg.get("merge_participant_overlap", 0.4))

    def _cluster_participants(kill_events: List[dict]) -> set[int]:
        ps: set[int] = set()
        for ev in kill_events:
            killer = _safe_int(ev.get("killerId"))
            victim = _safe_int(ev.get("victimId"))
            assists = [_safe_int(x) for x in (ev.get("assistingParticipantIds") or [])]
            for pid in [killer, victim] + assists:
                if pid > 0:
                    ps.add(pid)
        return ps

    merged: List[List[dict]] = []
    for cur in clusters:
        if not merged:
            merged.append(cur)
            continue

        prev = merged[-1]
        gap = _safe_int(cur[0].get("timestamp")) - _safe_int(prev[-1].get("timestamp"))
        if gap <= merge_gap_ms and _dist(cur[0], prev[-1]) <= max_dist:
            a = _cluster_participants(prev)
            b = _cluster_participants(cur)
            inter = len(a & b)
            union = len(a | b) or 1
            jacc = inter / union
            if jacc >= overlap_thr:
                prev.extend(cur)
                continue

        merged.append(cur)

    clusters = merged

    out: List[dict] = []
    for cur in clusters:
        start_ms = _safe_int(cur[0].get("timestamp"))
        end_ms = _safe_int(cur[-1].get("timestamp"))
        duration_ms = max(0, end_ms - start_ms)

        participants: set[int] = set()
        kills_by_team: Dict[int, int] = {}
        unique_by_team: Dict[int, set[int]] = {}

        for ev in cur:
            killer = _safe_int(ev.get("killerId"))
            victim = _safe_int(ev.get("victimId"))
            assists = [_safe_int(x) for x in (ev.get("assistingParticipantIds") or [])]
            for pid in [killer, victim] + assists:
                if pid > 0:
                    participants.add(pid)
                    team = _safe_int(pid_to_team.get(pid, 0))
                    if team:
                        unique_by_team.setdefault(team, set()).add(pid)

            kteam = _safe_int(pid_to_team.get(killer, 0))
            if kteam:
                kills_by_team[kteam] = kills_by_team.get(kteam, 0) + 1

        # Classification
        teams = sorted([t for t in unique_by_team.keys() if t in (100, 200)])
        t100 = len(unique_by_team.get(100, set()))
        t200 = len(unique_by_team.get(200, set()))
        kills_total = len(cur)

        label = "fight"
        is_teamfight = (t100 >= 3 and t200 >= 3)
        if is_teamfight:
            label = "teamfight"
        else:
            # A one-sided, quick single takedown is usually a pick (not a fight).
            if enable_pick and kills_total == 1 and duration_ms <= pick_max_ms:
                # one-sided if only one team got kills
                if len(kills_by_team) == 1:
                    label = "pick"

            # Gank: a jungler is involved, not a teamfight, and encounter is short.
            if enable_gank and label in ("fight", "pick") and duration_ms <= gank_max_ms:
                jg_involved = any(pid_to_role.get(pid) == "JUNGLE" for pid in participants)
                if jg_involved:
                    label = "gank"


        # Outcome + worth evaluation
        k100 = _safe_int(kills_by_team.get(100, 0))
        k200 = _safe_int(kills_by_team.get(200, 0))
        outcome = "tie"
        if k100 > k200:
            outcome = "team_100_win"
        elif k200 > k100:
            outcome = "team_200_win"

        window_end = end_ms + worth_after_ms
        obj_taken = []
        obj_score = {100: 0.0, 200: 0.0}
        for oe in obj_events:
            ts = _safe_int(oe.get("timestamp"))
            if ts < start_ms:
                continue
            if ts > window_end:
                break
            ttype = oe.get("type")
            if ttype == "ELITE_MONSTER_KILL":
                killer = _safe_int(oe.get("killerId"))
                team = _safe_int(pid_to_team.get(killer, 0))
                mt = str(oe.get("monsterType") or "")
                key = "dragon" if mt == "DRAGON" else ("baron" if mt == "BARON_NASHOR" else ("riftHerald" if mt in ("RIFTHERALD","RIFT_HERALD") else ("elder" if mt == "ELDER_DRAGON" else "monster")))
                w = _safe_float(weights.get(key, 0.0))
                if team in (100, 200):
                    obj_score[team] += w
                obj_taken.append({"timestamp": ts, "kind": key, "team": team, "monsterType": mt})
            elif ttype == "BUILDING_KILL":
                killer = _safe_int(oe.get("killerId"))
                team = _safe_int(pid_to_team.get(killer, 0))
                btype = str(oe.get("buildingType") or "")
                key = "turret" if "TOWER" in btype else ("inhib" if "INHIBITOR" in btype else "building")
                w = _safe_float(weights.get(key, 0.0))
                if team in (100, 200):
                    obj_score[team] += w
                obj_taken.append({"timestamp": ts, "kind": key, "team": team, "buildingType": btype})

        kill_w = _safe_float(weights.get("kill", 1.0))
        worth_100 = kill_w * k100 + _safe_float(obj_score.get(100, 0.0))
        worth_200 = kill_w * k200 + _safe_float(obj_score.get(200, 0.0))
        net_worth_100 = worth_100 - worth_200
        net_worth_200 = -net_worth_100

        out.append({
            "start_ms": start_ms,
            "end_ms": end_ms,
            "duration_ms": duration_ms,
            "kills": cur,
            "participants": sorted(participants),
            "unique_participants_by_team": {"100": t100, "200": t200},
            "kills_by_team": {str(k): int(v) for k, v in kills_by_team.items()},
            "label": label,
            "outcome": outcome,
            "kills_team_100": int(k100),
            "kills_team_200": int(k200),
            "objectives_in_window": obj_taken,
            "worth_score_team_100": float(worth_100),
            "worth_score_team_200": float(worth_200),
            "net_worth_team_100": float(net_worth_100),
            "net_worth_team_200": float(net_worth_200),
        })

    return out


def _vision_effectiveness_from_timeline(
    timeline: dict,
    pid_to_team: Dict[int, int],
    focus_team_id: int,
    cfg: dict,
) -> Dict[str, Any]:
    """
    Vision effectiveness (best-effort).

    If WARD_PLACED/WARD_KILL events include 'position' (some timeline versions do), we can estimate:
      - enemy_sightings: how often enemy champion positions come within ward_radius of an active ward
      - unique_enemies_seen per ward (de-duplicated via sighting_cooldown_seconds)

    If positions are not present (common), we fall back to counts + a note (no "walked over wards" possible).
    """
    ward_radius = _safe_float(cfg.get("ward_radius", 900.0))
    cooldown_ms = int(_safe_int(cfg.get("sighting_cooldown_seconds", 20), 20) * 1000)
    max_track = _safe_int(cfg.get("max_active_wards", 200), 200)

    events = _iter_timeline_events(timeline)
    wards_placed = [e for e in events if e.get("type") == "WARD_PLACED"]
    wards_killed = [e for e in events if e.get("type") == "WARD_KILL"]

    # Determine if we have ward positions at all
    has_positions = any(isinstance(w.get("position"), dict) for w in wards_placed) or any(isinstance(w.get("position"), dict) for w in wards_killed)

    placed_focus_team = 0
    killed_by_focus_team = 0
    for e in wards_placed:
        cid = _safe_int(e.get("creatorId"))
        if _safe_int(pid_to_team.get(cid, 0)) == focus_team_id:
            placed_focus_team += 1
    for e in wards_killed:
        kid = _safe_int(e.get("killerId"))
        if _safe_int(pid_to_team.get(kid, 0)) == focus_team_id:
            killed_by_focus_team += 1

    if not has_positions:
        return {
            "wards_placed_focus_team": placed_focus_team,
            "wards_killed_by_focus_team": killed_by_focus_team,
            "has_positions": False,
            "note": "Timeline ward events have no positions in this dataset; cannot count 'walk-overs' or sightings. Enable if your timeline includes ward positions.",
        }

    # Build active ward list
    # Each ward entry: {team, type, x, y, placed_ms, expire_ms, last_seen_ms_by_enemy: {pid: ms}, sightings_total, unique_enemies}
    durations = cfg.get("ward_durations_seconds") or {}
    default_dur = _safe_int(cfg.get("default_ward_duration_seconds", 90), 90)

    active: List[dict] = []
    placed_events = sorted(wards_placed, key=lambda e: _safe_int(e.get("timestamp")))

    def _ward_expire_ms(ev: dict) -> int:
        wt = str(ev.get("wardType") or "UNKNOWN")
        dur = _safe_int(durations.get(wt, default_dur), default_dur)
        return _safe_int(ev.get("timestamp")) + dur * 1000

    for ev in placed_events:
        pos = ev.get("position") or {}
        x, y = _safe_float(pos.get("x")), _safe_float(pos.get("y"))
        cid = _safe_int(ev.get("creatorId"))
        team = _safe_int(pid_to_team.get(cid, 0))
        if team not in (100, 200):
            continue
        active.append({
            "team": team,
            "wardType": str(ev.get("wardType") or "UNKNOWN"),
            "x": x, "y": y,
            "placed_ms": _safe_int(ev.get("timestamp")),
            "expire_ms": _ward_expire_ms(ev),
            "sightings_total": 0,
            "unique_enemies_seen": 0,
            "last_seen_ms_by_enemy": {},
        })
        if len(active) > max_track:
            active = active[-max_track:]

    # If we have kill positions, attempt to retire wards early when killed
    kill_events = sorted(wards_killed, key=lambda e: _safe_int(e.get("timestamp")))
    for ke in kill_events:
        kpos = ke.get("position") or {}
        kx, ky = _safe_float(kpos.get("x")), _safe_float(kpos.get("y"))
        ts = _safe_int(ke.get("timestamp"))
        kid = _safe_int(ke.get("killerId"))
        killer_team = _safe_int(pid_to_team.get(kid, 0))
        # Find nearest enemy ward within radius*0.75 (tighter)
        best = None
        best_d = None
        for w in active:
            if w["team"] == 0 or w["team"] == killer_team:
                continue
            if ts < w["placed_ms"] or ts > w["expire_ms"]:
                continue
            d = math.hypot(w["x"] - kx, w["y"] - ky)
            if d <= ward_radius * 0.75 and (best_d is None or d < best_d):
                best = w
                best_d = d
        if best is not None:
            best["expire_ms"] = min(best["expire_ms"], ts)

    # Sample enemy champion positions from frames
    frames = timeline.get("info", {}).get("frames", []) or []
    for fr in frames:
        ts = _safe_int(fr.get("timestamp"))
        pframes = fr.get("participantFrames") or {}
        # expire old wards
        for w in active:
            if ts > w["expire_ms"]:
                continue
            enemy_team = 200 if w["team"] == 100 else 100
            for pid_str, pf in pframes.items():
                pf = pf or {}
                pid = _safe_int(pid_str)
                if _safe_int(pid_to_team.get(pid, 0)) != enemy_team:
                    continue
                px, py = _safe_float(pf.get("position", {}).get("x")), _safe_float(pf.get("position", {}).get("y"))
                if px == 0.0 and py == 0.0:
                    continue
                d = math.hypot(w["x"] - px, w["y"] - py)
                if d <= ward_radius:
                    last = w["last_seen_ms_by_enemy"].get(pid)
                    if last is None or (ts - last) >= cooldown_ms:
                        w["last_seen_ms_by_enemy"][pid] = ts
                        w["sightings_total"] += 1

    # finalize ward stats
    focus_wards = [w for w in active if w["team"] == focus_team_id]
    for w in focus_wards:
        w["unique_enemies_seen"] = len(w["last_seen_ms_by_enemy"].keys())

    total_sightings = sum(w["sightings_total"] for w in focus_wards)
    wards_with_sighting = sum(1 for w in focus_wards if w["sightings_total"] > 0)

    return {
        "has_positions": True,
        "wards_placed_focus_team": placed_focus_team,
        "wards_killed_by_focus_team": killed_by_focus_team,
        "tracked_wards_focus_team": len(focus_wards),
        "enemy_sightings_total": int(total_sightings),
        "avg_sightings_per_tracked_ward": (total_sightings / len(focus_wards)) if focus_wards else 0.0,
        "pct_wards_with_any_sighting": (wards_with_sighting / len(focus_wards)) if focus_wards else 0.0,
        "top_wards_by_sightings": sorted(
            [{"wardType": w["wardType"], "placed_ms": w["placed_ms"], "sightings": w["sightings_total"], "unique_enemies": w["unique_enemies_seen"]}
             for w in focus_wards],
            key=lambda x: x["sightings"],
            reverse=True
        )[:_safe_int(cfg.get("top_n_wards", 10), 10)],
    }

def _duration_bucket(minutes: float, buckets: List[int]) -> str:
    if minutes <= 0:
        return "unknown"
    for b in sorted(buckets):
        if minutes < b:
            return f"<{b}m"
    return f">={max(buckets)}m"

def _per_participant_metrics(p: dict, team_kills: int, duration_min: float, team_win: Optional[bool] = None) -> Dict[str, Any]:
    k = _safe_int(p.get("kills"))
    d = _safe_int(p.get("deaths"))
    a = _safe_int(p.get("assists"))
    gold = _safe_int(p.get("goldEarned"))
    cs = _safe_int(p.get("totalMinionsKilled")) + _safe_int(p.get("neutralMinionsKilled"))
    dmg_c = _safe_int(p.get("totalDamageDealtToChampions"))
    dmg_obj = _safe_int(p.get("damageDealtToObjectives"))
    phys = _safe_int(p.get("physicalDamageDealtToChampions"))
    mag = _safe_int(p.get("magicDamageDealtToChampions"))
    tru = _safe_int(p.get("trueDamageDealtToChampions"))
    vision = _safe_int(p.get("visionScore"))
    wards_placed = _safe_int(p.get("wardsPlaced"))
    wards_killed = _safe_int(p.get("wardsKilled"))

    kp = (k + a) / team_kills if team_kills > 0 else 0.0
    kda = (k + a) / max(1, d)
    gpm = gold / duration_min if duration_min > 0 else 0.0
    dpm = dmg_c / duration_min if duration_min > 0 else 0.0
    dmg_per_gold = dmg_c / gold if gold > 0 else 0.0
    cs_per_min = cs / duration_min if duration_min > 0 else 0.0
    vision_per_min = vision / duration_min if duration_min > 0 else 0.0
    winrate = float(1.0 if team_win else 0.0) if team_win is not None else None

    items = []
    for i in range(7):
        val = _safe_int(p.get(f"item{i}"))
        if val:
            items.append(val)

    runes = []
    perks = p.get("perks") or {}
    for style in (perks.get("styles") or []):
        for sel in (style.get("selections") or []):
            rid = _safe_int(sel.get("perk"))
            if rid:
                runes.append(rid)

    return {
        "summonerName": str(p.get("summonerName") or ""),
        "puuid": str(p.get("puuid") or ""),
        "champion": p.get("championName") or "",
        "role": _norm_role(p),
        "kills": k,
        "deaths": d,
        "assists": a,
        "kda": kda,
        "kp": kp,
        "gold": gold,
        "cs": cs,
        "gpm": gpm,
        "dmg_to_champs": dmg_c,
        "dpm": dpm,
        "dmg_to_objectives": dmg_obj,
        "phys_dmg_champs": phys,
        "magic_dmg_champs": mag,
        "true_dmg_champs": tru,
        "dmg_per_gold": dmg_per_gold,
        "vision": vision,
        "wardsPlaced": wards_placed,
        "wardsKilled": wards_killed,
        "items_end": items,
        "runes": runes,
        # Window-friendly metrics
        "winrate": winrate,
        "cs_per_min": cs_per_min,
        "vision_per_min": vision_per_min,
        "participantId": _safe_int(p.get("participantId")),
        "teamId": _safe_int(p.get("teamId")),
    }

def _accum_init() -> dict:
    return {
        "n": 0,
        "kills": 0.0, "deaths": 0.0, "assists": 0.0, "kda": 0.0, "kp": 0.0,
        "gold": 0.0, "cs": 0.0, "gpm": 0.0,
        "dmg_to_champs": 0.0, "dpm": 0.0,
        "dmg_to_objectives": 0.0,
        "phys_dmg_champs": 0.0, "magic_dmg_champs": 0.0, "true_dmg_champs": 0.0,
        "dmg_per_gold": 0.0,
        "vision": 0.0, "wardsPlaced": 0.0, "wardsKilled": 0.0,
        "items_end": {}, "runes": {}, "champions": {},
    }

def _accum_add(acc: dict, m: dict) -> None:
    acc["n"] += 1
    for key in [
        "kills","deaths","assists","kda","kp","gold","cs","gpm","dmg_to_champs","dpm",
        "dmg_to_objectives","phys_dmg_champs","magic_dmg_champs","true_dmg_champs","dmg_per_gold",
        "vision","wardsPlaced","wardsKilled"
    ]:
        acc[key] += _safe_float(m.get(key))

    for it in (m.get("items_end") or []):
        acc["items_end"][it] = acc["items_end"].get(it, 0) + 1
    for r in (m.get("runes") or []):
        acc["runes"][r] = acc["runes"].get(r, 0) + 1

    champ = m.get("champion") or ""
    if champ:
        acc["champions"][champ] = acc["champions"].get(champ, 0) + 1

def _accum_finalize(acc: dict) -> dict:
    n = max(1, acc["n"])
    out = {"games": acc["n"]}
    for key in [
        "kills","deaths","assists","kda","kp","gold","cs","gpm","dmg_to_champs","dpm",
        "dmg_to_objectives","phys_dmg_champs","magic_dmg_champs","true_dmg_champs","dmg_per_gold",
        "vision","wardsPlaced","wardsKilled"
    ]:
        out[key] = acc[key] / n

    out["top_champions"] = sorted(acc["champions"].items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    out["top_items_end"] = sorted(acc["items_end"].items(), key=lambda kv: (-kv[1], kv[0]))[:15]
    out["top_runes"] = sorted(acc["runes"].items(), key=lambda kv: (-kv[1], kv[0]))[:15]
    return out

def _choose_focus_identity(bulky: dict) -> Tuple[str, str, int]:
    # Choose focus as participant who appears in the most matches (by puuid).
    # Deterministic tie-break: lower puuid.
    counts: Dict[str, int] = {}
    name_for: Dict[str, str] = {}

    for entry in bulky.values():
        match_info = entry.get("match_info") or {}
        parts = match_info.get("info", {}).get("participants", []) or []
        seen = set()
        for p in parts:
            pu = str(p.get("puuid") or "")
            if not pu or pu in seen:
                continue
            seen.add(pu)
            counts[pu] = counts.get(pu, 0) + 1
            if pu not in name_for:
                name_for[pu] = str(p.get("summonerName") or "")

    if not counts:
        raise ValueError("Could not determine focus: no puuid values found in any match")

    best_puuid, best_count = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    return best_puuid, name_for.get(best_puuid, ""), best_count

def _limit_tags(tags: List[str], max_n: int) -> List[str]:
    """De-dupe while preserving order, then cap."""
    seen = set()
    out: List[str] = []
    for t in tags:
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out[:max_n] if max_n and max_n > 0 else out


def _cluster_tags(enc: Dict[str, Any], focus_team_id: int, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Phase 1 cluster tags (aggressive, but bounded)."""
    tags: List[str] = []
    details: Dict[str, Any] = {}

    label = str(enc.get("label") or "")
    if label:
        tags.append(label)

    # Timing buckets
    start_ms = _safe_int(enc.get("start_ms"))
    start_min = start_ms / 60000.0
    if start_min < 10:
        tags.append("pre_10")
    elif start_min < 20:
        tags.append("10_20")
    else:
        tags.append("20_plus")

    # Outcome + quality
    outcome = str(enc.get("outcome") or "")
    kills_focus = _safe_int(enc.get("kills_focus_team"))
    kills_enemy = _safe_int(enc.get("kills_enemy_team"))
    # Opposition context: don't label something "clean" unless both sides actually showed.
    up = enc.get("unique_participants_by_team") or {}
    t100 = _safe_int(up.get("100"))
    t200 = _safe_int(up.get("200"))
    focus_count = t100 if focus_team_id == 100 else t200
    enemy_count = t200 if focus_team_id == 100 else t100
    min_opp_clean = _safe_int(cfg.get("min_opposition_for_clean", 2), 2)
    label_local = str(enc.get("label") or "")
    if (outcome == "team_100_win" and focus_team_id == 100) or (outcome == "team_200_win" and focus_team_id == 200):
        # won
        if kills_enemy == 0 and enemy_count >= min_opp_clean and label_local != "pick":
            tags.append("won_clean")
        elif kills_enemy >= _safe_int(cfg.get("costly_win_deaths_gte", 2), 2):
            tags.append("won_costly")
        else:
            tags.append("won_barely")
    elif (outcome == "team_200_win" and focus_team_id == 100) or (outcome == "team_100_win" and focus_team_id == 200):
        # lost
        if kills_focus == 0 and enemy_count >= min_opp_clean and label_local != "pick":
            tags.append("lost_clean")
        elif kills_focus >= _safe_int(cfg.get("costly_win_deaths_gte", 2), 2):
            tags.append("lost_costly")
        else:
            tags.append("lost_barely")
    else:
        tags.append("stalemate")

    # Objective-fight if any objectives were taken inside the worth window
    obj = enc.get("objectives_in_window") or []
    if obj:
        kinds = set(str(o.get("kind") or "") for o in obj)
        if any(k in set(cfg.get("objective_kinds") or []) for k in kinds):
            tags.append("objective_fight")

    # Worth it / tradeoffs
    net = _safe_float(enc.get("net_worth_focus_team"))
    worth_thr = _safe_float(cfg.get("worth_it_net_threshold", 1.0), 1.0)
    high_thr = _safe_float(cfg.get("high_value_net_threshold", 3.0), 3.0)
    kills_total = kills_focus + kills_enemy
    qualifies_value_qualifiers = bool(obj) or kills_total >= _safe_int(cfg.get("min_kills_for_value_qualifier", 2), 2) or label_local == "teamfight"

    if net >= worth_thr:
        tags.append("worth_it")
        if qualifies_value_qualifiers:
            if net >= high_thr:
                tags.append("high_value_win")
            else:
                tags.append("low_value_win")
    elif net <= -worth_thr:
        tags.append("not_worth_it")
        tags.append("high_cost_loss" if net <= -high_thr else "acceptable_loss")
    else:
        tags.append("neutral_trade")

    # Tradeoff directionality
    if kills_focus > kills_enemy and net < -worth_thr:
        tags.append("kill_for_objective_tradeoff")
    if kills_focus < kills_enemy and net > worth_thr:
        tags.append("objective_for_kill_tradeoff")

    details["net_worth_focus_team"] = net
    details["kills_focus_team"] = kills_focus
    details["kills_enemy_team"] = kills_enemy
    details["start_min"] = round(start_min, 2)
    return {
        "tags": _limit_tags(tags, _safe_int(cfg.get("max_cluster_tags", 8), 8)),
        "details": details,
    }


def _game_tags(game: Dict[str, Any], focus_team_id: int, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Phase 1 game tags."""
    tags: List[str] = []
    details: Dict[str, Any] = {}
    scores: Dict[str, float] = {}

    def _add(tag: str, score: float, why: str = "") -> None:
        if not tag:
            return
        tags.append(tag)
        # keep the strongest score if tag is added from multiple heuristics
        scores[tag] = max(_safe_float(scores.get(tag), 0.0), float(max(0.0, min(1.0, score))))
        if why:
            details.setdefault("evidence", {}).setdefault(tag, []).append(why)

    win = bool(game.get("win"))
    duration_min = _safe_float(game.get("duration_min"))

    # Duration tags
    short_lte = _safe_float(cfg.get("short_game_minutes_lte", 20), 20)
    long_gte = _safe_float(cfg.get("long_game_minutes_gte", 32), 32)
    if duration_min and duration_min <= short_lte:
        _add("short_game", 0.6 + min(0.35, (short_lte - duration_min) / max(1.0, short_lte)))
    elif duration_min and duration_min >= long_gte:
        _add("long_game", 0.6 + min(0.35, (duration_min - long_gte) / max(1.0, long_gte)))
    else:
        _add("medium_game", 0.55)

    # Kill pacing (teamwide)
    total_kills = _safe_int(game.get("total_kills"))
    kpm = (total_kills / duration_min) if duration_min else 0.0
    details["kills_per_min"] = round(kpm, 3)
    chaotic_gte = _safe_float(cfg.get("kills_per_min_chaotic_gte", 0.9), 0.9)
    low_lte = _safe_float(cfg.get("kills_per_min_low_lte", 0.45), 0.45)
    if kpm >= chaotic_gte:
        sc = 0.65 + min(0.35, (kpm - chaotic_gte) / max(0.15, chaotic_gte))
        _add("chaotic_game", sc, f"kills/min={kpm:.2f} >= {chaotic_gte:.2f}")
        _add("high_kill_game", sc)
    elif kpm <= low_lte:
        sc = 0.65 + min(0.35, (low_lte - kpm) / max(0.15, low_lte))
        _add("controlled_game", sc, f"kills/min={kpm:.2f} <= {low_lte:.2f}")
        _add("low_kill_macro_game", sc)

    # Objective narrative (coarse)
    obj = game.get("objectives") or {}
    team_obj = (obj.get("team") or {})
    enemy_obj = (obj.get("enemy") or {})
    d_edge = _safe_int(team_obj.get("dragons")) - _safe_int(enemy_obj.get("dragons"))
    b_edge = _safe_int(team_obj.get("barons")) - _safe_int(enemy_obj.get("barons"))
    details["dragon_edge"] = d_edge
    details["baron_edge"] = b_edge
    if d_edge >= 2:
        _add("won_off_dragons" if win else "lost_to_dragons", 0.6 + min(0.35, (abs(d_edge) - 2) / 2.0), f"dragon_edge={d_edge}")
    if b_edge >= 1:
        _add("won_off_baron" if win else "lost_to_baron", 0.6 + min(0.35, (abs(b_edge) - 1) / 2.0), f"baron_edge={b_edge}")

    # Trade-heavy if many encounters are neutral trades or not worth it but objectives were taken
    fq = game.get("fight_quality") or {}
    encs = fq.get("encounters") or []
    tradeish = 0
    obj_trades = 0
    for e in encs:
        et = e.get("tags") or []
        if "neutral_trade" in et:
            tradeish += 1
        if (e.get("objectives_in_window") or []):
            obj_trades += 1
    if encs:
        if tradeish / len(encs) >= 0.35 or obj_trades / len(encs) >= 0.35:
            _add("objective_trade_heavy", 0.6 + min(0.35, max(tradeish, obj_trades) / max(1, len(encs))), "frequent neutral trades / objective-in-window")

    # Outcome tags
    if win and duration_min <= 25 and d_edge >= 1:
        _add("snowball_win", 0.65, f"duration<=25, dragon_edge={d_edge}")
    if (not win) and duration_min <= 25 and d_edge <= -1:
        _add("snowball_loss", 0.65, f"duration<=25, dragon_edge={d_edge}")
    if win and duration_min >= 30 and (d_edge < 0 or b_edge < 0):
        _add("comeback_win", 0.65, f"duration>=30, edges: dragons={d_edge}, baron={b_edge}")
    if (not win) and duration_min >= 30 and (d_edge > 0 or b_edge > 0):
        _add("threw_lead_loss", 0.65, f"duration>=30, edges: dragons={d_edge}, baron={b_edge}")

    return {
        "tags": _limit_tags([t for t in tags if t], _safe_int(cfg.get("max_game_tags", 10), 10)),
        "details": details,
        "scores": scores,
    }


def _player_tags(
    focus_summary: Dict[str, Any],
    deltas: Dict[str, Any],
    focus_champ_counts: Dict[str, int],
    distributions_out: Dict[str, Any],
    fight_out: Dict[str, Any],
    cfg: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Phase 1 player tags. Returns list of {tag, confidence, evidence, sample_size}.

    This layer is intentionally high-signal. We:
      - compute confidences from margins to thresholds (not fixed constants)
      - de-duplicate mutually exclusive families (e.g., high/low variance)
      - avoid over-tagging when sample sizes are small
    """
    out: List[Dict[str, Any]] = []
    chosen_families: set[str] = set()

    games = _safe_int((focus_summary.get("games") or focus_summary.get("total_games") or 0))
    if games <= 0:
        return []

    # Users want *all* identity tags surfaced (even low confidence) so they can
    # see the full picture. We still keep a hard cap as a safety valve.
    min_games = _safe_int(cfg.get("min_games_for_player_tags", 20), 20)
    max_player = _safe_int(cfg.get("max_player_tags", 60), 60)

    def _conf_from_margin(margin: float, base: float = 0.55) -> float:
        # margin ~= 0 -> base, margin >= 1 -> higher confidence, negative -> lower.
        return float(max(0.5, min(0.95, base + 0.18 * max(-1.0, min(2.0, margin)))))

    def _add(tag: str, confidence: float, evidence: List[str], family: str = "", sample: int = games) -> None:
        if not tag:
            return
        # Do not de-duplicate by family: we want to surface every applicable tag.
        out.append({
            "tag": tag,
            "confidence": float(max(0.0, min(1.0, confidence))),
            "evidence": evidence,
            "sample_size": int(sample),
        })
        if family:
            chosen_families.add(family)

    # -----------------
    # Champion pool tags
    # -----------------
    top_champ = None
    top_n = 0
    if focus_champ_counts:
        top_champ, top_n = sorted(focus_champ_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    share = (top_n / games) if games else 0.0
    one_trick_thr = _safe_float(cfg.get("one_trick_share_gte", 0.6), 0.6)
    if top_champ and share >= one_trick_thr:
        _add(
            "one_trick",
            _conf_from_margin((share - one_trick_thr) / max(0.05, 1.0 - one_trick_thr), base=0.65),
            [f"Top champion {top_champ} appears in {top_n}/{games} games ({share:.0%})."],
            family="champ_pool",
        )
    elif top_champ and share >= _safe_float(cfg.get("narrow_pool_share_gte", 0.45), 0.45):
        _add(
            "narrow_pool_high_mastery",
            _conf_from_margin((share - 0.45) / 0.15, base=0.6),
            [f"Top champion share is {share:.0%} across {games} games."],
            family="champ_pool",
        )

    # If we don't have enough games, do NOT stop early. Instead, keep emitting
    # tags but let confidence reflect the smaller sample size via the evidence.
    if games < min_games:
        out.append({
            "tag": "low_sample_size",
            "confidence": 0.55,
            "evidence": [f"Only {games} games available; some tags may be noisy. Target ≥{min_games} for stable identity signals."],
            "sample_size": int(games),
        })

    # -----------------------
    # Baseline deltas (macro)
    # -----------------------
    # Use the focus player's primary role delta if present; fall back to overall.
    pr = str(focus_summary.get("primary_role") or focus_summary.get("role") or "").upper()
    dv = deltas.get(pr) or deltas.get(pr.lower()) or deltas.get("overall") or {}
    gpm_edge = _safe_float(dv.get("gpm"))
    dpm_edge = _safe_float(dv.get("dpm"))
    objd_edge = _safe_float(dv.get("dmg_to_objectives"))
    vpm_edge = _safe_float(dv.get("vision"))

    # Gold conversion family
    gold_thr = _safe_float(cfg.get("gold_high_gpm_edge_gte", 20.0), 20.0)
    impact_thr = _safe_float(cfg.get("impact_low_dpm_edge_lte", -40.0), -40.0)
    if gpm_edge >= gold_thr and dpm_edge <= impact_thr:
        _add(
            "high_gold_low_impact",
            _conf_from_margin(min((gpm_edge - gold_thr) / max(10.0, gold_thr), (impact_thr - dpm_edge) / max(30.0, abs(impact_thr))), base=0.62),
            [f"GPM vs role baseline: {gpm_edge:+.1f}", f"DPM vs role baseline: {dpm_edge:+.1f}"],
            family="gold_conversion",
        )
    if gpm_edge <= -gold_thr and dpm_edge >= -impact_thr:
        _add(
            "low_gold_high_impact",
            _conf_from_margin(min((-gold_thr - gpm_edge) / max(10.0, gold_thr), (dpm_edge + impact_thr) / max(30.0, abs(impact_thr))), base=0.6),
            [f"GPM vs role baseline: {gpm_edge:+.1f}", f"DPM vs role baseline: {dpm_edge:+.1f}"],
            family="gold_conversion",
        )

    # Objective pressure family (macro identity that is not fight-centric)
    obj_thr = _safe_float(cfg.get("objective_damage_edge_gte", 60.0), 60.0)
    if objd_edge >= obj_thr:
        _add(
            "objective_damage_specialist",
            _conf_from_margin((objd_edge - obj_thr) / max(30.0, obj_thr), base=0.6),
            [f"Objective damage/min vs role baseline: {objd_edge:+.1f}"],
            family="macro_objectives",
        )
    elif objd_edge <= -obj_thr:
        _add(
            "objective_neglect",
            _conf_from_margin((-obj_thr - objd_edge) / max(30.0, obj_thr), base=0.6),
            [f"Objective damage/min vs role baseline: {objd_edge:+.1f}"],
            family="macro_objectives",
        )

    # Vision family
    vthr = _safe_float(cfg.get("vision_leader_edge_gte", 0.12), 0.12)
    if vpm_edge >= vthr:
        _add(
            "vision_leader",
            _conf_from_margin((vpm_edge - vthr) / max(0.08, vthr), base=0.6),
            [f"Vision/min vs role baseline: {vpm_edge:+.2f}"],
            family="vision",
        )
    elif vpm_edge <= -vthr:
        _add(
            "vision_deficient",
            _conf_from_margin((-vthr - vpm_edge) / max(0.08, vthr), base=0.6),
            [f"Vision/min vs role baseline: {vpm_edge:+.2f}"],
            family="vision",
        )

    # -----------------
    # Consistency/variance
    # -----------------
    dist = distributions_out.get("focus") or {}
    deaths_std = _safe_float((dist.get("deaths") or {}).get("std"))
    dpm_std = _safe_float((dist.get("dpm") or {}).get("std"))
    var_deaths_thr = _safe_float(cfg.get("high_variance_deaths_std_gte", 2.5), 2.5)
    var_dpm_thr = _safe_float(cfg.get("high_variance_dpm_std_gte", 220.0), 220.0)
    if deaths_std >= var_deaths_thr or dpm_std >= var_dpm_thr:
        margin = max((deaths_std - var_deaths_thr) / max(0.5, var_deaths_thr), (dpm_std - var_dpm_thr) / max(50.0, var_dpm_thr))
        _add(
            "high_variance_player",
            _conf_from_margin(margin, base=0.6),
            [f"Deaths std: {deaths_std:.2f}", f"DPM std: {dpm_std:.1f}"],
            family="variance",
        )
    elif deaths_std and deaths_std <= _safe_float(cfg.get("low_variance_deaths_std_lte", 1.4), 1.4):
        _add(
            "low_variance_player",
            _conf_from_margin((_safe_float(cfg.get("low_variance_deaths_std_lte", 1.4), 1.4) - deaths_std) / 0.6, base=0.58),
            [f"Deaths std: {deaths_std:.2f}"],
            family="variance",
        )

    # --------------
    # Fight-value family (keep to ONE tag)
    # --------------
    tf_mean = _safe_float((fight_out.get("worth_net_focus_team_mean") or {}).get("teamfight"))
    tf_part = _safe_float(fight_out.get("participation_rate_teamfights_avg"))
    tf_part_thr = _safe_float(cfg.get("teamfight_participation_gte", 0.6), 0.6)
    tf_worth_thr = _safe_float(cfg.get("teamfight_worth_mean_abs_gte", 0.75), 0.75)
    if tf_part >= tf_part_thr and abs(tf_mean) >= tf_worth_thr:
        if tf_mean <= -tf_worth_thr:
            _add(
                "high_participation_low_value_fights",
                _conf_from_margin(min((tf_part - tf_part_thr) / 0.25, (-tf_worth_thr - tf_mean) / 1.25), base=0.6),
                [f"Teamfight net worth (mean): {tf_mean:+.2f}", f"Teamfight participation: {tf_part:.0%}"],
                family="fight_value",
            )
        elif tf_mean >= tf_worth_thr:
            _add(
                "high_participation_high_value_fights",
                _conf_from_margin(min((tf_part - tf_part_thr) / 0.25, (tf_mean - tf_worth_thr) / 1.25), base=0.6),
                [f"Teamfight net worth (mean): {tf_mean:+.2f}", f"Teamfight participation: {tf_part:.0%}"],
                family="fight_value",
            )

    return out[:max_player]


def main() -> None:
    ap = argparse.ArgumentParser(description="Analyze bulky processed match+timeline JSON into report artifacts.")
    ap.add_argument("--input", required=True, help="Path to bulky processed_data.json (root dict keyed by match id).")
    ap.add_argument("--output", default="artifacts.json", help="Output artifacts JSON.")
    ap.add_argument("--focus_puuid", default="", help="Optional override: set focus by puuid.")
    ap.add_argument("--settings", default="settings.json", help="Optional settings JSON (knobs for extra analytics).")
    ap.add_argument("--legend_items", default="legend_items.json")
    ap.add_argument("--legend_runes", default="legend_runes.json")
    args = ap.parse_args()

    root = Path(__file__).parent.resolve()
    in_path = (root / args.input).resolve() if not Path(args.input).is_absolute() else Path(args.input).resolve()
    out_path = (root / args.output).resolve() if not Path(args.output).is_absolute() else Path(args.output).resolve()

    bulky = _load_json(in_path)

    settings_path = (root / args.settings).resolve() if args.settings and not Path(args.settings).is_absolute() else (Path(args.settings).resolve() if args.settings else None)
    settings = _load_settings(settings_path)

    # Legends optional
    legend_items = {}
    legend_runes = {}
    li = root / args.legend_items
    lr = root / args.legend_runes
    if li.exists():
        legend_items = _load_json(li).get("items", {}) or {}
    if lr.exists():
        legend_runes = _load_json(lr).get("runes", {}) or {}

    # Focus selection: most-games unless override provided
    if args.focus_puuid:
        focus_puuid = args.focus_puuid
        focus_name = ""
        focus_found_in = 0
    else:
        focus_puuid, focus_name, focus_found_in = _choose_focus_identity(bulky)

    focus_acc = _accum_init()
    role_acc = {r: _accum_init() for r in ROLE_ORDER}

    total_games_considered = 0
    total_wins = 0
    focus_role_counts: Dict[str, int] = {}
    focus_champ_counts: Dict[str, int] = {}
    build_orders_freq: Dict[str, int] = {}
    build_orders_wins: Dict[str, int] = {}

    # Per-match records for extra analytics (do not change existing aggregates)
    focus_games: List[Dict[str, Any]] = []
    role_games: Dict[str, List[Dict[str, Any]]] = {r: [] for r in ROLE_ORDER if r != "UNKNOWN"}
    # Per-position slot records (all 10 players per match: focus team + enemy team, by role)
    POS_ROLES = ["TOP","JUNGLE","MIDDLE","BOTTOM","UTILITY"]
    position_games: Dict[str, List[Dict[str, Any]]] = {}
    for side in ("FOCUS_TEAM", "ENEMY_TEAM"):
        for r in POS_ROLES:
            position_games[f"{side}_{r}"] = []

    focus_per_champ: Dict[str, Dict[str, Any]] = {}
    matchup_vs_enemy_jg: Dict[str, Dict[str, int]] = {}  # champ -> {games,wins}
    ally_synergy: Dict[str, Dict[str, Dict[str, int]]] = {  # role -> champ -> {games,wins}
        "TOP": {}, "MIDDLE": {}, "BOTTOM": {}, "UTILITY": {}
    }
    skipped: Dict[str, int] = {
        "missing_participants": 0,
        "missing_focus": 0,
        "missing_timeline": 0,
    }

    for match_id in sorted(bulky.keys()):
        entry = bulky.get(match_id) or {}
        match_info = entry.get("match_info") or {}
        timeline = entry.get("match_timeline") or {}
        parts = match_info.get("info", {}).get("participants", []) or []
        if not parts:
            skipped["missing_participants"] += 1
            continue
        if not timeline:
            skipped["missing_timeline"] += 1

        # Find focus participant in this match
        focus_participant = None
        for p in parts:
            if str(p.get("puuid") or "") == focus_puuid:
                focus_participant = p
                break
        if focus_participant is None:
            # Skip matches that don't contain the chosen focus identity
            skipped["missing_focus"] += 1
            continue

        total_games_considered += 1
        duration_min = _match_duration_min(match_info)
        focus_pid = _safe_int(focus_participant.get("participantId"))
        focus_team = _safe_int(focus_participant.get("teamId"))

        # focus team kills for KP
        team_kills_by_team: Dict[int, int] = {100: 0, 200: 0}
        for p in parts:
            tid = _safe_int(p.get("teamId"))
            if tid in (100, 200):
                team_kills_by_team[tid] = team_kills_by_team.get(tid, 0) + _safe_int(p.get("kills"))
        # win/loss (from teams array)
        # Build a teamId -> win map so we can compute per-participant winrate samples for rolling windows.
        team_win_by_id: Dict[int, bool] = {}
        win = False
        for t in match_info.get("info", {}).get("teams", []) or []:
            tid = _safe_int(t.get("teamId"))
            if tid in (100, 200):
                team_win_by_id[tid] = bool(t.get("win"))
        win = bool(team_win_by_id.get(focus_team, False))
        if win:
            total_wins += 1

        build_orders = _extract_build_orders(timeline)

        # Context
        info = match_info.get("info", {}) or {}
        game_version = str(info.get("gameVersion") or "")
        queue_id = _safe_int(info.get("queueId"))
        map_id = _safe_int(info.get("mapId"))
        game_creation = _safe_int(info.get("gameCreation") or info.get("gameStartTimestamp") or 0)
        duration_bucket = _duration_bucket(duration_min, settings.get("context", {}).get("duration_buckets_min", [20, 30, 40, 50]))
        is_remake = duration_min > 0 and duration_min <= _safe_float(settings.get("context", {}).get("remake_minutes", 7.0))
        early_surrender = bool(info.get("gameEndedInEarlySurrender"))
        ended_in_surrender = bool(info.get("gameEndedInSurrender"))

        # Team objectives (from teams array)
        team_obj = {"dragons": 0, "barons": 0, "heralds": 0, "towers": 0, "inhibitors": 0}
        enemy_obj = {"dragons": 0, "barons": 0, "heralds": 0, "towers": 0, "inhibitors": 0}
        for t in (info.get("teams", []) or []):
            tid = _safe_int(t.get("teamId"))
            obj = (t.get("objectives") or {})
            dst = team_obj if tid == focus_team else enemy_obj
            if isinstance(obj, dict):
                dst["dragons"] = _safe_int((obj.get("dragon") or {}).get("kills"))
                dst["barons"] = _safe_int((obj.get("baron") or {}).get("kills"))
                dst["heralds"] = _safe_int((obj.get("riftHerald") or {}).get("kills"))
                dst["towers"] = _safe_int((obj.get("tower") or {}).get("kills"))
                dst["inhibitors"] = _safe_int((obj.get("inhibitor") or {}).get("kills"))

        # Identify enemy jungler + ally champs by role (for synergy)
        enemy_jg_champ = ""
        ally_by_role: Dict[str, str] = {}
        for p in parts:
            role = _norm_role(p)
            tid = _safe_int(p.get("teamId"))
            champ = str(p.get("championName") or "")
            if tid != focus_team and role == "JUNGLE" and champ:
                enemy_jg_champ = champ
            if tid == focus_team and str(p.get("puuid") or "") != focus_puuid and role in ally_synergy and champ:
                ally_by_role[role] = champ

        focus_m: Optional[Dict[str, Any]] = None
        for p in parts:
            tid = _safe_int(p.get("teamId"))
            m = _per_participant_metrics(p, team_kills_by_team.get(tid, 0), duration_min, team_win_by_id.get(tid))
            pid = m["participantId"]
            role = m["role"]

            if str(m.get("puuid") or "") == focus_puuid:
                focus_m = m
                if not focus_name:
                    focus_name = str(p.get("summonerName") or p.get("riotIdGameName") or focus_name or "")
                _accum_add(focus_acc, m)
                focus_role_counts[role] = focus_role_counts.get(role, 0) + 1
                champ = m.get("champion") or ""
                if champ:
                    focus_champ_counts[champ] = focus_champ_counts.get(champ, 0) + 1

                seq = build_orders.get(pid, [])[:8]
                if seq:
                    key = ",".join(str(x) for x in seq)
                    build_orders_freq[key] = build_orders_freq.get(key, 0) + 1
                    try:
                        if team_win_by_id.get(_safe_int(m.get("teamId"))) is True:
                            build_orders_wins[key] = build_orders_wins.get(key, 0) + 1
                    except Exception:
                        pass
                
                # Per-champion breakdown (focus)
                if settings.get("enable", {}).get("focus_champion_breakdown", True):
                    ch = str(m.get("champion") or "")
                    if ch:
                        pc = focus_per_champ.setdefault(ch, {
                            "games": 0, "wins": 0,
                            "metrics": {k: [] for k in ["kda","kp","cs","gpm","dpm","vision","dmg_to_objectives","dmg_per_gold","deaths"]},
                            "end_items": {},
                            "end_items_win": {},
                            "end_items_loss": {},
                            "runes": {},
                            "runes_win": {},
                            "runes_loss": {},
                            "first8_item_orders": {},
                            "first8_item_orders_win": {},
                            "first8_item_orders_loss": {},
                        })
                        pc["games"] += 1
                        pc["wins"] += 1 if win else 0
                        for mk in pc["metrics"].keys():
                            pc["metrics"][mk].append(_safe_float(m.get(mk)))
                        for it in (m.get("items_end") or []):
                            pc["end_items"][it] = pc["end_items"].get(it, 0) + 1
                            bucket = "end_items_win" if win else "end_items_loss"
                            pc[bucket][it] = pc[bucket].get(it, 0) + 1
                        for r in (m.get("runes") or []):
                            pc["runes"][r] = pc["runes"].get(r, 0) + 1
                            bucket = "runes_win" if win else "runes_loss"
                            pc[bucket][r] = pc[bucket].get(r, 0) + 1
                        seq = build_orders.get(pid, [])[:8]
                        if seq:
                            skey = ",".join(str(x) for x in seq)
                            pc["first8_item_orders"][skey] = pc["first8_item_orders"].get(skey, 0) + 1
                            bucket = "first8_item_orders_win" if win else "first8_item_orders_loss"
                            pc[bucket][skey] = pc[bucket].get(skey, 0) + 1
            else:
                _accum_add(role_acc[role], m)
                # Teammate role trend tracking (focus team only, excluding focus participant)
                if _safe_int(p.get("teamId")) == focus_team and role in role_games:
                    role_games[role].append({
                        "match_id": match_id,
                        "game_creation": game_creation,
                        "queue_id": queue_id,
                        "duration_min": duration_min,
                        "metrics": {k: m.get(k) for k in [
                            "winrate","kills","deaths","assists","kda","kp","cs","cs_per_min","gold","gpm",
                            "dmg_to_champs","dpm","dmg_to_objectives","vision","dmg_per_gold"
                        ]},
                    })

        
        # Populate per-position slot records for rolling windows (all 10 players by role)
        for p in parts:
            role_p = _norm_role(p)
            if role_p not in POS_ROLES:
                continue
            team_p = _safe_int(p.get("teamId"))
            side_key = None
            if team_p == focus_team:
                side_key = "FOCUS_TEAM"
            elif team_p in (100, 200) and team_p != focus_team:
                side_key = "ENEMY_TEAM"
            if not side_key:
                continue
            mpos = _per_participant_metrics(p, team_kills_by_team.get(team_p, 0), duration_min, team_win_by_id.get(team_p))
            position_games[f"{side_key}_{role_p}"].append({
                "match_id": match_id,
                "game_creation": game_creation,
                "queue_id": queue_id,
                "duration_min": duration_min,
                "metrics": {k: mpos.get(k) for k in [
                    "winrate","kills","deaths","assists","kda","kp","cs","cs_per_min","gold","gpm","dmg_to_champs","dpm","dmg_to_objectives","vision","dmg_per_gold"
                ]},
            })

        # Collect per-match focus record (trends, distributions, objectives, tempo, gold, fights, synergy)
        if focus_m is not None:
            challenges = focus_participant.get("challenges") or {}
            # Early game / tempo markers (mostly from challenges)
            early = {
                "jungle_cs_before_10": _safe_int(challenges.get("jungleCsBefore10Minutes")),
                "lane_minions_10": _safe_int(challenges.get("laneMinionsFirst10Minutes")),
                "crabs": _safe_int(challenges.get("initialCrabCount")),
                "solo_kills": _safe_int(challenges.get("soloKills")),
                "first_turret_takedown": bool(challenges.get("takedownsFirstTurret")),
                "first_turret_assist": bool(challenges.get("takedownsFirstTurretAssist")),
                "max_cs_adv": _safe_int(challenges.get("maxCsAdvantageOnLaneOpponent")),
                "max_level_lead": _safe_int(challenges.get("maxLevelLeadLaneOpponent")),
            }

            # Objective + timing-ish markers (also challenges)
            obj = {
                "team": dict(team_obj),
                "enemy": dict(enemy_obj),
                "steals": _safe_int(challenges.get("epicMonsterSteals")),
                "steals_without_smite": _safe_int(challenges.get("epicMonsterStolenWithoutSmite")),
                "earliest_dragon": _safe_float(challenges.get("earliestDragonTakedown")),
                "earliest_baron": _safe_float(challenges.get("earliestBaron")),
                "dragon_takedowns": _safe_int(challenges.get("dragonTakedowns")),
                "baron_takedowns": _safe_int(challenges.get("baronTakedowns")),
                "rift_herald_takedowns": _safe_int(challenges.get("riftHeraldTakedowns")),
            }

            # Gold spend patterns (approx via timeline currentGold)
            gold_spend = {}
            if settings.get("enable", {}).get("gold_spend_patterns", True) and timeline:
                cfg = settings.get("gold_windows", {}) or {}
                thresholds = [int(x) for x in (cfg.get("thresholds_gold") or [800, 1200, 1600])]
                min_len_s = _safe_int(cfg.get("min_window_seconds"), 45)
                series = _participant_gold_series(timeline, focus_pid)
                # purchase event timestamps
                purchases = [
                    _safe_int(e.get("timestamp")) for e in _iter_timeline_events(timeline)
                    if e.get("type") == "ITEM_PURCHASED" and _safe_int(e.get("participantId")) == focus_pid
                ]
                purchases.sort()
                notable = [
                    _safe_int(e.get("timestamp")) for e in _iter_timeline_events(timeline)
                    if e.get("type") in ("CHAMPION_KILL", "ELITE_MONSTER_KILL", "BUILDING_KILL")
                ]
                notable.sort()

                windows = []
                for thr in thresholds:
                    start = None
                    maxg = 0
                    for ts, cg in series:
                        if cg >= thr and start is None:
                            start = ts
                            maxg = cg
                        elif start is not None:
                            maxg = max(maxg, cg)
                            # window ends on purchase or drop below threshold
                            ended = cg < thr
                            if ended:
                                end = ts
                                dur_s = int((end - start) / 1000)
                                if dur_s >= min_len_s:
                                    # events during window
                                    ev_ct = 0
                                    for et in notable:
                                        if start <= et <= end:
                                            ev_ct += 1
                                    windows.append({"threshold": thr, "start_ms": start, "end_ms": end, "duration_s": dur_s, "max_gold": int(maxg), "events": ev_ct})
                                start = None
                                maxg = 0
                    # close trailing window
                    if start is not None:
                        end = series[-1][0] if series else start
                        dur_s = int((end - start) / 1000)
                        if dur_s >= min_len_s:
                            ev_ct = 0
                            for et in notable:
                                if start <= et <= end:
                                    ev_ct += 1
                            windows.append({"threshold": thr, "start_ms": start, "end_ms": end, "duration_s": dur_s, "max_gold": int(maxg), "events": ev_ct})

                gold_spend = {
                    "window_count": len(windows),
                    "windows": windows[:cfg.get("max_windows_per_match", 10)],
                }

            # Fight presence quality (from clustered takedowns)
            fight_quality = {}
            vision_effectiveness = {}
            if timeline:
                # participantId -> team / role maps
                pid_to_team = {}
                pid_to_role = {}
                for pp in (match_info.get("info", {}).get("participants") or []):
                    pid = _safe_int(pp.get("participantId"))
                    if pid:
                        pid_to_team[pid] = _safe_int(pp.get("teamId"))
                        pid_to_role[pid] = _norm_role(pp)

                # Fights / ganks / picks
                if settings.get("enable", {}).get("fight_presence_quality", True):
                    cfg = settings.get("fights") or settings.get("fight_presence_quality") or {}
                    clusters = _combat_clusters_from_timeline(timeline, cfg, pid_to_team, pid_to_role)

                    late_s = _safe_int(cfg.get("late_arrival_seconds", 8), 8)
                    counts = {"pick": 0, "gank": 0, "fight": 0, "teamfight": 0}
                    participated = {"pick": 0, "gank": 0, "fight": 0, "teamfight": 0}
                    late_arrivals = {"fight": 0, "teamfight": 0}
                    fought_total = 0
                    encounters_summary = []  # per-encounter outcome + worth (truncated)
                    net_worth_participated = {"fight": [], "teamfight": [], "gank": [], "pick": []}

                    for cl in clusters:
                        label = str(cl.get("label") or "fight")
                        if label not in counts:
                            label = "fight"
                        counts[label] += 1
                        fought_total += 1

                        # outcome / worth relative to focus team
                        nw = 0.0
                        if focus_team == 100:
                            nw = _safe_float(cl.get("net_worth_team_100"))
                        elif focus_team == 200:
                            nw = _safe_float(cl.get("net_worth_team_200"))
                        net_worth_participated.setdefault(label, [])

                        # participation + late arrival (only meaningful for fight/teamfight)
                        start_ms = _safe_int(cl.get("start_ms"))
                        first_involve = None
                        in_cluster = False
                        for ev in (cl.get("kills") or []):
                            tms = _safe_int(ev.get("timestamp"))
                            killer = _safe_int(ev.get("killerId"))
                            victim = _safe_int(ev.get("victimId"))
                            assists = [_safe_int(x) for x in (ev.get("assistingParticipantIds") or [])]
                            if focus_pid in ([killer, victim] + assists):
                                in_cluster = True
                                if first_involve is None or tms < first_involve:
                                    first_involve = tms

                        if in_cluster:
                            participated[label] += 1
                            net_worth_participated[label].append(nw)
                            # store a compact encounter record (for downstream per-fight analysis)
                        enc_rec = {
                            "label": label,
                            "start_ms": start_ms,
                            "end_ms": _safe_int(cl.get("end_ms")),
                            "duration_ms": _safe_int(cl.get("duration_ms")),
                            "outcome": str(cl.get("outcome") or ""),
                            "net_worth_focus_team": float(nw),
                            "kills_focus_team": int(_safe_int(cl.get("kills_team_100")) if focus_team == 100 else _safe_int(cl.get("kills_team_200"))),
                            "kills_enemy_team": int(_safe_int(cl.get("kills_team_200")) if focus_team == 100 else _safe_int(cl.get("kills_team_100"))),
                            "objectives_in_window": cl.get("objectives_in_window") or [],
                            "participants": cl.get("participants") or [],
                        }

                        # Lightweight event tags (mechanical only) for the kill events that define this encounter.
                        if settings.get("enable", {}).get("tags", True) and (settings.get("tags") or {}).get("enable_event_tags", True):
                            evs = []
                            kills = cl.get("kills") or []
                            for i, kev in enumerate(kills):
                                etags: List[str] = []
                                if i == 0:
                                    etags.append("cluster_start")
                                if i == len(kills) - 1:
                                    etags.append("cluster_end")
                                # A single kill in a short window is a common "pick" signature.
                                if len(kills) == 1 and label == "pick":
                                    etags.append("pick_trigger")
                                evs.append({
                                    "timestamp": _safe_int(kev.get("timestamp")),
                                    "killerId": _safe_int(kev.get("killerId")),
                                    "victimId": _safe_int(kev.get("victimId")),
                                    "tags": _limit_tags(etags, _safe_int((settings.get("tags") or {}).get("max_event_tags", 3), 3)),
                                })
                            enc_rec["events"] = evs

                        # Cluster tags
                        if settings.get("enable", {}).get("tags", True) and (settings.get("tags") or {}).get("enable_cluster_tags", True):
                            tcfg = settings.get("tags") or {}
                            t = _cluster_tags(enc_rec, focus_team, tcfg)
                            enc_rec["tags"] = t.get("tags") or []
                            enc_rec["tag_details"] = t.get("details") or {}

                        encounters_summary.append(enc_rec)

                        if label in ("fight", "teamfight") and first_involve is not None:
                            if (first_involve - start_ms) / 1000.0 >= late_s:
                                late_arrivals[label] += 1

                    fight_quality = {
                        "clusters_total": fought_total,
                        "clusters_by_type": counts,
                        "participated_by_type": participated,
                        "participation_rate_overall": (sum(participated.values()) / fought_total) if fought_total else 0.0,
                        "participation_rate_fights": (participated["fight"] / counts["fight"]) if counts["fight"] else 0.0,
                        "participation_rate_teamfights": (participated["teamfight"] / counts["teamfight"]) if counts["teamfight"] else 0.0,
                        "late_arrivals": late_arrivals,
                        "late_arrival_rate_fights": (late_arrivals["fight"] / participated["fight"]) if participated["fight"] else 0.0,
                        "late_arrival_rate_teamfights": (late_arrivals["teamfight"] / participated["teamfight"]) if participated["teamfight"] else 0.0,
                        "worth_net_focus_team_mean": {k: (_mean(v) if v else 0.0) for k, v in net_worth_participated.items()},
                        "worth_net_focus_team_dist": {k: {"count": len(v), "mean": _mean(v) if v else 0.0, "p25": _pct(v, 25) if v else 0.0, "p50": _pct(v, 50) if v else 0.0, "p75": _pct(v, 75) if v else 0.0} for k, v in net_worth_participated.items()},
                        "encounters": encounters_summary[:_safe_int(cfg.get("max_encounters_per_match", 25), 25)],
                        "notes": {
                            "trade_detection": "Trades without takedowns are not reliably detectable from Riot timeline events; clusters are anchored on CHAMPION_KILL sequences.",
                            "teamfight_definition": "teamfight = encounter with >=3 unique champs from BOTH teams involved in the clustered takedown window.",
                            "gank_definition": "gank = jungler involved in a short non-teamfight encounter (see settings).",
                            "pick_definition": "pick = quick single takedown with no counter-kill (see settings).",
                        }
                    }

                # Vision effectiveness
                if settings.get("enable", {}).get("vision_effectiveness", True):
                    vcfg = settings.get("vision_effectiveness") or {}
                    vision_effectiveness = _vision_effectiveness_from_timeline(timeline, pid_to_team, focus_team, vcfg)

            # Matchups / synergy
            if settings.get("enable", {}).get("matchups_and_synergy", True):
                if enemy_jg_champ:
                    mm = matchup_vs_enemy_jg.setdefault(enemy_jg_champ, {"games": 0, "wins": 0})
                    mm["games"] += 1
                    mm["wins"] += 1 if win else 0
                for r, champ in ally_by_role.items():
                    m2 = ally_synergy[r].setdefault(champ, {"games": 0, "wins": 0})
                    m2["games"] += 1
                    m2["wins"] += 1 if win else 0

            total_kills_match = sum(_safe_int(p.get("kills")) for p in parts)

            g_rec = {
                "match_id": str(match_id),
                "game_creation": game_creation,
                "win": bool(win),
                "role": str(focus_m.get("role")),
                "champion": str(focus_m.get("champion")),
                "duration_min": float(duration_min),
                "duration_bucket": duration_bucket,
                "queue_id": queue_id,
                "map_id": map_id,
                "game_version": game_version,
                "side": "BLUE" if focus_team == 100 else ("RED" if focus_team == 200 else str(focus_team)),
                "is_remake": bool(is_remake),
                "early_surrender": bool(early_surrender),
                "surrender": bool(ended_in_surrender),
                "total_kills": int(total_kills_match),
                "metrics": {
                    # NOTE: winrate must be a per-game sample (1/0) so rolling-window distributions work.
                    "winrate": 1.0 if win else 0.0,
                    **{k: focus_m.get(k) for k in [
                        "kills","deaths","assists","kda","kp","cs","gold","gpm","dmg_to_champs","dpm","dmg_to_objectives","vision","dmg_per_gold"
                    ]},
                },
                "early": early,
                "objectives": obj,
                "gold_spend": gold_spend,
                "fight_quality": fight_quality,
                "vision_effectiveness": vision_effectiveness,
                "enemy_jungler": enemy_jg_champ,
                "allies": ally_by_role,
            }

            # Game-level tags (Phase 1)
            if settings.get("enable", {}).get("tags", True) and (settings.get("tags") or {}).get("enable_game_tags", True):
                tcfg = settings.get("tags") or {}
                gt = _game_tags(g_rec, focus_team, tcfg)
                g_rec["game_tags"] = gt.get("tags") or []
                g_rec["game_tag_details"] = gt.get("details") or {}
                g_rec["game_tag_scores"] = gt.get("scores") or {}

            focus_games.append(g_rec)

    focus_summary = _accum_finalize(focus_acc)
    role_summaries = {r: _accum_finalize(role_acc[r]) for r in ROLE_ORDER}

    focus_role = "UNKNOWN"
    if focus_role_counts:
        focus_role = sorted(focus_role_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]

    deltas: Dict[str, float] = {}
    base = role_summaries.get(focus_role, {}) or {}
    if base.get("games", 0) > 0 and focus_summary.get("games", 0) > 0:
        for k in ["gpm","dpm","kp","kda","cs","gold","dmg_to_champs","dmg_to_objectives","vision","dmg_per_gold"]:
            deltas[k] = _safe_float(focus_summary.get(k)) - _safe_float(base.get(k))

    def name_item(i: int) -> str:
        return str(legend_items.get(str(i)) or legend_items.get(i) or i)

    top_builds = sorted(build_orders_freq.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    builds_named = []
    for seq, cnt in top_builds:
        ids = [int(x) for x in seq.split(",") if x.strip().isdigit()]
        w = int(build_orders_wins.get(seq, 0))
        wr = (w / cnt) if cnt else 0.0
        builds_named.append({
            "count": cnt,
            "wins": w,
            "winrate": wr,
            "sequence_ids": ids,
            "sequence_names": [name_item(i) for i in ids],
        })

    # ----------------------------
    # Extra analytics (Steps 1-9)
    # ----------------------------

    # Sort focus games by timestamp (most recent first). Falls back to insertion order if timestamps missing.
    focus_games_sorted = sorted(
        focus_games,
        key=lambda g: (-_safe_int(g.get("game_creation")), str(g.get("match_id")))
    ) if focus_games else []

    # 1) Rolling windows (block windows)
    rolling_windows_out: Dict[str, Any] = {}
    if settings.get("enable", {}).get("rolling_windows", True) and focus_games_sorted:
        cfg = settings.get("rolling_windows", {}) or {}
        ws = max(1, _safe_int(cfg.get("window_size"), 5))
        min_games = _safe_int(cfg.get("min_games"), ws * 4)
        metrics = cfg.get("metrics") or []
        percentiles = cfg.get("percentiles") or [10, 25, 50, 75, 90]

        def _pct_local(sorted_vals: List[float], p: float) -> float:
            if not sorted_vals:
                return 0.0
            if p <= 0:
                return float(sorted_vals[0])
            if p >= 100:
                return float(sorted_vals[-1])
            k = (len(sorted_vals) - 1) * (p / 100.0)
            f = math.floor(k)
            c = math.ceil(k)
            if f == c:
                return float(sorted_vals[int(k)])
            d0 = sorted_vals[f] * (c - k)
            d1 = sorted_vals[c] * (k - f)
            return float(d0 + d1)

        def _dist_summary(vals: List[float]) -> Dict[str, Any]:
            s = sorted(vals)
            out = {
                "count": len(vals),
                "mean": _mean(vals) if vals else 0.0,
            }
            for p in percentiles:
                out[f"p{int(p)}"] = _pct_local(s, float(p))
            return out

        def _window_summary(games: List[Dict[str, Any]]) -> Dict[str, Any]:
            out_w: Dict[str, Any] = {}
            out_w["games"] = len(games)
            out_w["start_game_creation"] = _safe_int(games[0].get("game_creation")) if games else 0
            out_w["end_game_creation"] = _safe_int(games[-1].get("game_creation")) if games else 0
            out_w["avg"] = {}
            out_w["dist"] = {}
            for m in metrics:
                vals = []
                for g in games:
                    v = (g.get("metrics") or {}).get(m)
                    if v is None:
                        continue
                    vals.append(_safe_float(v))
                if vals:
                    out_w["avg"][m] = _mean(vals)
                    out_w["dist"][m] = _dist_summary(vals)
                else:
                    out_w["avg"][m] = 0.0
                    out_w["dist"][m] = {"count": 0, "mean": 0.0}
            return out_w

        # Focus windows
        if len(focus_games_sorted) >= min_games:
            windows = []
            for start in range(0, len(focus_games_sorted) - ws + 1, ws):
                chunk = focus_games_sorted[start:start + ws]
                w = {"index": int(start // ws), "match_ids": [str(g.get("match_id")) for g in chunk]}
                w.update(_window_summary(chunk))
                windows.append(w)

            trend = {}
            if len(windows) >= 2:
                newest = windows[0]["avg"]
                oldest = windows[-1]["avg"]
                for m in metrics:
                    trend[m] = _safe_float(newest.get(m)) - _safe_float(oldest.get(m))

            rolling_windows_out = {
                "window_size": ws,
                "window_count": len(windows),
                "windows": windows,
                "trend_newest_minus_oldest": trend,
            }
        else:
            rolling_windows_out = {
                "window_size": ws,
                "window_count": 0,
                "windows": [],
                "note": f"Not enough games for rolling windows (need >= {min_games}).",
            }

        # Teammate role windows (focus team only, excluding focus player)
        roles_out: Dict[str, Any] = {}
        for role, games in role_games.items():
            games_sorted = sorted(games, key=lambda g: (-_safe_int(g.get("game_creation")), str(g.get("match_id"))))
            if len(games_sorted) >= min_games:
                r_windows = []
                for start in range(0, len(games_sorted) - ws + 1, ws):
                    chunk = games_sorted[start:start + ws]
                    w = {"index": int(start // ws), "match_ids": [str(g.get("match_id")) for g in chunk]}
                    w.update(_window_summary(chunk))
                    r_windows.append(w)
                r_trend = {}
                if len(r_windows) >= 2:
                    newest = r_windows[0]["avg"]
                    oldest = r_windows[-1]["avg"]
                    for m in metrics:
                        r_trend[m] = _safe_float(newest.get(m)) - _safe_float(oldest.get(m))
                roles_out[role] = {
                    "window_size": ws,
                    "window_count": len(r_windows),
                    "windows": r_windows,
                    "trend_newest_minus_oldest": r_trend,
                }
            else:
                roles_out[role] = {
                    "window_size": ws,
                    "window_count": 0,
                    "windows": [],
                    "note": f"Not enough games for rolling windows (need >= {min_games}).",
                }

        rolling_windows_out["roles_focus_team"] = roles_out
        # All-position windows (focus team + enemy team roles)
        pos_out: Dict[str, Any] = {}
        for pos_key, games in position_games.items():
            games_sorted = sorted(games, key=lambda g: (-_safe_int(g.get("game_creation")), str(g.get("match_id"))))
            if len(games_sorted) >= min_games:
                p_windows = []
                for start in range(0, len(games_sorted) - ws + 1, ws):
                    chunk = games_sorted[start:start + ws]
                    w = {"index": int(start // ws), "match_ids": [str(g.get("match_id")) for g in chunk]}
                    w.update(_window_summary(chunk))
                    p_windows.append(w)
                p_trend = {}
                if len(p_windows) >= 2:
                    newest = p_windows[0]["avg"]
                    oldest = p_windows[-1]["avg"]
                    for m in metrics:
                        p_trend[m] = _safe_float(newest.get(m)) - _safe_float(oldest.get(m))
                pos_out[pos_key] = {"window_size": ws, "window_count": len(p_windows), "windows": p_windows, "trend_newest_minus_oldest": p_trend}
            else:
                pos_out[pos_key] = {"window_size": ws, "window_count": 0, "windows": [], "note": f"Not enough games for rolling windows (need >= {min_games})."}
        rolling_windows_out["positions"] = pos_out

# 2) Distributions
    distributions_out: Dict[str, Any] = {}
    if settings.get("enable", {}).get("distributions", True) and focus_games_sorted:
        cfg = settings.get("distributions", {}) or {}
        pct_list = [float(p) for p in (cfg.get("percentiles") or [10, 25, 50, 75, 90])]
        metrics = cfg.get("metrics") or []
        bad_thr = cfg.get("bad_game_thresholds") or {}
        out: Dict[str, Any] = {}
        for m in metrics:
            vals = []
            for g in focus_games_sorted:
                v = (g.get("metrics") or {}).get(m)
                if v is None:
                    continue
                vals.append(_safe_float(v))
            out[m] = {
                "count": len(vals),
                "mean": _mean(vals),
                "std": _std(vals),
                "percentiles": {str(int(p)): _pct(vals, p) for p in pct_list},
            }

        # Bad game scoring (focus only)
        bad_cfg = cfg.get("bad_game") or {}
        deaths_gte = _safe_int(bad_thr.get("deaths_gte"), 8)
        cs_per_min_lt = _safe_float(bad_thr.get("cs_per_min_lt"), 5.5)
        kp_lt = _safe_float(bad_thr.get("kp_lt"), 0.40)
        gpm_lt = _safe_float(bad_thr.get("gpm_lt"), 350)
        dpm_lt = _safe_float(bad_thr.get("dpm_lt"), 450)
        min_score = _safe_int(bad_cfg.get("min_score"), 2)

        n = len(focus_games_sorted)
        scores: List[int] = []
        if n:
            for g in focus_games_sorted:
                mtr = (g.get("metrics") or {})
                score = 0
                if _safe_int(mtr.get("deaths")) >= deaths_gte:
                    score += 1
                # cs/min
                if _safe_float(mtr.get("cs_per_min")) < cs_per_min_lt:
                    score += 1
                if _safe_float(mtr.get("kp")) < kp_lt:
                    score += 1
                if _safe_float(mtr.get("gpm")) < gpm_lt:
                    score += 1
                if _safe_float(mtr.get("dpm")) < dpm_lt:
                    score += 1
                scores.append(score)

        bad_rate = {
            "thresholds": {
                "deaths_gte": deaths_gte,
                "cs_per_min_lt": cs_per_min_lt,
                "kp_lt": kp_lt,
                "gpm_lt": gpm_lt,
                "dpm_lt": dpm_lt,
            },
            "score_rule": "1 point per failed threshold; bad if score >= min_score",
            "min_score": min_score,
            "score_distribution": {str(s): scores.count(s) for s in sorted(set(scores))} if scores else {},
            "bad_game_rate": (sum(1 for s in scores if s >= min_score) / n) if n else 0.0,
            "avg_score": _mean([float(s) for s in scores]) if scores else 0.0,
        }

        distributions_out = {"metrics": out, "bad_game": bad_rate}

    # 3) Focus champion breakdown (finalize)
    focus_champions_out: List[Dict[str, Any]] = []
    if settings.get("enable", {}).get("focus_champion_breakdown", True) and focus_per_champ:
        cfg = settings.get("champion_breakdown", {}) or {}
        top_n = _safe_int(cfg.get("top_n"), 15)
        top_items_n = _safe_int(cfg.get("top_items"), 10)
        top_runes_n = _safe_int(cfg.get("top_runes"), 10)
        top_builds_n = _safe_int(cfg.get("top_builds"), 6)
        min_games = _safe_int(cfg.get("min_games_per_champ"), 3)

        for champ, pc in focus_per_champ.items():
            g = _safe_int(pc.get("games"))
            if g < min_games:
                continue
            wins = _safe_int(pc.get("wins"))
            met = {}
            for mk, arr in (pc.get("metrics") or {}).items():
                met[mk] = _mean([_safe_float(x) for x in (arr or [])])

            def topk(d: dict, n: int) -> List[Tuple[str, int]]:
                items = sorted(((str(k), _safe_int(v)) for k, v in (d or {}).items()), key=lambda kv: (-kv[1], kv[0]))
                return items[:n]

            # win-signal: items/runes more common in wins than losses (simple diff)
            win_signal_items = []
            for k, v in (pc.get("end_items_win") or {}).items():
                diff = v - _safe_int((pc.get("end_items_loss") or {}).get(k))
                if diff != 0:
                    win_signal_items.append((str(k), diff))
            win_signal_items.sort(key=lambda kv: (-kv[1], kv[0]))

            win_signal_runes = []
            for k, v in (pc.get("runes_win") or {}).items():
                diff = v - _safe_int((pc.get("runes_loss") or {}).get(k))
                if diff != 0:
                    win_signal_runes.append((str(k), diff))
            win_signal_runes.sort(key=lambda kv: (-kv[1], kv[0]))

            focus_champions_out.append({
                "champion": champ,
                "games": g,
                "wins": wins,
                "winrate": (wins / g) if g else 0.0,
                "avg_metrics": met,
                "top_end_items": topk(pc.get("end_items"), top_items_n),
                "top_runes": topk(pc.get("runes"), top_runes_n),
                "top_first8_builds": topk(pc.get("first8_item_orders"), top_builds_n),
                "win_signal": {
                    "items_more_common_in_wins": win_signal_items[:top_items_n],
                    "runes_more_common_in_wins": win_signal_runes[:top_runes_n],
                }
            })

        focus_champions_out.sort(key=lambda d: (-_safe_int(d.get("games")), -_safe_float(d.get("winrate")), str(d.get("champion"))))
        focus_champions_out = focus_champions_out[:top_n]

    # 4) Objective control + timing aggregates
    objectives_out: Dict[str, Any] = {}
    if settings.get("enable", {}).get("objective_layer", True) and focus_games_sorted:
        team_drag = [_safe_int((g.get("objectives") or {}).get("team", {}).get("dragons")) for g in focus_games_sorted]
        enemy_drag = [_safe_int((g.get("objectives") or {}).get("enemy", {}).get("dragons")) for g in focus_games_sorted]
        team_bar = [_safe_int((g.get("objectives") or {}).get("team", {}).get("barons")) for g in focus_games_sorted]
        enemy_bar = [_safe_int((g.get("objectives") or {}).get("enemy", {}).get("barons")) for g in focus_games_sorted]
        steals = [_safe_int((g.get("objectives") or {}).get("steals")) for g in focus_games_sorted]
        steals_wo = [_safe_int((g.get("objectives") or {}).get("steals_without_smite")) for g in focus_games_sorted]
        earliest_dragon = [_safe_float((g.get("objectives") or {}).get("earliest_dragon")) for g in focus_games_sorted if (g.get("objectives") or {}).get("earliest_dragon")]
        earliest_baron = [_safe_float((g.get("objectives") or {}).get("earliest_baron")) for g in focus_games_sorted if (g.get("objectives") or {}).get("earliest_baron")]

        objectives_out = {
            "team_objectives_avg": {
                "dragons": _mean(team_drag),
                "barons": _mean(team_bar),
            },
            "enemy_objectives_avg": {
                "dragons": _mean(enemy_drag),
                "barons": _mean(enemy_bar),
            },
            "objective_edge_avg": {
                "dragons": _mean([t - e for t, e in zip(team_drag, enemy_drag)]) if team_drag else 0.0,
                "barons": _mean([t - e for t, e in zip(team_bar, enemy_bar)]) if team_bar else 0.0,
            },
            "steals": {
                "avg": _mean(steals),
                "games_with_steal_rate": sum(1 for x in steals if x > 0) / len(steals) if steals else 0.0,
                "without_smite_avg": _mean(steals_wo),
            },
            "earliest": {
                "earliest_dragon_seconds_p50": _pct(earliest_dragon, 50) if earliest_dragon else 0.0,
                "earliest_baron_seconds_p50": _pct(earliest_baron, 50) if earliest_baron else 0.0,
            },
        }

    # 5) Early game & tempo markers aggregates
    early_out: Dict[str, Any] = {}
    if settings.get("enable", {}).get("early_game_tempo", True) and focus_games_sorted:
        jg_cs10 = [_safe_int((g.get("early") or {}).get("jungle_cs_before_10")) for g in focus_games_sorted]
        lane_cs10 = [_safe_int((g.get("early") or {}).get("lane_minions_10")) for g in focus_games_sorted]
        crabs = [_safe_int((g.get("early") or {}).get("crabs")) for g in focus_games_sorted]
        solo = [_safe_int((g.get("early") or {}).get("solo_kills")) for g in focus_games_sorted]
        first_tower = [1 if (g.get("early") or {}).get("first_turret_takedown") else 0 for g in focus_games_sorted]

        early_out = {
            "avg": {
                "jungle_cs_before_10": _mean(jg_cs10),
                "lane_minions_first_10": _mean(lane_cs10),
                "initial_crab_count": _mean(crabs),
                "solo_kills": _mean(solo),
                "first_turret_takedown_rate": _mean(first_tower),
            },
            "percentiles": {
                "jungle_cs_before_10_p50": _pct(jg_cs10, 50),
                "jungle_cs_before_10_p75": _pct(jg_cs10, 75),
            },
        }

    # 6) Gold spend patterns aggregates
    gold_out: Dict[str, Any] = {}
    if settings.get("enable", {}).get("gold_spend_patterns", True) and focus_games_sorted:
        total_windows = 0
        durations = []
        by_thr: Dict[str, List[int]] = {}
        for g in focus_games_sorted:
            gs = g.get("gold_spend") or {}
            wins = gs.get("windows") or []
            total_windows += _safe_int(gs.get("window_count"))
            for w in wins:
                durations.append(_safe_int(w.get("duration_s")))
                thr = str(_safe_int(w.get("threshold")))
                by_thr.setdefault(thr, []).append(_safe_int(w.get("duration_s")))
        gold_out = {
            "avg_windows_per_game": (total_windows / len(focus_games_sorted)) if focus_games_sorted else 0.0,
            "avg_window_duration_s": _mean([float(x) for x in durations]) if durations else 0.0,
            "by_threshold": {thr: {"count": len(arr), "avg_duration_s": _mean([float(x) for x in arr])} for thr, arr in by_thr.items()},
        }

    # 7) Fight / pick / gank / teamfight aggregates
    fight_out: Dict[str, Any] = {}
    if settings.get("enable", {}).get("fight_presence_quality", True) and focus_games_sorted:
        totals = {"pick": 0, "gank": 0, "fight": 0, "teamfight": 0}
        part_totals = {"pick": 0, "gank": 0, "fight": 0, "teamfight": 0}
        fights_part_rates = []
        teamfight_part_rates = []
        late_fight_rates = []
        late_teamfight_rates = []
        clusters_total = 0

        for g in focus_games_sorted:
            fq = g.get("fight_quality") or {}
            clusters_total += _safe_int(fq.get("clusters_total"))
            cbt = (fq.get("clusters_by_type") or {})
            pbt = (fq.get("participated_by_type") or {})
            for k in totals.keys():
                totals[k] += _safe_int(cbt.get(k))
                part_totals[k] += _safe_int(pbt.get(k))
            fights_part_rates.append(_safe_float(fq.get("participation_rate_fights")))
            teamfight_part_rates.append(_safe_float(fq.get("participation_rate_teamfights")))
            late_fight_rates.append(_safe_float(fq.get("late_arrival_rate_fights")))
            late_teamfight_rates.append(_safe_float(fq.get("late_arrival_rate_teamfights")))

        n = len(focus_games_sorted)
        fight_out = {
            "avg_clusters_per_game": (clusters_total / n) if n else 0.0,
            "avg_clusters_per_game_by_type": {k: (v / n) if n else 0.0 for k, v in totals.items()},
            "participation_rate_fights_avg": _mean(fights_part_rates),
            "participation_rate_teamfights_avg": _mean(teamfight_part_rates),
            "late_arrival_rate_fights_avg": _mean(late_fight_rates),
            "late_arrival_rate_teamfights_avg": _mean(late_teamfight_rates),
            "totals": {"clusters_by_type": totals, "participated_by_type": part_totals},
        }

    # 8) Vision effectiveness aggregates (best-effort)
    vision_out: Dict[str, Any] = {}
    if settings.get("enable", {}).get("vision_effectiveness", True) and focus_games_sorted:
        has_pos = 0
        sight = []
        pct_any = []
        for g in focus_games_sorted:
            ve = g.get("vision_effectiveness") or {}
            if ve.get("has_positions"):
                has_pos += 1
                sight.append(_safe_float(ve.get("avg_sightings_per_tracked_ward")))
                pct_any.append(_safe_float(ve.get("pct_wards_with_any_sighting")))
        vision_out = {
            "games_with_ward_positions": has_pos,
            "games_total": len(focus_games_sorted),
            "avg_sightings_per_tracked_ward": _mean(sight) if sight else 0.0,
            "avg_pct_wards_with_any_sighting": _mean(pct_any) if pct_any else 0.0,
            "note": "If games_with_ward_positions is 0, your timeline data lacks ward positions; 'walk-over' / sightings cannot be computed and only basic ward counts are available per game.",
        }

# 9) Matchups + synergy aggregates
    matchup_out: Dict[str, Any] = {}
    if settings.get("enable", {}).get("matchups_and_synergy", True) and (matchup_vs_enemy_jg or ally_synergy):
        top_enemy = sorted(
            ((champ, d.get("games", 0), (d.get("wins", 0) / d.get("games", 1))) for champ, d in matchup_vs_enemy_jg.items()),
            key=lambda t: (-t[1], -t[2], t[0])
        )[:15]
        top_allies = {}
        for role, mp in ally_synergy.items():
            arr = sorted(
                ((champ, d.get("games", 0), (d.get("wins", 0) / d.get("games", 1))) for champ, d in mp.items()),
                key=lambda t: (-t[1], -t[2], t[0])
            )[:15]
            top_allies[role] = arr

        matchup_out = {
            "enemy_junglers": [{"champion": c, "games": g, "winrate": wr} for c, g, wr in top_enemy],
            "ally_synergy_by_role": {
                r: [{"champion": c, "games": g, "winrate": wr} for c, g, wr in arr] for r, arr in top_allies.items()
            },
        }

    # 9) Context + data quality
    context_out: Dict[str, Any] = {}
    if settings.get("enable", {}).get("context_and_quality", True) and focus_games_sorted:
        by_queue: Dict[str, int] = {}
        by_bucket: Dict[str, int] = {}
        by_side: Dict[str, int] = {}
        remakes = 0
        early_surr = 0
        surr = 0
        for g in focus_games_sorted:
            by_queue[str(g.get("queue_id"))] = by_queue.get(str(g.get("queue_id")), 0) + 1
            by_bucket[str(g.get("duration_bucket"))] = by_bucket.get(str(g.get("duration_bucket")), 0) + 1
            by_side[str(g.get("side"))] = by_side.get(str(g.get("side")), 0) + 1
            remakes += 1 if g.get("is_remake") else 0
            early_surr += 1 if g.get("early_surrender") else 0
            surr += 1 if g.get("surrender") else 0
        context_out = {
            "breakdowns": {
                "queue_id": dict(sorted(by_queue.items(), key=lambda kv: (-kv[1], kv[0]))),
                "duration_bucket": dict(sorted(by_bucket.items(), key=lambda kv: (-kv[1], kv[0]))),
                "side": dict(sorted(by_side.items(), key=lambda kv: (-kv[1], kv[0]))),
            },
            "flags": {
                "remake_count": remakes,
                "early_surrender_count": early_surr,
                "surrender_count": surr,
            },
            "skipped_matches": dict(skipped),
        }

    # ----------------------------
    # Tags (Phase 1)
    # ----------------------------
    tag_cfg = settings.get("tags") or {}
    focus_player_tags = []
    if settings.get("enable", {}).get("tags", True) and tag_cfg.get("enable_player_tags", True):
        focus_player_tags = _player_tags(
            focus_summary=focus_summary,
            deltas={"overall": deltas, "jungle": deltas},
            focus_champ_counts=focus_champ_counts,
            distributions_out=distributions_out,
            fight_out=fight_out,
            cfg=tag_cfg,
        )

    per_game_tags = []
    if settings.get("enable", {}).get("tags", True) and tag_cfg.get("include_per_game_tags_section", True):
        for g in focus_games_sorted:
            encs = ((g.get("fight_quality") or {}).get("encounters") or [])
            per_game_tags.append({
                "match_id": g.get("match_id"),
                "win": bool(g.get("win")),
                "role": g.get("role"),
                "champion": g.get("champion"),
                "duration_min": _safe_float(g.get("duration_min")),
                "tags": g.get("game_tags") or [],
                "tag_details": g.get("game_tag_details") or {},
                "encounters": [
                    {
                        "label": e.get("label"),
                        "start_ms": e.get("start_ms"),
                        "duration_ms": e.get("duration_ms"),
                        "outcome": e.get("outcome"),
                        "net_worth_focus_team": e.get("net_worth_focus_team"),
                        "kills_focus_team": e.get("kills_focus_team"),
                        "kills_enemy_team": e.get("kills_enemy_team"),
                        "objectives_in_window": e.get("objectives_in_window") or [],
                        "tags": e.get("tags") or [],
                        "tag_details": e.get("tag_details") or {},
                        "events": e.get("events") or [],
                    }
                    for e in encs
                ],
            })

    artifacts = {
        "title": "League Bulk Data Report (All Participants, Role Baselines)",
        "subtitle": "Bulky processed JSON → focus analytics + role averages for everyone else (excluding focus) → PDF",
        "generated_at_iso": __import__("datetime").datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "source_name": in_path.name,
        "summary": {
            "games": total_games_considered,
            "wins": total_wins,
            "losses": total_games_considered - total_wins,
            "winrate": (total_wins / total_games_considered) if total_games_considered else 0.0,
            "focus_role": focus_role,
        },
        "focus_identity": {
            "focus_puuid": focus_puuid,
            "focus_summonerName": focus_name,
            "selection_rule": "most_games",
            "matches_with_focus_found": focus_found_in if not args.focus_puuid else total_games_considered,
            "matches_considered": total_games_considered,
        },
        "focus": focus_summary,
        "role_averages_excluding_focus": role_summaries,
        "focus_vs_role_delta": deltas,
        "focus_top_champions": sorted(focus_champ_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:12],
        "focus_build_orders_top": builds_named,
        # --- Added analytics (Steps 1-9; existing fields preserved) ---
        "rolling_windows": rolling_windows_out,
        "distributions": distributions_out,
        "focus_champion_breakdown": focus_champions_out,
        "objective_layer": objectives_out,
        "early_game_tempo": early_out,
        "gold_spend_patterns": gold_out,
        "fight_presence_quality": fight_out,
        "vision_effectiveness": vision_out,
        "matchups_and_synergy": matchup_out,
        "context_and_quality": context_out,
        "focus_player_tags": focus_player_tags,
        "per_game_tags": per_game_tags,
        "legend_meta": {"items_loaded": len(legend_items), "runes_loaded": len(legend_runes)},
        "notes": {
            "role_baselines_exclude_focus": True,
            "focus_selection": "Focus is the puuid that appears in the most matches (ties broken by puuid). Matches missing that puuid are skipped.",
            "kp_note": "KP is computed relative to focus player's team kills; role baselines include KP only for players on the focus team (otherwise 0).",
            "dmg_per_gold": "Damage to champions / gold earned.",
        },
    }

    out_path.write_text(json.dumps(artifacts, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
    print(f"Wrote artifacts: {out_path}")

if __name__ == "__main__":
    main()