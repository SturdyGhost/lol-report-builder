from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from reportlab.platypus import Paragraph, Spacer, PageBreak
from reportlab.lib.units import inch

from .utils import first_present, fmt_num, fmt_pct, wrap
from .grading import score_to_grade, confidence_language
from .pdf_builder import styled_table, add_image

def section_title(story, styles, title: str):
    story.append(Paragraph(title, styles["H2"]))
    story.append(Spacer(1, 0.08*inch))

def add_kpi_grid(story, styles, kpis: List[Tuple[str, str]]):
    data = [["Metric", "Value"]] + [[k, v] for k, v in kpis]
    story.append(styled_table(data, col_widths=[2.2*inch, 4.2*inch]))
    story.append(Spacer(1, 0.12*inch))

def add_overview(story, styles, meta: Dict[str, Any]):
    story.append(Paragraph("Player Report", styles["H1"]))
    focus = meta.get("focus_player") or "—"
    sample = meta.get("games") or "—"
    story.append(Paragraph(f"<b>Focus:</b> {focus} &nbsp;&nbsp; <b>Games analyzed:</b> {sample}", styles["KPI"]))
    if meta.get("time_range"):
        story.append(Paragraph(f"<b>Time range:</b> {meta['time_range']}", styles["Small"]))
    story.append(Spacer(1, 0.18*inch))

def add_report_card(story, styles, processed_report: Dict[str, Any]):
    section_title(story, styles, "Report Card (Expanded)")
    # Expect either a list of categories, or map
    card = first_present(processed_report, [
        ("report_card",),
        ("reportCard",),
        ("scorecard",),
    ], default=None)

    categories: List[Dict[str, Any]] = []

    if isinstance(card, list):
        categories = card
    elif isinstance(card, dict):
        # common: {category: {score, notes, confidence, evidence}}
        for k, v in card.items():
            if isinstance(v, dict):
                categories.append({"category": k, **v})
            else:
                categories.append({"category": k, "score": v})

    # If missing, create a sensible placeholder list from known summary scores
    if not categories:
        # fall back to overall score + a few known sub-scores if present
        overall = first_present(processed_report, [("overall_score",), ("overall", "score"), ("summary", "overall_score")], default=None)
        if overall is not None:
            categories.append({"category": "Overall", "score": overall, "confidence": first_present(processed_report, [("overall_confidence",),], default=None)})
        for key, label in [
            ("laning", "Laning / Early Game"),
            ("teamfighting", "Teamfighting"),
            ("objectives", "Objective Focus"),
            ("vision", "Vision / Map Control"),
            ("economy", "Gold & Tempo"),
        ]:
            v = first_present(processed_report, [("scores", key), (key, "score")], default=None)
            if v is not None:
                categories.append({"category": label, "score": v, "confidence": first_present(processed_report, [("scores", key+"_confidence"), (key, "confidence")], default=None)})

    # Expand/normalize to 10-15 categories if possible by splitting composites
    expanded = _expand_categories(categories, processed_report)

    data = [["Category", "Score", "Grade", "Confidence", "What it means (evidence)" ]]

    for c in expanded:
        score = c.get("score")
        score_f = float(score) if isinstance(score, (int, float, str)) and str(score).replace('.','',1).isdigit() else None
        grade, label = score_to_grade(score_f) if score_f is not None else ("—", "Missing")
        conf = c.get("confidence")
        conf_txt = fmt_pct(conf, 0) if isinstance(conf, (int, float)) else "—"
        evidence = c.get("evidence") or c.get("notes") or label
        evidence = wrap(evidence, 110)
        data.append([
            str(c.get("category", "—")),
            fmt_num(score_f, 1) if score_f is not None else "—",
            grade,
            conf_txt,
            evidence
        ])

    story.append(styled_table(data, col_widths=[1.55*inch, 0.75*inch, 0.55*inch, 0.75*inch, 2.8*inch]))
    story.append(Spacer(1, 0.14*inch))

    # Add grading legend
    story.append(Paragraph("<b>Grading anchor:</b> 50 = C (peer average). Higher = outperforming peers; lower = underperforming.", styles["Small"]))
    story.append(Spacer(1, 0.10*inch))

