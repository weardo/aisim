"""AISim Dashboard — Interactive world simulation explorer.

Run: streamlit run dashboard.py
"""

import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from collections import defaultdict
import json, os

st.set_page_config(page_title="AISim — World Scenario Explorer", layout="wide")


@st.cache_data
def get_available_scenarios():
    import glob
    return sorted(glob.glob("scenarios/*.yaml"))


@st.cache_data
def get_nation_list():
    import csv
    with open("data/world_2026/nations.csv") as f:
        return [row["name"] for row in csv.DictReader(f)]


@st.cache_data(show_spinner="Running simulation for ALL nations...")
def run_simulation_cached(scenario_path, ticks):
    """Run simulation for ALL nations, cache the result."""
    from aisim.world import World
    from aisim.components.economy import Economy
    from aisim.components.social import Social
    from aisim.components.military import Military
    from aisim.components.finance import Finance
    from aisim.components.demographics import Demographics
    from aisim.components.energy import Energy
    from aisim.components.technology import Technology
    from aisim.components.climate import Climate
    from aisim.components.regulatory import Regulatory
    from aisim.components.media import Media
    from aisim.components.diplomacy import Diplomacy

    world = World.from_scenario(scenario_path)
    world.quiet = True
    world.scenario.duration_ticks = ticks

    # Capture ALL nations
    nation_ids = {}
    for name in world.nation_names:
        nation_ids[name] = world.registry.id_of(name)

    series = defaultdict(lambda: defaultdict(list))
    time_points = []

    def snapshot(t):
        time_points.append(t)
        for name, eid in nation_ids.items():
            econ = world.state.get_component(eid, Economy)
            if econ:
                series[name]["GDP ($T)"].append(econ.gdp / 1e12)
                series[name]["Inflation (%)"].append(econ.inflation * 100)
                series[name]["Unemployment (%)"].append(econ.unemployment * 100)
                series[name]["Trade Balance ($B)"].append(econ.trade_balance / 1e9)

            social = world.state.get_component(eid, Social)
            if social:
                series[name]["Stability"].append(social.stability_index)
                series[name]["Unrest"].append(social.unrest_level)
                series[name]["Public Trust"].append(social.public_trust)

            mil = world.state.get_component(eid, Military)
            if mil:
                series[name]["Military Strength"].append(mil.strength)
                series[name]["Military Readiness"].append(mil.readiness)

            fin = world.state.get_component(eid, Finance)
            if fin:
                series[name]["Interest Rate (%)"].append(fin.interest_rate * 100)
                series[name]["Exchange Rate"].append(fin.exchange_rate_index)
                series[name]["Stock Market"].append(fin.stock_market_index)
                series[name]["Foreign Reserves ($B)"].append(fin.foreign_reserves / 1e9)

            demo = world.state.get_component(eid, Demographics)
            if demo:
                series[name]["Population (M)"].append(demo.population / 1e6)

            energy = world.state.get_component(eid, Energy)
            if energy:
                series[name]["Energy Price Index"].append(energy.energy_price_index)
                series[name]["Renewable Share (%)"].append(energy.renewable_share * 100)

            tech = world.state.get_component(eid, Technology)
            if tech:
                series[name]["Innovation Index"].append(tech.innovation_index)

            climate = world.state.get_component(eid, Climate)
            if climate:
                series[name]["Disaster Risk"].append(climate.disaster_risk)
                series[name]["CO2 Emissions (Mt)"].append(climate.co2_emissions / 1e6)

            reg = world.state.get_component(eid, Regulatory)
            if reg:
                series[name]["Business Freedom"].append(reg.business_freedom)
                series[name]["Corruption Index"].append(reg.corruption_index)

            media = world.state.get_component(eid, Media)
            if media:
                series[name]["Press Freedom"].append(media.press_freedom)
                series[name]["Disinformation"].append(media.disinformation_level)

            diplo = world.state.get_component(eid, Diplomacy)
            if diplo:
                tensions = list(diplo.diplomatic_tension.values())
                series[name]["Max Tension"].append(max(tensions) if tensions else 0)

    snapshot(0.0)
    for day in range(1, ticks + 1):
        world.clock.advance_to(float(day))
        snapshot(float(day))

    return time_points, dict(series), list(nation_ids.keys())


COLORS = [
    "#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd",
    "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
    "#aec7e8", "#ffbb78", "#98df8a", "#ff9896", "#c5b0d5",
    "#c49c94", "#f7b6d2", "#c7c7c7", "#dbdb8d", "#9edae5",
]

METRIC_GROUPS = {
    "Economy": ["GDP ($T)", "Inflation (%)", "Unemployment (%)", "Trade Balance ($B)"],
    "Social": ["Stability", "Unrest", "Public Trust"],
    "Military & Geopolitics": ["Military Strength", "Military Readiness", "Max Tension"],
    "Finance": ["Interest Rate (%)", "Stock Market", "Exchange Rate", "Foreign Reserves ($B)"],
    "Technology & Energy": ["Innovation Index", "Renewable Share (%)", "Energy Price Index"],
    "Climate & Regulatory": ["Disaster Risk", "CO2 Emissions (Mt)", "Business Freedom", "Corruption Index"],
    "Demographics & Media": ["Population (M)", "Press Freedom", "Disinformation"],
}

# ─── SIDEBAR ───

st.sidebar.title("AISim")
st.sidebar.caption("World Scenario Explorer")

