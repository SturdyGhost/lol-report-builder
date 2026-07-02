from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple, Union

JSONDict = Dict[str, Any]
JSONType = Union[JSONDict, List[Any]]


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pct(x: float | int | None, decimals: int = 1) -> str:
    if x is None:
        return ""
    return f"{float(x)*100:.{decimals}f}%"


def _num(x: Any, decimals: int = 2) -> str:
    if x is None:
        return ""
    try:
        xf = float(x)
        if xf.is_integer():
            return str(int(xf))
        return f"{xf:.{decimals}f}"
    except Exception:
        return str(x)


def _safe_get(d: dict, *keys: str, default=None):
    cur = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def _sorted_items_by_games(d: Dict[str, dict]) -> List[Tuple[str, dict]]:
    # Deterministic: games desc, then key asc
    items = list(d.items())
    items.sort(key=lambda kv: (-int(kv[1].get("games", 0)), str(kv[0])))
    return items


def _sorted_items_by_wr(d: Dict[str, dict], min_games: int) -> List[Tuple[str, dict]]:
    items = [(k, v) for k, v in d.items() if int(v.get("games", 0)) >= min_games]
    items.sort(key=lambda kv: (-float(kv[1].get("winrate", 0.0)), -int(kv[1].get("games", 0)), str(kv[0])))
    return items


def _grade_rank(g: str) -> int:
    # Worst first
    order = {"F": 0, "D": 1, "C": 2, "B": 3, "A": 4}
    return order.get(str(g).upper(), -1)


