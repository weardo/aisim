"""Run AISim: world scenario explorer."""

import sys
from aisim.world import World


def main() -> None:
    if len(sys.argv) > 1:
        scenario_path = sys.argv[1]
        output_path = sys.argv[2] if len(sys.argv) > 2 else None
    else:
        scenario_path = "scenarios/sanctions_cascade.yaml"
        output_path = None

    world = World.from_scenario(scenario_path, output_path=output_path)

    print("=" * 60)
    print(f"AISim — {world.scenario.name}")
    print(f"Nations: {', '.join(n for n in world.nation_names)}")
    print(f"Domains: economics, geopolitics")
    print(f"Duration: {world.scenario.duration_ticks} days")
    print("=" * 60)

    world.run()

    from aisim.components.economy import Economy
    print("\n" + "=" * 60)
    print(f"FINAL STATE (Day {world.scenario.duration_ticks})")
    print("=" * 60)
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        print(f"\n{name.upper()}:")
        print(f"  GDP:           ${econ.gdp:.2e}")
        print(f"  Inflation:     {econ.inflation:.2%}")
        print(f"  Unemployment:  {econ.unemployment:.2%}")
        print(f"  Trade Balance: ${econ.trade_balance:.2e}")
        print(f"  Debt/GDP:      {econ.debt_to_gdp:.2f}")

    if output_path:
        print(f"\nResults saved to: {output_path}")


if __name__ == "__main__":
    main()
