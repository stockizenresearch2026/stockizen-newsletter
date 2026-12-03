"""Stockizen-styled index chart: candles, 20/50 DMA, pivot zones."""
import pathlib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = pathlib.Path(__file__).resolve().parent.parent
for f in (ROOT / "assets" / "fonts").glob("*.ttf"):
    font_manager.fontManager.addfont(str(f))
FONT = "Poppins" if any("Poppins" in f.name for f in font_manager.fontManager.ttflist) else "DejaVu Sans"

INK, MUTED, GRID = "#111111", "#6b6b6b", "#ececec"
UP, DOWN = "#0a8f4c", "#d1342f"
YELLOW, BLUE = "#FFD400", "#2f6fdf"


def draw_index_chart(full, name, tech, path, window=60):
    full = full.copy()
    full["dma20"] = full["Close"].rolling(20).mean()   # computed on full history
    full["dma50"] = full["Close"].rolling(50).mean()
    h = full.tail(window)
    x = range(len(h))

    plt.rcParams.update({"font.family": FONT})
    fig, ax = plt.subplots(figsize=(9, 6), dpi=120)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    for i, (o, hi, lo, c) in enumerate(zip(h.Open, h.High, h.Low, h.Close)):
        col = UP if c >= o else DOWN
        ax.vlines(i, lo, hi, color=col, linewidth=1.2)
        ax.add_patch(plt.Rectangle((i - 0.32, min(o, c)), 0.64, max(abs(c - o), 0.0001),
                                   color=col, linewidth=0))

    ax.plot(x, h["dma20"], color=BLUE, linewidth=2.4, label="20 DMA")
    ax.plot(x, h["dma50"], color=YELLOW, linewidth=2.8, label="50 DMA")

    # Pivot zones for the next session (dashed lines, values in the header)
    n = len(h)
    lo_all, hi_all = min(h.Low.min(), tech["s1"]), max(h.High.max(), tech["r1"])
    for lvl, col in ((tech["r1"], DOWN), (tech["pivot"], MUTED), (tech["s1"], UP)):
        ax.hlines(lvl, n - 15, n + 1, colors=col, linestyles="--", linewidth=1.6)
    last = h["Close"].iloc[-1]
    ax.text(n + 1.6, last, f"{last:,.0f}", fontsize=15, fontweight="bold", color="white", va="center",
            bbox=dict(boxstyle="round,pad=0.3", fc=INK, ec=INK))
    x0 = 0.985
    for lab, val, col in (("S1", tech["s1"], UP), ("Pivot", tech["pivot"], MUTED), ("R1", tech["r1"], DOWN)):
        t = fig.text(x0, 0.895, f"{lab} {val:,.0f}", fontsize=15, fontweight="bold", color=col, ha="right")
        fig.canvas.draw()
        x0 -= t.get_window_extent().width / fig.bbox.width + 0.025

    step = max(1, n // 4)
    ax.set_xticks(list(range(0, n, step)))
    ax.set_xticklabels([d.strftime("%d %b") for d in h.index[::step]], fontsize=14, color=MUTED)
    ax.tick_params(axis="y", labelsize=14, colors=MUTED)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="y", color=GRID, linewidth=1)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.set_xlim(-1, n + 9)

    pad = (hi_all - lo_all) * 0.08
    ax.set_ylim(lo_all - pad, hi_all + pad)

    fig.text(0.015, 0.95, name, fontsize=24, fontweight="bold", color=INK)
    fig.text(0.015, 0.895, f"Daily · {n} sessions · {tech['as_of']}", fontsize=14, color=MUTED)
    ax.legend(loc="upper left", bbox_to_anchor=(0.0, 1.0), frameon=False, fontsize=14, ncol=2)
    fig.text(0.985, 0.012, "stockizenresearch.com", fontsize=12, color=MUTED, ha="right")
    fig.subplots_adjust(left=0.1, right=0.98, top=0.82, bottom=0.09)
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def sparkline(closes, path, width_px=240, height_px=72):
    """Small 1-month trend line, green if up over the period, red if down."""
    plt.rcParams.update({"font.family": FONT})
    dpi = 120
    fig, ax = plt.subplots(figsize=(width_px / dpi * 2, height_px / dpi * 2), dpi=dpi)  # 2x for retina
    c = list(closes)
    col = UP if c[-1] >= c[0] else DOWN
    ax.plot(range(len(c)), c, color=col, linewidth=3.2, solid_capstyle="round")
    lo = min(c)
    ax.fill_between(range(len(c)), c, lo - (max(c) - lo) * 0.15, color=col, alpha=0.10)
    ax.scatter([len(c) - 1], [c[-1]], color=col, s=40, zorder=3)
    ax.set_xlim(-0.5, len(c) - 0.3)
    ax.set_ylim(lo - (max(c) - lo) * 0.15, max(c) + (max(c) - lo) * 0.12)
    ax.axis("off")
    fig.subplots_adjust(0, 0, 1, 1)
    fig.savefig(path, transparent=True)
    plt.close(fig)


