from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from reportlab.platypus import Spacer, PageBreak

from .data_loader import Inputs
from .pdf_builder import doc, build_styles
from .metrics import build_game_rows, build_window_series
from .charts import build_trend_charts
from .sections import (
    add_overview,
    add_report_card,
    add_identity_tags,
    add_build_openers,
    add_items_overview,
    add_trends,
    add_legend_appendix,
)

def generate_pdf_report(inputs: Inputs, out_path: str, window_size: int = 10) -> str:
    styles = build_styles()
    story = []

    # Meta
    meta: Dict[str, Any] = {
        "focus_player": inputs.focus_player,
        "games": _infer_game_count(inputs),
        "time_range": _infer_time_range(inputs),
    }
    add_overview(story, styles, meta)

    # Report card + identity tags + builds
    add_report_card(story, styles, inputs.processed_report)
    add_identity_tags(story, styles, inputs.processed_report)
    add_build_openers(story, styles, inputs.processed_report)
    add_items_overview(story, styles, inputs.processed_report)

    # Trends (charts from processed_data)
    rows = build_game_rows(inputs.processed_data, inputs.focus_player)
    if rows:
        series = build_window_series(rows, window_size=window_size)
        with tempfile.TemporaryDirectory() as td:
            chart_dir = Path(td) / "charts"
            chart_paths = build_trend_charts(series, chart_dir)
            # convert to str paths
            add_trends(story, styles, {k: str(v) for k, v in chart_paths.items()})
    else:
        story.append(PageBreak())
        story.append(Spacer(1, 12))
        story.append(Spacer(1, 12))

    add_legend_appendix(story, styles, inputs.legend_text)

    d = doc(out_path)
    d.build(story)
    return out_path

def _infer_game_count(inputs: Inputs) -> Optional[int]:
    for path in [
        ("meta","games"),
        ("meta","game_count"),
        ("summary","games"),
        ("summary","n_games"),
        ("games_analyzed",),
    ]:
        v = _safe(inputs.processed_report, *path)
        if isinstance(v, int):
            return v
        if isinstance(v, float):
            return int(v)
    # fallback from processed_data matches length
    matches = _safe(inputs.processed_data, "matches")
    if isinstance(matches, list):
        return len(matches)
    matches = _safe(inputs.processed_data, "games")
    if isinstance(matches, list):
        return len(matches)
    return None

def _infer_time_range(inputs: Inputs) -> Optional[str]:
    for path in [
        ("meta","time_range"),
        ("meta","date_range"),
        ("summary","time_range"),
    ]:
        v = _safe(inputs.processed_report, *path)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None

def _safe(d: Any, *path: Any):
    cur = d
    for p in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
        if cur is None:
            return None
    return cur