def build_league_report_artifacts(
    data: JSONType,
    source_name: str,
    title: str,
    subtitle: str,
) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("League report expects root JSON object (dict).")

    meta = _safe_get(data, "meta", default={}) or {}
    averages = _safe_get(data, "averages", default={}) or {}
    splits = _safe_get(data, "splits", default={}) or {}
    opp = _safe_get(data, "opponent_compare", default={}) or {}
    champs = _safe_get(data, "champion_profile", default={}) or {}
    runes = _safe_get(data, "runes", default={}) or {}
    items = _safe_get(data, "items", "presence", default={}) or {}
    unspent = _safe_get(data, "unspent_gold", default={}) or {}
    event_tags = _safe_get(data, "event_behavior", "event_tags", default={}) or {}
    game_tags = _safe_get(data, "tags", "game_tags", default={}) or {}
    scorecard = _safe_get(data, "scorecard", default={}) or {}

    games = int(meta.get("games", 0))
    wins = int(meta.get("wins", 0))
    losses = int(meta.get("losses", 0))
    winrate = float(meta.get("winrate", 0.0))
    avg_dur_s = float(meta.get("avg_dur_s", 0.0))

    # -------------------------
    # Overview section
    # -------------------------
    overview_table = {
        "type": "table",
        "title": "Account Summary",
        "columns": ["Games", "Wins", "Losses", "Winrate", "Avg Game Length"],
        "rows": [[
            str(games),
            str(wins),
            str(losses),
            _pct(winrate),
            f"{avg_dur_s/60:.1f} min"
        ]],
        "style": "tight",
    }

    avg_table = {
        "type": "table",
        "title": "Overall Averages (per game)",
        "columns": ["K", "D", "A", "KDA", "CS", "Gold", "Damage", "Damage Taken", "VisionScore", "CC"],
        "rows": [[
            _num(averages.get("k")),
            _num(averages.get("d")),
            _num(averages.get("a")),
            _num((float(averages.get("k", 0)) + float(averages.get("a", 0))) / max(1.0, float(averages.get("d", 1)))),
            _num(averages.get("cs"), 1),
            _num(averages.get("gold"), 0),
            _num(averages.get("dmg"), 0),
            _num(averages.get("dt"), 0),
            _num(averages.get("vs"), 2),
            _num(averages.get("cc"), 2),
        ]],
        "style": "tight",
    }

    overview_bullets = [
        f"Winrate is {_pct(winrate)} over {games} games.",
        "This report is deterministic: same JSON → same sections/order → same PDF structure.",
    ]

    # -------------------------
    # Win/Loss splits + conversion
    # -------------------------
    win_avg = _safe_get(splits, "win", default={}) or {}
    loss_avg = _safe_get(splits, "loss", default={}) or {}
    lead = _safe_get(splits, "lead_bucket_wr", default={}) or {}

    splits_table = {
        "type": "table",
        "title": "Win vs Loss Averages",
        "columns": ["Result", "K", "D", "A", "CS", "Gold", "Damage"],
        "rows": [
            ["Wins", _num(win_avg.get("k")), _num(win_avg.get("d")), _num(win_avg.get("a")),
             _num(win_avg.get("cs"), 1), _num(win_avg.get("gold"), 0), _num(win_avg.get("dmg"), 0)],
            ["Losses", _num(loss_avg.get("k")), _num(loss_avg.get("d")), _num(loss_avg.get("a")),
             _num(loss_avg.get("cs"), 1), _num(loss_avg.get("gold"), 0), _num(loss_avg.get("dmg"), 0)],
        ],
        "style": "tight",
    }

    behind = lead.get("behind", {})
    even = lead.get("even", {})
    ahead = lead.get("ahead", {})

    conversion_table = {
        "type": "table",
        "title": "Game State Conversion (lead buckets)",
        "columns": ["State", "Games", "Winrate"],
        "rows": [
            ["Behind", str(int(behind.get("games", 0))), _pct(behind.get("winrate", 0.0))],
            ["Even", str(int(even.get("games", 0))), _pct(even.get("winrate", 0.0))],
            ["Ahead", str(int(ahead.get("games", 0))), _pct(ahead.get("winrate", 0.0))],
        ],
        "style": "tight",
    }

    conversion_bullets = []
    if int(behind.get("games", 0)) > 0:
        conversion_bullets.append(
            f"Behind games are {_pct(behind.get('winrate', 0.0))} over {behind.get('games')} games — comeback conversions are the biggest lever."
        )
    if int(ahead.get("games", 0)) > 0:
        conversion_bullets.append(
            f"Ahead games are {_pct(ahead.get('winrate', 0.0))} over {ahead.get('games')} games — you generally close when you get a lead."
        )

    # -------------------------
    # Opponent comparison
    # -------------------------
    opp_table = {
        "type": "table",
        "title": "You vs Opponent (mean delta per game)",
        "columns": ["Metric", "Mean", "Median", "Interpretation"],
        "rows": [
            ["Gold", _num(_safe_get(opp, "gold", "mean"), 0), _num(_safe_get(opp, "gold", "median"), 0), "Positive = you earned more"],
            ["Damage", _num(_safe_get(opp, "dmg", "mean"), 0), _num(_safe_get(opp, "dmg", "median"), 0), "Negative = you dealt less"],
            ["CS", _num(_safe_get(opp, "cs", "mean"), 1), _num(_safe_get(opp, "cs", "median"), 1), "Positive = you farmed more"],
            ["Turrets", _num(_safe_get(opp, "turrets", "mean"), 2), _num(_safe_get(opp, "turrets", "median"), 2), "Positive = more structure impact"],
        ],
        "style": "tight",
    }

    # -------------------------
    # Champion pool
    # -------------------------
    champ_rows = []
    for champ, v in _sorted_items_by_games(champs):
        g = int(v.get("games", 0))
        wr = float(v.get("winrate", 0.0))
        avg = v.get("avg", {}) or {}
        champ_rows.append([
            champ,
            str(g),
            _pct(wr),
            f"{_num(avg.get('k'),1)}/{_num(avg.get('d'),1)}/{_num(avg.get('a'),1)}",
            _num(avg.get("cs"), 1),
            _num(avg.get("gold"), 0),
            _num(avg.get("dmg"), 0),
        ])

    champ_table = {
        "type": "table",
        "title": "Champion Pool (sorted by games)",
        "columns": ["Champion", "Games", "WR", "K/D/A", "CS", "Gold", "Damage"],
        "rows": champ_rows[:15],
        "style": "dense",
    }

    # -------------------------
    # Runes
    # -------------------------
    keystone = _safe_get(runes, "keystone", default={}) or {}
    primary = _safe_get(runes, "primary_style", default={}) or {}
    sub = _safe_get(runes, "sub_style", default={}) or {}

    def rune_table(rune_dict: dict, title_: str) -> dict:
        rows = []
        for k, v in _sorted_items_by_games(rune_dict):
            rows.append([str(k), str(int(v.get("games", 0))), _pct(v.get("winrate", 0.0))])
        return {
            "type": "table",
            "title": title_,
            "columns": ["ID", "Games", "WR"],
            "rows": rows[:12],
            "style": "tight",
        }

    rune_tables = [
        rune_table(keystone, "Keystone Runes"),
        rune_table(primary, "Primary Rune Trees"),
        rune_table(sub, "Secondary Rune Trees"),
    ]

    # -------------------------
    # Items: top by usage + top by WR (min games)
    # -------------------------
    MIN_ITEM_GAMES = 5

    item_usage_rows = []
    for item_id, v in _sorted_items_by_games(items):
        g = int(v.get("games", 0))
        if g <= 0:
            continue
        item_usage_rows.append([str(item_id), str(g), _pct(v.get("winrate", 0.0))])

    items_usage_table = {
        "type": "table",
        "title": f"Items (most common) — top 20 (no min-games filter)",
        "columns": ["Item ID", "Games", "WR"],
        "rows": item_usage_rows[:20],
        "style": "dense",
    }

    item_wr_rows = []
    for item_id, v in _sorted_items_by_wr(items, min_games=MIN_ITEM_GAMES):
        item_wr_rows.append([str(item_id), str(int(v.get("games", 0))), _pct(v.get("winrate", 0.0))])

    items_bestwr_table = {
        "type": "table",
        "title": f"Items (best WR) — min {MIN_ITEM_GAMES} games, top 15",
        "columns": ["Item ID", "Games", "WR"],
        "rows": item_wr_rows[:15],
        "style": "tight",
    }

    # -------------------------
    # Tags / events
    # -------------------------
    tag_rows = []
    for k in sorted(game_tags.keys(), key=lambda x: (-int(game_tags[x]), str(x))):
        tag_rows.append([str(k), str(int(game_tags[k]))])

    game_tags_table = {
        "type": "table",
        "title": "Game-level Tags (counts)",
        "columns": ["Tag", "Count"],
        "rows": tag_rows[:25],
        "style": "tight",
    }

    et_rows = []
    for k in sorted(event_tags.keys(), key=lambda x: (-int(event_tags[x]), str(x))):
        et_rows.append([str(k), str(int(event_tags[k]))])

    event_tags_table = {
        "type": "table",
        "title": "Event Tags (top 25 by count)",
        "columns": ["Event Tag", "Count"],
        "rows": et_rows[:25],
        "style": "dense",
    }

    # -------------------------
    # Unspent gold
    # -------------------------
    unspent_table = {
        "type": "table",
        "title": "Tempo: Unspent Gold Windows",
        "columns": ["Metric", "Mean", "Median", "Notes"],
        "rows": [
            ["Windows per game", _num(_safe_get(unspent, "window_count", "mean"), 2), _num(_safe_get(unspent, "window_count", "median"), 2), ""],
            ["Avg window duration", _num(_safe_get(unspent, "duration_ms", "mean")/1000.0, 1) + "s" if _safe_get(unspent, "duration_ms", "mean") else "", _num(_safe_get(unspent, "duration_ms", "median")/1000.0, 1) + "s" if _safe_get(unspent, "duration_ms", "median") else "", ""],
            ["Max unspent gold", _num(_safe_get(unspent, "max_unspent", "mean"), 0), _num(_safe_get(unspent, "max_unspent", "median"), 0), "Higher = more time sitting on gold"],
            ["Events during window", _num(_safe_get(unspent, "events_in_window", "mean"), 1), _num(_safe_get(unspent, "events_in_window", "median"), 1), "More events = more missed power spikes"],
        ],
        "style": "tight",
    }

    # -------------------------
    # Scorecard + plan
    # -------------------------
    sc_rows = []
    for metric_name in sorted(scorecard.keys(), key=lambda k: ( _grade_rank(scorecard[k].get("grade","")), str(k) )):
        v = scorecard[metric_name] or {}
        sc_rows.append([metric_name, _num(v.get("metric"), 3), str(v.get("grade", ""))])

    scorecard_table = {
        "type": "table",
        "title": "Report Card (worst grades first)",
        "columns": ["Metric", "Value", "Grade"],
        "rows": sc_rows,
        "style": "dense",
    }

    # Build a deterministic “Top fixes” list: worst grades first, then stable name
    worst = []
    for metric_name, v in scorecard.items():
        grade = str((v or {}).get("grade", ""))
        worst.append(( _grade_rank(grade), metric_name, v ))
    worst.sort(key=lambda t: (t[0], t[1]))

    plan_bullets = []
    for rank, metric_name, v in worst[:6]:
        grade = str((v or {}).get("grade", ""))
        plan_bullets.append(f"[{grade}] {metric_name}: {_num((v or {}).get('metric'), 3)}")

    # -------------------------
    # Assemble sections
    # -------------------------
    sections = [
        {
            "title": "Overview",
            "blocks": [
                overview_table,
                {"type": "bullets", "title": "Headlines", "items": overview_bullets},
                avg_table,
            ],
        },
        {
            "title": "Win/Loss Splits & Conversion",
            "blocks": [
                splits_table,
                conversion_table,
                {"type": "bullets", "title": "Interpretation", "items": conversion_bullets},
            ],
        },
        {
            "title": "Opponent Comparison",
            "blocks": [opp_table],
        },
        {
            "title": "Champion Pool",
            "blocks": [champ_table],
        },
        {
            "title": "Runes & Items",
            "blocks": [
                *rune_tables,
                items_usage_table,
                items_bestwr_table,
            ],
        },
        {
            "title": "Tempo",
            "blocks": [unspent_table],
        },
        {
            "title": "Tags & Fights/Objectives Context",
            "blocks": [game_tags_table, event_tags_table],
        },
        {
            "title": "Report Card & Priority Plan",
            "blocks": [
                scorecard_table,
                {"type": "bullets", "title": "Fix-first list (deterministic)", "items": plan_bullets},
            ],
        },
    ]

    return {
        "title": title,
        "subtitle": subtitle,
        "generated_at_iso": _iso_now(),
        "source_name": source_name,
        "sections": sections,
    }
