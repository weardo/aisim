"""Generate a historical snapshot for a specific year."""

import subprocess
import sys
import os

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Generate world data snapshot for a specific year")
    parser.add_argument("year", type=int, help="Target year (e.g., 2020)")
    parser.add_argument("--output", default=None, help="Output directory (default: data/snapshots/world_YYYY)")
    args = parser.parse_args()

    output = args.output or f"data/snapshots/world_{args.year}"
    os.makedirs(output, exist_ok=True)

    # Import and run the generator with modified year
    sys.path.insert(0, os.path.dirname(__file__))

    # Monkey-patch the output dir and year in generate_world_data
    import generate_world_data as gen
    gen.OUTPUT_DIR = output

    # Override fetch_indicator to use target year
    original_fetch = gen.fetch_indicator
    def fetch_with_year(indicator, year=args.year, fallback_years=None):
        if fallback_years is None:
            fallback_years = [args.year - 1, args.year - 2, args.year - 3]
        return original_fetch(indicator, year=year, fallback_years=fallback_years)
    gen.fetch_indicator = fetch_with_year

    print(f"Generating {args.year} snapshot to {output}/")

    countries = gen.get_countries()
    print(f"Found {len(countries)} economies")

    gen.generate_nations_csv(countries)
    gen.generate_profiles_csv(countries)
    gen.generate_demographics_csv(countries)
    gen.generate_military_csv(countries)
    gen.generate_technology_csv(countries)
    gen.generate_energy_csv(countries)
    gen.generate_social_csv(countries)
    gen.generate_media_csv(countries)
    gen.generate_regulatory_csv(countries)
    gen.generate_finance_csv(countries)
    gen.generate_climate_csv(countries)
    gen.generate_trade_csv(countries)
    gen.generate_alliances_csv(countries)

    print(f"Done! Snapshot written to {output}/")

if __name__ == "__main__":
    main()
