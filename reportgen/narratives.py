from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple, Optional

# Pure narrative generation helpers. Best-effort and resilient to missing data.


def _safe_float(x: Any) -> Optional[float]:
    try:
        if x is None:
            return None
        f = float(x)
        if math.isnan(f):
            return None
        return f
    except Exception:
        return None


def _num(x: Any, decimals: int = 2) -> str:
    f = _safe_float(x)
    if f is None:
        return "—"
    if float(f).is_integer():
        return str(int(f))
    return f"{f:.{decimals}f}"


def _pct(x: Any, decimals: int = 1) -> str:
    f = _safe_float(x)
    if f is None:
        return "—"
    return f"{f * 100:.{decimals}f}%"


def _conf_phrase(conf: Any) -> str:
    c = _safe_float(conf)
    if c is None:
        return "situationally"
    if c >= 0.90:
        return "consistently"
    if c >= 0.75:
        return "frequently"
    if c >= 0.60:
        return "often"
    return "occasionally"

def _top_strengths_from_card(card: Dict[str, Any], k: int = 3) -> Tuple[List[str], List[str]]:
    cats = (card.get("detail", {}) or {}).get("categories", {}) or {}
    scored: List[Tuple[str, float]] = []
    for name, info in cats.items():
        s = _safe_float((info or {}).get("score"))
        if s is not None:
            scored.append((name, s))
    if not scored:
        return [], []
    scored.sort(key=lambda kv: kv[1], reverse=True)
    strengths = [f"{n} ({_num(s,1)})" for n, s in scored[:k]]
    scored.sort(key=lambda kv: kv[1])
    weaknesses = [f"{n} ({_num(s,1)})" for n, s in scored[:k]]
    return strengths, weaknesses


def narrative_report_card(a: Dict[str, Any], card: Dict[str, Any]) -> List[str]:
    overall = (card.get("overall", {}) or {}).get("score", None)
    grade = (card.get("overall", {}) or {}).get("grade", "")
    strengths, weaknesses = _top_strengths_from_card(card, k=3)

    p1 = (
        "This report card summarizes your performance using same-role deltas (you minus the average opponent in your role). "
        "The scale is centered so 50 = average (a C). Scores above 50 mean you are outperforming your lane counterpart; "
        "scores below 50 highlight the most efficient improvement levers."
    )

    bits = []
    if overall is not None:
        bits.append(f"Overall: {grade} ({_num(overall,1)}/100).")
    if strengths:
        bits.append("Strengths: " + ", ".join(strengths) + ".")
    if weaknesses:
        bits.append("Levers: " + ", ".join(weaknesses) + ".")
    p2 = " ".join(bits) if bits else "Overall scoring is derived from the categories below."

    p3 = (
        "How to use this: pick 1–2 low-scoring categories that also have high weight, then cross-check them in Trends, "
        "Objectives, and Encounter Value to see when and how they show up in real games."
    )
    return [p1, p2, p3]

def narrative_identity_tags(a: Dict[str, Any]) -> List[str]:
    tags = a.get("focus_player_tags", []) or []
    if not isinstance(tags, list) or not tags:
        return [
            "Identity tags are behavior labels extracted from repeated patterns across your games. "
            "If this section is empty, your dataset likely lacks enough games or the necessary fields."
        ]
    ranked = sorted(
        [(str(t.get("tag","")), _safe_float(t.get("confidence")) or 0.0) for t in tags if t.get("tag")],
        key=lambda kv: kv[1],
        reverse=True,
    )
    top = ranked[:5]

    p1 = (
        "Identity tags describe the play patterns opponents experience most often when facing you. "
        "Confidence reflects how consistently the tag appears across your sample; it does not mean the tag is good or bad."
    )
    p2 = "Most consistent tendencies: " + ", ".join([f"{n} ({_pct(c,0)})" for n, c in top]) + "." if top else ""
    p3 = (
        "Use high-confidence tags as your 'default assumptions' and build decision rules around them (when to fight, reset, ward). "
        "Lower-confidence tags are situational; use them to spot draft/game-state specific adjustments."
    )
    return [p1, p2, p3] if p2 else [p1, p3]


