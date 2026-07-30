"""
Split eCircuitMania dashboard — reads directly from Delta Lake tables.

The page layout adapts to which filter is "in charge":
  Player > Map > Competition > Lineup > (none)
See the VIEW sections near the bottom for what each mode shows.

Each view also has an in-page "Refine this view" container with local
filters for the other dimensions -- these narrow that view's own base
dataframe (e.g. a player's full history) without touching the sidebar,
and every metric/chart/table in the view is built from the result.

Run with:  streamlit run app.py
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st
from deltalake import DeltaTable

DELTA_DIR = "data/bronze"

st.set_page_config(page_title="Split eCircuitMania Dashboard", layout="wide")

@st.cache_data
def load_table(name: str) -> pd.DataFrame:
    return DeltaTable(f"{DELTA_DIR}/{name}").to_pandas()


competitions = load_table("competitions")
lineups = load_table("lineups")
stats = load_table("stats")

st.title("🏁 Split eCircuitMania Dashboard")

# ---------------------------------------------------------------------------
# Sidebar filters (cascading: each narrows based on what's selected above it)
# Order: Player -> Competition -> Lineup -> Map
# ---------------------------------------------------------------------------
st.sidebar.header("Filters")

player_options = ["All"] + sorted(stats["Player"].unique().tolist())
selected_player = st.sidebar.selectbox("Player", player_options)

filtered_stats = stats if selected_player == "All" else stats[stats["Player"] == selected_player]

comp_options = ["All"] + sorted(filtered_stats["Competition"].unique().tolist())
selected_comp = st.sidebar.selectbox("Competition", comp_options)
if selected_comp != "All":
    filtered_stats = filtered_stats[filtered_stats["Competition"] == selected_comp]

lineup_options = ["All"] + sorted(filtered_stats["Lineup"].unique().tolist())
selected_lineup = st.sidebar.selectbox("Lineup", lineup_options)
if selected_lineup != "All":
    filtered_stats = filtered_stats[filtered_stats["Lineup"] == selected_lineup]

map_options = ["All"] + sorted(filtered_stats["Map"].unique().tolist())
selected_map = st.sidebar.selectbox("Map", map_options)
if selected_map != "All":
    filtered_stats = filtered_stats[filtered_stats["Map"] == selected_map]

# Independent, single-dimension base dataframes -- computed directly from the
# full `stats` table (not the cascade above), regardless of sidebar widget
# order. These describe "this whole competition" / "this whole player" / etc,
# and are what each view's local filter container narrows down further.
comp_stats = stats if selected_comp == "All" else stats[stats["Competition"] == selected_comp]
player_stats = stats[stats["Player"] == selected_player] if selected_player != "All" else None
map_stats = stats[stats["Map"] == selected_map] if selected_map != "All" else None
lineup_stats = stats[stats["Lineup"] == selected_lineup] if selected_lineup != "All" else None

# ---------------------------------------------------------------------------
# View mode: which filter combination drives the page layout.
# Priority: Player > Map > Competition > Lineup > none
# ---------------------------------------------------------------------------
if selected_player != "All":
    view = "player"
elif selected_map != "All":
    view = "map"
elif selected_comp != "All":
    view = "competition"
elif selected_lineup != "All":
    view = "lineup"
else:
    view = "none"

ALL_DIMS = ["Map", "Lineup", "Player", "Competition"]


# ---------------------------------------------------------------------------
# Reusable render helpers
# ---------------------------------------------------------------------------
def render_local_filters(
    base_df: pd.DataFrame,
    dims: list[str],
    key_prefix: str,
) -> pd.DataFrame:
    st.markdown("**Refine this view**")

    view_df = base_df.copy()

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
            horizontal=False,
            key=f"{key_prefix}_{dim}_mode",
        )

        if selected:
            if mode == "Include":
                view_df = view_df[view_df[dim].isin(selected)]
            else:
                view_df = view_df[~view_df[dim].isin(selected)]

    return view_df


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


def render_best_performance(df: pd.DataFrame, title: str = "Best performance") -> None:
    st.subheader(title)
    t1, t2, t3 = st.tabs(["Top 3 CON", "Top 3 PAC", "Top 3 AFP"])
    with t1:
        st.dataframe(top_n(df, "CON"), width="stretch", hide_index=True)
    with t2:
        st.dataframe(top_n(df, "PAC"), width="stretch", hide_index=True)
    with t3:
        st.dataframe(top_n(df, "AFP"), width="stretch", hide_index=True)


def render_total_averages(df: pd.DataFrame) -> None:
    st.subheader("Averages (CON / PAC / AFP)")
    st.markdown("**Total (current filter)**")
    tot1, tot2, tot3 = st.columns(3)
    tot1.metric("Average consistency", f"{df['CON'].mean():.1f}")
    tot2.metric("Average pace", f"{df['PAC'].mean():.1f}")
    tot3.metric("Average finish percentile", f"{df['AFP'].mean():.1f}")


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


def render_con_pac_scatter(points_df: pd.DataFrame, lines_basis_df: pd.DataFrame) -> None:
    st.subheader("Consistency (CON) vs Pace (PAC)")

    unique_lineups = sorted(lines_basis_df["Lineup"].unique())
    palette = px.colors.qualitative.Plotly
    lineup_colors = {lu: palette[i % len(palette)] for i, lu in enumerate(unique_lineups)}

    fig2 = px.scatter(
        points_df,
        x="PAC",
        y="CON",
        color="Lineup",
        color_discrete_map=lineup_colors,
        hover_data=["Player", "Map"],
        title="CON vs PAC, with each lineup's average marked",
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


# ---------------------------------------------------------------------------
# VIEW: no filters — global overview
# ---------------------------------------------------------------------------
if view == "none":
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Competitions tracked", competitions.shape[0])
    col2.metric("Total unique players", lineups["Player"].nunique())
    col3.metric("Unique lineups", lineups["Lineup"].nunique())
    col4.metric("Unique maps", stats["Map"].nunique())

    st.subheader("Competitions")
    st.dataframe(competitions, width="stretch")

    render_best_performance(filtered_stats)

    st.subheader("CON / PAC / AFP over time")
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
        title="Average CON / PAC / AFP by competition, over time",
    )
    st.plotly_chart(fig_trend, width="stretch")

    render_total_averages(filtered_stats)
    render_dimension_tabs(filtered_stats, ALL_DIMS)
    render_afp_leaderboard(filtered_stats, red_line=True)
    render_raw_table(filtered_stats, sort_col="PAC", hide_index=False)

# ---------------------------------------------------------------------------
# VIEW: competition filter
# ---------------------------------------------------------------------------
elif view == "competition":
    st.badge(selected_comp, color="blue")

    with st.container(border=True):
        view_df = render_local_filters(comp_stats, ["Lineup", "Map", "Player"], key_prefix="comp")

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
        render_con_pac_scatter(view_df, view_df)
        render_raw_table(view_df, sort_col="PAC", hide_index=True)

# ---------------------------------------------------------------------------
# VIEW: player filter
# ---------------------------------------------------------------------------
elif view == "player":
    st.badge(selected_player, color="violet")

    with st.container(border=True):
        view_df = render_local_filters(player_stats, ["Competition", "Map", "Lineup"], key_prefix="player")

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

        render_total_averages(view_df)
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
            title=f"{selected_player}'s CON & PAC over time",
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

        comparison_df = pd.DataFrame(comparisons).dropna(subset=["Pct"])
        if comparison_df.empty:
            st.info("No lineup peers to compare against for the current filters.")
        else:
            comparison_df["Direction"] = comparison_df["Pct"].apply(
                lambda v: "Above" if v >= 0 else "Below"
            )
            metric_tabs = st.tabs(["CON", "PAC", "AFP"])
            for tab, metric in zip(metric_tabs, ["CON", "PAC", "AFP"]):
                with tab:
                    sub = comparison_df[comparison_df["Metric"] == metric]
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
# VIEW: map filter only
# ---------------------------------------------------------------------------
elif view == "map":
    st.badge(selected_map, color="green")

    with st.container(border=True):
        view_df = render_local_filters(map_stats, ["Lineup", "Player"], key_prefix="map")

    if view_df.empty:
        st.warning("No data matches this combination of filters.")
    else:
        render_total_averages(view_df)
        render_dimension_tabs(
            view_df, [d for d in ALL_DIMS if d not in {"Map","Competition"}], sort_col="PAC", hide_index=True
        )
        render_afp_leaderboard(view_df, red_line=True)
        # Lines reflect this same view_df -- i.e. this map (and any local Lineup/Player
        # narrowing), matching the numbers in the "By Lineup" tab above.
        render_con_pac_scatter(view_df, view_df)
        render_raw_table(view_df, sort_col="PAC", hide_index=True)

# ---------------------------------------------------------------------------
# VIEW: lineup filter only
# ---------------------------------------------------------------------------
elif view == "lineup":
    st.badge(selected_lineup, color="orange")

    with st.container(border=True):
        view_df = render_local_filters(lineup_stats, ["Competition", "Map", "Player"], key_prefix="lineup")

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