from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional

import matplotlib.pyplot as plt

def _clean(vals: List[Optional[float]]) -> List[float]:
    out = []
    for v in vals:
        if v is None:
            out.append(float("nan"))
        else:
            out.append(float(v))
    return out

def line_chart(series: List[Optional[float]], title: str, x_label: str, y_label: str, out_path: Path):
    x = list(range(1, len(series) + 1))
    y = _clean(series)

    fig = plt.figure(figsize=(7.2, 3.2), dpi=160)
    ax = fig.add_subplot(111)
    ax.plot(x, y, marker="o", linewidth=2)
    ax.set_title(title)
    ax.set_xlabel(x_label)
    ax.set_ylabel(y_label)
    ax.grid(True, alpha=0.25)

    # Make NaNs not ruin y-limits
    finite = [v for v in y if not (isinstance(v, float) and math.isnan(v))]
    if finite:
        mn, mx = min(finite), max(finite)
        pad = (mx - mn) * 0.12 if mx != mn else (abs(mx) * 0.12 + 1.0)
        ax.set_ylim(mn - pad, mx + pad)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)

def build_trend_charts(window_series: Dict[str, List[Optional[float]]], out_dir: Path) -> Dict[str, Path]:
    """Returns mapping metric -> png path."""
    out: Dict[str, Path] = {}

    def save(key: str, title: str, y: str):
        p = out_dir / f"trend_{key}.png"
        line_chart(window_series.get(key, []), title=title, x_label="Game window (10 games)", y_label=y, out_path=p)
        out[key] = p

    save("cs", "CS per game (windowed avg)", "CS")
    save("kills", "Kills per game (windowed avg)", "Kills")
    save("deaths", "Deaths per game (windowed avg)", "Deaths")
    save("assists", "Assists per game (windowed avg)", "Assists")
    save("kda", "KDA (windowed avg)", "KDA")
    save("damage", "Damage to champions (windowed avg)", "Damage")
    save("gold", "Gold earned (windowed avg)", "Gold")
    save("vision", "Vision score (windowed avg)", "Vision")
    save("obj_damage", "Objective damage (windowed avg)", "Objective dmg")
    save("winrate", "Winrate (windowed)", "Winrate")

    return out
