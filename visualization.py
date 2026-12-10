"""Plotly (interactive) and Matplotlib (static) charts. Every function returns None when the
required columns are unavailable, so the UI can disable the chart gracefully."""
from __future__ import annotations

import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from . import data_analysis as da

NAVY, BLUE, SKY, TEAL, AMBER, RED, GREY = "#0B1F3A", "#2563EB", "#60A5FA", "#14B8A6", "#F59E0B", "#EF4444", "#94A3B8"
PALETTE = [BLUE, TEAL, AMBER, "#8B5CF6", "#EC4899", SKY, "#22C55E", RED, "#64748B", "#A16207"]
STATUS_COLORS = {"In stock": BLUE, "Low stock": AMBER, "Out of stock": RED, "Discontinued": GREY, "Unknown": "#CBD5E1"}
CSCALE = [[0, "#93C5FD"], [1, "#1E3A8A"]]
MAX_SCATTER_POINTS = 5000
MAX_CATEGORIES = 25


def _style(fig: go.Figure, title: str, x: str | None = None, y: str | None = None, height: int = 400,
           legend: bool = True) -> go.Figure:
    fig.update_layout(
        template="plotly_white", height=height, showlegend=legend,
        title=dict(text=title, x=0.01, font=dict(size=16, color=NAVY)),
        margin=dict(l=50, r=20, t=60, b=50), font=dict(family="Segoe UI, Inter, sans-serif", color=NAVY),
        paper_bgcolor="white", plot_bgcolor="white", hoverlabel=dict(bgcolor="white", font_size=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1.0),
    )
    if x is not None:
        fig.update_xaxes(title_text=x, gridcolor="#EEF2F7")
    if y is not None:
        fig.update_yaxes(title_text=y, gridcolor="#EEF2F7")
    return fig


def _num(df, col):
    return pd.to_numeric(df[col], errors="coerce").astype("float64")


def _top_categories(df: pd.DataFrame, k: int = MAX_CATEGORIES):
    vc = df["category"].astype(str).value_counts()
    return list(vc.index[:k]), len(vc) > k


# 1 ---------------------------------------------------------------------------
def category_bar(df: pd.DataFrame) -> go.Figure | None:
    if not da.has_cols(df, "category"):
        return None
    vc = df["category"].astype(str).value_counts()
    note = ""
    if len(vc) > MAX_CATEGORIES:
        vc, note = vc.head(MAX_CATEGORIES), f" (top {MAX_CATEGORIES} of {df['category'].nunique()})"
    share = vc / vc.sum() * 100 if vc.sum() else vc
    fig = go.Figure(go.Bar(
        x=vc.index, y=vc.values, marker=dict(color=vc.values, colorscale=CSCALE),
        customdata=np.round(share.values, 1),
        hovertemplate="<b>%{x}</b><br>Products: %{y:,}<br>Share: %{customdata}%<extra></extra>"))
    return _style(fig, f"Products per category{note}", "Category", "Number of products", legend=False)


# 2 ---------------------------------------------------------------------------
def price_histogram(df: pd.DataFrame, bins: int = 40) -> go.Figure | None:
    if not da.has_cols(df, "price"):
        return None
    p = _num(df, "price").dropna()
    edges = np.histogram_bin_edges(p.to_numpy(), bins=bins)
    sources = df["source"].astype(str).unique() if "source" in df.columns else ["All"]
    fig = go.Figure()
    for i, src in enumerate(sources[:8]):
        sub = df[df["source"].astype(str) == src] if "source" in df.columns else df
        h = da.histogram(sub["price"], edges=edges)
        fig.add_bar(x=(h["left"] + h["right"]) / 2, y=h["count"], name=str(src), marker_color=PALETTE[i % len(PALETTE)],
                    customdata=np.stack([h["left"], h["right"]], axis=-1),
                    hovertemplate="Price %{customdata[0]:.2f} - %{customdata[1]:.2f}<br>Products: %{y:,}<extra>" + str(src) + "</extra>")
    fig.update_layout(barmode="stack", bargap=0.02)
    fig.add_vline(x=float(p.mean()), line_dash="dash", line_color=RED, annotation_text=f"mean {p.mean():.2f}", annotation_position="top")
    fig.add_vline(x=float(p.median()), line_dash="dot", line_color=TEAL, annotation_text=f"median {p.median():.2f}", annotation_position="bottom")
    return _style(fig, "Price distribution", "Price", "Number of products", legend=len(sources) > 1)


