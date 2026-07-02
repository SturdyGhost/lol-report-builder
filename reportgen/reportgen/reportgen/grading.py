from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

@dataclass(frozen=True)
class GradeBand:
    lo: float
    hi: float
    grade: str
    label: str

# Anchor: 50 -> C (true average)
BANDS: List[GradeBand] = [
    GradeBand(85, 100, "A+", "Extremely rare dominance"),
    GradeBand(75, 84.999, "A",  "Clear outperformance vs peers"),
    GradeBand(65, 74.999, "A-", "Strong advantage; reliably above average"),

    GradeBand(60, 64.999, "B+", "Noticeable edge"),
    GradeBand(55, 59.999, "B",  "Solidly above average"),
    GradeBand(52, 54.999, "B-", "Slight but real advantage"),

    GradeBand(48, 51.999, "C+", "Near average, leaning positive"),
    GradeBand(45, 47.999, "C",  "True average"),
    GradeBand(42, 44.999, "C-", "Slightly below average"),

    GradeBand(38, 41.999, "D+", "Consistent weakness"),
    GradeBand(32, 37.999, "D",  "Clear deficiency"),
    GradeBand(25, 31.999, "D-", "Actively hurting outcomes"),

    GradeBand(float("-inf"), 24.999, "F", "Systemic problem / role misuse"),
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
