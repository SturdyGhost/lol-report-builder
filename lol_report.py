#!/usr/bin/env python3
"""
lol_report.py  –  Single-file HTML report generator for LoL player data.
Usage:
    python lol_report.py --artifacts reportgen/artifacts.json \
                         --data reportgen/WhiteCustard_processed_data.json \
                         --legend legend_items.json \
                         --rune-legend legend_runes.json \
                         --out Reports/WhiteCustard.html
"""
from __future__ import annotations
import argparse, base64, io, json, math, os, sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

# ─── helpers ──────────────────────────────────────────────────────────────────

def _g(d, *path, default=None):
    cur = d
    for k in path:
        if not isinstance(cur, dict): return default
        cur = cur.get(k)
        if cur is None: return default
    return cur

def _pct(x, dec=1):
    try: return f"{float(x)*100:.{dec}f}%"
    except: return "—"

def _num(x, dec=1):
    if x is None: return "—"
    try:
        f = float(x)
        if math.isnan(f): return "—"
        return str(int(round(f))) if dec == 0 else f"{f:.{dec}f}"
    except: return "—"

def _delta(val, base, dec=1, pct=False):
    try:
        d = float(val) - float(base)
        sign = "+" if d >= 0 else ""
        if pct:
            return f"{sign}{d*100:.{dec}f}%"
        return f"{sign}{d:.{dec}f}"
    except: return "—"

def _grade(score):
    if score is None: return ("—", "grade-none")
    s = float(score)
    if s >= 90: return ("A+", "grade-aplus")
    if s >= 80: return ("A",  "grade-a")
    if s >= 70: return ("B+", "grade-bplus")
    if s >= 60: return ("B",  "grade-b")
    if s >= 50: return ("C+", "grade-cplus")
    if s >= 40: return ("C",  "grade-c")
    if s >= 30: return ("D",  "grade-d")
    return ("F", "grade-f")

def _score(val, baseline, std, higher=True):
    if not std: return 50.0
    z = (float(val) - float(baseline)) / float(std)
    if not higher: z = -z
    return max(0.0, min(100.0, 50.0 + z * 20.0))

def _item_name(iid, leg):
    return leg.get(str(iid), f"Item {iid}")

def _rune_name(rid, leg):
    return leg.get(str(rid), f"Rune {rid}")

def _role_label(r):
    return {"JUNGLE":"Jungle","TOP":"Top","MIDDLE":"Mid","BOTTOM":"Bot/ADC","UTILITY":"Support"}.get(str(r).upper(), r)

# ─── chart helpers ─────────────────────────────────────────────────────────────

DARK_BG  = "#0F172A"
CARD_BG  = "#1E293B"
BORDER   = "#334155"
TEXT     = "#E2E8F0"
MUTED    = "#94A3B8"
GOLD     = "#F59E0B"
BLUE     = "#3B82F6"
GREEN    = "#10B981"
RED      = "#EF4444"
PURPLE   = "#8B5CF6"
CYAN     = "#06B6D4"

plt.rcParams.update({
    "figure.facecolor": CARD_BG, "axes.facecolor": CARD_BG,
    "axes.edgecolor": BORDER, "axes.labelcolor": MUTED,
    "xtick.color": MUTED, "ytick.color": MUTED,
    "text.color": TEXT, "grid.color": BORDER, "grid.alpha": 0.5,
    "axes.spines.top": False, "axes.spines.right": False,
})

def _b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight",
                facecolor=fig.get_facecolor())
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()

def chart_line_multi(series: Dict[str, List], title: str, ylabel: str,
                     colors_: List[str] = None, w=9, h=3) -> str:
    fig, ax = plt.subplots(figsize=(w, h))
    palette = colors_ or [BLUE, GOLD, GREEN, RED, PURPLE, CYAN]
    for i, (label, vals) in enumerate(series.items()):
        clean = [(j+1, v) for j, v in enumerate(vals) if v is not None]
        if not clean: continue
        xs, ys = zip(*clean)
        col = palette[i % len(palette)]
        ax.plot(xs, ys, marker="o", ms=4, lw=2, color=col, label=label)
        ax.fill_between(xs, ys, alpha=0.08, color=col)
    ax.set_title(title, fontsize=10, color=TEXT, weight="bold", pad=8)
    ax.set_ylabel(ylabel, fontsize=8)
    ax.set_xlabel("5-game window", fontsize=8)
    ax.grid(True, axis="y", lw=0.4)
    if len(series) > 1:
        ax.legend(fontsize=8, framealpha=0.3, labelcolor=TEXT)
    fig.tight_layout()
    return _b64(fig)

def chart_bar_h(labels, vals, colors_, title="", w=8, h=None) -> str:
    h = h or max(2.2, len(labels) * 0.36 + 0.8)
    fig, ax = plt.subplots(figsize=(w, h))
    bars = ax.barh(labels, vals, color=colors_, height=0.55)
    for bar, v in zip(bars, vals):
        ax.text(bar.get_width() + max(vals)*0.01, bar.get_y()+bar.get_height()/2,
                f"{v:.1f}", va="center", ha="left", fontsize=8, color=MUTED)
    ax.set_title(title, fontsize=9, color=TEXT, weight="bold", pad=6)
    ax.invert_yaxis()
    ax.grid(True, axis="x", lw=0.4)
    fig.tight_layout()
    return _b64(fig)

def chart_scatter(rows) -> str:
    wx, wy, lx, ly = [], [], [], []
    for r in rows:
        k = r.get("kills",0) or 0
        d = r.get("deaths",0) or 0
        a = r.get("assists",0) or 0
        kda = (k+a)/max(d,1)
        dur = (r.get("_dur_s") or 1800)/60
        cs_pm = (r.get("totalMinionsKilled",0) or 0) / dur
        if r.get("_win"): wx.append(cs_pm); wy.append(kda)
        else: lx.append(cs_pm); ly.append(kda)
    fig, ax = plt.subplots(figsize=(8, 3.5))
    ax.scatter(lx, ly, alpha=0.6, s=22, color=RED,   label="Loss", zorder=3)
    ax.scatter(wx, wy, alpha=0.6, s=22, color=GREEN, label="Win",  zorder=4)
    all_kda = wy + ly
    if all_kda:
        ax.axhline(sum(all_kda)/len(all_kda), color=GOLD, lw=1, ls="--", label="Avg KDA", alpha=0.7)
    ax.set_xlabel("CS / min", fontsize=8); ax.set_ylabel("KDA", fontsize=8)
    ax.set_title("KDA vs CS/min  (all games)", fontsize=9, color=TEXT, weight="bold")
    ax.legend(fontsize=8, framealpha=0.3, labelcolor=TEXT)
    ax.grid(True, lw=0.3)
    fig.tight_layout()
    return _b64(fig)

def chart_winrate_by_length(pgt) -> str:
    buckets = [("<20 min",[]), ("20–30 min",[]), ("30–40 min",[]), ("40+ min",[])]
    for g in pgt:
        d = g.get("duration_min", 0) or 0
        w = bool(g.get("win", False))
        if d < 20:   buckets[0][1].append(w)
        elif d < 30: buckets[1][1].append(w)
        elif d < 40: buckets[2][1].append(w)
        else:        buckets[3][1].append(w)
    labels, vals, clrs = [], [], []
    for lbl, games in buckets:
        if not games: continue
        wr = sum(games)/len(games)*100
        labels.append(f"{lbl}  ({len(games)}g)")
        vals.append(wr)
        clrs.append(GREEN if wr >= 52 else RED if wr < 45 else GOLD)
    fig, ax = plt.subplots(figsize=(7, 2.4))
    bars = ax.barh(labels, vals, color=clrs, height=0.45)
    ax.axvline(50, color=MUTED, lw=1, ls="--", alpha=0.6)
    for bar, v in zip(bars, vals):
        ax.text(v+0.5, bar.get_y()+bar.get_height()/2, f"{v:.1f}%",
                va="center", fontsize=9, color=TEXT)
    ax.set_xlim(0, 110); ax.set_title("Winrate by Game Length", fontsize=9, color=TEXT, weight="bold")
    ax.grid(True, axis="x", lw=0.3)
    ax.invert_yaxis()
    fig.tight_layout()
    return _b64(fig)