# 3 ---------------------------------------------------------------------------
def rating_distribution(df: pd.DataFrame) -> go.Figure | None:
    if not da.has_cols(df, "rating"):
        return None
    r = _num(df, "rating").round(1)
    sources = df["source"].astype(str).unique() if "source" in df.columns else ["All"]
    fig = go.Figure()
    for i, src in enumerate(sources[:8]):
        sub = r[df["source"].astype(str) == src] if "source" in df.columns else r
        vc = sub.dropna().value_counts().sort_index()
        fig.add_bar(x=vc.index, y=vc.values, name=str(src), marker_color=PALETTE[i % len(PALETTE)],
                    hovertemplate="Rating %{x}<br>Products: %{y:,}<extra>" + str(src) + "</extra>")
    fig.update_layout(barmode="stack")
    return _style(fig, "Rating distribution", "Rating (0-5)", "Number of products", legend=len(sources) > 1)


# 4 ---------------------------------------------------------------------------
def cost_vs_price(df: pd.DataFrame) -> go.Figure | None:
    if not da.has_cols(df, "cost", "price"):
        return None
    d = df.dropna(subset=["cost", "price"])
    total = len(d)
    if total == 0:
        return None
    if total > MAX_SCATTER_POINTS:
        d = d.sample(MAX_SCATTER_POINTS, random_state=42)
    fig = go.Figure()
    cats, _ = _top_categories(d, 10) if "category" in d.columns else ([None], False)
    for i, cat in enumerate(cats):
        sub = d[d["category"].astype(str) == cat] if cat is not None else d
        fig.add_trace(go.Scattergl(
            x=_num(sub, "cost"), y=_num(sub, "price"), mode="markers", name=str(cat or "Products"),
            marker=dict(size=5, opacity=0.55, color=PALETTE[i % len(PALETTE)]),
            customdata=np.stack([sub["sku"].astype(str), sub["product_name"].astype(str),
                                 sub["margin_pct"].round(1) if "margin_pct" in sub.columns else np.zeros(len(sub))], axis=-1),
            hovertemplate="<b>%{customdata[0]}</b> %{customdata[1]}<br>Cost: %{x:.2f}<br>Price: %{y:.2f}<br>Margin: %{customdata[2]}%<extra></extra>"))
    hi = float(max(d["cost"].max(), d["price"].max()))
    fig.add_trace(go.Scatter(x=[0, hi], y=[0, hi], mode="lines", name="Break-even (price = cost)",
                             line=dict(color=RED, dash="dash"), hoverinfo="skip"))
    suffix = f" - random sample of {len(d):,} of {total:,} products" if total > MAX_SCATTER_POINTS else ""
    return _style(fig, f"Cost vs selling price{suffix}", "Cost", "Price", height=460)


# 5 ---------------------------------------------------------------------------
def stock_availability(df: pd.DataFrame) -> go.Figure | None:
    t = da.stock_status_counts(df)
    if t.empty or (len(t) == 1 and t["status"].iloc[0] == "Unknown"):
        return None
    fig = go.Figure(go.Bar(
        x=t["status"], y=t["products"], marker_color=[STATUS_COLORS.get(s, GREY) for s in t["status"]],
        text=[f"{v:.1f}%" for v in t["share_%"]], textposition="outside", customdata=t["share_%"].round(2),
        hovertemplate="<b>%{x}</b><br>Products: %{y:,}<br>Share: %{customdata}%<extra></extra>"))
    return _style(fig, "Stock availability", "Availability status", "Number of products", legend=False)


# 6 ---------------------------------------------------------------------------
def discontinued_vs_active(df: pd.DataFrame) -> go.Figure | None:
    if not da.has_cols(df, "discontinued"):
        return None
    d = df.dropna(subset=["discontinued"])
    flag = d["discontinued"].astype("boolean")
    active, disc = int((flag == False).sum()), int((flag == True).sum())  # noqa: E712
    fig = make_subplots(rows=1, cols=2, specs=[[{"type": "domain"}, {"type": "xy"}]],
                        column_widths=[0.35, 0.65], subplot_titles=("Overall", "By category (share %)"))
    fig.add_trace(go.Pie(labels=["Active", "Discontinued"], values=[active, disc], hole=0.55,
                         marker=dict(colors=[BLUE, GREY]), textinfo="percent",
                         hovertemplate="%{label}: %{value:,} (%{percent})<extra></extra>"), 1, 1)
    if da.has_cols(d, "category"):
        cats, _ = _top_categories(d, 15)
        sub = d[d["category"].astype(str).isin(cats)]
        ct = pd.crosstab(sub["category"].astype(str), sub["discontinued"].astype(bool).map({True: "Discontinued", False: "Active"}))
        ct = ct.reindex(columns=["Active", "Discontinued"], fill_value=0)
        pct = ct.div(ct.sum(axis=1), axis=0) * 100
        for name, color in (("Active", BLUE), ("Discontinued", GREY)):
            fig.add_trace(go.Bar(x=pct.index, y=pct[name], name=name, marker_color=color, customdata=ct[name],
                                 hovertemplate="%{x}<br>" + name + ": %{y:.1f}% (%{customdata:,} products)<extra></extra>"), 1, 2)
        fig.update_layout(barmode="stack")
    return _style(fig, "Active vs discontinued products", height=400)


