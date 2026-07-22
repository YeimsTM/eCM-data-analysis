"""
SplitStats dashboard — reads directly from Delta Lake tables.

Run with:  streamlit run app.py
"""

import pandas as pd
import plotly.express as px
import streamlit as st
from deltalake import DeltaTable

DELTA_DIR = "data/bronze"

st.set_page_config(page_title="SplitStats Dashboard", layout="wide")


@st.cache_data
def load_table(name: str) -> pd.DataFrame:
    return DeltaTable(f"{DELTA_DIR}/{name}").to_pandas()


competitions = load_table("competitions")
lineups = load_table("lineups")
stats = load_table("stats")

st.title("🏁 SplitStats Dashboard")

st.sidebar.header("Filters")

comp_options = ["All"] + sorted(stats["Competition"].unique().tolist())
selected_comp = st.sidebar.selectbox("Competition", comp_options)

comp_stats = stats if selected_comp == "All" else stats[stats["Competition"] == selected_comp]

filtered_stats = comp_stats

# Each subsequent filter's options are derived from the data left after the
# filters above it, so choices narrow down instead of showing dead-end options.
map_options = ["All"] + sorted(filtered_stats["Map"].unique().tolist())
selected_map = st.sidebar.selectbox("Map", map_options)
if selected_map != "All":
    filtered_stats = filtered_stats[filtered_stats["Map"] == selected_map]

lineup_options = ["All"] + sorted(filtered_stats["Lineup"].unique().tolist())
selected_lineup = st.sidebar.selectbox("Lineup", lineup_options)
if selected_lineup != "All":
    filtered_stats = filtered_stats[filtered_stats["Lineup"] == selected_lineup]

player_options = ["All"] + sorted(filtered_stats["Player"].unique().tolist())
selected_player = st.sidebar.selectbox("Player", player_options)
if selected_player != "All":
    filtered_stats = filtered_stats[filtered_stats["Player"] == selected_player]

col1, col2, col3 = st.columns(3)
col1.metric("Competitions tracked", competitions.shape[0])
col2.metric("Total unique players", lineups["Player"].nunique())
col3.metric("Stat rows shown", filtered_stats.shape[0])

st.subheader("Averages (CON / PAC / AFP)")

st.markdown("**Total (current filter)**")
tot1, tot2, tot3 = st.columns(3)
tot1.metric("Average consistency", f"{filtered_stats['CON'].mean():.1f}")
tot2.metric("Average pace", f"{filtered_stats['PAC'].mean():.1f}")
tot3.metric("Average finish percentile", f"{filtered_stats['AFP'].mean():.1f}")


def grouped_averages(df: pd.DataFrame, group_col: str) -> pd.DataFrame:
    return (
        df.groupby(group_col, as_index=False)[["CON", "PAC", "AFP"]]
        .mean()
        .round(1)
        .sort_values("AFP", ascending=False)
    )


tab_map, tab_lineup, tab_player, tab_comp = st.tabs(
    ["By Map", "By Lineup", "By Player", "By Competition"]
)
with tab_map:
    st.dataframe(grouped_averages(filtered_stats, "Map"), width='stretch')
with tab_lineup:
    st.dataframe(grouped_averages(filtered_stats, "Lineup"), width='stretch')
with tab_player:
    st.dataframe(grouped_averages(filtered_stats, "Player"), width='stretch')
with tab_comp:
    st.dataframe(grouped_averages(filtered_stats, "Competition"), width='stretch')

st.subheader("Average Finish Percentile (AFP) leaderboard")
leaderboard = (
    filtered_stats.groupby("Player", as_index=False)["AFP"]
    .mean()
    .sort_values("AFP", ascending=False)
    .head(20)
)
fig = px.bar(leaderboard, x="Player", y="AFP", title="Top 20 players by average AFP")
st.plotly_chart(fig, width='stretch')

st.subheader("Consistency (CON) vs Pace (PAC)")

# Colors and average lines are derived from comp_stats (only the Competition
# filter applied) rather than filtered_stats, so every lineup in the selected
# competition always gets a line — even if the Map/Lineup/Player filters have
# narrowed the points currently plotted down to a subset of lineups.
unique_lineups = sorted(comp_stats["Lineup"].unique())
palette = px.colors.qualitative.Plotly
lineup_colors = {lineup: palette[i % len(palette)] for i, lineup in enumerate(unique_lineups)}

fig2 = px.scatter(
    filtered_stats,
    x="PAC",
    y="CON",
    color="Lineup",
    color_discrete_map=lineup_colors,
    hover_data=["Player", "Map"],
    title="CON vs PAC, with each lineup's average marked",
)

lineup_averages = comp_stats.groupby("Lineup")[["CON", "PAC"]].mean()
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

st.plotly_chart(fig2, width='stretch')

if len(unique_lineups) > 8:
    st.caption(
        "Tip: with this many lineups shown, the average lines and labels can get busy — "
        "use the Lineup filter to narrow it down."
    )

st.subheader("Raw stats table")
st.dataframe(filtered_stats, width='stretch')