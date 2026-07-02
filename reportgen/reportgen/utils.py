from __future__ import annotations

import math
import re
from typing import Any, Iterable, List, Sequence, Tuple

def safe_get(d: Any, *path: Any, default=None):
    """Safe nested getter. Supports dict keys and list indices."""
    cur = d
    for p in path:
        try:
            if isinstance(p, int):
                cur = cur[p]
            else:
                cur = cur.get(p)
        except Exception:
            return default
        if cur is None:
            return default
    return cur

def first_present(d: Any, paths: Sequence[Tuple[Any, ...]], default=None):
    for path in paths:
        v = safe_get(d, *path, default=None)
        if v is not None:
            return v
    return default

def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))

def fmt_pct(x: float, digits: int = 1) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return f"{x*100:.{digits}f}%"

def fmt_num(x: Any, digits: int = 0) -> str:
    try:
        if x is None:
            return "—"
        if isinstance(x, str):
            if re.fullmatch(r"-?\d+(\.\d+)?", x.strip()):
                x = float(x)
            else:
                return x
        if isinstance(x, (int, float)):
            if digits == 0:
                return f"{x:,.0f}"
            return f"{x:,.{digits}f}"
        return str(x)
    except Exception:
        return "—"

def wrap(text: str, width: int = 95) -> str:
    if not text:
        return ""
    lines = []
    for para in str(text).splitlines():
        para = re.sub(r"\s+", " ", para).strip()
        if not para:
            lines.append("")
            continue
        words = para.split(" ")
        cur = ""
        for w in words:
            if len(cur) + len(w) + 1 <= width:
                cur = (cur + " " + w).strip()
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return "\n".join(lines)

def uniq_keep_order(items: Iterable[Any]) -> List[Any]:
    seen = set()
    out: List[Any] = []
    for it in items:
        if it in seen:
            continue
        seen.add(it)
        out.append(it)
    return out