def narrative_game_and_encounter_tags(a: Dict[str, Any]) -> List[str]:
    gt = a.get("game_tags_summary", []) or []
    et = a.get("encounter_tags_summary", []) or []
    out: List[str] = []
    if gt:
        top = sorted(gt, key=lambda x: float(x.get("confidence", 0) or 0), reverse=True)[:4]
        out.append(
            "Game tags summarize how your matches tend to play out (tempo, control, volatility). Top patterns: " +
            ", ".join(f"{t.get('tag','')} ({_pct(t.get('confidence'),0)})" for t in top if t.get("tag")) + "."
        )
    if et:
        top = sorted(et, key=lambda x: float(x.get("confidence", 0) or 0), reverse=True)[:4]
        out.append(
            "Encounter tags summarize patterns inside ganks/skirmishes/teamfights. Top patterns: " +
            ", ".join(f"{t.get('tag','')} ({_pct(t.get('confidence'),0)})" for t in top if t.get("tag")) + "."
        )
    if not out:
        out.append(
            "Game and encounter tags quantify recurring patterns at the match level and the moment-to-moment level."
        )
    out.append(
        "Interpretation tip: treat tags as trend signals, not absolutes. Use them to focus your review on the situations that repeat."
    )
    return out

def narrative_champion_pool(a: Dict[str, Any]) -> List[str]:
    s = a.get("summary", {}) or {}
    overall_wr = s.get("winrate", None)
    champ_pool = a.get("focus_champion_breakdown", {}) or {}
    if not isinstance(champ_pool, dict) or not champ_pool:
        return [
            "This section highlights what you play and how outcomes differ by champion. "
            "If the table is sparse, it usually means the sample is small or champion details were missing."
        ]
    champs: List[Tuple[str, int, float]] = []
    for champ, v in champ_pool.items():
        vv = v or {}
        games = int(vv.get("games", 0) or 0)
        wr = _safe_float(vv.get("winrate")) or 0.0
        champs.append((champ, games, wr))
    champs.sort(key=lambda x: (-x[1], -x[2], x[0]))
    top = champs[:3]

    p1 = (
        "Use this table to spot comfort picks (high games + high WR) and trap picks (high games + low WR). "
        "When a champion underperforms, compare its CS/min, vision, and objective damage against your own averages."
    )
    bits = []
    if top:
        bits.append("Most played: " + ", ".join([f"{c} ({g}g, {_pct(w)})" for c, g, w in top]) + ".")
    if overall_wr is not None:
        bits.append(f"Overall sample winrate: {_pct(overall_wr)}.")
    p2 = " ".join(bits) if bits else ""
    return [p1, p2] if p2 else [p1]


def narrative_build_openers_and_final_items(a: Dict[str, Any]) -> List[str]:
    openers = a.get("focus_build_orders_top", []) or []
    final_items = a.get("focus_final_items_end", []) or []
    out: List[str] = []
    if openers:
        common = max(openers, key=lambda b: int(b.get("count", 0) or 0))
        out.append(
            "Build openers are your early 'default plan' (first few completed items). "
            f"Most common opener: {common.get('count','?')} games at {_pct(common.get('winrate'))} WR."
        )
        best = max(openers, key=lambda b: float(b.get("winrate", 0) or 0))
        if best is not common:
            out.append(
                f"Best opener by winrate: {best.get('count','?')} games at {_pct(best.get('winrate'))} WR."
            )
    if final_items:
        top = sorted(final_items, key=lambda r: int(r.get("games", 0) or 0), reverse=True)[:5]
        out.append(
            "Final items summarize what you end games with (late-game identity). "
            "Most common finals: " +
            ", ".join([f"{r.get('item','')} ({r.get('games','?')}g, {_pct(r.get('winrate'))})" for r in top if r.get("item")]) +
            "."
        )
    if not out:
        out.append("Build sections tie item choices to outcomes. If empty, processed_data may be missing item timelines.")
    out.append("Interpretation tip: treat item correlations as hypotheses, then validate them in match-by-match review.")
    return out

def narrative_role_baselines(a: Dict[str, Any]) -> List[str]:
    d = a.get("focus_vs_role_delta", {}) or {}
    if not isinstance(d, dict) or not d:
        return [
            "Role baselines compare you to opponents in the same role. If this section is empty, the baseline deltas were not computed."
        ]
    scored: List[Tuple[str, float]] = []
    for k, v in d.items():
        f = _safe_float(v)
        if f is not None:
            scored.append((k, f))
    scored.sort(key=lambda kv: abs(kv[1]), reverse=True)
    big = scored[:4]
    p1 = (
        "These tables show what an average player in each role looks like in your sample, and how you differ from the average opponent "
        "in your role (focus − baseline). Large deltas indicate your main win conditions and the main ways opponents can punish you."
    )
    if big:
        p2 = "Biggest same-role deltas: " + ", ".join([f"{k} ({_num(v,2)})" for k, v in big]) + "."
        return [p1, p2]
    return [p1]

