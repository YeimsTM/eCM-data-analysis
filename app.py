"""
Split eCircuitMania dashboard — reads directly from Delta Lake tables.

Navigation is button-based (Global / Competition / Map / Lineup / Player)
instead of a sidebar. Picking a non-Global view shows a dropdown to choose
the specific entity, plus a "Refine this view" container with local
filters for the other dimensions. Every metric/chart/table in the view is
built from the resulting filtered dataframe.

Run with:  streamlit run app.py
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from deltalake import DeltaTable

DELTA_DIR = "data/bronze"

st.set_page_config(page_title="Split eCircuitMania Dashboard", layout="wide")
st.logo("images/Split_Purple_White.png")


@st.cache_data
def load_table(name: str) -> pd.DataFrame:
    return DeltaTable(f"{DELTA_DIR}/{name}").to_pandas()


competitions = load_table("competitions")
lineups = load_table("lineups")
stats = load_table("stats")

st.title("🏁 Split eCircuitMania Dashboard")

# ---------------------------------------------------------------------------
# Navigation: buttons instead of a sidebar. Clicking one sets the active
# view; Streamlit reruns the script on every click, so the state is already
# updated by the time the VIEW sections below read it.
# ---------------------------------------------------------------------------
NAV_ITEMS = [
    ("global", "🌐 Global"),
    ("competition", "🏆 Competition"),
    ("map", "🗺️ Map"),
    ("lineup", "👥 Lineup"),
    ("player", "🧑 Player"),
]

if "view" not in st.session_state:
    st.session_state.view = "global"

nav_cols = st.columns(len(NAV_ITEMS))
clicked = None
for col, (key, label) in zip(nav_cols, NAV_ITEMS):
    is_active = st.session_state.view == key
    if col.button(label, width="stretch", type="primary" if is_active else "secondary"):
        clicked = key

if clicked is not None and clicked != st.session_state.view:
    st.session_state.view = clicked
    st.rerun()

view = st.session_state.view

ALL_DIMS = ["Map", "Lineup", "Player", "Competition"]


# ---------------------------------------------------------------------------
# Reusable render helpers
# ---------------------------------------------------------------------------
def render_local_filters(
    base_df: pd.DataFrame,
    dims: list[str],
    key_prefix: str,
    title: str = "Refine this view",
) -> tuple[pd.DataFrame, list[dict]]:
    """In-page filter row for the given dimensions, with an Include/Exclude
    toggle per dimension. Returns the filtered dataframe plus the list of
    filters actually applied, so callers can replay the same conditions
    against a different base dataframe (e.g. for a comparison group)."""
    st.markdown(f"**{title}**")

    view_df = base_df.copy()
    applied_filters: list[dict] = []

    for dim in dims:
        c1, c2 = st.columns([3, 1])

        options = sorted(view_df[dim].dropna().unique().tolist())

        selected = c1.multiselect(
            dim,
            options,
            key=f"{key_prefix}_{dim}_values",
            placeholder="All",
        )

        mode = c2.radio(
            "Mode",
            ["Include", "Exclude"],
            label_visibility="collapsed",
            key=f"{key_prefix}_{dim}_mode",
        )

        if selected:
            if mode == "Include":
                view_df = view_df[view_df[dim].isin(selected)]
            else:
                view_df = view_df[~view_df[dim].isin(selected)]
            applied_filters.append({"dim": dim, "mode": mode, "values": selected})

    return view_df, applied_filters


def apply_filters(df: pd.DataFrame, filters: list[dict]) -> pd.DataFrame:
    """Replays the filters returned by render_local_filters against any df."""
    for f in filters:
        if f["mode"] == "Include":
            df = df[df[f["dim"]].isin(f["values"])]
        else:
            df = df[~df[f["dim"]].isin(f["values"])]
    return df


def grouped_averages(df: pd.DataFrame, group_col: str, sort_col: str = "PAC") -> pd.DataFrame:
    return (
        df.groupby(group_col, as_index=False)[["CON", "PAC", "AFP"]]
        .mean()
        .round(1)
        .sort_values(sort_col, ascending=False)
    )


def top_n(df: pd.DataFrame, metric: str, n: int = 3) -> pd.DataFrame:
    cols = ["Player", "Lineup", "Competition", "Map", metric]
    return df.sort_values(metric, ascending=False).head(n)[cols]


def render_dimension_tabs(
    df: pd.DataFrame, dims: list[str], sort_col: str = "PAC", hide_index: bool = False
) -> None:
    tabs = st.tabs([f"By {d}" for d in dims])
    for tab, dim in zip(tabs, dims):
        with tab:
            st.dataframe(
                grouped_averages(df, dim, sort_col=sort_col),
                width="stretch",
                hide_index=hide_index,
            )


def render_best_performance(df: pd.DataFrame, title: str = "Best performances") -> None:
    st.subheader(title)
    t1, t2, t3 = st.tabs(["Top 3 CON", "Top 3 PAC", "Top 3 AFP"])
    with t1:
        st.dataframe(top_n(df, "CON"), width="stretch", hide_index=True)
    with t2:
        st.dataframe(top_n(df, "PAC"), width="stretch", hide_index=True)
    with t3:
        st.dataframe(top_n(df, "AFP"), width="stretch", hide_index=True)


def render_total_averages(df: pd.DataFrame) -> None:
    st.subheader("Metrics")
    tot1, tot2, tot3 = st.columns(3)
    tot1.metric("Average consistency", f"{df['CON'].mean():.1f}")
    tot2.metric("Average pace", f"{df['PAC'].mean():.1f}")
    tot3.metric("Average finish percentile", f"{df['AFP'].mean():.1f}")


def render_total_averages_with_delta(
    df: pd.DataFrame,
    comparison_df: pd.DataFrame,
    caption: str = "Percentage is calculated vs average of all other players under the same refine filters",
) -> None:
    """Same three metric cards, but each shows a delta = % difference between
    this player's average and the average of the comparison group. The
    comparison group's raw average is shown on hover."""
    st.subheader("Metrics")
    st.caption(caption)
    cols = st.columns(3)
    specs = [("CON", "Average consistency"), ("PAC", "Average pace"), ("AFP", "Average finish percentile")]
    for col, (metric, label) in zip(cols, specs):
        current_avg = df[metric].mean()
        other_avg = comparison_df[metric].mean() if not comparison_df.empty else None
        delta_str = None
        help_str = None
        if other_avg is not None and pd.notna(other_avg):
            help_str = f"Comparison group average: {other_avg:.1f}"
            if other_avg != 0:
                pct = (current_avg - other_avg) / other_avg * 100
                delta_str = f"{pct:+.1f}%"
        col.metric(label, f"{current_avg:.1f}", delta=delta_str, help=help_str)