def chart_tag_winrates(pgt) -> str:
    tag_data: Dict[str, List[bool]] = {}
    for g in pgt:
        w = bool(g.get("win", False))
        for t in (g.get("tags") or []):
            tag_data.setdefault(t, []).append(w)
    # filter to tags with 5+ games, sort by games desc
    filtered = [(t, v) for t, v in tag_data.items() if len(v) >= 5]
    filtered.sort(key=lambda x: -len(x[1]))
    labels, wrs, cnts, clrs = [], [], [], []
    for t, v in filtered[:12]:
        wr = sum(v)/len(v)*100
        labels.append(t.replace("_"," "))
        wrs.append(wr)
        cnts.append(len(v))
        clrs.append(GREEN if wr >= 55 else RED if wr <= 45 else GOLD)
    if not labels:
        return ""
    fig, ax = plt.subplots(figsize=(8, max(3.0, len(labels)*0.42+0.8)))
    bars = ax.barh(labels, wrs, color=clrs, height=0.55)
    ax.axvline(50, color=MUTED, lw=1, ls="--", alpha=0.6)
    for bar, v, n in zip(bars, wrs, cnts):
        ax.text(v+0.5, bar.get_y()+bar.get_height()/2,
                f"{v:.0f}%  ({n}g)", va="center", fontsize=8, color=TEXT)
    ax.set_xlim(0, 120)
    ax.set_title("Winrate by Game Scenario Tag", fontsize=9, color=TEXT, weight="bold")
    ax.grid(True, axis="x", lw=0.3); ax.invert_yaxis()
    fig.tight_layout()
    return _b64(fig)

def chart_champ_comparison(cbd, legend) -> str:
    champs = [c for c in cbd if c.get("games",0) >= 3]
    if not champs: return ""
    names = [c["champion"] for c in champs]
    wrs   = [(c.get("winrate") or 0)*100 for c in champs]
    kdas  = [_g(c,"avg_metrics","kda") or 0 for c in champs]
    clrs  = [GREEN if w >= 52 else RED if w < 45 else GOLD for w in wrs]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, max(2.4, len(names)*0.4+1.0)))
    ax1.barh(names, wrs,  color=clrs, height=0.5)
    ax1.axvline(50, color=MUTED, lw=1, ls="--", alpha=0.6)
    for i, v in enumerate(wrs):
        ax1.text(v+0.3, i, f"{v:.1f}%", va="center", fontsize=8, color=TEXT)
    ax1.set_title("Winrate", fontsize=9, color=TEXT, weight="bold"); ax1.invert_yaxis()
    ax2.barh(names, kdas, color=BLUE, height=0.5)
    for i, v in enumerate(kdas):
        ax2.text(v+0.02, i, f"{v:.2f}", va="center", fontsize=8, color=TEXT)
    ax2.set_title("Avg KDA", fontsize=9, color=TEXT, weight="bold"); ax2.invert_yaxis()
    for ax in (ax1, ax2): ax.grid(True, axis="x", lw=0.3)
    fig.suptitle("Champion Pool Comparison", fontsize=10, color=TEXT, weight="bold", y=1.02)
    fig.tight_layout()
    return _b64(fig)

def chart_dmg_breakdown(focus) -> str:
    magic = focus.get("magic_dmg_champs") or 0
    phys  = focus.get("phys_dmg_champs") or 0
    true_ = focus.get("true_dmg_champs") or 0
    total = magic + phys + true_ or 1
    vals  = [phys/total*100, magic/total*100, true_/total*100]
    labels= [f"Physical\n{vals[0]:.0f}%", f"Magic\n{vals[1]:.0f}%", f"True\n{vals[2]:.0f}%"]
    clrs  = [RED, BLUE, GOLD]
    fig, ax = plt.subplots(figsize=(4.5, 3.0))
    wedges, _ = ax.pie(vals, colors=clrs, startangle=90,
                       wedgeprops=dict(width=0.55, edgecolor=DARK_BG, linewidth=2))
    ax.legend(wedges, labels, loc="center", fontsize=8.5, framealpha=0.2,
              labelcolor=TEXT, bbox_to_anchor=(0.5, 0.5))
    ax.set_title("Damage Type Breakdown", fontsize=9, color=TEXT, weight="bold", pad=10)
    fig.tight_layout()
    return _b64(fig)

# ─── data loading ──────────────────────────────────────────────────────────────

def load_json(path: Path) -> Any:
    raw = path.read_bytes()
    if raw[:3] == b"\xef\xbb\xbf": raw = raw[3:]
    return json.loads(raw.decode("utf-8", errors="replace"))

def load_legend(path: Path) -> dict:
    if not path or not path.exists(): return {}
    try:
        raw = load_json(path)
        return raw.get("runes", raw) if "runes" in raw else raw
    except: return {}

def load_per_game(data: dict, puuid: str) -> List[dict]:
    rows = []
    for mid, match in data.items():
        info  = _g(match, "match_info", "info") or {}
        parts = info.get("participants") or []
        dur_s = float(info.get("gameDuration") or info.get("gameLength") or 0)
        gc    = int(info.get("gameCreation") or 0)
        for p in parts:
            if (p.get("puuid") or "") != puuid: continue
            team_id = p.get("teamId") or 100
            team_kills = sum(q.get("kills",0) for q in parts if q.get("teamId")==team_id)
            team_won = False
            for t in (info.get("teams") or []):
                if t.get("teamId") == team_id:
                    team_won = bool(t.get("win", False)); break
            r = dict(p)
            r.update(_match_id=mid, _dur_s=dur_s, _gc=gc, _win=team_won, _team_kills=team_kills)
            rows.append(r); break
    rows.sort(key=lambda r: r["_gc"])
    return rows