def _linear_trend(xs: List[float], ys: List[float]) -> Optional[float]:
    if len(xs) < 2 or len(xs) != len(ys):
        return None
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return None
    return num / den


def narrative_trends(a: Dict[str, Any], windows: List[Dict[str, Any]]) -> List[str]:
    if not windows:
        return [
            "Trends summarize short rolling windows so you can see improvement/decline and volatility. "
            "If this is empty, rolling windows were not computed or were filtered out."
        ]
    xs = list(range(1, len(windows) + 1))
    wrs = []
    impacts = []
    for w in windows:
        avg = w.get("avg", {}) or {}
        wrs.append(_safe_float(avg.get("winrate")) or 0.0)
        impacts.append(_safe_float(w.get("impact_score")) or _safe_float(avg.get("impact_score")) or 0.0)

    wr_slope = _linear_trend([float(x) for x in xs], wrs)
    imp_slope = _linear_trend([float(x) for x in xs], impacts)

    p1 = (
        "Rolling windows compress many games into a few data points so you can spot streaks, volatility, and true direction. "
        "Treat a single window as noise; treat repeated movement across multiple windows as signal."
    )
    bits = []
    if wr_slope is not None:
        bits.append("Winrate trend: " + ("upward" if wr_slope > 0.01 else "downward" if wr_slope < -0.01 else "flat") + ".")
    if imp_slope is not None:
        bits.append("Impact trend: " + ("upward" if imp_slope > 0.5 else "downward" if imp_slope < -0.5 else "flat") + ".")
    p2 = " ".join(bits) if bits else ""
    p3 = (
        "If your impact rises but winrate doesn't, focus on conversion (objectives after winning fights). "
        "If winrate rises but impact falls, check for being carried — then stabilize fundamentals."
    )
    return [p1] + ([p2] if p2 else []) + [p3]


def narrative_objectives(a: Dict[str, Any]) -> List[str]:
    obj = a.get("objectives_and_tempo", {}) or {}
    ms = obj.get("mis_smited_estimate", None)
    p1 = (
        "Objectives & tempo measure how well you convert leads into dragons, heralds, barons, towers, and resets. "
        "Objective patterns are some of the most transferable skills across champions and patches."
    )
    if ms is not None:
        p2 = f"Mis-smite estimate: {_num(ms,0)} times where your team was on an objective but you were not the last hit."
        return [p1, p2, "Use mis-smite moments to review: were you zoned, dead, low smite HP discipline, or did a teammate burst early?"]
    return [p1, "Use the tables below to see whether your wins come from controlled objective play or chaotic fighting."]


def narrative_fights(a: Dict[str, Any]) -> List[str]:
    ev = a.get("encounter_value_summary", {}) or a.get("fights_and_encounters", {}) or {}
    p1 = (
        "Encounter value goes beyond participation: it asks whether fights were worth taking based on net swing (gold, objectives, deaths). "
        "High participation with low value usually means you are present, but not converting."
    )
    worth = ev.get("worth_rate", None)
    if worth is not None:
        return [p1, f"Worth-it rate (estimated): {_pct(worth)} of key encounters were positive-swing.", "Use this to tighten fight selection and post-fight objectives."]
    return [p1, "Use the encounter tables to identify which fight types generate value for you (ganks, skirmishes, teamfights)."]


def narrative_matchups(a: Dict[str, Any]) -> List[str]:
    p1 = (
        "Matchups & synergy show which allies you perform best with and which enemies consistently suppress your impact. "
        "Use this to guide duo partners, draft preferences, and which matchups need specific game plans."
    )
    hard = a.get("hardest_enemy_champions", []) or []
    if hard:
        top = hard[:3]
        return [p1, "Hardest enemy champions (sample): " + ", ".join(f"{r.get('champion','')}" for r in top if r.get('champion')) + ".", "For each hard matchup, look for the first losing objective/fight and build a plan to survive that breakpoint."]
    return [p1, "If the matchup tables are sparse, increase sample size or ensure enemy champion fields are present in processed_data."]


def narrative_walkthrough_section(a: Dict[str, Any]) -> List[str]:
    return [
        "The match-by-match walkthrough is where numbers become decisions. Use the match overview to see the game state, "
        "then read the tagged encounters to identify the few moments that swung the outcome.",
        "Best workflow: review your lowest-impact losses first, then your highest-impact wins to see what you did differently.",
    ]
