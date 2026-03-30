from __future__ import annotations

import argparse
import os
import sys


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="aisim", description="AISim — World Scenario Explorer")
    subparsers = parser.add_subparsers(dest="command")

    run_parser = subparsers.add_parser("run", help="Run a simulation scenario")
    run_parser.add_argument("scenario", help="Path to YAML scenario file")
    run_parser.add_argument("--ticks", type=int, default=None, help="Override duration_ticks")
    run_parser.add_argument("--output", "-o", help="Path for CSV output")
    run_parser.add_argument("--parquet-dir", help="Directory for Parquet provenance output")
    run_parser.add_argument("--quiet", "-q", action="store_true", help="Suppress per-tick output")
    run_parser.add_argument("--sensitivity", help="Run sensitivity analysis on parameter")
    run_parser.add_argument("--runs", type=int, default=10, help="Number of Monte Carlo runs")
    run_parser.add_argument("--coefficients", help="Path to coefficients YAML file")

    ingest_parser = subparsers.add_parser("ingest", help="Fetch real-world events from GDELT")
    ingest_parser.add_argument("--days", type=int, default=1, help="Days back to fetch")
    ingest_parser.add_argument("--output", default="data/events/live", help="Output directory")

    cal_parser = subparsers.add_parser("calibrate", help="Auto-calibrate coefficients against target data")
    cal_parser.add_argument("scenario", help="Path to replay scenario YAML")
    cal_parser.add_argument("--target", required=True, help="Path to target data directory (e.g., data/world_2026)")
    cal_parser.add_argument("--ticks", type=int, default=None, help="Override duration")
    cal_parser.add_argument("--sensitivity-samples", type=int, default=30, help="Sensitivity sweep samples")
    cal_parser.add_argument("--optimize-calls", type=int, default=50, help="Optimization iterations")
    cal_parser.add_argument("--top-k", type=int, default=8, help="Number of coefficients to optimize")
    cal_parser.add_argument("--output", "-o", default="calibration", help="Output directory")

    args = parser.parse_args(argv)

    if args.command == "run":
        _cmd_run(args)
    elif args.command == "calibrate":
        _cmd_calibrate(args)
    elif args.command == "ingest":
        _cmd_ingest(args)
    else:
        parser.print_help()
        sys.exit(1)


def _cmd_run(args) -> None:
    from aisim.world import World
    from aisim.components.economy import Economy
    from aisim.components.demographics import Demographics
    from aisim.components.technology import Technology
    from aisim.components.energy import Energy
    from aisim.components.social import Social
    from aisim.components.finance import Finance

    coefficients = None
    if args.coefficients:
        from aisim.calibration.coefficients import load_coefficients
        coefficients = load_coefficients(args.coefficients)

    world = World.from_scenario(
        args.scenario,
        output_path=args.output,
        parquet_dir=args.parquet_dir,
        coefficients=coefficients,
    )

    if args.ticks:
        world.scenario.duration_ticks = args.ticks
    if args.quiet:
        world.quiet = True

    print("=" * 60)
    print(f"AISim — {world.scenario.name}")
    print(f"Nations: {', '.join(world.nation_names)}")
    print(f"Duration: {world.scenario.duration_ticks} days")
    print("=" * 60)

    world.run()

    print("\n" + "=" * 60)
    print(f"FINAL STATE (Day {world.scenario.duration_ticks})")
    print("=" * 60)
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        if econ:
            print(f"\n{name.upper()}:")
            print(f"  GDP:           ${econ.gdp:.2e}")
            print(f"  Inflation:     {econ.inflation:.2%}")
            print(f"  Unemployment:  {econ.unemployment:.2%}")
            print(f"  Trade Balance: ${econ.trade_balance:.2e}")
        demo = world.state.get_component(eid, Demographics)
        if demo:
            print(f"  Population:    {demo.population:.0f}")
            print(f"  Growth Rate:   {demo.growth_rate:.2%}")
        tech = world.state.get_component(eid, Technology)
        if tech:
            print(f"  Innovation:    {tech.innovation_index:.2f}")
        energy = world.state.get_component(eid, Energy)
        if energy:
            print(f"  Renewable:     {energy.renewable_share:.0%}")
        social = world.state.get_component(eid, Social)
        if social:
            print(f"  Stability:     {social.stability_index:.2f}")
            print(f"  Unrest:        {social.unrest_level:.2f}")
        finance = world.state.get_component(eid, Finance)
        if finance:
            print(f"  Interest Rate: {finance.interest_rate:.2%}")

    top = world.volatility.get_top(n=5)
    if top:
        print("\nVOLATILITY (top 5):")
        for eid, score in top:
            try:
                name = world.registry.name_of(eid)
            except KeyError:
                name = f"entity_{eid}"
            print(f"  {name}: {score:.3f}")

    if args.sensitivity:
        from aisim.analysis.sensitivity import sensitivity_analysis
        print(f"\nRunning sensitivity analysis on {args.sensitivity}...")
        report = sensitivity_analysis(
            scenario_path=args.scenario,
            parameter=args.sensitivity,
            n_runs=args.runs,
            ticks=world.scenario.duration_ticks,
        )
        print(report.summary())

    world.close()
    if args.output:
        print(f"\nCSV output: {args.output}")
    if args.parquet_dir:
        print(f"Parquet provenance: {args.parquet_dir}")


def _cmd_calibrate(args) -> None:
    import csv
    import logging
    from aisim.calibration.optimizer import calibrate

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    # Load target data (GDP, inflation, unemployment from nations.csv)
    targets = {}
    target_nations_path = os.path.join(args.target, "nations.csv")
    with open(target_nations_path) as f:
        for row in csv.DictReader(f):
            targets[row["name"]] = {
                "gdp": float(row["gdp"]),
                "inflation": float(row["inflation"]),
                "unemployment": float(row["unemployment"]),
                "trade_balance": float(row["trade_balance"]),
            }

    print(f"Calibrating against {len(targets)} nations from {args.target}")

    result = calibrate(
        scenario_path=args.scenario,
        targets=targets,
        n_sensitivity=args.sensitivity_samples,
        n_optimize=args.optimize_calls,
        top_k=args.top_k,
        ticks=args.ticks,
        output_dir=args.output,
    )

    print(f"\nFinal drift: {result['drift']:.4f}")
    print(f"Active parameters: {result['active_params']}")
    print(f"Results saved to {args.output}/")


def _cmd_ingest(args) -> None:
    from aisim.data.gdelt import ingest_latest
    count = ingest_latest(days_back=args.days, output_dir=args.output)
    print(f"Ingested {count} events from GDELT")
