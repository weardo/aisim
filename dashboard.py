"""AISim Dashboard — Interactive world simulation explorer.

Run: streamlit run dashboard.py
"""

import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from collections import defaultdict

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


def run_simulation(scenario_path, ticks, selected_nations):
    """Run simulation capturing state every single day for smooth curves."""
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

    nation_ids = {}
    for name in selected_nations:
        try:
            nation_ids[name] = world.registry.id_of(name)
        except KeyError:
            pass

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

    # Capture day 0
    snapshot(0.0)

    # Advance day by day for smooth curves
    for day in range(1, ticks + 1):
        world.clock.advance_to(float(day))
        snapshot(float(day))

    return time_points, dict(series)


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

all_nations = get_nation_list()
default_nations = [n for n in ["usa", "china", "russia", "germany", "india", "uk",
                                "japan", "brazil", "turkey", "saudi_arabia"]
                   if n in all_nations]
selected = st.sidebar.multiselect("Nations", all_nations, default=default_nations)

run_btn = st.sidebar.button("Run Simulation", type="primary", use_container_width=True)

# ─── MAIN ───

st.title("AISim — World Scenario Explorer")
st.caption("217 nations | 11 domains | 25 cross-domain links | 8 event cascades")

if run_btn and selected:
    with st.spinner(f"Running {ticks}-day simulation with {len(selected)} nations..."):
        time_points, series = run_simulation(scenario, ticks, selected)

    st.success(f"Simulation complete: {len(time_points)} data points, {len(selected)} nations")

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
            for j, name in enumerate(selected):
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
    for name in selected:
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

elif not selected:
    st.info("Select nations from the sidebar and click **Run Simulation**")
else:
    st.info("Configure scenario, duration, and nations in the sidebar, then click **Run Simulation**")
