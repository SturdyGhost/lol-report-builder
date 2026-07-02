from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

@dataclass(frozen=True)
class GradeBand:
    lo: float
    hi: float
    grade: str
    label: str

"""Letter grading for 0–100 role-relative scores.

Design intent:
  - 50 is the true average (C).
  - Above 50 should climb quickly because it's outperforming your *direct role opponent*.
  - Below 50 should fall with similar symmetry.
"""

# Anchor: 50 -> C (true average)
BANDS: List[GradeBand] = [
    GradeBand(85, 100, "A+", "Extremely rare dominance"),
    GradeBand(75, 84.999, "A",  "Clear outperformance vs role opponent"),
    GradeBand(68, 74.999, "A-", "Strong advantage; reliably above average"),

    GradeBand(62, 67.999, "B+", "Noticeable edge"),
    GradeBand(56, 61.999, "B",  "Solidly above average"),
    GradeBand(53, 55.999, "B-", "Slight but real advantage"),

    GradeBand(51, 52.999, "C+", "Near average, leaning positive"),
    GradeBand(49, 50.999, "C",  "True average"),
    GradeBand(47, 48.999, "C-", "Slightly below average"),

    GradeBand(43, 46.999, "D+", "Consistent weakness"),
    GradeBand(37, 42.999, "D",  "Clear deficiency"),
    GradeBand(30, 36.999, "D-", "Actively hurting outcomes"),

    GradeBand(float("-inf"), 29.999, "F", "Systemic problem / role misuse"),
]

def score_to_grade(score: float) -> Tuple[str, str]:
    """Returns (grade, label)."""
    if score is None:
        return ("—", "Missing")
    for b in BANDS:
        if b.lo <= score <= b.hi:
            return (b.grade, b.label)
    return ("—", "Out of range")

def confidence_language(conf: float) -> str:
    if conf is None:
        return "Confidence: —"
    if conf >= 0.90:
        return "Confidence: Very high"
    if conf >= 0.75:
        return "Confidence: High"
    if conf >= 0.60:
        return "Confidence: Moderate"
    return "Confidence: Low"