def render_afp_leaderboard(df: pd.DataFrame, red_line: bool = False) -> None:
    st.subheader("Average Finish Percentile (AFP) leaderboard")
    leaderboard = (
        df.groupby("Player", as_index=False)["AFP"]
        .mean()
        .sort_values("AFP", ascending=False)
        .head(20)
    )
    fig = px.bar(leaderboard, x="Player", y="AFP", title="Top 20 players by average AFP")
    if red_line:
        fig.add_hline(y=50, line_dash="dash", line_color="red", annotation_text="AFP = 50")
    st.plotly_chart(fig, width="stretch")


def render_con_pac_scatter(
    points_df: pd.DataFrame, lines_basis_df: pd.DataFrame, title: str = "CON vs PAC, with each lineup's average marked"
) -> None:
    st.subheader("Consistency (CON) vs Pace (PAC)")

    unique_lineups = sorted(lines_basis_df["Lineup"].unique())
    palette = px.colors.qualitative.Plotly
    lineup_colors = {lu: palette[i % len(palette)] for i, lu in enumerate(unique_lineups)}

    hover_cols = [c for c in ["Player", "Map"] if c in points_df.columns]

    fig2 = px.scatter(
        points_df,
        x="PAC",
        y="CON",
        color="Lineup",
        color_discrete_map=lineup_colors,
        hover_data=hover_cols,
        title=title,
    )

    lineup_averages = lines_basis_df.groupby("Lineup")[["CON", "PAC"]].mean()
    for lineup, row in lineup_averages.iterrows():
        color = lineup_colors[lineup]
        fig2.add_hline(
            y=row["CON"],
            line_dash="dot",
            line_color=color,
            opacity=0.6,
            annotation_text=f"{lineup} avg CON: {row['CON']:.1f}",
            annotation_position="top left",
            annotation_font_color=color,
            annotation_font_size=10,
        )
        fig2.add_vline(
            x=row["PAC"],
            line_dash="dot",
            line_color=color,
            opacity=0.6,
            annotation_text=f"{lineup} avg PAC: {row['PAC']:.1f}",
            annotation_position="top right",
            annotation_font_color=color,
            annotation_font_size=10,
        )

    st.plotly_chart(fig2, width="stretch")
    if len(unique_lineups) > 8:
        st.caption(
            "Tip: with this many lineups shown, the average lines and labels can get busy — "
            "use the local Lineup filter above to narrow it down."
        )


