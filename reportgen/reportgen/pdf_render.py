from __future__ import annotations

import math
import os
import tempfile
from datetime import datetime
from typing import Any, Dict, List, Tuple, Optional

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    KeepTogether,
    Image,
)
from reportlab.lib import colors
from xml.sax.saxutils import escape as _xml_escape

# Charts
from matplotlib import pyplot as plt


# -----------------------------
# Style constants
# -----------------------------

_THEME_BG_HEADER = colors.HexColor("#eef2f6")
_THEME_BG_STRIPE = colors.HexColor("#fafbfd")
_THEME_GRID = colors.HexColor("#c7cdd6")
_THEME_TEXT_MUTED = colors.HexColor("#4b5563")


# -----------------------------
# Formatting helpers
# -----------------------------

def _pct(x: Any, decimals: int = 1) -> str:
    try:
        return f"{float(x) * 100:.{decimals}f}%"
    except Exception:
        return "—"


def _num(x: Any, decimals: int = 2) -> str:
    # IMPORTANT: keep 0 values; only None/NaN should become an em-dash.
    if x is None:
        return "—"
    try:
        xf = float(x)
        if math.isnan(xf):
            return "—"
        if xf.is_integer():
            return str(int(xf))
        return f"{xf:.{decimals}f}"
    except Exception:
        s = str(x)
        return s if s.strip() else "—"


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _mk_table(columns: List[str], rows: List[List[str]], font_size: float = 8.6, col_widths: Optional[List[float]] = None) -> Table:
    data = [columns] + rows
    t = Table(data, repeatRows=1, colWidths=col_widths)
    t.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, _THEME_GRID),
                ("BACKGROUND", (0, 0), (-1, 0), _THEME_BG_HEADER),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.black),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), font_size),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )

    # Zebra striping for readability.
    if len(data) > 2:
        for r in range(1, len(data)):
            if r % 2 == 0:
                t.setStyle(TableStyle([("BACKGROUND", (0, r), (-1, r), _THEME_BG_STRIPE)]))
    return t


def _bullets(items: List[str], styles) -> List[Any]:
    if not items:
        return []
    out: List[Any] = []
    for s in items:
        out.append(Paragraph(f"• {s}", styles["RGBullet"]))
    out.append(Spacer(1, 4))
    return out


def _line_chart(title: str, xs: List[int], ys: List[float]) -> Optional[str]:
    """Render a simple line chart to a temporary PNG and return its path."""
    try:
        if not xs or not ys or len(xs) != len(ys):
            return None
        fig = plt.figure(figsize=(6.4, 2.4), dpi=140)
        ax = fig.add_subplot(111)
        ax.plot(xs, ys, marker="o", linewidth=1.5, markersize=3)
        ax.set_title(title)
        ax.set_xlabel("Window")
        ax.set_ylabel("Avg")
        ax.grid(True, alpha=0.25)
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
        tmp.close()
        fig.tight_layout()
        fig.savefig(tmp.name, bbox_inches="tight")
        plt.close(fig)
        return tmp.name
    except Exception:
        return None


# -----------------------------
# Scoring model (report card)
# -----------------------------

def _grade_from_score(score_0_100: float) -> str:
    s = float(score_0_100)
    # Grading is centered on 50 = "C" (average peer performance).
    # Bands are intentionally wide so small samples don't whipsaw grades.
    if s >= 80:
        return "A"
    if s >= 65:
        return "B"
    if s >= 50:
        return "C"
    if s >= 35:
        return "D"
    return "F"


def _score_from_delta(delta: float, scale: float, invert: bool = False) -> float:
    """Map a delta to a 0-100 score.

    - delta is focus - baseline
    - scale is the magnitude where we consider it a strong difference
    - invert=True means negative deltas are *good* (e.g., deaths)
    """
    if scale <= 0:
        scale = 1.0
    d = float(delta)
    if invert:
        d = -d
    # logistic-ish mapping centered at 50
    x = d / scale
    score = 50.0 + 45.0 * math.tanh(x)
    return _clamp(score, 0.0, 100.0)


def compute_report_card(a: Dict[str, Any]) -> Dict[str, Any]:
    """Compute a pragmatic report card using focus_vs_role_delta.

    This model is intentionally transparent and robust to missing fields.
    """
    d = a.get("focus_vs_role_delta", {}) or {}
    focus = a.get("focus", {}) or {}

    # We expose a more granular report card (10-15 categories) while still
    # only using data already present in focus_vs_role_delta.
    #
    # Scales chosen to create meaningful differentiation for typical soloQ ranges.
    # These can be tuned later; we also surface evidence text for explainability.
    weights = {
        "CS / Clear Speed": 0.09,
        "Gold Income (GPM)": 0.10,
        "Total Gold": 0.06,
        "Damage Output (DPM)": 0.12,
        "Champion Damage": 0.09,
        "Objective Damage": 0.12,
        "Damage Efficiency (Dmg/Gold)": 0.10,
        "Fight Presence (KP)": 0.10,
        "Fight Quality (KDA)": 0.12,
        "Vision": 0.10,
    }

    categories: List[Tuple[str, List[Tuple[str, str, float, bool]]]] = [
        ("CS / Clear Speed", [("cs", "CS", 25.0, False)]),
        ("Gold Income (GPM)", [("gpm", "Gold per minute", 40.0, False)]),
        ("Total Gold", [("gold", "Total gold", 1200.0, False)]),
        ("Damage Output (DPM)", [("dpm", "Damage per minute", 120.0, False)]),
        ("Champion Damage", [("dmg_to_champs", "Damage to champions", 2500.0, False)]),
        ("Objective Damage", [("dmg_to_objectives", "Objective damage", 6000.0, False)]),
        ("Damage Efficiency (Dmg/Gold)", [("dmg_per_gold", "Damage per gold", 0.35, False)]),
        ("Fight Presence (KP)", [("kp", "Kill participation", 0.08, False)]),
        ("Fight Quality (KDA)", [("kda", "KDA", 0.45, False)]),
        ("Vision", [("vision", "Vision score", 6.0, False)]),
    ]

    rows = []
    detail: Dict[str, Any] = {"categories": {}}

    weighted_sum = 0.0
    weight_total = 0.0
    for cat_name, metrics in categories:
        metric_scores: List[float] = []
        evidence: List[str] = []
        for key, label, scale, invert in metrics:
            if key not in d:
                continue
            score = _score_from_delta(float(d.get(key, 0.0)), scale, invert=invert)
            metric_scores.append(score)
            evidence.append(f"{label}: delta {_num(d.get(key), 3)} → score {_num(score, 1)}")

        if metric_scores:
            cat_score = sum(metric_scores) / len(metric_scores)
        else:
            cat_score = 50.0
            evidence.append("No comparable deltas available; defaulted to 50.")

        w = float(weights.get(cat_name, 0.0))
        weighted_sum += cat_score * w
        weight_total += w
        detail["categories"][cat_name] = {"score": cat_score, "evidence": evidence}
        rows.append([cat_name, _num(cat_score, 1), _grade_from_score(cat_score), "; ".join(evidence[:2])])

    overall = weighted_sum / (weight_total if weight_total > 0 else 1.0)
    detail["overall"] = {"score": overall, "grade": _grade_from_score(overall)}
    detail["weights"] = weights
    return {"overall": detail["overall"], "rows": rows, "detail": detail}