def _expand_categories(categories: List[Dict[str, Any]], processed_report: Dict[str, Any]) -> List[Dict[str, Any]]:
    # If already 10+ categories, keep as is (up to 15, stable order).
    if len(categories) >= 10:
        return categories[:15]

    # Otherwise: enrich from known keys in processed_report (best-effort)
    out = list(categories)

    def add_if(key_paths, name, evidence_paths=None, conf_paths=None):
        score = first_present(processed_report, key_paths, default=None)
        if score is None:
            return
        if any(str(c.get("category")).lower() == name.lower() for c in out):
            return
        item = {"category": name, "score": score}
        if conf_paths:
            item["confidence"] = first_present(processed_report, conf_paths, default=None)
        if evidence_paths:
            item["evidence"] = first_present(processed_report, evidence_paths, default=None)
        out.append(item)

    add_if([( "scores", "objective_damage"), ("objective_damage", "score")], "Objective Damage Contribution",
           evidence_paths=[("objective_damage", "evidence"), ("signals", "objective_damage", "evidence")],
           conf_paths=[("objective_damage", "confidence"), ("signals", "objective_damage", "confidence")])
    add_if([( "scores", "objective_participation"), ("objective_participation", "score")], "Objective Participation Timing")
    add_if([( "scores", "gold_to_damage"), ("gold_to_damage", "score")], "Gold to Damage Conversion")
    add_if([( "scores", "gold_to_objectives"), ("gold_to_objectives", "score")], "Gold to Objective Conversion")
    add_if([( "scores", "fight_selection"), ("fight_selection", "score")], "Fight Selection Quality")
    add_if([( "scores", "fight_impact"), ("fight_impact", "score")], "Fight Win Contribution")
    add_if([( "scores", "map_pressure"), ("map_pressure", "score")], "Map Pressure & Rotations")
    add_if([( "scores", "tempo"), ("tempo", "score")], "Tempo & Resets")
    add_if([( "scores", "snowball"), ("snowball", "score")], "Snowball Conversion")
    add_if([( "scores", "comeback"), ("comeback", "score")], "Comeback Contribution")
    add_if([( "scores", "risk"), ("risk", "score")], "Risk Discipline")
    add_if([( "scores", "build_consistency"), ("build_consistency", "score")], "Build Consistency / Adaptation")
    add_if([( "scores", "vision"), ("vision", "score")], "Vision & Map Control")

    # cap 15
    return out[:15]

def add_identity_tags(story, styles, processed_report: Dict[str, Any]):
    section_title(story, styles, "Player Identity Tags (All)")
    tags = first_present(processed_report, [
        ("identity_tags",),
        ("identityTags",),
        ("player_identity", "tags"),
        ("tags",),
    ], default=[])

    if not isinstance(tags, list) or not tags:
        story.append(Paragraph("No identity tags found in processed_report.json.", styles["Body"]))
        story.append(Spacer(1, 0.12*inch))
        return

    data = [["Tag", "Confidence", "Evidence"]]
    for t in tags:
        if isinstance(t, dict):
            tag = t.get("tag") or t.get("name") or "—"
            conf = t.get("confidence")
            ev = t.get("evidence") or t.get("why") or "—"
        else:
            tag, conf, ev = str(t), None, "—"
        data.append([str(tag), fmt_pct(conf, 0) if isinstance(conf, (int, float)) else "—", wrap(str(ev), 120)])
    story.append(styled_table(data, col_widths=[1.6*inch, 0.9*inch, 3.95*inch]))
    story.append(Spacer(1, 0.12*inch))