def render_raw_table(df: pd.DataFrame, sort_col: str | None = "PAC", hide_index: bool = True) -> None:
    st.subheader("Raw stats table")
    if sort_col:
        df = df.sort_values(sort_col, ascending=False)
    st.dataframe(df, width="stretch", hide_index=hide_index)


def render_competition_timeline(competitions_df: pd.DataFrame) -> None:
    """Plotly timeline: Start date on the x-axis, one marker per competition
    with alternating above/below text labels connected by thin leader lines,
    plus native hover showing the name and exact date."""
    st.subheader("Competition timeline")

    timeline_df = competitions_df.sort_values("Start date").reset_index(drop=True)
    dates = timeline_df["Start date"]
    names = timeline_df["Competition"]
    levels = [1 if i % 2 == 0 else -1 for i in range(len(dates))]

    fig = go.Figure()

    # Baseline
    fig.add_trace(
        go.Scatter(
            x=[dates.min(), dates.max()],
            y=[0, 0],
            mode="lines",
            line=dict(color="lightgray", width=1),
            hoverinfo="skip",
            showlegend=False,
        )
    )

    # Leader lines from the baseline up/down to each label
    for date, level in zip(dates, levels):
        fig.add_trace(
            go.Scatter(
                x=[date, date],
                y=[0, level],
                mode="lines",
                line=dict(color="gray", width=1, dash="dot"),
                hoverinfo="skip",
                showlegend=False,
            )
        )

    # Markers on the baseline, with hover showing name + date
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[0] * len(dates),
            mode="markers",
            marker=dict(size=10, color="royalblue"),
            text=names,
            hovertemplate="%{text}<br>%{x|%b %d, %Y}<extra></extra>",
            showlegend=False,
        )
    )

    # Static text labels, alternating above/below
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=levels,
            mode="text",
            text=names,
            textposition=["bottom center" if lvl > 0 else "top center" for lvl in levels],
            showlegend=False,
            hoverinfo="skip",
        )
    )

    fig.update_yaxes(visible=False, range=[-2, 2])
    fig.update_xaxes(title="Start date")
    fig.update_layout(
        height=320,
        margin=dict(l=20, r=20, t=20, b=20),
    )

    st.plotly_chart(fig, width="stretch")


# ---------------------------------------------------------------------------
# VIEW: Global — overview across everything
# ---------------------------------------------------------------------------
if view == "global":
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Competitions tracked", competitions.shape[0])
    col2.metric("Total unique players", lineups["Player"].nunique())
    col3.metric("Unique lineups", lineups["Lineup"].nunique())
    col4.metric("Unique maps", stats["Map"].nunique())

    st.subheader("Competitions")
    st.dataframe(competitions, width="stretch")

    render_competition_timeline(competitions)

    render_best_performance(stats)

    st.subheader("Consistency, Pace & Average Finish Percentile over time")
    comp_dates = competitions[["Competition", "Start date"]]
    trend = (
        stats.groupby("Competition", as_index=False)[["CON", "PAC", "AFP"]]
        .mean()
        .merge(comp_dates, on="Competition")
        .sort_values("Start date")
    )
    trend_long = trend.melt(
        id_vars=["Competition", "Start date"],
        value_vars=["CON", "PAC", "AFP"],
        var_name="Metric",
        value_name="Value",
    )
    fig_trend = px.line(
        trend_long,
        x="Start date",
        y="Value",
        color="Metric",
        markers=True,
        hover_data=["Competition"],
    )
    st.plotly_chart(fig_trend, width="stretch")

    render_total_averages(stats)
    render_dimension_tabs(stats, ALL_DIMS)
    render_afp_leaderboard(stats, red_line=True)
    render_raw_table(stats, sort_col="PAC", hide_index=False)