# ─── CSS ──────────────────────────────────────────────────────────────────────

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{background:#0F172A;color:#E2E8F0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;font-size:14px;line-height:1.5}
a{color:#3B82F6;text-decoration:none}
h1{font-size:2.4rem;font-weight:800;letter-spacing:-0.03em}
h2{font-size:1.35rem;font-weight:700;color:#F8FAFC;margin-bottom:.5rem}
h3{font-size:1.05rem;font-weight:600;color:#CBD5E1;margin-bottom:.4rem}

.container{max-width:1320px;margin:0 auto;padding:0 28px}

/* hero */
.hero{background:linear-gradient(135deg,#0F2040 0%,#1E293B 60%,#0F172A 100%);border-bottom:1px solid #334155;padding:52px 0 36px}
.hero-inner{display:flex;align-items:flex-end;gap:32px;flex-wrap:wrap}
.hero-name{font-size:3.2rem;font-weight:900;letter-spacing:-0.04em;background:linear-gradient(135deg,#F8FAFC 40%,#F59E0B);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text}
.hero-meta{display:flex;gap:12px;flex-wrap:wrap;margin-top:10px;align-items:center}
.badge{display:inline-flex;align-items:center;gap:5px;padding:4px 12px;border-radius:20px;font-size:12px;font-weight:600;letter-spacing:.02em}
.badge-role{background:#1D4ED8;color:#BFDBFE}
.badge-wr-good{background:#064E3B;color:#6EE7B7}
.badge-wr-avg{background:#78350F;color:#FDE68A}
.badge-wr-bad{background:#7F1D1D;color:#FCA5A5}
.hero-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:16px;margin-top:28px}
.hstat{background:rgba(255,255,255,.04);border:1px solid #334155;border-radius:12px;padding:14px 16px}
.hstat-label{font-size:11px;color:#64748B;text-transform:uppercase;letter-spacing:.08em;font-weight:600}
.hstat-value{font-size:1.6rem;font-weight:800;color:#F8FAFC;margin-top:2px}
.hstat-delta{font-size:11px;margin-top:2px}
.delta-pos{color:#34D399}.delta-neg{color:#F87171}.delta-neu{color:#94A3B8}

/* nav */
.nav{background:#1E293B;border-bottom:1px solid #334155;position:sticky;top:0;z-index:100}
.nav-inner{display:flex;gap:0;overflow-x:auto;scrollbar-width:none}
.nav-inner::-webkit-scrollbar{display:none}
.nav-link{padding:14px 18px;font-size:12px;font-weight:600;color:#94A3B8;white-space:nowrap;border-bottom:2px solid transparent;transition:.15s}
.nav-link:hover{color:#E2E8F0;border-bottom-color:#3B82F6}

/* sections */
.section{padding:40px 0 20px}
.section-header{display:flex;align-items:baseline;gap:16px;margin-bottom:24px;padding-bottom:12px;border-bottom:1px solid #334155}
.section-num{font-size:12px;font-weight:700;color:#F59E0B;letter-spacing:.1em}
.section-sub{font-size:13px;color:#64748B;margin-left:auto}

/* cards */
.card{background:#1E293B;border:1px solid #334155;border-radius:12px;padding:20px 22px;margin-bottom:18px}
.card-title{font-size:13px;font-weight:700;color:#94A3B8;text-transform:uppercase;letter-spacing:.08em;margin-bottom:12px}

/* kpi grid */
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:14px;margin-bottom:24px}
.kpi{background:#1E293B;border:1px solid #334155;border-radius:10px;padding:16px 18px}
.kpi-label{font-size:11px;color:#64748B;text-transform:uppercase;letter-spacing:.07em;font-weight:600}
.kpi-value{font-size:1.5rem;font-weight:800;color:#F8FAFC;margin-top:3px}
.kpi-sub{font-size:11px;margin-top:2px;color:#64748B}

/* tables */
table{width:100%;border-collapse:collapse;font-size:13px}
th{background:#0F172A;color:#94A3B8;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.07em;padding:9px 12px;text-align:left;border-bottom:1px solid #334155}
td{padding:9px 12px;border-bottom:1px solid #1E3A5F;vertical-align:top;color:#CBD5E1}
tr:last-child td{border-bottom:none}
tr:hover td{background:rgba(255,255,255,.025)}
.tbl-wrap{background:#1E293B;border:1px solid #334155;border-radius:10px;overflow:hidden;margin-bottom:18px}

/* grade badges */
.grade{display:inline-block;min-width:32px;text-align:center;padding:2px 7px;border-radius:6px;font-weight:800;font-size:12px}
.grade-aplus{background:#064E3B;color:#6EE7B7}
.grade-a    {background:#065F46;color:#A7F3D0}
.grade-bplus{background:#1D4ED8;color:#BFDBFE}
.grade-b    {background:#1E40AF;color:#BFDBFE}
.grade-cplus{background:#78350F;color:#FDE68A}
.grade-c    {background:#92400E;color:#FDE68A}
.grade-d    {background:#7F1D1D;color:#FCA5A5}
.grade-f    {background:#450A0A;color:#FCA5A5}
.grade-none {background:#1E293B;color:#64748B}

/* win/loss */
.win{color:#34D399;font-weight:700}.loss{color:#F87171;font-weight:700}
.tag-pill{display:inline-block;background:rgba(59,130,246,.15);border:1px solid rgba(59,130,246,.3);color:#93C5FD;border-radius:20px;padding:2px 10px;font-size:11px;font-weight:600;margin:2px 2px}

/* progress bar */
.pbar{background:#0F172A;border-radius:4px;height:6px;overflow:hidden;margin-top:4px}
.pbar-fill{height:100%;border-radius:4px}

/* champ cards */
.champ-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px;margin-bottom:20px}
.champ-card{background:#1E293B;border:1px solid #334155;border-radius:12px;padding:18px 20px}
.champ-name{font-size:1.05rem;font-weight:800;color:#F8FAFC}
.champ-meta{font-size:12px;color:#64748B;margin-top:2px}
.champ-stats{display:grid;grid-template-columns:1fr 1fr;gap:6px 16px;margin-top:12px}
.cs-label{font-size:11px;color:#64748B}.cs-value{font-size:13px;font-weight:700;color:#CBD5E1}

/* two-col layout */
.two-col{display:grid;grid-template-columns:1fr 1fr;gap:18px}
@media(max-width:800px){.two-col{grid-template-columns:1fr}}

/* chart containers */
.chart-wrap{background:#1E293B;border:1px solid #334155;border-radius:10px;padding:16px;margin-bottom:18px;text-align:center}
.chart-wrap img{max-width:100%;border-radius:6px}
.chart-label{font-size:11px;color:#64748B;margin-top:8px}

/* improvement */
.imp-item{background:#1E293B;border:1px solid #334155;border-left:4px solid;border-radius:0 10px 10px 0;padding:16px 20px;margin-bottom:14px}
.imp-high{border-left-color:#EF4444}.imp-med{border-left-color:#F59E0B}.imp-low{border-left-color:#10B981}
.imp-title{font-weight:700;font-size:14px;color:#F8FAFC}
.imp-meta{font-size:12px;color:#64748B;margin:.3rem 0 .6rem}
.imp-action{font-size:13px;color:#CBD5E1;margin:.3rem 0;padding-left:14px;position:relative}
.imp-action::before{content:'→';position:absolute;left:0;color:#64748B}

/* insight callout */
.insight{background:rgba(245,158,11,.07);border:1px solid rgba(245,158,11,.25);border-radius:10px;padding:14px 18px;margin-bottom:14px;font-size:13px;color:#FDE68A}
.insight strong{color:#FCD34D}

/* page footer */
.footer{padding:40px 0;text-align:center;color:#334155;font-size:12px;border-top:1px solid #1E293B;margin-top:40px}

@media print{
  .nav{display:none}
  .hero{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  .card,.tbl-wrap,.champ-card,.chart-wrap{page-break-inside:avoid;-webkit-print-color-adjust:exact;print-color-adjust:exact}
  body{background:#fff;color:#000}
}
"""

# ─── scorecard data ─────────────────────────────────────────────────────────────

def build_scorecard(art, role, legend):
    focus = art.get("focus") or {}
    delta = art.get("focus_vs_role_delta") or {}
    dist  = _g(art, "distributions", "metrics") or {}
    ra    = (_g(art, "role_averages_excluding_focus") or {}).get(role, {})

    def bl(key):      return ra.get(key) or (focus.get(key,0) - delta.get(key,0))
    def std(key):     return _g(dist, key, "std") or 1
    def pct_base(key):return bl(key) * 100

    rows = []
    def row(label, val, base, std_val, higher=True, is_pct=False, note=""):
        s  = _score(val, base, std_val, higher)
        g, gc = _grade(s)
        dv = _delta(val, base, pct=is_pct)
        dclass = "delta-pos" if (float(val)-float(base)) * (1 if higher else -1) > 0 else \
                 "delta-neg" if (float(val)-float(base)) * (1 if higher else -1) < 0 else "delta-neu"
        fv = _pct(val) if is_pct else _num(val, 2)
        fb = _pct(base) if is_pct else _num(base, 2)
        rows.append(dict(label=label, you=fv, peers=fb, delta=dv, dclass=dclass,
                         score=s, grade=g, grade_class=gc, note=note))

    row("KDA",                   focus.get("kda",0),   bl("kda"),   std("kda"),   note="Kill+Assist / Death ratio")
    row("Kill Participation",    focus.get("kp",0),    bl("kp"),    std("kp"),    is_pct=True, note="% of team kills you touched")
    row("Damage Per Minute",     focus.get("dpm",0),   bl("dpm"),   std("dpm"),   note="Champion damage normalised by game length")
    row("Gold Per Minute",       focus.get("gpm",0),   bl("gpm"),   std("gpm"),   note="Economy rate across all games")
    row("Objective Damage",      focus.get("dmg_to_objectives",0), bl("dmg_to_objectives"), std("dmg_to_objectives"), note="Structures + objectives damage per game")
    row("Gold → Damage Efficiency", focus.get("dmg_per_gold",0), bl("dmg_per_gold"), std("dmg_per_gold"), note="Damage dealt per gold earned")
    row("Vision Score",          focus.get("vision",0), bl("vision"), std("vision"), note="Ward placement, trinkets, denials combined")
    row("CS Total",              focus.get("cs",0),    bl("cs"),    std("cs"),    note="Jungle camps + minions per game")
    row("Deaths (lower = better)", focus.get("deaths",0), ra.get("deaths") or focus.get("deaths",0), std("deaths"), higher=False, note="Avg deaths per game")

    if role == "JUNGLE":
        jcs    = _g(art,"early_game_tempo","avg","jungle_cs_before_10") or 0
        jcs_50 = _g(art,"early_game_tempo","percentiles","jungle_cs_before_10_p50") or 60
        s = _score(jcs, jcs_50, 8); g, gc = _grade(s)
        rows.append(dict(label="Jungle CS <10 min", you=_num(jcs,1), peers=_num(jcs_50,0),
                         delta=_delta(jcs,jcs_50), dclass="delta-pos" if jcs>=jcs_50 else "delta-neg",
                         score=s, grade=g, grade_class=gc, note="Camp clear efficiency before 10 minutes"))
        tf = _g(art,"fight_presence_quality","participation_rate_teamfights_avg") or 0
        s = _score(tf*100, 65, 15); g, gc = _grade(s)
        rows.append(dict(label="Teamfight Attendance", you=_pct(tf), peers="~65%",
                         delta=_delta(tf*100,65,pct=False), dclass="delta-pos" if tf>=0.65 else "delta-neg",
                         score=s, grade=g, grade_class=gc, note="Rate of participation in teamfights"))
    return rows

# ─── HTML BUILDERS ─────────────────────────────────────────────────────────────

def h(tag, content="", cls="", **attrs):
    attr_str = (f' class="{cls}"' if cls else "") + \
               "".join(f' {k.rstrip("_")}="{v}"' for k,v in attrs.items())
    return f"<{tag}{attr_str}>{content}</{tag}>"

def img64(b64, alt="chart"):
    return f'<img src="data:image/png;base64,{b64}" alt="{alt}" style="max-width:100%">' if b64 else ""

def delta_span(d_str, d_class):
    return f'<span class="{d_class}">{d_str}</span>'

def section_wrap(id_, num, title, sub, content):
    return f"""
<section class="section" id="{id_}">
<div class="container">
  <div class="section-header">
    <span class="section-num">{num:02d}</span>
    <h2>{title}</h2>
    <span class="section-sub">{sub}</span>
  </div>
  {content}
</div>
</section>"""

# ─── SECTION BUILDERS ─────────────────────────────────────────────────────────

def sec_scorecard(art, role, legend):
    rows = build_scorecard(art, role, legend)
    rows_html = ""
    for r in rows:
        rows_html += f"""<tr>
  <td><strong>{r['label']}</strong><br><small style="color:#475569">{r['note']}</small></td>
  <td style="font-weight:700;color:#F8FAFC">{r['you']}</td>
  <td style="color:#64748B">{r['peers']}</td>
  <td>{delta_span(r['delta'], r['dclass'])}</td>
  <td style="text-align:center">{r['score']:.0f}</td>
  <td style="text-align:center"><span class="grade {r['grade_class']}">{r['grade']}</span></td>
</tr>"""
    tbl = f"""
<div class="tbl-wrap">
<table>
<thead><tr><th>Metric</th><th>You</th><th>Peers</th><th>Delta</th><th style="text-align:center">Score</th><th style="text-align:center">Grade</th></tr></thead>
<tbody>{rows_html}</tbody>
</table>
</div>
<p style="font-size:12px;color:#475569;margin-top:6px">Score anchor: 50 = C (exact peer average). Every standard deviation from peers = ±20 points.</p>
"""
    return section_wrap("scorecard", 2, "Performance Scorecard",
                        "All key metrics graded against role peers", tbl)


def sec_role_analysis(art, role, pgt, legend):
    focus = art.get("focus") or {}
    delta = art.get("focus_vs_role_delta") or {}
    early = art.get("early_game_tempo") or {}
    fq    = art.get("fight_presence_quality") or {}
    obj   = art.get("objective_layer") or {}

    html = ""

    if role == "JUNGLE":
        # ── early game ────────────────────────────────
        jcs    = _g(early,"avg","jungle_cs_before_10") or 0
        jcs_50 = _g(early,"percentiles","jungle_cs_before_10_p50") or 60
        jcs_75 = _g(early,"percentiles","jungle_cs_before_10_p75") or 68
        crabs  = _g(early,"avg","initial_crab_count") or 0
        solo_k = _g(early,"avg","solo_kills") or 0

        jcs_verdict = (
            "Strong full-clear efficiency — consistently banking farm before making plays."
            if jcs >= jcs_75 else (
            "Average clear speed — hitting peer median, suggesting a balanced gank/farm split."
            if jcs >= jcs_50 else
            "Below-average jungle CS before 10. Gank-heavy pathing is creating a CS deficit that compounds into a gold gap by mid-game."
            ))

        html += f"""
<div class="two-col">
<div class="card">
  <div class="card-title">Early Game — Clear &amp; Tempo</div>
  <table><tbody>
  <tr><td>Jungle CS before min 10</td><td style="font-weight:700;color:#F8FAFC">{_num(jcs,1)}</td><td style="color:#64748B">p50: {_num(jcs_50,0)} · p75: {_num(jcs_75,0)}</td></tr>
  <tr><td>Scuttles secured (first 2)</td><td style="font-weight:700;color:#F8FAFC">{_num(crabs,2)}</td><td style="color:#64748B">max: 2.0</td></tr>
  <tr><td>Solo kills per game</td><td style="font-weight:700;color:#F8FAFC">{_num(solo_k,2)}</td><td style="color:#64748B">—</td></tr>
  </tbody></table>
  <div class="insight" style="margin-top:12px">
    <strong>Assessment:</strong> {jcs_verdict}
  </div>
</div>

<div class="card">
  <div class="card-title">Fight Presence</div>
  <table><tbody>
  <tr><td>Teamfight attendance</td>
      <td style="font-weight:700;color:#F8FAFC">{_pct(_g(fq,'participation_rate_teamfights_avg'))}</td>
      <td style="color:#64748B">avg ~65%</td></tr>
  <tr><td>Teamfight late-arrival rate</td>
      <td style="font-weight:700;color:#F8FAFC">{_pct(_g(fq,'late_arrival_rate_teamfights_avg'))}</td>
      <td style="color:#64748B">lower = better</td></tr>
  <tr><td>Small fight / skirmish rate</td>
      <td style="font-weight:700;color:#F8FAFC">{_pct(_g(fq,'participation_rate_fights_avg'))}</td>
      <td></td></tr>
  </tbody></table>

  <div style="margin-top:14px">
  <div class="card-title">Encounters per game (avg)</div>"""
        by_type = _g(fq,"avg_clusters_per_game_by_type") or {}
        for et in ["gank","pick","fight","teamfight"]:
            v = by_type.get(et, 0)
            tot_t = _g(fq,"totals","clusters_by_type") or {}
            part_t= _g(fq,"totals","participated_by_type") or {}
            tot = tot_t.get(et,0)
            par = part_t.get(et,0)
            pct_par = par/tot*100 if tot else 0
            col = GREEN if pct_par > 60 else RED if pct_par < 20 else GOLD
            html += f"""
  <div style="margin:.4rem 0">
    <div style="display:flex;justify-content:space-between;font-size:12px">
      <span style="text-transform:capitalize;color:#CBD5E1">{et}</span>
      <span style="color:#94A3B8">{_num(v,2)}/game &nbsp;·&nbsp; participated {par}/{tot} ({pct_par:.0f}%)</span>
    </div>
    <div class="pbar"><div class="pbar-fill" style="width:{min(pct_par,100):.0f}%;background:{col}"></div></div>
  </div>"""
        html += "</div></div></div>"  # close card + two-col

        # ── objective section ─────────────────────────
        team_d  = _g(obj,"team_objectives_avg","dragons") or 0
        enemy_d = _g(obj,"enemy_objectives_avg","dragons") or 0
        edge_d  = _g(obj,"objective_edge_avg","dragons") or 0
        team_b  = _g(obj,"team_objectives_avg","barons") or 0
        enemy_b = _g(obj,"enemy_objectives_avg","barons") or 0
        edge_b  = _g(obj,"objective_edge_avg","barons") or 0
        earl_d  = (_g(obj,"earliest","earliest_dragon_seconds_p50") or 0) / 60
        earl_b  = (_g(obj,"earliest","earliest_baron_seconds_p50") or 0) / 60
        steals  = _g(obj,"steals","avg") or 0
        steal_r = _g(obj,"steals","games_with_steal_rate") or 0

        html += f"""
<div class="card" style="margin-top:0">
  <div class="card-title">Objective Control</div>
  <table>
  <thead><tr><th>Objective</th><th>Team avg/game</th><th>Enemy avg/game</th><th>Edge</th></tr></thead>
  <tbody>
  <tr>
    <td>Dragons</td>
    <td style="font-weight:700;color:#F8FAFC">{_num(team_d,2)}</td>
    <td style="color:#64748B">{_num(enemy_d,2)}</td>
    <td><span class="{'delta-pos' if edge_d>=0 else 'delta-neg'}">{'+' if edge_d>=0 else ''}{_num(edge_d,2)}</span></td>
  </tr>
  <tr>
    <td>Barons</td>
    <td style="font-weight:700;color:#F8FAFC">{_num(team_b,2)}</td>
    <td style="color:#64748B">{_num(enemy_b,2)}</td>
    <td><span class="{'delta-pos' if edge_b>=0 else 'delta-neg'}">{'+' if edge_b>=0 else ''}{_num(edge_b,2)}</span></td>
  </tr>
  <tr><td>Epic monster steals</td><td>{_num(steals,2)}/game</td><td>{_pct(steal_r)} of games</td><td>—</td></tr>
  <tr><td>Earliest dragon (p50)</td><td>{_num(earl_d,1)} min</td><td></td><td></td></tr>
  <tr><td>Earliest baron (p50)</td><td>{_num(earl_b,1)} min</td><td></td><td></td></tr>
  </tbody></table>
  <div class="insight" style="margin-top:12px">
    <strong>Dragon edge of {'+' if edge_d>=0 else ''}{_num(edge_d,2)}/game</strong> —
    {'Strong dragon priority: converting early aggression into stacks consistently.' if edge_d >= 0.5 else
     'Teams are roughly breaking even on dragons — a contested pattern, not a clear strength.' if abs(edge_d)<0.3 else
     'Dragon deficit is significant. This is a direct contributor to late-game losses; prioritise securing and contesting dragons harder.'}
  </div>
</div>"""

    else:
        # generic role section for non-jungle
        html += f"""<div class="card"><div class="card-title">Role Overview</div>
<p>CS: <strong>{_num(focus.get('cs',0),0)}</strong> &nbsp; GPM: <strong>{_num(focus.get('gpm',0),0)}</strong> &nbsp;
DPM: <strong>{_num(focus.get('dpm',0),0)}</strong> &nbsp; Vision: <strong>{_num(focus.get('vision',0),0)}</strong></p></div>"""

    return section_wrap("role", 3, f"{_role_label(role)} Analysis",
                        "Role-specific metrics and deep-dive", html)


def sec_game_patterns(pgt):
    wrl = chart_winrate_by_length(pgt)
    wrt = chart_tag_winrates(pgt)

    # aggregate tag wins
    tag_data: Dict[str, List] = {}
    for g in pgt:
        w = bool(g.get("win"))
        for t in (g.get("tags") or []):
            tag_data.setdefault(t, []).append(w)

    insights = []
    long_games = tag_data.get("long_game", [])
    if long_games:
        wr = sum(long_games)/len(long_games)*100
        insights.append(f"<strong>Long game problem:</strong> {_num(len(long_games),0)} games went 30+ minutes — {wr:.0f}% WR. "
                        "When the game doesn't end quickly, performance drops significantly. Snowball harder or improve late-game macro.")

    med_games = tag_data.get("medium_game", [])
    if med_games:
        wr = sum(med_games)/len(med_games)*100
        insights.append(f"<strong>Comfort zone is 20–30 min:</strong> {_num(len(med_games),0)} games in this window at {wr:.0f}% WR. This is the strongest performance bracket.")

    short_games = tag_data.get("short_game", [])
    if short_games:
        wr = sum(short_games)/len(short_games)*100
        insights.append(f"<strong>Sub-20 min games:</strong> {len(short_games)} games at {wr:.0f}% WR — elite close-out rate when snowballing early.")

    od = tag_data.get("won_off_dragons", [])
    ld = tag_data.get("lost_to_dragons", [])
    if od or ld:
        insights.append(f"<strong>Dragon dependency is binary:</strong> In the {len(od)} games where your team secured dragons → <span class='delta-pos'>100% WR</span>. "
                        f"In the {len(ld)} games where enemy secured them → <span class='delta-neg'>0% WR</span>. Dragon control is the single biggest win predictor.")

    threw = tag_data.get("threw_lead_loss", [])
    if threw:
        insights.append(f"<strong>Lead conversion issue:</strong> {len(threw)} games tagged as 'threw lead loss' — games where an early lead was not converted. "
                        "Identifying when to close out vs scale is a key growth area.")

    insights_html = "".join(f'<div class="insight">{i}</div>' for i in insights)

    html = f"""
{insights_html}
<div class="two-col">
  <div class="chart-wrap">{img64(wrl, 'WR by length')}<div class="chart-label">Winrate by game length</div></div>
  <div class="chart-wrap">{img64(wrt, 'WR by tag')}<div class="chart-label">Winrate by game scenario tag</div></div>
</div>"""

    # tag frequency table
    rows_html = ""
    for t, v in sorted(tag_data.items(), key=lambda x: -len(x[1])):
        if len(v) < 3: continue
        wr = sum(v)/len(v)*100
        colour = "#34D399" if wr>=55 else "#F87171" if wr<=45 else "#FCD34D"
        rows_html += f"<tr><td>{t.replace('_',' ')}</td><td>{len(v)}</td><td style='color:{colour};font-weight:700'>{wr:.1f}%</td></tr>"

    html += f"""
<div class="tbl-wrap">
<table><thead><tr><th>Scenario Tag</th><th>Games</th><th>WR</th></tr></thead>
<tbody>{rows_html}</tbody></table></div>"""

    return section_wrap("patterns", 4, "Game Scenario Patterns",
                        "Winrate broken down by how games played out", html)


def sec_champions(art, cbd, legend):
    champ_chart = chart_champ_comparison(cbd, legend)
    cards_html = ""

    for cb in cbd:
        champ = cb.get("champion","?")
        games = cb.get("games",0)
        wr    = cb.get("winrate",0) or 0
        m     = cb.get("avg_metrics") or {}
        wr_col = "#34D399" if wr>=0.52 else "#F87171" if wr<0.45 else "#FCD34D"
        wr_badge = "badge-wr-good" if wr>=0.52 else "badge-wr-bad" if wr<0.45 else "badge-wr-avg"

        # top items
        top_items = cb.get("top_end_items") or []
        item_names = [_item_name(i, legend) for i,_ in top_items[:5]]

        # top runes
        top_runes = cb.get("top_runes") or []
        rune_names = [_rune_name(r, legend) for r,_ in top_runes[:4]]

        # win signal items
        ws = (cb.get("win_signal") or {})
        win_items = [_item_name(i, legend) for i,d in (ws.get("items_more_common_in_wins") or [])[:3] if d > 0]

        cards_html += f"""
<div class="champ-card">
  <div style="display:flex;justify-content:space-between;align-items:baseline">
    <span class="champ-name">{champ}</span>
    <span class="badge {wr_badge}">{_pct(wr)} WR</span>
  </div>
  <div class="champ-meta">{games} games</div>
  <div class="champ-stats">
    <div><div class="cs-label">KDA</div><div class="cs-value">{_num(_g(cb,'avg_metrics','kda'),2)}</div></div>
    <div><div class="cs-label">CS/game</div><div class="cs-value">{_num(_g(cb,'avg_metrics','cs'),0)}</div></div>
    <div><div class="cs-label">GPM</div><div class="cs-value">{_num(_g(cb,'avg_metrics','gpm'),0)}</div></div>
    <div><div class="cs-label">DPM</div><div class="cs-value">{_num(_g(cb,'avg_metrics','dpm'),0)}</div></div>
    <div><div class="cs-label">KP</div><div class="cs-value">{_pct(_g(cb,'avg_metrics','kp'))}</div></div>
    <div><div class="cs-label">Avg Deaths</div><div class="cs-value">{_num(_g(cb,'avg_metrics','deaths'),1)}</div></div>
  </div>
  {'<div style="margin-top:10px"><div class="cs-label" style="margin-bottom:3px">Core items</div><div style="font-size:12px;color:#94A3B8">' + " · ".join(item_names) + '</div></div>' if item_names else ''}
  {'<div style="margin-top:6px"><div class="cs-label" style="margin-bottom:3px">Runes</div><div style="font-size:12px;color:#94A3B8">' + " · ".join(rune_names) + '</div></div>' if rune_names else ''}
  {'<div style="margin-top:6px"><div class="cs-label" style="margin-bottom:3px;color:#34D399">Win-correlated items</div><div style="font-size:12px;color:#6EE7B7">' + " · ".join(win_items) + '</div></div>' if win_items else ''}
</div>"""

    html = ""
    if champ_chart:
        html += f'<div class="chart-wrap">{img64(champ_chart,"champ comparison")}</div>'
    html += f'<div class="champ-grid">{cards_html}</div>'

    # build orders table
    orders = art.get("focus_build_orders_top") or []
    if orders:
        order_rows = ""
        for o in orders[:8]:
            names = o.get("sequence_names") or []
            seq = " → ".join(names[:8])
            wr  = o.get("winrate",0) or 0
            cnt = o.get("count",0)
            wr_col2 = "#34D399" if wr>0.55 else "#F87171" if wr<0.45 else "#FCD34D"
            order_rows += f"<tr><td style='font-size:12px'>{seq}</td><td>{cnt}</td><td style='color:{wr_col2};font-weight:700'>{_pct(wr)}</td></tr>"
        html += f"""
<h3 style="margin:20px 0 8px">Top Build Order Sequences (first 8 items purchased)</h3>
<div class="tbl-wrap"><table>
<thead><tr><th>Sequence</th><th>Count</th><th>WR</th></tr></thead>
<tbody>{order_rows}</tbody></table></div>"""

    return section_wrap("champions", 5, "Champion Pool",
                        "Per-champion performance and build analysis", html)


def sec_matchups(art):
    ms = art.get("matchups_and_synergy") or {}
    role = _g(art,"summary","focus_role") or "JUNGLE"
    html = ""

    if role == "JUNGLE":
        enemies = ms.get("enemy_junglers") or []
        rows_html = ""
        for e in enemies:
            wr = e.get("winrate",0) or 0
            col = "#34D399" if wr>=0.60 else "#F87171" if wr<=0.40 else "#FCD34D"
            signal = "Favourable" if wr>=0.60 else ("Unfavourable" if wr<=0.40 else "Even")
            rows_html += f"<tr><td><strong>{e.get('champion')}</strong></td><td>{e.get('games',0)}</td><td style='color:{col};font-weight:700'>{_pct(wr)}</td><td style='color:{col}'>{signal}</td></tr>"
        html += f"""
<div class="card">
  <div class="card-title">vs Enemy Junglers (all games where this jungle was played against you)</div>
  <div class="tbl-wrap"><table>
  <thead><tr><th>Enemy Jungler</th><th>Games</th><th>Your WR</th><th>Signal</th></tr></thead>
  <tbody>{rows_html}</tbody></table></div>
</div>"""

    ally = ms.get("ally_synergy_by_role") or {}
    ally_html = ""
    for lane, allies in ally.items():
        if not allies: continue
        sub_rows = ""
        for a in allies:
            wr = a.get("winrate",0) or 0
            col = "#34D399" if wr>=0.60 else "#F87171" if wr<=0.40 else "#FCD34D"
            sub_rows += f"<tr><td>{a.get('champion')}</td><td>{a.get('games',0)}</td><td style='color:{col};font-weight:700'>{_pct(wr)}</td></tr>"
        ally_html += f"""
<div>
  <h3 style="margin:.6rem 0 .4rem;font-size:13px;color:#94A3B8">{_role_label(lane)}</h3>
  <div class="tbl-wrap"><table>
  <thead><tr><th>Champion</th><th>Games</th><th>WR w/ them</th></tr></thead>
  <tbody>{sub_rows}</tbody></table></div>
</div>"""

    html += f'<h3 style="margin-bottom:12px">Ally Synergy by Lane</h3><div class="two-col">{ally_html}</div>'
    return section_wrap("matchups", 6, "Ally Synergy &amp; Matchups",
                        "Winrates with teammates and against common enemy picks", html)


def sec_trends(art):
    rw = art.get("rolling_windows") or {}
    positions = _g(rw,"positions") or {}
    role = _g(art,"summary","focus_role") or "JUNGLE"
    key = f"FOCUS_TEAM_{role}"
    pos = positions.get(key) or {}
    windows = pos.get("windows") or []

    if not windows:
        return section_wrap("trends", 7, "Performance Trends", "", "<p style='color:#64748B'>Insufficient data.</p>")

    metrics = ["winrate","kda","kp","cs","gpm","dpm","vision","dmg_to_objectives"]
    series_all = {m: [w.get("avg",{}).get(m) for w in windows] for m in metrics}

    trend = pos.get("trend_newest_minus_oldest") or {}

    # Trend summary table
    trend_rows = ""
    labels_ = {"winrate":"Win Rate","kda":"KDA","kp":"Kill Part.","cs":"CS",
                "gpm":"GPM","dpm":"DPM","vision":"Vision","dmg_to_objectives":"Obj Dmg"}
    for m, lbl in labels_.items():
        vals = [v for v in (series_all.get(m) or []) if v is not None]
        if len(vals) < 2: continue
        first, last = vals[0], vals[-1]
        ch = last - first
        is_pct = m in ("winrate","kp")
        direction = "↑ Improving" if ch > abs(first)*0.03 else ("↓ Declining" if ch < -abs(first)*0.03 else "→ Stable")
        col = "#34D399" if "Improving" in direction else "#F87171" if "Declining" in direction else "#94A3B8"
        fv  = _pct(first) if is_pct else _num(first, 1)
        lv  = _pct(last)  if is_pct else _num(last, 1)
        trend_rows += f"<tr><td>{lbl}</td><td>{fv}</td><td>{lv}</td><td style='color:{col}'>{direction}</td></tr>"

    chart_wr  = chart_line_multi({"Winrate": series_all["winrate"]},   "Win Rate Trend", "Win Rate", [GREEN])
    chart_kda = chart_line_multi({"KDA": series_all["kda"]},           "KDA Trend",      "KDA",      [BLUE])
    chart_cs  = chart_line_multi({"CS": series_all["cs"]},             "CS Trend",       "CS",       [GOLD])
    chart_eco = chart_line_multi({"GPM": series_all["gpm"], "DPM": series_all["dpm"]},
                                 "GPM / DPM Trend", "Per Minute", [PURPLE, RED])
    chart_vis = chart_line_multi({"Vision": series_all["vision"]},     "Vision Trend",   "Score",    [CYAN])
    chart_obj = chart_line_multi({"Obj Dmg": series_all["dmg_to_objectives"]},
                                 "Objective Damage Trend", "Damage", [GOLD])

    html = f"""
<div class="card">
  <div class="card-title">Trend Summary (first window → latest window)</div>
  <div class="tbl-wrap"><table>
  <thead><tr><th>Metric</th><th>Earliest 5-game avg</th><th>Latest 5-game avg</th><th>Direction</th></tr></thead>
  <tbody>{trend_rows}</tbody></table></div>
</div>
<div style="display:grid;grid-template-columns:1fr 1fr;gap:14px">
  <div class="chart-wrap">{img64(chart_wr)}</div>
  <div class="chart-wrap">{img64(chart_kda)}</div>
  <div class="chart-wrap">{img64(chart_cs)}</div>
  <div class="chart-wrap">{img64(chart_eco)}</div>
  <div class="chart-wrap">{img64(chart_vis)}</div>
  <div class="chart-wrap">{img64(chart_obj)}</div>
</div>"""
    return section_wrap("trends", 7, "Performance Trends",
                        "5-game rolling averages across 100 games", html)


def sec_consistency(art):
    dist  = _g(art,"distributions","metrics") or {}
    bad   = _g(art,"distributions","bad_game") or {}
    bad_r = bad.get("bad_game_rate",0)
    thr   = bad.get("thresholds") or {}
    score_d = bad.get("score_distribution") or {}

    # distribution table
    dist_rows = ""
    for key, lbl in [("kills","Kills"),("deaths","Deaths"),("assists","Assists"),
                     ("kda","KDA"),("kp","KP"),("cs","CS"),("gpm","GPM"),
                     ("dpm","DPM"),("vision","Vision"),("dmg_to_objectives","Obj Dmg")]:
        d  = dist.get(key) or {}
        p  = d.get("percentiles") or {}
        is_p = key == "kp"
        fmt_ = lambda v: _pct(v) if is_p and v is not None else _num(v,1)
        dist_rows += f"<tr><td>{lbl}</td><td>{fmt_(d.get('mean'))}</td><td>{fmt_(d.get('std'))}</td><td>{fmt_(p.get('10'))}</td><td>{fmt_(p.get('25'))}</td><td>{fmt_(p.get('50'))}</td><td>{fmt_(p.get('75'))}</td><td>{fmt_(p.get('90'))}</td></tr>"

    # bad game breakdown
    bad_rows = ""
    interps = {
        "1": "One threshold missed — close to a normal game",
        "2": "Two thresholds missed — a sub-par game",
        "3": "Three missed — a rough game",
        "4": "Four missed — a performance breakdown",
        "5": "All five missed — complete collapse",
    }
    total_g = (art.get("summary") or {}).get("games") or 100
    for k in sorted(score_d.keys(), key=int):
        cnt = score_d[k]
        bad_rows += f"<tr><td>{k} flags</td><td>{cnt}</td><td>{_pct(cnt/total_g)}</td><td style='color:#64748B;font-size:12px'>{interps.get(k,'')}</td></tr>"

    deaths_std = _g(dist,"deaths","std") or 0
    dpm_std    = _g(dist,"dpm","std") or 0

    var_insight = ""
    if deaths_std >= 2.5:
        var_insight = f"<div class='insight'><strong>High death variance (σ={_num(deaths_std,2)}):</strong> Death counts swing wildly game to game — feast-or-famine pattern. When you die a lot, the whole game falls apart. Establishing a consistent death floor is more impactful than chasing peak performance.</div>"
    elif deaths_std >= 1.8:
        var_insight = f"<div class='insight'><strong>Moderate death variance (σ={_num(deaths_std,2)}):</strong> Reasonable but there are occasional catastrophic games pulling the average up.</div>"

    html = f"""
{var_insight}
<div class="two-col">
<div class="card">
  <div class="card-title">Performance Flag Analysis</div>
  <p style="font-size:12px;color:#64748B;margin-bottom:10px">Thresholds: Deaths ≥{thr.get('deaths_gte',8)} · CS/min &lt;{thr.get('cs_per_min_lt',5.5)} · KP &lt;{_pct(thr.get('kp_lt',0.38))} · GPM &lt;{thr.get('gpm_lt',350)} · DPM &lt;{thr.get('dpm_lt',450)}. Flagged = 2+ thresholds missed.</p>
  <div style="font-size:2rem;font-weight:800;color:{'#F87171' if bad_r>=0.60 else '#FCD34D' if bad_r>=0.40 else '#34D399'}">{_pct(bad_r,0)}</div>
  <div style="font-size:12px;color:#64748B;margin-bottom:12px">of games are performance-flagged</div>
  <div class="tbl-wrap"><table>
  <thead><tr><th>Flags Hit</th><th>Games</th><th>%</th><th>Meaning</th></tr></thead>
  <tbody>{bad_rows}</tbody></table></div>
</div>
<div class="card">
  <div class="card-title">Full Metric Distribution</div>
  <div class="tbl-wrap"><table style="font-size:12px">
  <thead><tr><th>Metric</th><th>Mean</th><th>σ</th><th>p10</th><th>p25</th><th>p50</th><th>p75</th><th>p90</th></tr></thead>
  <tbody>{dist_rows}</tbody></table></div>
</div>
</div>"""
    return section_wrap("consistency", 8, "Consistency &amp; Variance",
                        "How stable is performance across 100 games?", html)


def sec_vision(art):
    focus  = art.get("focus") or {}
    delta  = art.get("focus_vs_role_delta") or {}
    vis_d  = delta.get("vision",0)
    vis    = focus.get("vision",0)
    placed = focus.get("wardsPlaced",0)
    killed = focus.get("wardsKilled",0)
    eff    = art.get("vision_effectiveness") or {}

    verdict = (
        "Above average — solid map awareness investment." if vis_d >= 2 else
        "At peer level — acceptable but room to improve." if abs(vis_d) < 2 else
        "Below average — a consistent liability. Vision score directly impacts objective setup success."
    )
    col = "#34D399" if vis_d >= 2 else "#F87171" if vis_d < -1.5 else "#FCD34D"

    html = f"""
<div class="two-col">
<div class="card">
  <div class="card-title">Vision Score</div>
  <div style="font-size:2.4rem;font-weight:800;color:{col}">{_num(vis,0)}</div>
  <div style="font-size:12px;color:#64748B;margin-bottom:12px">avg/game · <span class="{'delta-pos' if vis_d>=0 else 'delta-neg'}">{'+' if vis_d>=0 else ''}{_num(vis_d,1)} vs peers</span></div>
  <p style="font-size:13px;color:#CBD5E1">{verdict}</p>

  <div style="margin-top:16px">
  <div style="display:flex;justify-content:space-between;margin-bottom:4px;font-size:12px"><span>Wards placed avg</span><span style="font-weight:700">{_num(placed,1)}/game</span></div>
  <div style="display:flex;justify-content:space-between;margin-bottom:4px;font-size:12px"><span>Enemy wards cleared avg</span><span style="font-weight:700">{_num(killed,1)}/game</span></div>
  </div>
</div>
<div class="card">
  <div class="card-title">Vision Note</div>
  <p style="font-size:13px;color:#CBD5E1;line-height:1.7">
  {'Vision score sits <strong style="color:#F87171">' + _num(abs(vis_d),1) + ' below the jungle average</strong>. This is a recurring pattern — not a one-off. Every point of vision score represents an opportunity to set up dragons, barons, and ganks with information. The gap is large enough that fixing it likely contributes directly to winrate.' if vis_d <= -1.5 else
   'Vision score is near the jungle average. Focused improvement (control wards, trinket swaps, denying enemy wards) could push this into a genuine strength.'}
  </p>
  <div style="margin-top:14px;font-size:12px;color:#475569">{eff.get('note','')}</div>
</div>
</div>"""
    return section_wrap("vision", 9, "Vision &amp; Map Control",
                        "Ward metrics and vision score analysis", html)


def sec_game_log(rows, legend):
    if not rows: return ""
    recent = rows[-30:]
    rows_html = ""
    for i, r in enumerate(recent, 1):
        k   = r.get("kills",0) or 0
        d   = r.get("deaths",0) or 0
        a   = r.get("assists",0) or 0
        dur = (r.get("_dur_s") or 1200) / 60
        cs  = r.get("totalMinionsKilled",0) or 0
        gld = r.get("goldEarned",0) or 0
        dmg = r.get("totalDamageDealtToChampions",0) or 0
        vis = r.get("visionScore",0) or 0
        obj = r.get("damageDealtToObjectives",0) or 0
        win = r.get("_win", False)
        kda = (k+a)/max(d,1)
        cs_pm = cs/dur if dur else 0
        wl_cls = "win" if win else "loss"
        rows_html += f"""<tr>
<td style="color:#475569;font-size:11px">{i}</td>
<td style="font-weight:600">{r.get('championName','?')}</td>
<td class="{wl_cls}">{'W' if win else 'L'}</td>
<td>{k}/{d}/{a}</td>
<td style="color:#F8FAFC;font-weight:600">{kda:.2f}</td>
<td>{cs} <span style="color:#475569;font-size:11px">({cs_pm:.1f}/m)</span></td>
<td>{int(gld//dur) if dur else '—'}</td>
<td>{int(dmg//dur) if dur else '—'}</td>
<td>{vis}</td>
<td>{_num(obj,0)}</td>
<td style="color:#475569">{dur:.0f}</td>
</tr>"""

    scatter = chart_scatter(rows)
    html = f"""
<div class="tbl-wrap" style="overflow-x:auto">
<table style="font-size:12px;min-width:800px">
<thead><tr>
<th>#</th><th>Champion</th><th>W/L</th><th>K/D/A</th><th>KDA</th>
<th>CS</th><th>GPM</th><th>DPM</th><th>Vision</th><th>Obj Dmg</th><th>Min</th>
</tr></thead>
<tbody>{rows_html}</tbody>
</table></div>
{'<div class="chart-wrap" style="margin-top:14px">' + img64(scatter,"scatter") + '</div>' if scatter else ''}"""

    return section_wrap("gamelog", 10, "Recent Game Log",
                        f"Last {len(recent)} games · chronological order", html)


def sec_improvement(art, role):
    focus = art.get("focus") or {}
    delta = art.get("focus_vs_role_delta") or {}
    dist  = _g(art,"distributions","metrics") or {}
    bad_r = _g(art,"distributions","bad_game","bad_game_rate") or 0

    pris = []

    vision_d = delta.get("vision",0)
    if vision_d <= -1.5:
        pris.append(("high","Vision Score",
            f"{_num(abs(vision_d),1)} below peers",
            ["Buy 1–2 control wards every back — non-negotiable in high-elo.",
             "Swap to Farsight Alteration post-level 9 for permanent deep vision without leaving jungle.",
             "Before every dragon/baron fight: ward pit entrance and flanks first, then contest."]))

    dpm_d = delta.get("dpm",0)
    if dpm_d <= -60:
        pris.append(("high","Damage Output (DPM)",
            f"{_num(abs(dpm_d),0)} below peers",
            ["Review where you are during teamfights — are you far back or in auto-attack range?",
             "Ensure your build hits first item powerspike before 15 minutes.",
             "Look at low-DPM games: are you clearing camps while fights are happening?"]))

    deaths_avg = focus.get("deaths",0)
    deaths_std = _g(dist,"deaths","std") or 0
    if deaths_avg >= 6.5 or deaths_std >= 2.5:
        pris.append(("high","Death Reduction / Consistency",
            f"{_num(deaths_avg,1)} deaths/game avg, σ={_num(deaths_std,2)}",
            ["Track the scenarios where you die most — is it early invades, mid-game overextension, or late-game teamfights?",
             "When ahead: take objectives, not more fights. Every unnecessary death when winning snowballs the enemy back.",
             "Deep ward before walking into unwarded enemy territory — most avoidable deaths come from lack of information."]))

    dpg_d = delta.get("dmg_per_gold",0)
    if dpg_d <= -0.10:
        pris.append(("medium","Gold-to-Damage Efficiency",
            f"{_num(dpg_d,3)} per gold vs peers",
            ["Audit your build path — are you buying too many defensive or utility items?",
             "Ensure you're spending gold promptly — unspent gold during a fight is wasted stats.",
             "Compare your completed-item timing vs high-performing jungle players on your champion."]))

    if role == "JUNGLE":
        jcs = _g(art,"early_game_tempo","avg","jungle_cs_before_10") or 0
        jcs_50 = _g(art,"early_game_tempo","percentiles","jungle_cs_before_10_p50") or 60
        if jcs < jcs_50 - 4:
            pris.append(("medium","Jungle Clear Efficiency (pre-10)",
                f"{_num(jcs,1)} CS before min 10 (peers: {_num(jcs_50,0)})",
                ["Practice your clear path in the practice tool — optimal routes save 30–45 seconds per clear.",
                 "Even when ganking, return to complete abandoned camps immediately after.",
                 "Prioritise getting all 6 camps plus both scuttles before your first gank when possible."]))

    if bad_r >= 0.55:
        pris.append(("medium","Game-to-Game Consistency",
            f"{_pct(bad_r)} of games hit 2+ performance flags",
            ["Before each game: set a concrete target (e.g., 7+ CS/min, 40%+ KP, 0 deaths before 15 min).",
             "Review your last 5 flagged games — look for the common trigger (matchup, state of game, macro decision).",
             "If you're 0–2 in a session, take 20 minutes off. Tilt is the single biggest winrate destroyer."]))

    # game length insight
    pgt_raw = art.get("per_game_tags") or []
    long_games = [g for g in pgt_raw if (g.get("duration_min") or 0) >= 30]
    if long_games:
        long_wr = sum(1 for g in long_games if g.get("win"))/len(long_games)
        if long_wr < 0.45:
            pris.append(("high","Late-Game Macro",
                f"{_pct(long_wr)} WR in {len(long_games)} games 30+ min",
                ["When ahead after 25 min: group for Baron, push open lanes, force a decisive fight — don't farm.",
                 "Track your item completion timing. If you're not 3 items by 30 minutes something in your economy is broken.",
                 "Study how to close out leads on your champions — watch VODs of high-elo players on Ekko/Viego in similar situations."]))

    pris.sort(key=lambda x: {"high":0,"medium":1,"low":2}.get(x[0],3))

    items_html = ""
    for priority, area, gap, actions in pris:
        items_html += f"""
<div class="imp-item imp-{priority}">
  <div class="imp-title">{area}</div>
  <div class="imp-meta">Gap: {gap} &nbsp;·&nbsp; Priority: <strong>{'HIGH' if priority=='high' else 'MEDIUM' if priority=='medium' else 'LOW'}</strong></div>
  {''.join(f'<div class="imp-action">{a}</div>' for a in actions)}
</div>"""

    return section_wrap("improvement", 11, "Improvement Priorities",
                        "Evidence-based, highest-leverage areas ranked by impact", items_html)


# ─── HERO SECTION ─────────────────────────────────────────────────────────────

def build_hero(art, focus, summary, delta, player_name):
    role  = summary.get("focus_role","JUNGLE")
    games = summary.get("games",0)
    wr    = summary.get("winrate",0)
    wins  = summary.get("wins",0)
    losses= summary.get("losses",0)
    champs= focus.get("top_champions") or []

    wr_badge_cls = "badge-wr-good" if wr>=0.52 else "badge-wr-bad" if wr<0.48 else "badge-wr-avg"
    wr_display   = f"{wr*100:.0f}% WR"

    tags_raw = art.get("focus_player_tags") or []
    tag_pills = "".join(f'<span class="tag-pill">{t.get("tag","").replace("_"," ")}</span>' for t in tags_raw)
    champ_pills = "".join(f'<span class="badge badge-role" style="font-size:11px">{c[0]} ({c[1]}g)</span>' for c in champs[:4])

    k = focus.get("kills",0); d = focus.get("deaths",0); a = focus.get("assists",0)
    gpm  = focus.get("gpm",0); dpm = focus.get("dpm",0); vis = focus.get("vision",0)
    kda  = focus.get("kda",0); obj = focus.get("dmg_to_objectives",0)

    def delt_html(val, d_val, higher=True, pct=False, dec=1):
        diff = float(d_val or 0)
        cls = "delta-pos" if (diff>=0)==higher else "delta-neg"
        s = f"{'+' if diff>=0 else ''}{diff*100:.{dec}f}%" if pct else f"{'+' if diff>=0 else ''}{diff:.{dec}f}"
        return f'<span class="{cls}" style="font-size:11px">{s} vs peers</span>'

    stats_html = f"""
<div class="hero-stats">
  <div class="hstat"><div class="hstat-label">K / D / A</div><div class="hstat-value" style="font-size:1.1rem">{_num(k,1)} / {_num(d,1)} / {_num(a,1)}</div></div>
  <div class="hstat"><div class="hstat-label">KDA</div><div class="hstat-value">{_num(kda,2)}</div>{delt_html(kda, delta.get('kda',0))}</div>
  <div class="hstat"><div class="hstat-label">Kill Part.</div><div class="hstat-value">{_pct(focus.get('kp',0))}</div>{delt_html(0, delta.get('kp',0), pct=True)}</div>
  <div class="hstat"><div class="hstat-label">CS/game</div><div class="hstat-value">{_num(focus.get('cs',0),0)}</div></div>
  <div class="hstat"><div class="hstat-label">GPM</div><div class="hstat-value">{_num(gpm,0)}</div>{delt_html(gpm, delta.get('gpm',0), dec=0)}</div>
  <div class="hstat"><div class="hstat-label">DPM</div><div class="hstat-value">{_num(dpm,0)}</div>{delt_html(dpm, delta.get('dpm',0), dec=0)}</div>
  <div class="hstat"><div class="hstat-label">Vision</div><div class="hstat-value">{_num(vis,0)}</div>{delt_html(vis, delta.get('vision',0))}</div>
  <div class="hstat"><div class="hstat-label">Obj Dmg</div><div class="hstat-value" style="font-size:1.1rem">{_num(obj,0)}</div>{delt_html(obj, delta.get('dmg_to_objectives',0), dec=0)}</div>
</div>"""

    return f"""
<div class="hero">
<div class="container">
  <div class="hero-inner">
    <div>
      <div class="hero-name">{player_name}</div>
      <div class="hero-meta">
        <span class="badge badge-role">{_role_label(role)}</span>
        <span class="badge {wr_badge_cls}">{wr_display}</span>
        <span style="color:#64748B;font-size:13px">{wins}W – {losses}L &nbsp;·&nbsp; {games} games</span>
      </div>
      <div style="margin-top:10px">{champ_pills}</div>
      <div style="margin-top:8px">{tag_pills}</div>
    </div>
  </div>
  {stats_html}
</div>
</div>"""


# ─── MAIN ASSEMBLY ─────────────────────────────────────────────────────────────

def build_html(art, raw_data, legend, player_name):
    summary = art.get("summary") or {}
    focus   = art.get("focus") or {}
    delta   = art.get("focus_vs_role_delta") or {}
    role    = summary.get("focus_role","JUNGLE")
    cbd     = art.get("focus_champion_breakdown") or []
    pgt     = art.get("per_game_tags") or []

    puuid = _g(art,"focus_identity","focus_puuid") or ""
    rows  = load_per_game(raw_data, puuid) if raw_data else []

    dmg_chart_b64 = chart_dmg_breakdown(focus)

    hero  = build_hero(art, focus, summary, delta, player_name)
    nav_links = "".join(f'<a class="nav-link" href="#{i}">{t}</a>' for i,t in [
        ("scorecard","Scorecard"),("role","Role Analysis"),("patterns","Game Patterns"),
        ("champions","Champions"),("matchups","Matchups"),("trends","Trends"),
        ("consistency","Consistency"),("vision","Vision"),("gamelog","Game Log"),
        ("improvement","Improvement"),
    ])

    sections = "".join([
        f'<section class="section" id="overview"><div class="container">'
        f'<div class="section-header"><span class="section-num">01</span><h2>At a Glance</h2></div>'
        f'<div class="two-col">'
        f'<div class="chart-wrap">{img64(dmg_chart_b64,"damage")}<div class="chart-label">Damage type split</div></div>'
        f'<div class="card"><div class="card-title">Data Context</div>'
        f'<table><tbody>'
        f'<tr><td>Total games</td><td style="font-weight:700">{summary.get("games",0)}</td></tr>'
        f'<tr><td>Queue type</td><td style="font-weight:700">Ranked Solo/Duo</td></tr>'
        f'<tr><td>Blue side games</td><td style="font-weight:700">{_g(art,"context_and_quality","breakdowns","side","BLUE",default=0)}</td></tr>'
        f'<tr><td>Red side games</td><td style="font-weight:700">{_g(art,"context_and_quality","breakdowns","side","RED",default=0)}</td></tr>'
        f'<tr><td>Remakes</td><td style="font-weight:700">{_g(art,"context_and_quality","flags","remake_count",default=0)}</td></tr>'
        f'<tr><td>Primary champion</td><td style="font-weight:700">{(focus.get("top_champions") or [["?",0]])[0][0]}</td></tr>'
        f'<tr><td>Magic dmg to champs</td><td style="font-weight:700">{_num(focus.get("magic_dmg_champs",0),0)}/game</td></tr>'
        f'<tr><td>Physical dmg to champs</td><td style="font-weight:700">{_num(focus.get("phys_dmg_champs",0),0)}/game</td></tr>'
        f'</tbody></table></div></div>'
        f'</div></section>',

        sec_scorecard(art, role, legend),
        sec_role_analysis(art, role, pgt, legend),
        sec_game_patterns(pgt),
        sec_champions(art, cbd, legend),
        sec_matchups(art),
        sec_trends(art),
        sec_consistency(art),
        sec_vision(art),
        sec_game_log(rows, legend),
        sec_improvement(art, role),
    ])

    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{player_name} — LoL Analysis Report</title>
<style>{CSS}</style>
</head>
<body>
{hero}
<nav class="nav"><div class="container nav-inner">{nav_links}</div></nav>
{sections}
<div class="footer"><div class="container">Generated {generated} · lol_report.py · 100 ranked games</div></div>
</body>
</html>"""


# ─── CLI ──────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifacts",   required=True)
    ap.add_argument("--data",        default="")
    ap.add_argument("--legend",      default="")
    ap.add_argument("--rune-legend", default="")
    ap.add_argument("--out",         required=True)
    ap.add_argument("--player",      default="")
    args = ap.parse_args()

    art_path = Path(args.artifacts)
    if not art_path.exists():
        print(f"ERROR: {art_path} not found"); sys.exit(1)

    print(f"Loading artifacts ({art_path.stat().st_size//1024} KB)...")
    art = load_json(art_path)

    raw_data = {}
    if args.data:
        dp = Path(args.data)
        if dp.exists():
            print(f"Loading match data ({dp.stat().st_size//1024//1024} MB)...")
            try: raw_data = load_json(dp)
            except Exception as e: print(f"WARNING: could not load match data: {e}")

    legend = {}
    for lp in [args.legend, args.rune_legend]:
        if lp:
            p = Path(lp)
            if p.exists():
                raw = load_legend(p)
                legend.update(raw)

    player_name = args.player or _g(art,"focus_identity","focus_summonerName") or "Player"
    print(f"Generating report for: {player_name}...")

    out = args.out
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)

    html = build_html(art, raw_data, legend, player_name)
    Path(out).write_text(html, encoding="utf-8")
    print(f"[OK] Report -> {out}  ({len(html)//1024} KB)")

if __name__ == "__main__":
    main()