# 7 ---------------------------------------------------------------------------
def website_comparison(df: pd.DataFrame) -> go.Figure | None:
    s = da.source_stats(df)
    if s.empty:
        return None
    labels = [f"{r.source}" + (f" ({r.currency})" if r.currency else "") for r in s.itertuples()]
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Products per source", "Average price per source (not currency-converted)"))
    fig.add_trace(go.Bar(x=labels, y=s["products"], marker_color=BLUE, name="Products",
                         hovertemplate="%{x}<br>Products: %{y:,}<extra></extra>"), 1, 1)
    if s["avg_price"].notna().any():
        fig.add_trace(go.Bar(x=labels, y=s["avg_price"], marker_color=TEAL, name="Avg price", customdata=s["median_price"],
                             hovertemplate="%{x}<br>Avg price: %{y:.2f}<br>Median: %{customdata:.2f}<extra></extra>"), 1, 2)
    return _style(fig, "Website / dataset comparison", height=400, legend=False)


# 8 ---------------------------------------------------------------------------
def category_avg_price(df: pd.DataFrame) -> go.Figure | None:
    cs = da.category_stats(df)
    if cs.empty or "avg_price" not in cs.columns:
        return None
    cs = cs.sort_values("avg_price", ascending=False).head(MAX_CATEGORIES)
    fig = go.Figure(go.Bar(
        x=cs["category"], y=cs["avg_price"], marker=dict(color=cs["avg_price"], colorscale=CSCALE),
        customdata=np.stack([cs["min_price"], cs["max_price"], cs["products"]], axis=-1),
        hovertemplate="<b>%{x}</b><br>Avg price: %{y:.2f}<br>Range: %{customdata[0]:.2f} - %{customdata[1]:.2f}<br>Products: %{customdata[2]:,}<extra></extra>"))
    return _style(fig, "Average price by category", "Category", "Average price", legend=False)


# 9 ---------------------------------------------------------------------------
def profitability(df: pd.DataFrame) -> go.Figure | None:
    cs = da.category_stats(df)
    if cs.empty or "avg_margin_pct" not in cs.columns:
        return None
    cs = cs.sort_values("avg_margin_pct", ascending=False).head(MAX_CATEGORIES)
    two = "total_profit_on_stock" in cs.columns and cs["total_profit_on_stock"].notna().any()
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=cs["category"], y=cs["avg_margin_pct"], name="Avg margin %", marker_color=BLUE,
                hovertemplate="<b>%{x}</b><br>Avg margin: %{y:.1f}%<extra></extra>")
    if two:
        fig.add_trace(go.Scatter(x=cs["category"], y=cs["total_profit_on_stock"], name="Potential profit on stock",
                                 mode="lines+markers", line=dict(color=AMBER, width=3),
                                 hovertemplate="<b>%{x}</b><br>Potential profit on stock: %{y:,.0f}<extra></extra>"), secondary_y=True)
    _style(fig, "Profitability by category", "Category", None)
    fig.update_yaxes(title_text="Average margin (%)", rangemode="tozero", secondary_y=False)
    if two:
        fig.update_yaxes(title_text="Potential profit on stock (units x unit profit)", secondary_y=True, showgrid=False)
    return fig


# 10 --------------------------------------------------------------------------
def top10_comparison(df: pd.DataFrame, by: str = "price") -> go.Figure | None:
    t = da.top_n(df, by, 10, tie_break="price" if by != "price" else None)
    if t.empty:
        return None
    labels = (t["sku"].astype(str) + " - " + t["product_name"].astype(str)).tolist()
    fig = go.Figure()
    if by == "price":
        fig.add_bar(y=labels, x=t["price"], name="Price", orientation="h", marker_color=BLUE,
                    hovertemplate="%{y}<br>Price: %{x:.2f}<extra></extra>")
        if "cost" in t.columns and t["cost"].notna().any():
            fig.add_bar(y=labels, x=t["cost"], name="Cost", orientation="h", marker_color=GREY,
                        hovertemplate="%{y}<br>Cost: %{x:.2f}<extra></extra>")
        title, xt = "Top 10 highest-priced products: price vs cost", "Amount"
    else:
        fig.add_bar(y=labels, x=t["rating"], name="Rating", orientation="h", marker_color=TEAL,
                    customdata=t["price"] if "price" in t.columns else None,
                    hovertemplate="%{y}<br>Rating: %{x:.1f}<br>Price: %{customdata:.2f}<extra></extra>")
        title, xt = "Top 10 highest-rated products (ties broken by price)", "Rating"
    fig.update_layout(barmode="group", yaxis=dict(autorange="reversed"))
    return _style(fig, title, xt, None, height=460)