def add_build_openers(story, styles, processed_report: Dict[str, Any]):
    section_title(story, styles, "Build Openers (with Winrate)")
    openers = first_present(processed_report, [
        ("build_openers",),
        ("buildOpeners",),
        ("items", "openers"),
        ("openers",),
    ], default=[])

    if not isinstance(openers, list) or not openers:
        story.append(Paragraph("No build opener data found.", styles["Body"]))
        story.append(Spacer(1, 0.12*inch))
        return

    data = [["Opener", "Games", "Winrate", "Notes"]]
    for o in openers:
        if not isinstance(o, dict):
            continue
        items = o.get("items") or o.get("opener") or o.get("build") or []
        if isinstance(items, list):
            opener = " + ".join(map(str, items))
        else:
            opener = str(items)

        games = o.get("games") or o.get("count") or o.get("n") or 0
        wins = o.get("wins") or o.get("win_count") or None
        wr = None
        try:
            if wins is not None and games:
                wr = float(wins) / float(games)
        except Exception:
            wr = o.get("winrate")

        notes = o.get("notes") or o.get("why") or ""
        data.append([opener, fmt_num(games), fmt_pct(wr, 1) if isinstance(wr, (int, float)) else "—", wrap(notes, 110)])
    story.append(styled_table(data, col_widths=[2.8*inch, 0.7*inch, 0.8*inch, 2.15*inch]))
    story.append(Spacer(1, 0.12*inch))

def add_items_overview(story, styles, processed_report: Dict[str, Any]):
    section_title(story, styles, "All Items Purchased (Frequency)")
    items = first_present(processed_report, [
        ("items",),
        ("item_stats",),
        ("builds", "items"),
    ], default=None)

    # Many schemas: items -> {itemName: {games,wins,delta}} OR list
    rows: List[Dict[str, Any]] = []
    if isinstance(items, list):
        rows = [x for x in items if isinstance(x, dict)]
    elif isinstance(items, dict):
        # If it contains openers, skip that key
        for k, v in items.items():
            if k in ("openers", "build_openers"):
                continue
            if isinstance(v, dict):
                rows.append({"item": k, **v})
            else:
                rows.append({"item": k, "games": v})

    if not rows:
        story.append(Paragraph("No item frequency data found.", styles["Body"]))
        story.append(Spacer(1, 0.12*inch))
        return

    # sort by games desc
    def games_of(r): 
        g = r.get("games") or r.get("count") or r.get("n") or 0
        try: return float(g)
        except: return 0.0
    rows.sort(key=games_of, reverse=True)

    data = [["Item", "Games", "Winrate", "Win signal"]]
    for r in rows[:60]:
        item = r.get("item") or r.get("name") or "—"
        games = r.get("games") or r.get("count") or r.get("n") or 0
        wins = r.get("wins") or r.get("win_count") or None
        wr = r.get("winrate")
        try:
            if wins is not None and games:
                wr = float(wins)/float(games)
        except Exception:
            pass
        signal = r.get("win_signal") or r.get("delta_winrate") or r.get("lift") or r.get("impact") or ""
        data.append([str(item), fmt_num(games), fmt_pct(wr, 1) if isinstance(wr, (int, float)) else "—", str(signal) if signal != "" else "—"])

    story.append(styled_table(data, col_widths=[2.65*inch, 0.7*inch, 0.85*inch, 2.25*inch]))
    story.append(Spacer(1, 0.12*inch))
    story.append(Paragraph("Showing top 60 by frequency.", styles["Small"]))
    story.append(Spacer(1, 0.12*inch))

def add_trends(story, styles, chart_paths: Dict[str, str]):
    section_title(story, styles, "Trends Over Time (10-game windows)")
    story.append(Paragraph("These line charts show windowed averages so you can see directionality instead of game-to-game noise.", styles["Body"]))
    story.append(Spacer(1, 0.08*inch))

    order = ["winrate","cs","kills","deaths","assists","kda","damage","gold","vision","obj_damage"]
    for k in order:
        p = chart_paths.get(k)
        if not p:
            continue
        story.append(add_image(str(p), width=6.6*inch))
        story.append(Spacer(1, 0.14*inch))

def add_legend_appendix(story, styles, legend_text: str):
    if not legend_text.strip():
        return
    story.append(PageBreak())
    section_title(story, styles, "Legend")
    story.append(Paragraph("Mappings used to expand abbreviations and compact fields.", styles["Body"]))
    story.append(Spacer(1, 0.08*inch))
    story.append(Paragraph("<pre>" + legend_text.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;") + "</pre>", styles["Small"]))