def draw_today_chart(ohlc, name, levels, close, path, window=30):
    """Today's map. Top: candles + EMA 10/20/50 + today's levels in a TODAY lane.
    Bottom: RSI(14) with 70/30 bands. `ohlc` rows come from data.json
    (t, o, h, l, c, e10, e20, e50, rsi); `levels` = [(label, value, kind)]."""
    NAVY, EM = "#0B2545", "#0E8A5F"
    E10, E20, E50 = "#F59E0B", "#2563EB", "#7C3AED"
    rows = ohlc[-window:]
    n = len(rows)
    plt.rcParams.update({"font.family": FONT})
    fig, (ax, rx) = plt.subplots(2, 1, figsize=(7.2, 8.0), dpi=120, sharex=True,
                                 gridspec_kw={"height_ratios": [3.2, 1], "hspace": 0.06})
    fig.patch.set_facecolor("white")
    # candles
    for i, r in enumerate(rows):
        col = UP if r["c"] >= r["o"] else DOWN
        ax.vlines(i, r["l"], r["h"], color=col, linewidth=1.3)
        ax.add_patch(plt.Rectangle((i - 0.34, min(r["o"], r["c"])), 0.68, max(abs(r["c"] - r["o"]), 0.0001),
                                   color=col, linewidth=0))
    # EMAs (computed on full history in fetch_market, so they are settled)
    last = rows[-1]
    for key, col, lab in (("e10", E10, "10 EMA"), ("e20", E20, "20 EMA"), ("e50", E50, "50 EMA")):
        pts = [(i, r[key]) for i, r in enumerate(rows) if r.get(key)]
        if pts:
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color=col, linewidth=2.2,
                    label=f"{lab} {last.get(key, 0):,.0f}")
    lane0, lane1 = n + 0.5, n + 4
    ax.axvspan(lane0, lane1, color="#E8F4EE", zorder=0)
    rx.axvspan(lane0, lane1, color="#E8F4EE", zorder=0)
    ax.text((lane0 + lane1) / 2, 1.0, "TODAY", transform=ax.get_xaxis_transform(), ha="center", va="bottom",
            fontsize=15, fontweight="bold", color=NAVY)
    vals = [v for _, v, _ in levels] + [r["l"] for r in rows] + [r["h"] for r in rows] + \
           [r[k] for r in rows for k in ("e10", "e20", "e50") if r.get(k)]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.05
    ax.set_ylim(lo - pad, hi + pad)
    span = (hi - lo + 2 * pad)
    gap = span * 0.075
    placed = []
    for lab, v, kind in sorted(levels, key=lambda x: -x[1]):
        col = {"res": DOWN, "sup": UP, "piv": NAVY}.get(kind, INK)
        ax.hlines(v, n - 6, lane1, colors=col, linestyles="--", linewidth=1.4)
        ty = v if not placed else min(v, placed[-1] - gap)
        placed.append(ty)
        ax.plot([lane1, lane1 + 0.3], [v, ty], color=col, linewidth=1.2, clip_on=False)
        ax.text(lane1 + 0.3, ty, f"{lab} {v:,.0f}", fontsize=14, fontweight="bold", color="white",
                va="center", bbox=dict(boxstyle="round,pad=0.25", fc=col, ec=col))
    ax.hlines(close, n - 1, lane0, colors=INK, linewidth=1.1)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.tick_params(axis="y", labelsize=15, colors=MUTED)
    ax.grid(axis="y", color=GRID, linewidth=1)
    for sp in ("top", "right", "left", "bottom"):
        ax.spines[sp].set_visible(False)
    leg = ax.legend(loc="upper left", frameon=False, fontsize=13, handlelength=1.4, borderaxespad=0.2)
    # RSI(14) panel
    rs = [(i, r["rsi"]) for i, r in enumerate(rows) if r.get("rsi") is not None]
    rx.axhspan(30, 70, color="#F3F5F8", zorder=0)
    rx.axhline(70, color=DOWN, linestyle="--", linewidth=1.1)
    rx.axhline(30, color=UP, linestyle="--", linewidth=1.1)
    if rs:
        rx.plot([p[0] for p in rs], [p[1] for p in rs], color=NAVY, linewidth=2.2)
        lv = rs[-1][1]
        rx.text(lane1 + 0.3, lv, f"RSI {lv:.0f}", fontsize=14, fontweight="bold", color="white", va="center",
                bbox=dict(boxstyle="round,pad=0.25", fc=NAVY, ec=NAVY))
    rx.set_ylim(15, 85)
    rx.set_yticks([30, 50, 70])
    rx.tick_params(axis="y", labelsize=13, colors=MUTED)
    rx.text(-0.6, 18, "RSI (14)", fontsize=13, fontweight="bold", color=NAVY, va="bottom")
    for sp in ("top", "right", "left"):
        rx.spines[sp].set_visible(False)
    rx.spines["bottom"].set_color(GRID)
    step = max(1, n // 4)
    rx.set_xticks(list(range(0, n, step)))
    rx.set_xticklabels([r["t"] for r in rows[::step]], fontsize=14, color=MUTED)
    rx.set_xlim(-1, lane1 + 13)
    fig.text(0.015, 0.955, name, fontsize=26, fontweight="bold", color=NAVY)
    fig.text(0.015, 0.918, f"{n} sessions · EMA 10/20/50 · RSI(14)", fontsize=14, color=MUTED)
    fig.text(0.985, 0.008, "Stockizen Research", fontsize=12, color=MUTED, ha="right")
    fig.subplots_adjust(left=0.15, right=0.99, top=0.885, bottom=0.06)
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    try:                                   # 128-colour PNG: much smaller, loads fast on mobile data
        from PIL import Image
        Image.open(path).convert("RGB").quantize(colors=128, method=Image.Quantize.MEDIANCUT).save(path, optimize=True)
    except Exception:
        pass