# Trend (only when real history exists) ---------------------------------------
def price_trend_chart(trend: pd.DataFrame | None) -> go.Figure | None:
    if trend is None or trend.empty:
        return None
    fig = go.Figure()
    for i, (src, g) in enumerate(trend.groupby("source", observed=True)):
        fig.add_trace(go.Scatter(x=g["scraped_date"], y=g["avg_price"], mode="lines+markers", name=str(src),
                                 line=dict(color=PALETTE[i % len(PALETTE)]),
                                 hovertemplate="%{x}<br>Avg price: %{y:.2f}<extra>" + str(src) + "</extra>"))
    return _style(fig, "Average scraped price over time", "Scrape date", "Average price")


# ------------------------------------------------------------------ matplotlib
def static_summary_figure(df: pd.DataFrame):
    """Static 2x3 overview (Matplotlib) suitable for reports. Returns a Figure or None."""
    if len(df) == 0:
        return None
    fig, axes = plt.subplots(2, 3, figsize=(16, 9))
    fig.suptitle("Product Data - Static Overview", fontsize=16, color=NAVY, fontweight="bold")

    def _off(ax, msg):
        ax.text(0.5, 0.5, msg, ha="center", va="center", color=GREY)
        ax.set_axis_off()

    ax = axes[0, 0]
    if da.has_cols(df, "category"):
        vc = df["category"].astype(str).value_counts().head(12)
        ax.barh(vc.index[::-1], vc.values[::-1], color=BLUE)
        ax.set_title("Products per category"); ax.set_xlabel("Products")
    else:
        _off(ax, "category unavailable")
    ax = axes[0, 1]
    if da.has_cols(df, "price"):
        p = _num(df, "price").dropna()
        ax.hist(p, bins=40, color=TEAL, edgecolor="white")
        ax.axvline(p.mean(), color=RED, ls="--", label=f"mean {p.mean():.1f}"); ax.legend()
        ax.set_title("Price distribution"); ax.set_xlabel("Price"); ax.set_ylabel("Products")
    else:
        _off(ax, "price unavailable")
    ax = axes[0, 2]
    if da.has_cols(df, "rating"):
        ax.hist(_num(df, "rating").dropna(), bins=25, color=BLUE, edgecolor="white")
        ax.set_title("Rating distribution"); ax.set_xlabel("Rating"); ax.set_ylabel("Products")
    else:
        _off(ax, "rating unavailable")
    ax = axes[1, 0]
    if da.has_cols(df, "cost", "price"):
        d = df.dropna(subset=["cost", "price"])
        hb = ax.hexbin(_num(d, "cost"), _num(d, "price"), gridsize=40, cmap="Blues", mincnt=1)
        fig.colorbar(hb, ax=ax, label="Products")
        hi = float(max(d["cost"].max(), d["price"].max()))
        ax.plot([0, hi], [0, hi], color=RED, ls="--", lw=1, label="break-even"); ax.legend(loc="upper left")
        ax.set_title("Cost vs price (density)"); ax.set_xlabel("Cost"); ax.set_ylabel("Price")
    else:
        _off(ax, "cost/price unavailable")
    ax = axes[1, 1]
    cs = da.category_stats(df)
    if not cs.empty and "avg_margin_pct" in cs.columns:
        cs = cs.sort_values("avg_margin_pct").tail(12)
        ax.barh(cs["category"], cs["avg_margin_pct"], color=TEAL)
        ax.set_title("Average margin % by category"); ax.set_xlabel("Margin %")
    else:
        _off(ax, "margin unavailable (needs cost & price)")
    ax = axes[1, 2]
    t = da.stock_status_counts(df)
    if not t.empty:
        ax.pie(t["products"], labels=t["status"], autopct="%1.1f%%", colors=[STATUS_COLORS.get(s, GREY) for s in t["status"]],
               wedgeprops=dict(width=0.45, edgecolor="white"))
        ax.set_title("Availability status")
    else:
        _off(ax, "stock unavailable")
    for a in axes.flat:
        for sp in ("top", "right"):
            a.spines[sp].set_visible(False)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    return fig


def fig_to_png_bytes(fig, dpi: int = 150) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()