# ---------------------------------------------------------------------------
# VIEW: Competition
# ---------------------------------------------------------------------------
elif view == "competition":
    comp_list = sorted(stats["Competition"].unique().tolist())
    selected_comp = st.selectbox("Select competition", comp_list, key="select_competition")
    st.badge(selected_comp, color="blue")

    comp_stats = stats[stats["Competition"] == selected_comp]

    with st.container(border=True):
        view_df, _ = render_local_filters(comp_stats, ["Lineup", "Map", "Player"], key_prefix="comp")

    if view_df.empty:
        st.warning("No data matches this combination of filters.")
    else:
        col1, col2, col3 = st.columns(3)
        col1.metric("Players tracked", view_df["Player"].nunique())
        col2.metric("Lineups tracked", view_df["Lineup"].nunique())
        col3.metric("Total maps", view_df["Map"].nunique())

        render_total_averages(view_df)
        render_dimension_tabs(
            view_df, [d for d in ALL_DIMS if d != "Competition"], sort_col="PAC", hide_index=True
        )
        render_afp_leaderboard(view_df, red_line=True)

        player_avg_df = (
            view_df.groupby("Player", as_index=False)
            .agg({"CON": "mean", "PAC": "mean", "Lineup": "first"})
        )
        render_con_pac_scatter(
            player_avg_df,
            view_df,
            title="CON vs PAC per player (averaged across maps), with each lineup's average marked",
        )
        render_raw_table(view_df, sort_col="PAC", hide_index=True)

# ---------------------------------------------------------------------------
# VIEW: Player
# ---------------------------------------------------------------------------
elif view == "player":
    player_list = sorted(stats["Player"].unique().tolist())
    selected_player = st.selectbox("Select player", player_list, key="select_player")
    st.badge(selected_player, color="violet")

    player_stats = stats[stats["Player"] == selected_player]

    with st.container(border=True):
        view_df, local_filters = render_local_filters(
            player_stats, ["Competition", "Map", "Lineup"], key_prefix="player"
        )

    if view_df.empty:
        st.warning("No data matches this combination of filters.")
    else:
        freq = view_df.groupby("Lineup")["Competition"].nunique().sort_values(ascending=False)
        top_lineup, top_lineup_count = freq.index[0], int(freq.iloc[0])

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Competitions played", view_df["Competition"].nunique())
        col2.metric("Unique lineups", view_df["Lineup"].nunique())
        col3.metric("Most frequent lineup", f"{top_lineup} ({top_lineup_count}x)")
        col4.metric("Maps played", view_df["Map"].nunique())

        render_best_performance(view_df, title="Best individual performances")

        # Comparison group for the Metrics cards. Either:
        #  - all OTHER players under the same local refine filters (default), or
        #  - a fully custom filter set applied to the whole stats table.
        cmp_mode = st.radio(
            "Compare against",
            ["Other players (same refine filters)", "Custom filter set"],
            horizontal=True,
            key="player_cmp_mode",
        )

        if cmp_mode == "Other players (same refine filters)":
            comparison_df = apply_filters(stats, local_filters)
            comparison_df = comparison_df[comparison_df["Player"] != selected_player]
            cmp_caption = (
                "Percentage is calculated vs average of all other players under the same refine filters"
            )
        else:
            with st.container(border=True):
                comparison_df, _ = render_local_filters(
                    stats,
                    ["Competition", "Map", "Lineup", "Player"],
                    key_prefix="player_cmp",
                    title="Comparison group filters",
                )
                exclude_self = st.checkbox(
                    f"Exclude {selected_player} from the comparison group",
                    value=True,
                    key="player_cmp_exclude_self",
                )
            if exclude_self:
                comparison_df = comparison_df[comparison_df["Player"] != selected_player]
            cmp_caption = (
                f"Percentage is calculated vs average of the custom comparison group "
                f"({len(comparison_df)} rows, {comparison_df['Player'].nunique()} players)"
            )

        if comparison_df.empty:
            st.warning("The comparison group is empty, so no deltas are shown.")

        render_total_averages_with_delta(view_df, comparison_df, caption=cmp_caption)

        render_dimension_tabs(
            view_df, [d for d in ALL_DIMS if d != "Player"], sort_col="PAC", hide_index=True
        )

        st.subheader("CON & PAC evolution across competitions")
        comp_dates = competitions[["Competition", "Start date"]]
        evolution = (
            view_df.groupby("Competition", as_index=False)[["CON", "PAC"]]
            .mean()
            .merge(comp_dates, on="Competition")
            .sort_values("Start date")
        )
        evolution_long = evolution.melt(
            id_vars=["Competition", "Start date"],
            value_vars=["CON", "PAC"],
            var_name="Metric",
            value_name="Value",
        )
        fig_evo = px.line(
            evolution_long,
            x="Start date",
            y="Value",
            color="Metric",
            markers=True,
            hover_data=["Competition"],
        )
        st.plotly_chart(fig_evo, width="stretch")

        st.subheader("Player vs. lineup average, by competition + map")
        st.caption(
            "% difference between the player's value and the lineup average (excluding the player) — "
            "green means the player is above the lineup average, red means below."
        )
        comparisons = []
        for _, row in view_df.iterrows():
            peers = stats[
                (stats["Competition"] == row["Competition"])
                & (stats["Map"] == row["Map"])
                & (stats["Lineup"] == row["Lineup"])
            ]
            peers_excl = peers[peers["Player"] != selected_player]
            group_label = f"{row['Competition']} – {row['Map']}"
            for metric in ["CON", "PAC", "AFP"]:
                lineup_avg_excl = peers_excl[metric].mean()
                pct_excl = (
                    (row[metric] - lineup_avg_excl) / lineup_avg_excl * 100
                    if pd.notna(lineup_avg_excl) and lineup_avg_excl else None
                )
                comparisons.append({"Group": group_label, "Metric": metric, "Pct": pct_excl})

        comparison_pct_df = pd.DataFrame(comparisons).dropna(subset=["Pct"])
        if comparison_pct_df.empty:
            st.info("No lineup peers to compare against for the current filters.")
        else:
            comparison_pct_df["Direction"] = comparison_pct_df["Pct"].apply(
                lambda v: "Above" if v >= 0 else "Below"
            )
            metric_tabs = st.tabs(["CON", "PAC", "AFP"])
            for tab, metric in zip(metric_tabs, ["CON", "PAC", "AFP"]):
                with tab:
                    sub = comparison_pct_df[comparison_pct_df["Metric"] == metric]
                    fig_cmp = px.bar(
                        sub,
                        x="Group",
                        y="Pct",
                        color="Direction",
                        color_discrete_map={"Above": "#2ecc71", "Below": "#e74c3c"},
                        title=f"{metric}: {selected_player} vs lineup average excl. player (% difference)",
                        labels={"Pct": "% difference"},
                    )
                    fig_cmp.add_hline(y=0, line_color="gray", line_width=1)
                    st.plotly_chart(fig_cmp, width="stretch")

        render_raw_table(view_df, sort_col="PAC", hide_index=True)