# -----------------------------
# Narrative helpers
# -----------------------------


def _top_n(items: List[Tuple[str, float]], n: int) -> List[Tuple[str, float]]:
    items = sorted(items, key=lambda kv: (-kv[1], kv[0]))
    return items[:n]


def _summarize_player_tags(a: Dict[str, Any]) -> Tuple[List[str], List[List[str]]]:
    tags = a.get("focus_player_tags", []) or []
    if not isinstance(tags, list):
        return [], []
    # Confidence caps based on data completeness. This keeps the narrative honest.
    vision_eff = a.get("vision_effectiveness", {}) or {}
    ward_pos_games = vision_eff.get("games_with_ward_positions", 0) or 0
    vision_conf_cap = 0.70 if int(ward_pos_games) == 0 else 1.00
    VISION_TAGS = {
        "vision_deficient",
        "vision_ignored",
        "vision_leader",
        "high_value_warding",
        "low_value_warding",
        "warding_in_objective_windows",
        "control_ward_low_usage",
        "control_ward_high_usage",
    }
    bullets = []
    rows: List[List[str]] = []
    # Surface *all* tags (user-requested). We still cap vision-related
    # confidences if ward-position data isn't present.
    for t in tags:
        tag = str(t.get("tag", ""))
        conf = t.get("confidence", None)
        sample = t.get("sample_size", "")
        ev = t.get("evidence", [])
        if isinstance(ev, list):
            ev_txt = " | ".join(str(x) for x in ev[:2])
        else:
            ev_txt = str(ev)
        conf_adj = conf
        cap_note = ""
        if tag in VISION_TAGS and conf is not None:
            try:
                c = float(conf)
                if c > vision_conf_cap:
                    conf_adj = vision_conf_cap
                    cap_note = " (capped: no ward position data)"
            except Exception:
                pass

        rows.append([tag, f"{_num(conf_adj, 2)}{cap_note}", str(sample), ev_txt[:140]])
        if tag:
            bullets.append(f"{tag} (confidence {_num(conf_adj,2)}, n={sample})")
    return bullets, rows


def _focus_position_key(a: Dict[str, Any]) -> Optional[str]:
    role = (a.get("summary", {}) or {}).get("focus_role")
    if not role:
        return None
    role = str(role).upper()
    return f"FOCUS_TEAM_{role}" if role != "NONE" else "FOCUS_TEAM_UNKNOWN"


def _extract_focus_windows(a: Dict[str, Any], n: Optional[int] = 10) -> List[Dict[str, Any]]:
    rw = a.get("rolling_windows", {}) or {}
    positions = rw.get("positions", {}) or {}
    key = _focus_position_key(a)
    if not key or key not in positions:
        return []
    wins = positions[key].get("windows", []) or []
    if n is None:
        return wins
    return wins[:n]


def _detect_mental_state_patterns(a: Dict[str, Any]) -> List[str]:
    """Heuristic: identify loss streak windows and recovery windows."""
    wins = _extract_focus_windows(a, n=50)
    if not wins:
        return []
    loss_streaks = 0
    recovery = 0
    for w in wins:
        avg = w.get("avg", {}) or {}
        wr = avg.get("winrate", None)
        if wr is None:
            continue
        if float(wr) <= 0.001:
            loss_streaks += 1
        if float(wr) >= 0.8:
            recovery += 1
    bullets = []
    if loss_streaks:
        bullets.append(f"Loss-streak windows (0–5): {loss_streaks} windows. Track what changes (sleep, queue time, champ, tilt triggers).")
    if recovery:
        bullets.append(f"High-win windows (≥4–1): {recovery} windows. These are your 'when it clicks' patterns to replicate.")
    bullets.append("Use the 5-game windows as a mental-state lens: they are short enough to capture tilt spirals and recoveries.")
    return bullets


def _match_walkthrough_blocks(a: Dict[str, Any]) -> List[Dict[str, Any]]:
    per = a.get("per_game_tags", []) or []
    if not isinstance(per, list):
        return []
    return per


def _encounter_highlights(encounters: List[Dict[str, Any]], top_k: int = 5) -> List[Dict[str, Any]]:
    if not encounters:
        return []
    # sort by absolute net worth impact (focus team perspective)
    def key_fn(e: Dict[str, Any]):
        nw = e.get("net_worth_focus_team", 0.0)
        try:
            return abs(float(nw))
        except Exception:
            return 0.0

    es = sorted(encounters, key=key_fn, reverse=True)
    return es[:top_k]


def _game_importance(g: Dict[str, Any]) -> float:
    """Heuristic importance score for a match.

    Used to decide whether a match gets a full walkthrough or a compressed summary.
    """
    score = 0.0
    tags = set(g.get("tags", []) or [])
    tag_details = g.get("tag_details", {}) or {}

    # Narrative-defining tags
    for t in ["threw_with_lead", "comeback_win", "won_from_behind", "lost_from_ahead"]:
        if t in tags:
            score += 3.0
    for t in ["chaotic_game", "objective_starved", "fight_heavy_loss", "fight_heavy_win"]:
        if t in tags:
            score += 1.5

    # Objective swing signals
    try:
        de = float(tag_details.get("dragon_edge", 0.0))
        if abs(de) >= 2:
            score += 2.0
        elif abs(de) >= 1:
            score += 1.0
    except Exception:
        pass
    try:
        be = float(tag_details.get("baron_edge", 0.0))
        if abs(be) >= 1:
            score += 2.0
    except Exception:
        pass

    # Fight density
    try:
        kpm = float(tag_details.get("kills_per_min", 0.0))
        if kpm >= 1.0:
            score += 1.0
    except Exception:
        pass

    # Encounter value extremes
    encounters = g.get("encounters", []) or []
    if encounters:
        hi = _encounter_highlights(encounters, top_k=1)
        if hi:
            try:
                nw = abs(float(hi[0].get("net_worth_focus_team", 0.0)))
                if nw >= 250.0:
                    score += 2.0
                elif nw >= 120.0:
                    score += 1.0
            except Exception:
                pass
        # many not_worth_it fights = important to review
        bad = 0
        for e in encounters:
            et = set(e.get("tags", []) or [])
            if "not_worth_it" in et:
                bad += 1
        if bad >= 2:
            score += 1.5
    return score