scenarios = get_available_scenarios()
scenario = st.sidebar.selectbox("Scenario", scenarios,
                                 format_func=lambda x: x.split("/")[-1].replace(".yaml", ""))

ticks = st.sidebar.slider("Duration (days)", 30, 1095, 365, step=30)

run_btn = st.sidebar.button("Run Simulation", type="primary", use_container_width=True)

# ─── MAIN ───

st.title("AISim — World Scenario Explorer")
st.caption("217 nations | 11 domains | 25 cross-domain links | 8 event cascades")

# Run simulation (cached — only re-runs if scenario or ticks change)
if run_btn:
    time_points, series, all_sim_nations = run_simulation_cached(scenario, ticks)
    st.session_state["sim_data"] = (time_points, series, all_sim_nations)
    st.session_state["sim_scenario"] = scenario
    st.session_state["sim_ticks"] = ticks

if "sim_data" in st.session_state:
    time_points, series, all_sim_nations = st.session_state["sim_data"]

    st.success(f"Simulation loaded: {len(all_sim_nations)} nations, {len(time_points)} days "
               f"({st.session_state['sim_scenario'].split('/')[-1]})")

    # ─── NATION SELECTOR (post-simulation, instant) ───
    st.sidebar.markdown("---")
    st.sidebar.subheader("Display")

    presets = {
        "G7": ["usa", "uk", "france", "germany", "italy", "japan", "canada"],
        "BRICS": ["brazil", "russia", "india", "china", "south_africa"],
        "Major Powers": ["usa", "china", "russia", "germany", "india", "uk", "japan"],
        "Conflict Zones": ["russia", "ukraine", "israel", "iran_islamic_rep", "turkey", "saudi_arabia"],
        "Emerging": ["india", "brazil", "indonesia", "mexico", "nigeria", "egypt", "turkey"],
        "Europe": ["germany", "france", "uk", "italy", "spain", "poland", "netherlands", "sweden"],
        "Asia-Pacific": ["china", "japan", "south_korea", "india", "indonesia", "australia"],
        "Middle East": ["saudi_arabia", "uae", "iran_islamic_rep", "israel", "turkey", "egypt"],
        "Americas": ["usa", "canada", "mexico", "brazil", "argentina", "colombia"],
        "Struggling": ["turkey", "argentina", "egypt", "nigeria", "pakistan", "iran_islamic_rep"],
    }

    preset = st.sidebar.selectbox("Presets", ["Custom"] + list(presets.keys()),
                                   key="preset_select")

    # When preset changes, update the displayed nations
    prev_preset = st.session_state.get("_prev_preset", None)
    if preset != prev_preset:
        st.session_state["_prev_preset"] = preset
        if preset != "Custom":
            st.session_state["display_nations"] = [
                n for n in presets[preset] if n in all_sim_nations
            ]
        elif prev_preset is None:
            # First load default
            st.session_state.setdefault("display_nations", [
                n for n in ["usa", "china", "russia", "germany", "india"]
                if n in all_sim_nations
            ])

    display_nations = st.sidebar.multiselect(
        "Nations to display", all_sim_nations,
        key="display_nations",
    )

    if not display_nations:
        st.warning("Select at least one nation to display")
        st.stop()

    # ─── ALL CHART GROUPS ───
    for group_name, metrics in METRIC_GROUPS.items():
        st.subheader(group_name)

        cols_per_row = min(len(metrics), 2)
        rows = (len(metrics) + cols_per_row - 1) // cols_per_row

        fig = make_subplots(rows=rows, cols=cols_per_row,
                            subplot_titles=metrics,
                            vertical_spacing=0.12,
                            horizontal_spacing=0.06)

        for i, metric in enumerate(metrics):
            row = i // cols_per_row + 1
            col = i % cols_per_row + 1
            for j, name in enumerate(display_nations):
                if name in series and metric in series[name]:
                    y = series[name][metric]
                    fig.add_trace(
                        go.Scatter(
                            x=time_points[:len(y)], y=y,
                            name=name.upper(),
                            line=dict(color=COLORS[j % len(COLORS)], width=2),
                            showlegend=(i == 0),
                            legendgroup=name,
                        ),
                        row=row, col=col,
                    )

        fig.update_layout(
            height=350 * rows,
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            margin=dict(t=60, b=40),
        )
        fig.update_xaxes(title_text="Day")
        st.plotly_chart(fig, use_container_width=True)

    # ─── SUMMARY TABLE ───
    st.subheader("Final State Summary")

    table_data = []
    for name in display_nations:
        if name not in series:
            continue
        row_data = {"Nation": name.upper()}
        for metric in ["GDP ($T)", "Inflation (%)", "Unemployment (%)", "Stability",
                        "Unrest", "Interest Rate (%)", "Military Strength",
                        "Stock Market", "Innovation Index", "Population (M)"]:
            if metric in series[name] and series[name][metric]:
                val = series[name][metric][-1]
                if "%" in metric:
                    row_data[metric] = f"{val:.1f}%"
                elif "$T" in metric:
                    row_data[metric] = f"${val:.2f}T"
                elif "$B" in metric:
                    row_data[metric] = f"${val:.0f}B"
                elif "(M)" in metric:
                    row_data[metric] = f"{val:.1f}M"
                else:
                    row_data[metric] = f"{val:.2f}"
        table_data.append(row_data)

    st.dataframe(table_data, use_container_width=True, hide_index=True)

else:
    st.info("Click **Run Simulation** in the sidebar to start. Simulation runs once for all 217 nations, "
            "then you can freely explore any combination of countries.")