# ---------------------------------------------------------------------------
# VIEW: Map
# ---------------------------------------------------------------------------
elif view == "map":
    map_list = sorted(stats["Map"].unique().tolist())
    selected_map = st.selectbox("Select map", map_list, key="select_map")
    st.badge(selected_map, color="green")

    map_stats = stats[stats["Map"] == selected_map]

    with st.container(border=True):
        view_df, _ = render_local_filters(map_stats, ["Lineup", "Player"], key_prefix="map")

    if view_df.empty:
        st.warning("No data matches this combination of filters.")
    else:
        render_total_averages(view_df)
        render_dimension_tabs(
            view_df, [d for d in ALL_DIMS if d not in {"Map", "Competition"}], sort_col="PAC", hide_index=True
        )
        render_afp_leaderboard(view_df, red_line=True)
        # Lines reflect this same view_df -- i.e. this map (and any local Lineup/Player
        # narrowing), matching the numbers in the "By Lineup" tab above.
        render_con_pac_scatter(view_df, view_df)
        render_raw_table(view_df, sort_col="PAC", hide_index=True)

# ---------------------------------------------------------------------------
# VIEW: Lineup
# ---------------------------------------------------------------------------
elif view == "lineup":
    lineup_list = sorted(stats["Lineup"].unique().tolist())
    selected_lineup = st.selectbox("Select lineup", lineup_list, key="select_lineup")
    st.badge(selected_lineup, color="orange")

    lineup_stats = stats[stats["Lineup"] == selected_lineup]

    with st.container(border=True):
        view_df, _ = render_local_filters(lineup_stats, ["Competition", "Map", "Player"], key_prefix="lineup")

    if view_df.empty:
        st.warning("No data matches this combination of filters.")
    else:
        col1, col2 = st.columns(2)
        col1.metric("Competitions played", view_df["Competition"].nunique())
        col2.metric("Unique players", view_df["Player"].nunique())

        render_total_averages(view_df)
        render_dimension_tabs(
            view_df, [d for d in ALL_DIMS if d != "Lineup"], sort_col="PAC", hide_index=True
        )
        render_raw_table(view_df, sort_col="PAC", hide_index=True)