# -----------------------------
# PDF builder
# -----------------------------


def build_pdf(out_path: str, a: Dict[str, Any], processed_data: Optional[Dict[str, Any]] = None) -> None:
    doc = SimpleDocTemplate(
        out_path,
        pagesize=LETTER,
        leftMargin=42,
        rightMargin=42,
        topMargin=42,
        bottomMargin=42,
        title=a.get("title", "League Report"),
        author="Lol Stats",
    )

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="RGTitle", fontSize=20, leading=24, spaceAfter=8))
    styles.add(ParagraphStyle(name="RGSub", fontSize=11, leading=14, spaceAfter=10, textColor=_THEME_TEXT_MUTED))
    styles.add(ParagraphStyle(name="RGH1", fontSize=15, leading=19, spaceBefore=8, spaceAfter=4))
    styles.add(ParagraphStyle(name="RGH2", fontSize=12.5, leading=15, spaceBefore=6, spaceAfter=4))
    styles.add(ParagraphStyle(name="RGNote", fontSize=9, leading=11, textColor=_THEME_TEXT_MUTED))
    styles.add(ParagraphStyle(name="RGBullet", fontSize=9, leading=11.5, leftIndent=10))
    styles.add(ParagraphStyle(name="RGBodyS", fontSize=8, leading=10))
    styles.add(ParagraphStyle(name="RGMono", fontName="Courier", fontSize=8, leading=9))

    story: List[Any] = []

    # -----------------------------
    # Cover / Executive summary
    # -----------------------------
    story.append(Paragraph(a.get("title", "League Report"), styles["RGTitle"]))
    story.append(Paragraph(a.get("subtitle", ""), styles["RGSub"]))
    story.append(Paragraph(f"<b>Generated:</b> {a.get('generated_at_iso','')}", styles["RGNote"]))
    story.append(Paragraph(f"<b>Source:</b> {a.get('source_name','')}", styles["RGNote"]))
    story.append(Spacer(1, 6))

    s = a.get("summary", {}) or {}
    story.append(
        _mk_table(
            ["Games", "Wins", "Losses", "Winrate", "Focus Role"],
            [[
                str(s.get("games", "")),
                str(s.get("wins", "")),
                str(s.get("losses", "")),
                _pct(s.get("winrate", 0.0)),
                str(s.get("focus_role", "")),
            ]],
            font_size=9.5,
        )
    )
    story.append(Spacer(1, 8))

    # Executive highlights
    card = compute_report_card(a)
    story.append(Paragraph("Executive Highlights", styles["RGH1"]))
    bullets = []
    bullets.append(f"Overall report card: {card['overall']['grade']} ({_num(card['overall']['score'],1)}/100).")
    d = a.get("focus_vs_role_delta", {}) or {}
    # pick a few large deltas by magnitude
    deltas: List[Tuple[str, float]] = []
    for k, v in d.items():
        try:
            deltas.append((k, abs(float(v))))
        except Exception:
            pass
    deltas.sort(key=lambda kv: kv[1], reverse=True)
    for k, _ in deltas[:4]:
        bullets.append(f"Same-role delta — {k}: {_num(d.get(k),3)} (focus − baseline).")
    story.extend(_bullets(bullets, styles))

    # -----------------------------
    # Table of contents (mapped)
    # -----------------------------
    story.append(Paragraph("Report Map", styles["RGH1"]))
    toc_rows = [
        ["Section", "What it answers"],
        ["Report Card", "What to work on first (scores + grades)"],
        ["Player Identity Tags", "How you tend to win/lose over many games"],
        ["Champion Pool & Builds", "What you play + what you buy + what correlates with wins"],
        ["Role Baselines & Deltas", "How you compare to others in the same role"],
        ["Trends & Mental State", "Short-window streaks, volatility, improvement/decline"],
        ["Objectives & Tempo", "Dragons/Barons/towers and how they swing outcomes"],
        ["Fights & Encounter Value", "Which fights were worth it and why"],
        ["Matchups & Synergy", "Who you win with/against"],
        ["Match-by-Match Walkthrough", "What happened in each game (narrative + data)"],
        ["Coaching Plan", "Prioritized fixes + drills + decision rules"],
        ["Appendix", "Definitions and notes"],
    ]
    story.append(
        _mk_table(["Section", "What it answers"], toc_rows[1:], font_size=8.8)
    )

    story.append(PageBreak())

    # -----------------------------
    # Report card
    # -----------------------------
    story.append(Paragraph("Report Card", styles["RGH1"]))
    story.append(Paragraph(
        "Scores are derived from your same-role deltas (focus − baseline). 50 is 'average'. "
        "Higher means you outperform peers; lower means a lever for improvement.",
        styles["RGNote"],
    ))
    # Make the scoring philosophy explicit so the reader knows what is weighted.
    w = card.get("detail", {}).get("weights", {}) or {}
    w_rows = [[k, _pct(v, 0)] for k, v in w.items()]
    story.append(Spacer(1, 4))
    if w_rows:
        story.append(KeepTogether([
            Paragraph("Scoring weights (why some levers matter more)", styles["RGH2"]),
            _mk_table(["Category", "Weight"], w_rows, font_size=8.2, col_widths=[200, 80]),
        ]))
        story.append(Spacer(1, 4))
        story.append(Paragraph(
            "Weights reflect solo queue impact: Objectives & Fighting tend to swing outcomes the most, while Economy and Vision support consistency.",
            styles["RGNote"],
        ))
    story.append(_mk_table(["Category", "Score", "Grade", "Evidence"], card["rows"], font_size=8.4))
    story.append(Spacer(1, 6))
    story.extend(_bullets([
        "Use this as a prioritization tool, not a judgment. The goal is to find the few categories that move winrate the most.",
        "Scores are intentionally stable: they won't swing wildly from one or two games.",
    ], styles))

    story.append(PageBreak())

    # -----------------------------
    # Focus player identity tags
    # -----------------------------
    story.append(Paragraph("Player Identity Tags", styles["RGH1"]))
    pt_bullets, pt_rows = _summarize_player_tags(a)
    if pt_bullets:
        story.extend(_bullets(pt_bullets, styles))
    if pt_rows:
        story.append(_mk_table(["Tag", "Conf", "Sample", "Evidence"], pt_rows, font_size=7.9))
    else:
        story.append(Paragraph("No player tags present in artifacts.json.", styles["RGNote"]))

    story.append(PageBreak())

    # -----------------------------
    # Champion pool & builds
    # -----------------------------
    story.append(Paragraph("Champion Pool & Builds", styles["RGH1"]))
    champ_pool = a.get("focus_champion_breakdown", {}) or {}
    # fallback: top champs list
    top_champs = a.get("focus_top_champions", []) or []

    if isinstance(champ_pool, dict) and champ_pool:
        rows = []
        for champ, v in sorted(champ_pool.items(), key=lambda kv: -int((kv[1] or {}).get("games", 0))):
            vv = v or {}
            rows.append([
                champ,
                str(int(vv.get("games", 0))),
                _pct(vv.get("winrate", 0.0)),
                _num((vv.get("avg", {}) or {}).get("kda"), 2),
                _num((vv.get("avg", {}) or {}).get("cs_per_min"), 2),
                _num((vv.get("avg", {}) or {}).get("gpm"), 1),
                _num((vv.get("avg", {}) or {}).get("dpm"), 1),
            ])
        story.append(_mk_table(
            ["Champion", "Games", "WR", "KDA", "CS/min", "GPM", "DPM"],
            rows[:25],
            font_size=8.0,
        ))
    elif top_champs:
        rows = [[c, str(n)] for c, n in top_champs]
        story.append(_mk_table(["Champion", "Games"], rows[:25], font_size=9.0))
    else:
        story.append(Paragraph("No champion pool data found.", styles["RGNote"]))

    story.append(Spacer(1, 6))
    story.append(Paragraph("Most Common Build Openers", styles["RGH2"]))
    builds = a.get("focus_build_orders_top", []) or []
    b_rows = []
    for b in builds[:20]:
        seq_txt = " → ".join(b.get("sequence_names") or [])
        # Use Paragraph to allow wrapping (prevents right-side cutoff).
        seq_cell = Paragraph(_xml_escape(seq_txt), styles["RGBodyS"])
        b_rows.append([
            str(b.get("count", "")),
            _pct(b.get("winrate", 0.0)),
            seq_cell,
        ])
    if b_rows:
        story.append(_mk_table(
            ["Games", "WR", "Sequence"],
            b_rows,
            font_size=8.0,
            col_widths=[46, 42, 470],
        ))
    else:
        story.append(Paragraph("No build order signatures available.", styles["RGNote"]))

    story.append(PageBreak())

    # -----------------------------
    # Role baselines & deltas
    # -----------------------------
    story.append(Paragraph("Role Baselines & Deltas", styles["RGH1"]))
    role_avgs = a.get("role_averages_excluding_focus", {}) or {}
    cols = ["Role", "Games", "KDA", "KP", "CS", "GPM", "DPM", "ObjDmg", "Vision", "Dmg/Gold"]
    rows = []
    for role in ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY", "NONE"]:
        r = role_avgs.get(role, {}) or {}
        rows.append([
            role,
            str(int(r.get("games", 0))),
            _num(r.get("kda"), 2),
            _num(r.get("kp"), 3),
            _num(r.get("cs"), 1),
            _num(r.get("gpm"), 1),
            _num(r.get("dpm"), 1),
            _num(r.get("dmg_to_objectives"), 0),
            _num(r.get("vision"), 1),
            _num(r.get("dmg_per_gold"), 3),
        ])
    story.append(_mk_table(cols, rows, font_size=7.9,
                           col_widths=[48, 40, 42, 42, 42, 46, 46, 56, 46, 60]))

    story.append(Spacer(1, 6))
    story.append(Paragraph("Your Same-Role Deltas", styles["RGH2"]))
    d = a.get("focus_vs_role_delta", {}) or {}
    d_rows = [[k, _num(v, 3)] for k, v in sorted(d.items())]
    story.append(_mk_table(["Metric", "Delta"], d_rows, font_size=8.4, col_widths=[220, 120]))

    story.append(PageBreak())

    # -----------------------------
    # Trends & mental state
    # -----------------------------
    story.append(Paragraph("Trends & Mental State", styles["RGH1"]))
    story.extend(_bullets(_detect_mental_state_patterns(a), styles))

    # Show *all* windows for focus role position.
    wins = _extract_focus_windows(a, n=None)
    if wins:
        # Compute a window-level "personal impact" score (0-100) using
        # percentile ranks within the player's own history. This makes the
        # number meaningful even without external baselines.
        def _pct_rank(values: List[float], x: float) -> float:
            if not values:
                return 0.5
            srt = sorted(values)
            # rank = proportion <= x
            lo = 0
            hi = len(srt)
            while lo < hi:
                mid = (lo + hi) // 2
                if srt[mid] <= x:
                    lo = mid + 1
                else:
                    hi = mid
            return float(lo) / float(len(srt))

        series = {
            "winrate": [],
            "kda": [],
            "cs_per_min": [],
            "gpm": [],
            "dpm": [],
            "vision_per_min": [],
        }
        for w in wins:
            avg = w.get("avg", {}) or {}
            for k in series.keys():
                try:
                    series[k].append(float(avg.get(k, 0.0) or 0.0))
                except Exception:
                    series[k].append(0.0)

        w_rows = []
        for w in wins:
            idx = w.get("window_index")
            avg = w.get("avg", {}) or {}
            try:
                impact = (
                    0.25 * _pct_rank(series["winrate"], float(avg.get("winrate", 0.0) or 0.0)) +
                    0.20 * _pct_rank(series["dpm"], float(avg.get("dpm", 0.0) or 0.0)) +
                    0.20 * _pct_rank(series["gpm"], float(avg.get("gpm", 0.0) or 0.0)) +
                    0.15 * _pct_rank(series["cs_per_min"], float(avg.get("cs_per_min", 0.0) or 0.0)) +
                    0.10 * _pct_rank(series["vision_per_min"], float(avg.get("vision_per_min", 0.0) or 0.0)) +
                    0.10 * _pct_rank(series["kda"], float(avg.get("kda", 0.0) or 0.0))
                )
            except Exception:
                impact = 0.5
            w_rows.append([
                str(idx),
                str(int(w.get("games", 0))),
                _pct(avg.get("winrate", 0.0)),
                _num(avg.get("kda"), 2),
                _num(avg.get("cs_per_min"), 2),
                _num(avg.get("gpm"), 1),
                _num(avg.get("dpm"), 1),
                _num(avg.get("vision_per_min"), 2),
                str(int(round(impact * 100.0))),
            ])
        story.append(_mk_table(
            ["Window", "Games", "WR", "KDA", "CS/min", "GPM", "DPM", "Vision/min", "Impact"],
            w_rows,
            font_size=8.0,
            col_widths=[42, 42, 44, 42, 52, 52, 52, 60, 48],
        ))
        story.append(Spacer(1, 6))
        story.append(Paragraph(
            "Interpretation: short windows are diagnostic. When WR drops to 0–20%, check whether deaths rise, "
            "CS/min collapses, or fight value turns negative.",
            styles["RGNote"],
        ))

        xs = [int(w.get("window_index") or w.get("index") or 0) for w in wins]
        chart_specs = [
            ("CS/min", [float((w.get("avg") or {}).get("cs_per_min", 0.0) or 0.0) for w in wins]),
            ("Deaths", [float((w.get("avg") or {}).get("deaths", 0.0) or 0.0) for w in wins]),
            ("DPM", [float((w.get("avg") or {}).get("dpm", 0.0) or 0.0) for w in wins]),
            ("Vision/min", [float((w.get("avg") or {}).get("vision_per_min", 0.0) or 0.0) for w in wins]),
            ("Objective Damage", [float((w.get("avg") or {}).get("dmg_to_objectives", 0.0) or 0.0) for w in wins]),
        ]
        story.append(Spacer(1, 8))
        story.append(Paragraph("Window Line Charts", styles["RGH2"]))
        for title, ys in chart_specs:
            p = _line_chart(title, xs, ys)
            if not p:
                continue
            story.append(Image(p, width=520, height=190))
            story.append(Spacer(1, 6))
    else:
        story.append(Paragraph("No rolling windows found for focus role.", styles["RGNote"]))

    story.append(PageBreak())

    # -----------------------------
    # Objectives & tempo
    # -----------------------------
    story.append(Paragraph("Objectives & Tempo", styles["RGH1"]))
    obj = a.get("objective_layer", {}) or {}
    team = obj.get("team_objectives_avg", {}) or {}
    enemy = obj.get("enemy_objectives_avg", {}) or {}
    edge = obj.get("objective_edge_avg", {}) or {}
    steals = obj.get("steals", {}) or {}
    earliest = obj.get("earliest", {}) or {}

    # Core objective control (schema-safe)
    obj_rows = [
        ["Metric", "Focus Team", "Enemy Team", "Edge"],
        ["Dragons (avg)", _num(team.get("dragons"), 2), _num(enemy.get("dragons"), 2), _num(edge.get("dragons"), 2)],
        ["Barons (avg)", _num(team.get("barons"), 2), _num(enemy.get("barons"), 2), _num(edge.get("barons"), 2)],
        ["Objective steals (avg)", _num(steals.get("avg"), 3), "—", "—"],
        ["Steal rate (games)", _pct(steals.get("games_with_steal_rate"), 1), "—", "—"],
        ["Steals w/out smite (avg)", _num(steals.get("without_smite_avg"), 3), "—", "—"],
    ]

    timing_rows = [
        ["Timing (median)", "Value"],
        ["Earliest dragon (p50)", f"{_num((earliest.get('earliest_dragon_seconds_p50', None) or 0)/60.0, 1)} min" if earliest.get('earliest_dragon_seconds_p50') is not None else "—"],
        ["Earliest baron (p50)", f"{_num((earliest.get('earliest_baron_seconds_p50', None) or 0)/60.0, 1)} min" if earliest.get('earliest_baron_seconds_p50') is not None else "—"],
    ]

    story.append(KeepTogether([
        Paragraph("Objective control overview", styles["RGH2"]),
        _mk_table(["Metric", "Focus", "Enemy", "Edge"], obj_rows[1:], font_size=8.2, col_widths=[140, 110, 110, 70]),
        Spacer(1, 6),
        _mk_table(["Timing", "Value"], timing_rows[1:], font_size=8.2, col_widths=[170, 140]),
    ]))

    # Early tempo (what your first 10 minutes usually look like)
    et = a.get("early_game_tempo", {}) or {}
    et_avg = et.get("avg", {}) or {}
    et_rows = []
    for k, label in [
        ("first_turret_takedown_rate", "First turret takedown rate"),
        ("initial_crab_count", "Scuttle crabs (avg)"),
        ("jungle_cs_before_10", "Jungle CS before 10"),
        ("lane_minions_first_10", "Lane minions first 10"),
        ("solo_kills", "Solo kills (avg)"),
    ]:
        if k in et_avg:
            v = et_avg.get(k)
            et_rows.append([label, _pct(v, 1) if "rate" in k else _num(v, 2)])

    if et_rows:
        story.append(Spacer(1, 8))
        story.append(Paragraph("Early tempo signals", styles["RGH2"]))
        story.append(_mk_table(["Signal", "Avg"], et_rows, font_size=8.2, col_widths=[210, 100]))

    story.extend(_bullets([
        "Interpretation: objective edges explain many games even when kills are close.",
        "Cross-check this section with encounter worth: good junglers convert skirmish wins into dragons/barons or deny theirs.",
    ], styles))

    story.append(PageBreak())

    # -----------------------------
    # Fights & encounter value
    # -----------------------------
    story.append(Paragraph("Fights & Encounter Value", styles["RGH1"]))
    fpq = a.get("fight_presence_quality", {}) or {}
    totals = (fpq.get("totals", {}) or {})

    # 1) Volume + participation snapshot
    story.append(Paragraph("Volume & Participation", styles["RGH2"]))
    vol_rows = []
    clusters_by_type = (totals.get("clusters_by_type") or {})
    participated_by_type = (totals.get("participated_by_type") or {})
    for t in ["teamfight", "fight", "gank", "pick"]:
        clusters = int(clusters_by_type.get(t, 0))
        part = int(participated_by_type.get(t, 0))
        pr = (part / clusters) if clusters else 0.0
        vol_rows.append([t, str(clusters), str(part), _pct(pr)])
    story.append(_mk_table(["Encounter Type", "Total", "Participated", "Participation"], vol_rows, font_size=8.4,
                           col_widths=[110, 60, 80, 90]))

    story.append(Spacer(1, 6))
    meta_rows = [
        ["Avg encounter clusters / game", _num(fpq.get("avg_clusters_per_game", 0.0), 2)],
        ["Teamfight participation (avg)", _pct(fpq.get("participation_rate_teamfights_avg", 0.0))],
        ["All-fight participation (avg)", _pct(fpq.get("participation_rate_fights_avg", 0.0))],
        ["Late to fights (avg)", _pct(fpq.get("late_arrival_rate_fights_avg", 0.0))],
        ["Late to teamfights (avg)", _pct(fpq.get("late_arrival_rate_teamfights_avg", 0.0))],
    ]
    story.append(_mk_table(["Metric", "Value"], meta_rows, font_size=8.2, col_widths=[260, 90]))

    # 2) "Worth it" derived from per-game encounter tags (if present)
    story.append(Spacer(1, 6))
    story.append(Paragraph("Encounter Value (Worth It)", styles["RGH2"]))
    pgt = a.get("per_game_tags", []) or []
    worth_counts = {"worth_it": 0, "not_worth_it": 0, "neutral": 0}
    net_vals: List[float] = []
    for g in pgt:
        for enc in (g.get("encounters") or []):
            tags = set(enc.get("tags") or [])
            if "worth_it" in tags or "high_value" in tags:
                worth_counts["worth_it"] += 1
            elif "not_worth_it" in tags or "low_value" in tags:
                worth_counts["not_worth_it"] += 1
            else:
                worth_counts["neutral"] += 1
            try:
                net_vals.append(float(enc.get("net_worth_focus_team", 0.0) or 0.0))
            except Exception:
                pass
    tot = sum(worth_counts.values())
    if tot:
        w_rows = [
            ["Worth it", str(worth_counts["worth_it"]), _pct(worth_counts["worth_it"] / tot)],
            ["Not worth it", str(worth_counts["not_worth_it"]), _pct(worth_counts["not_worth_it"] / tot)],
            ["Neutral", str(worth_counts["neutral"]), _pct(worth_counts["neutral"] / tot)],
            ["Avg net worth (focus team)", _num(sum(net_vals)/len(net_vals) if net_vals else 0.0, 3), ""],
        ]
        story.append(_mk_table(["Bucket", "Encounters", "Rate"], w_rows, font_size=8.2, col_widths=[140, 90, 90]))
    else:
        story.append(Paragraph("No per-game encounter tags found for worth analysis.", styles["RGNote"]))

    story.extend(_bullets([
        "Use this section to spot two patterns: (1) fighting too often when you can't convert, and (2) arriving late to the few fights that matter.",
        "If 'Not worth it' is high, default to spending gold + resetting vision before forcing contested objectives.",
    ], styles))

    story.append(PageBreak())

    # -----------------------------
    # Matchups & synergy
    # -----------------------------
    story.append(Paragraph("Matchups & Synergy", styles["RGH1"]))
    mas = a.get("matchups_and_synergy", {}) or {}
    # Enemy jungler matchups (analyzer emits `enemy_junglers`).
    mj = mas.get("enemy_junglers", mas.get("enemy_jungle_matchups")) or []
    if isinstance(mj, list) and mj:
        rows = []
        for m in mj[:20]:
            rows.append([
                str(m.get("champion", m.get("enemy_champion", ""))),
                str(int(m.get("games", 0))),
                _pct(m.get("winrate", 0.0)),
            ])
        story.append(Paragraph("Enemy Jungler Matchups", styles["RGH2"]))
        story.append(_mk_table(["Enemy JG", "Games", "WR"], rows, font_size=8.4))

    sy = mas.get("ally_synergy_by_role") or {}
    if isinstance(sy, dict) and sy:
        story.append(Spacer(1, 6))
        story.append(Paragraph("Ally Synergy (top pairs)", styles["RGH2"]))
        rows = []
        for role, lst in sy.items():
            if not isinstance(lst, list):
                continue
            for e in lst[:5]:
                rows.append([role, str(e.get("champion", e.get("ally_champion", ""))), str(int(e.get("games", 0))), _pct(e.get("winrate", 0.0))])
        if rows:
            story.append(_mk_table(["Ally Role", "Champion", "Games", "WR"], rows, font_size=8.2))

    story.append(PageBreak())

    # -----------------------------
    # Match-by-match walkthrough
    # -----------------------------
    story.append(Paragraph("Match-by-Match Walkthrough", styles["RGH1"]))
    story.append(Paragraph(
        "Each match includes: game tags, the most impactful encounters (by net worth), and a short narrative of why the game swung.",
        styles["RGNote"],
    ))
    story.append(Spacer(1, 4))

    per = _match_walkthrough_blocks(a)
    if not per and processed_data:
        # Fallback: basic match list from processed_data when tagging layer isn't present.
        # processed_data can be a list (matches) or a dict keyed by match_id.
        matches_any = processed_data.get("matches") or processed_data.get("games")
        if matches_any is None and isinstance(processed_data, dict):
            matches_any = list(processed_data.values())

        if isinstance(matches_any, list) and matches_any:
            per = []
            for m in matches_any:
                if not isinstance(m, dict):
                    continue
                meta = m.get("metadata", {}) if isinstance(m.get("metadata", {}), dict) else {}
                match_id = m.get("match_id") or m.get("matchId") or meta.get("matchId") or meta.get("match_id")
                dur_s = m.get("duration_s") or m.get("gameDuration") or m.get("gameDurationS") or 0

                focus = m.get("focus", {}) if isinstance(m.get("focus"), dict) else {}
                champ = focus.get("champion") or focus.get("championName") or m.get("champion") or m.get("championName")
                role = focus.get("role") or focus.get("team_position") or m.get("role") or m.get("team_position")
                win = focus.get("win") if "win" in focus else m.get("win")

                per.append({
                    "match_id": match_id,
                    "duration_min": float(dur_s) / 60.0 if dur_s else None,
                    "champion": champ,
                    "role": role,
                    "win": bool(win) if win is not None else False,
                    "tags": [],
                    "tag_details": {"note": "Tagging/encounters not present in artifacts.json for this run."},
                    "encounters": [],
                })
    if not per:
        story.append(Paragraph(
            "No per-match tags/encounters were found in artifacts.json. To enable full match walkthroughs, rerun analyze with tagging enabled. ",
            styles["RGNote"],
        ))
        story.append(PageBreak())

    # Key games index: highlight the most informative matches so the reader can jump there first.
    if per:
        scored = []
        for idx, g in enumerate(per, start=1):
            scored.append((idx, _game_importance(g), g))
        scored.sort(key=lambda t: (-t[1], t[0]))
        key_rows = []
        for idx, score, g in scored[:12]:
            champ = str(g.get("champion", ""))
            role = str(g.get("role", ""))
            win = "WIN" if bool(g.get("win", False)) else "LOSS"
            tags = ", ".join((g.get("tags", []) or [])[:4])
            key_rows.append([str(idx), win, f"{champ} ({role})", _num(score, 1), tags or "—"])
        story.append(KeepTogether([
            Paragraph("Key Games to Review First", styles["RGH2"]),
            _mk_table(["#", "Result", "Champion", "Importance", "Tags"], key_rows, font_size=8.0, col_widths=[26, 48, 150, 62, 220]),
            Paragraph("Importance is a heuristic: throws/comebacks, objective swings, and high-value encounters are prioritized.", styles["RGNote"]),
        ]))
        story.append(PageBreak())

    # (Walkthrough follows.)
    for i, g in enumerate(per, start=1):
        importance = _game_importance(g)
        is_key = importance >= 4.0
        champ = g.get("champion", "")
        mid = g.get("match_id", "")
        win = bool(g.get("win", False))
        dur = g.get("duration_min", None)
        tags = g.get("tags", []) or []
        role = g.get("role", "")
        tag_details = g.get("tag_details", {}) or {}

        header = f"Match {i}/{len(per)} — {'WIN' if win else 'LOSS'} — {champ} ({role})"
        story.append(Paragraph(header, styles["RGH1"]))
        story.append(Paragraph(f"<b>Match ID:</b> {mid}  |  <b>Duration:</b> {_num(dur,1)} min", styles["RGNote"]))
        story.append(Paragraph(f"<b>Importance:</b> {_num(importance,1)} ({'key game' if is_key else 'routine'})", styles["RGNote"]))
        story.append(Paragraph(f"<b>Game tags:</b> {', '.join(tags) if tags else 'None'}", styles["RGNote"]))

        # Match overview (team totals + participant panel). Requires processed_data.
        if processed_data and isinstance(processed_data, dict) and mid in processed_data:
            try:
                info = processed_data[mid].get("match_info", {})
                info = info.get("info", info.get("match_info", {})) if isinstance(info, dict) else {}
                participants = info.get("participants", []) if isinstance(info.get("participants"), list) else []
                # Team totals
                team_totals = {100: {"kills": 0, "gold": 0}, 200: {"kills": 0, "gold": 0}}
                for p in participants:
                    tid = int(p.get("teamId", 0) or 0)
                    if tid in team_totals:
                        team_totals[tid]["kills"] += int(p.get("kills", 0) or 0)
                        team_totals[tid]["gold"] += int(p.get("goldEarned", 0) or 0)

                story.append(Spacer(1, 4))
                story.append(Paragraph("Match Overview", styles["RGH2"]))
                story.append(_mk_table(
                    ["Team", "Kills", "Gold"],
                    [
                        ["Blue", str(team_totals[100]["kills"]), str(team_totals[100]["gold"])],
                        ["Red", str(team_totals[200]["kills"]), str(team_totals[200]["gold"])],
                    ],
                    font_size=8.2,
                    col_widths=[60, 60, 90],
                ))

                # Impact scoring within the match (0-100)
                def _impact(p: dict) -> float:
                    # Normalized vs match max
                    metrics = {
                        "dmg": float(p.get("totalDamageDealtToChampions", 0) or 0),
                        "gold": float(p.get("goldEarned", 0) or 0),
                        "obj": float(p.get("damageDealtToObjectives", 0) or 0),
                        "vision": float(p.get("visionScore", 0) or 0),
                    }
                    tid = int(p.get("teamId", 0) or 0)
                    team_kills = team_totals.get(tid, {}).get("kills", 0) or 0
                    kp = 0.0
                    if team_kills > 0:
                        kp = (float(p.get("kills", 0) or 0) + float(p.get("assists", 0) or 0)) / float(team_kills)
                    metrics["kp"] = kp

                    # Compute match maxes lazily
                    return metrics  # placeholder

                # Precompute maxes
                max_dmg = max([float(p.get("totalDamageDealtToChampions", 0) or 0) for p in participants] + [1.0])
                max_gold = max([float(p.get("goldEarned", 0) or 0) for p in participants] + [1.0])
                max_obj = max([float(p.get("damageDealtToObjectives", 0) or 0) for p in participants] + [1.0])
                max_vision = max([float(p.get("visionScore", 0) or 0) for p in participants] + [1.0])
                # KP max is 1.0 by definition

                def impact_score(p: dict) -> int:
                    tid = int(p.get("teamId", 0) or 0)
                    team_kills = team_totals.get(tid, {}).get("kills", 0) or 0
                    kp = ((float(p.get("kills", 0) or 0) + float(p.get("assists", 0) or 0)) / float(team_kills)) if team_kills > 0 else 0.0
                    dmg = float(p.get("totalDamageDealtToChampions", 0) or 0) / max_dmg
                    gold = float(p.get("goldEarned", 0) or 0) / max_gold
                    obj = float(p.get("damageDealtToObjectives", 0) or 0) / max_obj
                    vis = float(p.get("visionScore", 0) or 0) / max_vision
                    score = (0.35 * dmg) + (0.25 * gold) + (0.20 * kp) + (0.10 * obj) + (0.10 * vis)
                    return int(max(0, min(100, round(score * 100))))

                # Participant score panel
                rows = []
                # Sort by team then by role for readability
                role_order = {"TOP": 0, "JUNGLE": 1, "MIDDLE": 2, "BOTTOM": 3, "UTILITY": 4, "": 9, None: 9}
                def _rk(p):
                    return (int(p.get("teamId", 0) or 0), role_order.get(p.get("teamPosition"), 9), str(p.get("summonerName", "")))
                for p in sorted(participants, key=_rk):
                    team = "Blue" if int(p.get("teamId", 0) or 0) == 100 else "Red"
                    k = int(p.get("kills", 0) or 0)
                    d = int(p.get("deaths", 0) or 0)
                    a_ = int(p.get("assists", 0) or 0)
                    rows.append([
                        team,
                        str(p.get("summonerName", ""))[:16],
                        str(p.get("championName", "")),
                        str(p.get("teamPosition", "")),
                        f"{k}/{d}/{a_}",
                        str(int(p.get("totalMinionsKilled", 0) or 0) + int(p.get("neutralMinionsKilled", 0) or 0)),
                        str(int(p.get("goldEarned", 0) or 0)),
                        str(int(p.get("totalDamageDealtToChampions", 0) or 0)),
                        str(int(p.get("visionScore", 0) or 0)),
                        str(impact_score(p)),
                    ])

                story.append(_mk_table(
                    ["Team", "Player", "Champ", "Role", "K/D/A", "CS", "Gold", "Dmg", "Vision", "Impact"],
                    rows,
                    font_size=7.1,
                    col_widths=[36, 72, 54, 44, 48, 34, 44, 46, 44, 44],
                ))
            except Exception:
                pass

        # quick game-level evidence (keep routine games compact)
        ev = (tag_details.get("evidence") or {})
        if isinstance(ev, dict) and ev:
            ev_lines = []
            limit = 4 if is_key else 2
            for k, v in list(ev.items())[:limit]:
                if isinstance(v, list):
                    ev_lines.append(f"{k}: {v[0]}")
                else:
                    ev_lines.append(f"{k}: {v}")
            story.extend(_bullets(ev_lines, styles))

        # Encounters
        encounters = g.get("encounters", []) or []
        hi = _encounter_highlights(encounters, top_k=6 if is_key else 2)
        if hi:
            rows = []
            for e in hi:
                start_min = (e.get("tag_details") or {}).get("start_min", None)
                etags = e.get("tags", []) or []
                rows.append([
                    _num(start_min, 2),
                    "+" + str(int(e.get("kills_focus_team", 0))) + "/-" + str(int(e.get("kills_enemy_team", 0))),
                    _num(e.get("net_worth_focus_team", 0.0), 2),
                    ", ".join(etags)[:90],
                ])
            story.append(Paragraph("Most impactful encounters", styles["RGH2"]))
            story.append(_mk_table(["Start(min)", "Kills(F/E)", "NetWorth", "Tags"], rows, font_size=7.9, col_widths=[60, 70, 60, 335]))
        else:
            story.append(Paragraph("No encounter data present for this match.", styles["RGNote"]))

        # Narrative: why the game ended this way (objective edges + worth tag tendencies)
        bullets = []
        if "dragon_edge" in tag_details:
            bullets.append(f"Dragon edge (focus − enemy): {_num(tag_details.get('dragon_edge'),0)}")
        if "baron_edge" in tag_details:
            bullets.append(f"Baron edge (focus − enemy): {_num(tag_details.get('baron_edge'),0)}")
        if "kills_per_min" in tag_details:
            bullets.append(f"Kill pace: {_num(tag_details.get('kills_per_min'),3)}/min")
        # Encounter worth summary for the match
        worth_it = 0
        not_worth = 0
        for e in encounters:
            et = e.get("tags", []) or []
            if "worth_it" in et:
                worth_it += 1
            if "not_worth_it" in et:
                not_worth += 1
        if encounters:
            bullets.append(f"Encounter value mix: worth_it={worth_it}, not_worth_it={not_worth}, total={len(encounters)}")
        # Routine matches: keep this ultra-compact.
        story.extend(_bullets(bullets[: (6 if is_key else 3)], styles))

        story.append(PageBreak())

    # -----------------------------
    # Coaching plan
    # -----------------------------
    story.append(Paragraph("Coaching Plan", styles["RGH1"]))
    story.append(Paragraph(
        "This plan turns your report card + tags into a small set of repeatable rules. "
        "The goal is fewer 'thinking moments' in-game and more default behaviors.",
        styles["RGNote"],
    ))

    # Priority levers from report card (lowest two categories)
    card_rows = [(r[0], float(r[1])) for r in card["rows"] if r and len(r) >= 2]
    card_rows.sort(key=lambda kv: kv[1])
    priorities = [kv[0] for kv in card_rows[:2]]
    story.extend(_bullets([
        f"Top priorities (lowest categories): {', '.join(priorities) if priorities else 'N/A'}",
        "Rule 1 — Fight for an objective, not for dopamine: if no objective is up soon, treat fights as 'avoid unless free'.",
        "Rule 2 — Convert every won skirmish into something: dragon, herald, tower plates, enemy camps, deep vision.",
        "Rule 3 — When you lose two games in a row, switch to your highest mastery champion for 2 games before experimenting again.",
    ], styles))

    # Player tag driven coaching bullets
    tags = a.get("focus_player_tags", []) or []
    tag_names = [str(t.get("tag")) for t in tags if isinstance(t, dict) and t.get("tag")]
    coaching = []
    if "high_gold_low_impact" in tag_names:
        coaching.append("Gold→impact: prioritize fights where you can hit champions AND then take an objective. Avoid farming patterns that delay your first strong spike.")
    if "late_to_fights" in tag_names:
        coaching.append("Fight timing: start rotating 20–25 seconds earlier to objectives. Being early creates picks; being late creates losses.")
    if "throws_leads_frequently" in tag_names:
        coaching.append("Lead protection: when ahead, trade tempo for safety—clear vision, take guaranteed objectives, avoid coinflip river fights.")
    if "vision_deficient" in tag_names or "vision_ignored" in tag_names:
        coaching.append("Vision: treat control wards as an objective tool. Buy one before every dragon/baron window and place it with your team.")
    if coaching:
        story.append(Paragraph("Tag-driven coaching notes", styles["RGH2"]))
        story.extend(_bullets(coaching[:10], styles))

    story.append(PageBreak())

    # -----------------------------
    # Appendix
    # -----------------------------
    story.append(Paragraph("Appendix", styles["RGH1"]))
    lm = a.get("legend_meta", {}) or {}
    story.append(Paragraph(f"Items mapped: {lm.get('items_loaded',0)} | Runes mapped: {lm.get('runes_loaded',0)}", styles["RGNote"]))
    notes = a.get("notes", {}) or {}
    if isinstance(notes, dict):
        for k in sorted(notes.keys()):
            story.append(Paragraph(f"<b>{k}:</b> {notes[k]}", styles["RGNote"]))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        "Definitions: 'NetWorth' in encounters is a weighted trade model: kills gained vs objectives conceded within the encounter window. "
        "Tune the weights in settings.json to match your philosophy (e.g., dragons more valuable than kills).",
        styles["RGNote"],
    ))

    doc.build(story)
