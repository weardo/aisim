"""AISim visualization — run simulation and generate time-series charts."""

from __future__ import annotations

import os
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")  # headless backend
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker

from aisim.components.economy import Economy
from aisim.components.social import Social
from aisim.components.military import Military
from aisim.components.finance import Finance
from aisim.components.demographics import Demographics
from aisim.components.energy import Energy
from aisim.components.technology import Technology
from aisim.components.diplomacy import Diplomacy
from aisim.world import World


def run_and_capture(scenario_path: str, ticks: int = 365,
                    nations: list[str] | None = None) -> dict:
    """Run simulation and capture time-series data for selected nations."""
    world = World.from_scenario(scenario_path)
    world.quiet = True
    world.scenario.duration_ticks = ticks

    if nations is None:
        nations = ["usa", "china", "russia", "germany", "india", "uk",
                    "japan", "brazil", "saudi_arabia", "turkey"]

    # Resolve IDs
    nation_ids = {}
    for name in nations:
        try:
            nation_ids[name] = world.registry.id_of(name)
        except KeyError:
            pass

    # Capture initial state
    series: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    time_points: list[float] = []

    def snapshot(t: float):
        time_points.append(t)
        for name, eid in nation_ids.items():
            econ = world.state.get_component(eid, Economy)
            if econ:
                series[name]["gdp"].append(econ.gdp)
                series[name]["inflation"].append(econ.inflation * 100)
                series[name]["unemployment"].append(econ.unemployment * 100)
                series[name]["trade_balance"].append(econ.trade_balance)

            social = world.state.get_component(eid, Social)
            if social:
                series[name]["stability"].append(social.stability_index)
                series[name]["unrest"].append(social.unrest_level)
                series[name]["public_trust"].append(social.public_trust)

            mil = world.state.get_component(eid, Military)
            if mil:
                series[name]["military_strength"].append(mil.strength)
                series[name]["military_readiness"].append(mil.readiness)

            fin = world.state.get_component(eid, Finance)
            if fin:
                series[name]["interest_rate"].append(fin.interest_rate * 100)
                series[name]["exchange_rate"].append(fin.exchange_rate_index)
                series[name]["stock_market"].append(fin.stock_market_index)

            demo = world.state.get_component(eid, Demographics)
            if demo:
                series[name]["population"].append(demo.population)

            energy = world.state.get_component(eid, Energy)
            if energy:
                series[name]["energy_price"].append(energy.energy_price_index)
                series[name]["renewable_share"].append(energy.renewable_share * 100)

            tech = world.state.get_component(eid, Technology)
            if tech:
                series[name]["innovation"].append(tech.innovation_index)

            diplo = world.state.get_component(eid, Diplomacy)
            if diplo:
                tensions = list(diplo.diplomatic_tension.values())
                series[name]["max_tension"].append(max(tensions) if tensions else 0)

    # Capture at day 0
    snapshot(0.0)

    # Hook into the clock — capture state every N days
    capture_interval = max(1, ticks // 100)  # ~100 data points
    original_advance = world.clock.advance_to

    day = capture_interval
    while day <= ticks:
        original_advance(float(day))
        snapshot(float(day))
        day += capture_interval

    # Final capture
    if time_points[-1] < ticks:
        original_advance(float(ticks))
        snapshot(float(ticks))

    return {
        "time": time_points,
        "series": dict(series),
        "nations": list(nation_ids.keys()),
        "scenario": world.scenario.name,
        "ticks": ticks,
    }


# Color palette for nations
COLORS = {
    "usa": "#1f77b4", "china": "#d62728", "russia": "#2ca02c",
    "germany": "#ff7f0e", "india": "#9467bd", "uk": "#8c564b",
    "japan": "#e377c2", "brazil": "#7f7f7f", "saudi_arabia": "#bcbd22",
    "turkey": "#17becf", "nigeria": "#aec7e8", "south_africa": "#ffbb78",
    "france": "#98df8a", "italy": "#ff9896", "south_korea": "#c5b0d5",
}


def _color(name):
    return COLORS.get(name, "#333333")


def generate_dashboard(data: dict, output_dir: str = "output/charts") -> str:
    """Generate a multi-panel dashboard as PNG images."""
    os.makedirs(output_dir, exist_ok=True)
    time = data["time"]
    series = data["series"]
    nations = data["nations"]

    # === Panel 1: GDP Trajectories ===
    fig, ax = plt.subplots(figsize=(14, 7))
    for name in nations:
        if "gdp" in series[name]:
            gdp_t = [g / 1e12 for g in series[name]["gdp"]]
            ax.plot(time[:len(gdp_t)], gdp_t, label=name.upper(),
                    color=_color(name), linewidth=2)
    ax.set_xlabel("Day", fontsize=12)
    ax.set_ylabel("GDP (Trillions USD)", fontsize=12)
    ax.set_title(f"{data['scenario']} — GDP Trajectories ({data['ticks']} days)", fontsize=14)
    ax.legend(loc="upper left", fontsize=9, ncol=2)
    ax.grid(True, alpha=0.3)
    ax.yaxis.set_major_formatter(ticker.FormatStrFormatter('$%.1fT'))
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "01_gdp.png"), dpi=150)
    plt.close(fig)

    # === Panel 2: Stability & Unrest ===
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7))
    for name in nations:
        if "stability" in series[name]:
            ax1.plot(time[:len(series[name]["stability"])],
                     series[name]["stability"], label=name.upper(),
                     color=_color(name), linewidth=2)
        if "unrest" in series[name]:
            ax2.plot(time[:len(series[name]["unrest"])],
                     series[name]["unrest"], label=name.upper(),
                     color=_color(name), linewidth=2)
    ax1.set_xlabel("Day"); ax1.set_ylabel("Stability Index (0-1)")
    ax1.set_title("Political Stability"); ax1.legend(fontsize=8, ncol=2)
    ax1.set_ylim(-0.05, 1.05); ax1.grid(True, alpha=0.3)
    ax2.set_xlabel("Day"); ax2.set_ylabel("Unrest Level (0-1)")
    ax2.set_title("Social Unrest"); ax2.legend(fontsize=8, ncol=2)
    ax2.set_ylim(-0.05, 1.05); ax2.grid(True, alpha=0.3)
    fig.suptitle(f"{data['scenario']} — Social Dynamics", fontsize=14)
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "02_social.png"), dpi=150)
    plt.close(fig)

    # === Panel 3: Inflation & Interest Rates ===
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7))
    for name in nations:
        if "inflation" in series[name]:
            inf = series[name]["inflation"]
            # Cap display at 60% for readability (Turkey/Argentina)
            inf_display = [min(v, 60) for v in inf]
            ax1.plot(time[:len(inf_display)], inf_display,
                     label=name.upper(), color=_color(name), linewidth=2)
        if "interest_rate" in series[name]:
            rate = series[name]["interest_rate"]
            rate_display = [min(v, 60) for v in rate]
            ax2.plot(time[:len(rate_display)], rate_display,
                     label=name.upper(), color=_color(name), linewidth=2)
    ax1.set_xlabel("Day"); ax1.set_ylabel("Inflation (%)")
    ax1.set_title("Inflation Rate"); ax1.legend(fontsize=8, ncol=2)
    ax1.grid(True, alpha=0.3)
    ax2.set_xlabel("Day"); ax2.set_ylabel("Interest Rate (%)")
    ax2.set_title("Central Bank Rate (Taylor Rule)"); ax2.legend(fontsize=8, ncol=2)
    ax2.grid(True, alpha=0.3)
    fig.suptitle(f"{data['scenario']} — Monetary Dynamics", fontsize=14)
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "03_monetary.png"), dpi=150)
    plt.close(fig)

    # === Panel 4: Military & Tension ===
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7))
    for name in nations:
        if "military_strength" in series[name]:
            ax1.plot(time[:len(series[name]["military_strength"])],
                     series[name]["military_strength"], label=name.upper(),
                     color=_color(name), linewidth=2)
        if "max_tension" in series[name]:
            ax2.plot(time[:len(series[name]["max_tension"])],
                     series[name]["max_tension"], label=name.upper(),
                     color=_color(name), linewidth=2)
    ax1.set_xlabel("Day"); ax1.set_ylabel("Strength (0-1)")
    ax1.set_title("Military Strength"); ax1.legend(fontsize=8, ncol=2)
    ax1.set_ylim(-0.05, 1.05); ax1.grid(True, alpha=0.3)
    ax2.set_xlabel("Day"); ax2.set_ylabel("Peak Diplomatic Tension (0-1)")
    ax2.set_title("Diplomatic Tension"); ax2.legend(fontsize=8, ncol=2)
    ax2.set_ylim(-0.05, 1.05); ax2.grid(True, alpha=0.3)
    fig.suptitle(f"{data['scenario']} — Military & Geopolitics", fontsize=14)
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "04_military.png"), dpi=150)
    plt.close(fig)

    # === Panel 5: Finance ===
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7))
    for name in nations:
        if "stock_market" in series[name]:
            ax1.plot(time[:len(series[name]["stock_market"])],
                     series[name]["stock_market"], label=name.upper(),
                     color=_color(name), linewidth=2)
        if "exchange_rate" in series[name]:
            ax2.plot(time[:len(series[name]["exchange_rate"])],
                     series[name]["exchange_rate"], label=name.upper(),
                     color=_color(name), linewidth=2)
    ax1.set_xlabel("Day"); ax1.set_ylabel("Index (1.0 = baseline)")
    ax1.set_title("Stock Market Index"); ax1.legend(fontsize=8, ncol=2)
    ax1.grid(True, alpha=0.3)
    ax2.set_xlabel("Day"); ax2.set_ylabel("Index (1.0 = baseline)")
    ax2.set_title("Exchange Rate Index"); ax2.legend(fontsize=8, ncol=2)
    ax2.grid(True, alpha=0.3)
    fig.suptitle(f"{data['scenario']} — Financial Markets", fontsize=14)
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "05_finance.png"), dpi=150)
    plt.close(fig)

    # === Panel 6: Technology & Energy ===
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7))
    for name in nations:
        if "innovation" in series[name]:
            ax1.plot(time[:len(series[name]["innovation"])],
                     series[name]["innovation"], label=name.upper(),
                     color=_color(name), linewidth=2)
        if "renewable_share" in series[name]:
            ax2.plot(time[:len(series[name]["renewable_share"])],
                     series[name]["renewable_share"], label=name.upper(),
                     color=_color(name), linewidth=2)
    ax1.set_xlabel("Day"); ax1.set_ylabel("Innovation Index (0-1)")
    ax1.set_title("Technology Innovation"); ax1.legend(fontsize=8, ncol=2)
    ax1.set_ylim(-0.05, 1.05); ax1.grid(True, alpha=0.3)
    ax2.set_xlabel("Day"); ax2.set_ylabel("Renewable Share (%)")
    ax2.set_title("Energy Transition"); ax2.legend(fontsize=8, ncol=2)
    ax2.grid(True, alpha=0.3)
    fig.suptitle(f"{data['scenario']} — Technology & Energy", fontsize=14)
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "06_tech_energy.png"), dpi=150)
    plt.close(fig)

    print(f"6 charts saved to {output_dir}/")
    return output_dir


def visualize(scenario_path: str, ticks: int = 365,
              nations: list[str] | None = None,
              output_dir: str = "output/charts") -> str:
    """Run simulation and generate visualization."""
    print(f"Running simulation: {scenario_path} ({ticks} days)...")
    data = run_and_capture(scenario_path, ticks=ticks, nations=nations)
    print(f"Captured {len(data['time'])} time points for {len(data['nations'])} nations")
    print("Generating charts...")
    return generate_dashboard(data, output_dir=output_dir)
