"""Run AISim V0.1: 2-nation sanctions cascade simulation."""

from aisim.world import World


def main() -> None:
    print("=" * 60)
    print("AISim V0.1 — World Scenario Explorer")
    print("Scenario: USA sanctions Russia (heavy, day 30)")
    print("Entities: USA, Russia")
    print("Domain: Economics (daily heartbeat)")
    print("Duration: 60 days")
    print("=" * 60)

    world = World()
    world.run(ticks=60)

    from aisim.components.economy import Economy

    print("\n" + "=" * 60)
    print("FINAL STATE (Day 60)")
    print("=" * 60)
    for name in ["usa", "russia"]:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        print(f"\n{name.upper()}:")
        print(f"  GDP:           ${econ.gdp:.2e}")
        print(f"  Inflation:     {econ.inflation:.2%}")
        print(f"  Unemployment:  {econ.unemployment:.2%}")
        print(f"  Trade Balance: ${econ.trade_balance:.2e}")
        print(f"  Debt/GDP:      {econ.debt_to_gdp:.2f}")


if __name__ == "__main__":
    main()
