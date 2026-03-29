"""Generate world data CSVs for all nations using World Bank API."""

import csv
import os
import sys

try:
    import wbgapi as wb
except ImportError:
    print("Installing wbgapi...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "wbgapi"])
    import wbgapi as wb


OUTPUT_DIR = "data/world_2026"
os.makedirs(OUTPUT_DIR, exist_ok=True)


def safe_name(country_code, name):
    """Convert country name to a safe lowercase identifier."""
    # Use common short names
    OVERRIDES = {
        "USA": "usa", "GBR": "uk", "CHN": "china", "JPN": "japan",
        "DEU": "germany", "FRA": "france", "ITA": "italy", "CAN": "canada",
        "AUS": "australia", "BRA": "brazil", "IND": "india", "RUS": "russia",
        "KOR": "south_korea", "MEX": "mexico", "IDN": "indonesia",
        "SAU": "saudi_arabia", "TUR": "turkey", "CHE": "switzerland",
        "NLD": "netherlands", "POL": "poland", "SWE": "sweden",
        "BEL": "belgium", "ARG": "argentina", "NOR": "norway",
        "ISR": "israel", "ARE": "uae", "EGY": "egypt", "NGA": "nigeria",
        "ZAF": "south_africa", "ESP": "spain",
    }
    if country_code in OVERRIDES:
        return OVERRIDES[country_code]
    # Generate from name: lowercase, replace spaces/special chars with underscore
    return name.lower().replace(" ", "_").replace(",", "").replace("'", "").replace(".", "").replace("-", "_").replace("(", "").replace(")", "")


def get_countries():
    """Get list of all economies (exclude aggregates)."""
    countries = {}
    for c in wb.economy.list():
        # Skip aggregates (regions, income groups)
        if c.get("aggregate", False):
            continue
        code = c["id"]
        name = c["value"]
        safe = safe_name(code, name)
        countries[code] = {"name": safe, "full_name": name, "code": code}
    return countries


def fetch_indicator(indicator, year=2023, fallback_years=[2022, 2021, 2020]):
    """Fetch an indicator, trying recent years if latest unavailable."""
    data = {}
    for yr in [year] + fallback_years:
        try:
            for row in wb.data.fetch(indicator, time=yr):
                code = row["economy"]
                if code not in data and row["value"] is not None:
                    data[code] = row["value"]
        except Exception:
            continue
    return data


def generate_nations_csv(countries):
    """Generate nations.csv with GDP, inflation, unemployment, trade balance, debt."""
    print("Fetching economic indicators...")
    gdp = fetch_indicator("NY.GDP.MKTP.CD")  # GDP current USD
    inflation = fetch_indicator("FP.CPI.TOTL.ZG")  # Inflation %
    unemployment = fetch_indicator("SL.UEM.TOTL.ZS")  # Unemployment %
    trade_bal = fetch_indicator("BN.GSR.GNFS.CD")  # Net trade in goods and services
    debt_gdp = fetch_indicator("GC.DOD.TOTL.GD.ZS")  # Central gov debt % GDP

    path = os.path.join(OUTPUT_DIR, "nations.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "gdp", "inflation", "unemployment", "trade_balance", "debt_to_gdp"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            g = gdp.get(code, 1e9)  # default $1B
            inf = (inflation.get(code, 3.0)) / 100.0  # convert % to decimal
            unemp = (unemployment.get(code, 5.0)) / 100.0
            tb = trade_bal.get(code, 0)
            debt = (debt_gdp.get(code, 50.0)) / 100.0
            w.writerow([name, f"{g:.0f}", f"{inf:.4f}", f"{unemp:.4f}", f"{tb:.0f}", f"{debt:.2f}"])
    print(f"  Written {path} ({len(countries)} nations)")


def generate_profiles_csv(countries):
    """Generate behavior profiles with estimates based on governance indicators."""
    print("Fetching governance indicators for profiles...")
    # Use World Bank governance indicators as proxy
    mil_gdp = fetch_indicator("MS.MIL.XPND.GD.ZS")  # Military expenditure % GDP
    gov_eff = fetch_indicator("GE.EST")  # Government effectiveness (-2.5 to 2.5)
    rule_law = fetch_indicator("RL.EST")  # Rule of law
    voice = fetch_indicator("VA.EST")  # Voice and accountability

    path = os.path.join(OUTPUT_DIR, "profiles.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "aggression", "risk_tolerance", "cooperation_bias", "economic_priority"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            # Aggression: proxy from military spending ratio (higher = more aggressive)
            mil = mil_gdp.get(code, 2.0)
            aggression = min(max(mil / 10.0, 0.05), 0.95)  # 0-10% → 0.0-1.0

            # Risk tolerance: inverse of rule of law (lawless = more risk-taking)
            rl = rule_law.get(code, 0.0)
            risk_tolerance = min(max(0.5 - rl * 0.2, 0.1), 0.9)

            # Cooperation: voice and accountability as proxy
            va = voice.get(code, 0.0)
            cooperation = min(max(0.5 + va * 0.2, 0.1), 0.9)

            # Economic priority: governance effectiveness as proxy
            ge = gov_eff.get(code, 0.0)
            econ_priority = min(max(0.5 + ge * 0.15, 0.2), 0.9)

            w.writerow([name, f"{aggression:.2f}", f"{risk_tolerance:.2f}",
                        f"{cooperation:.2f}", f"{econ_priority:.2f}"])
    print(f"  Written {path}")


def generate_demographics_csv(countries):
    """Generate demographics data."""
    print("Fetching demographics...")
    population = fetch_indicator("SP.POP.TOTL")
    pop_growth = fetch_indicator("SP.POP.GROW")  # %
    urban = fetch_indicator("SP.URB.TOTL.IN.ZS")  # % urban
    # Median age not directly in WB, use fertility as proxy
    fertility = fetch_indicator("SP.DYN.TFRT.IN")

    path = os.path.join(OUTPUT_DIR, "demographics.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "population", "growth_rate", "median_age", "urbanization"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            pop = population.get(code, 1e6)
            gr = (pop_growth.get(code, 1.0)) / 100.0
            urb = (urban.get(code, 50.0)) / 100.0
            # Estimate median age from fertility (inverse relationship)
            fert = fertility.get(code, 2.5)
            med_age = max(15, min(50, 55 - fert * 8))  # rough: high fertility = low median age
            w.writerow([name, f"{pop:.0f}", f"{gr:.4f}", f"{med_age:.1f}", f"{urb:.2f}"])
    print(f"  Written {path}")


def generate_military_csv(countries):
    """Generate military data."""
    print("Fetching military data...")
    mil_gdp = fetch_indicator("MS.MIL.XPND.GD.ZS")
    mil_total = fetch_indicator("MS.MIL.XPND.CD")  # Total military expenditure USD

    # Known nuclear states
    NUCLEAR = {"USA", "RUS", "CHN", "GBR", "FRA", "IND", "PAK", "ISR", "PRK"}
    # Known active conflicts (approximate 2024)
    CONFLICTS = {"RUS": 1, "UKR": 1, "ISR": 1, "PSE": 1, "SDN": 1, "MMR": 1,
                 "SYR": 1, "YEM": 1, "SOM": 1, "AFG": 1, "MLI": 1, "BFA": 1,
                 "NER": 1, "COD": 1, "ETH": 1, "USA": 1, "IND": 1, "FRA": 1}

    path = os.path.join(OUTPUT_DIR, "military.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "strength", "readiness", "spending_gdp_ratio", "active_conflicts", "nuclear_capable"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            ratio = (mil_gdp.get(code, 1.5)) / 100.0
            total = mil_total.get(code, 1e8)

            # Strength: rough proxy from total spending (logarithmic scale)
            import math
            strength = min(max(math.log10(max(total, 1e6)) / 12.0, 0.05), 0.95)

            # Readiness: proxy from spending ratio (higher ratio = more ready, roughly)
            readiness = min(max(ratio * 10, 0.2), 0.95)

            conflicts = CONFLICTS.get(code, 0)
            nuclear = code in NUCLEAR

            w.writerow([name, f"{strength:.2f}", f"{readiness:.2f}", f"{ratio:.4f}",
                        conflicts, str(nuclear).lower()])
    print(f"  Written {path}")


def generate_trade_csv(countries):
    """Generate trade relationships from bilateral trade data."""
    print("Fetching trade data...")
    # Use exports and imports as proxy for bilateral trade
    exports = fetch_indicator("BX.GSR.GNFS.CD")  # Exports of goods and services
    imports = fetch_indicator("BM.GSR.GNFS.CD")  # Imports
    gdp_data = fetch_indicator("NY.GDP.MKTP.CD")

    # Generate top trade pairs based on GDP proximity and regional ties
    # This is an approximation — real bilateral data would come from UN Comtrade
    sorted_countries = sorted(countries.items(),
                              key=lambda x: gdp_data.get(x[0], 0), reverse=True)

    path = os.path.join(OUTPUT_DIR, "trade.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["party_a", "party_b", "volume", "tariff_rate", "dependency_score"])

        seen = set()
        for i, (code_a, info_a) in enumerate(sorted_countries[:50]):  # top 50 by GDP
            gdp_a = gdp_data.get(code_a, 1e9)
            exp_a = exports.get(code_a, gdp_a * 0.2)

            # Each nation trades with its top ~5 partners
            partners = []
            for j, (code_b, info_b) in enumerate(sorted_countries):
                if i == j:
                    continue
                gdp_b = gdp_data.get(code_b, 1e9)
                # Gravity model approximation: trade ~ GDP_a * GDP_b / distance
                # We don't have distance, so use GDP product as proxy
                trade_potential = (gdp_a * gdp_b) ** 0.5 / 1e12
                partners.append((code_b, info_b, trade_potential, gdp_b))

            partners.sort(key=lambda x: x[2], reverse=True)

            for code_b, info_b, potential, gdp_b in partners[:6]:
                pair = tuple(sorted([info_a["name"], info_b["name"]]))
                if pair in seen:
                    continue
                seen.add(pair)

                # Estimate bilateral trade volume
                volume = min(potential * 1e9, min(exp_a, exports.get(code_b, gdp_b * 0.2)) * 0.3)
                volume = max(volume, 1e8)  # minimum $100M

                tariff = 0.05  # default
                dep_score = min(volume / max(gdp_a, 1), 0.3)  # dependency capped at 0.3

                w.writerow([info_a["name"], info_b["name"],
                            f"{volume:.0f}", f"{tariff:.2f}", f"{dep_score:.4f}"])
    print(f"  Written {path} ({len(seen)} trade pairs)")


def generate_alliances_csv(countries):
    """Generate alliance data — hardcoded major alliances."""
    print("Generating alliances...")

    # Map country codes to safe names
    code_to_name = {code: info["name"] for code, info in countries.items()}

    alliances = [
        # NATO
        (["USA","GBR","FRA","DEU","ITA","CAN","ESP","NLD","POL","TUR","NOR","BEL",
          "PRT","DNK","CZE","ROU","GRC","HUN","BGR","HRV","SVK","SVN","LTU","LVA",
          "EST","ALB","MNE","MKD","FIN","SWE"], "military", 0.90, True),
        # EU Economic
        (["DEU","FRA","ITA","ESP","NLD","BEL","POL","SWE","AUT","IRL","FIN","PRT",
          "GRC","CZE","ROU","HUN","BGR","HRV","SVK","SVN","LTU","LVA","EST","CYP",
          "LUX","MLT","DNK"], "economic", 0.85, True),
        # Five Eyes
        (["USA","GBR","CAN","AUS","NZL"], "political", 0.92, True),
        # BRICS
        (["BRA","RUS","IND","CHN","ZAF","EGY","ETH","IRN","ARE","SAU"], "economic", 0.50, False),
        # SCO
        (["CHN","RUS","IND","PAK","KAZ","UZB","KGZ","TJK","IRN"], "political", 0.45, False),
        # ASEAN
        (["IDN","THA","MYS","SGP","PHL","VNM","MMR","KHM","LAO","BRN"], "economic", 0.60, True),
        # African Union
        (["NGA","ZAF","EGY","ETH","KEN","GHA","TZA","UGA","MOZ","AGO","CMR","CIV",
          "SEN","SDN","MLI","BFA","NER","TCD","COD","RWA"], "political", 0.35, True),
        # Arab League (major members)
        (["SAU","ARE","EGY","IRQ","JOR","KWT","QAT","BHR","OMN","LBN","MAR","TUN",
          "DZA","LBY","SDN","YEM","SYR"], "political", 0.40, True),
        # CSTO
        (["RUS","BLR","KAZ","ARM","KGZ","TJK"], "military", 0.55, True),
        # AUKUS
        (["USA","GBR","AUS"], "military", 0.85, True),
        # Quad
        (["USA","JPN","IND","AUS"], "political", 0.65, False),
        # US-Japan
        (["USA","JPN"], "military", 0.90, True),
        # US-South Korea
        (["USA","KOR"], "military", 0.88, True),
        # US-Israel
        (["USA","ISR"], "military", 0.92, True),
        # GCC
        (["SAU","ARE","KWT","QAT","BHR","OMN"], "economic", 0.70, True),
        # MERCOSUR
        (["BRA","ARG","URY","PRY"], "economic", 0.50, True),
        # USMCA
        (["USA","CAN","MEX"], "economic", 0.80, True),
        # RCEP
        (["CHN","JPN","KOR","AUS","NZL","IDN","THA","MYS","SGP","PHL","VNM",
          "MMR","KHM","LAO","BRN"], "economic", 0.55, True),
    ]

    path = os.path.join(OUTPUT_DIR, "alliances.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["members", "type", "strength", "binding"])
        for members_codes, atype, strength, binding in alliances:
            # Convert codes to names, skip any not in our country list
            names = []
            for mc in members_codes:
                if mc in code_to_name:
                    names.append(code_to_name[mc])
            if len(names) >= 2:
                w.writerow([";".join(names), atype, f"{strength:.2f}",
                            str(binding).lower()])
    print(f"  Written {path}")


def generate_simple_domain_csv(countries, filename, fields, indicator_map, defaults):
    """Generate a simple domain CSV from World Bank indicators."""
    print(f"Fetching data for {filename}...")
    data = {}
    for field, indicator in indicator_map.items():
        if indicator:
            data[field] = fetch_indicator(indicator)
        else:
            data[field] = {}

    path = os.path.join(OUTPUT_DIR, filename)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name"] + fields)
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            row = [info["name"]]
            for field in fields:
                val = data.get(field, {}).get(code, defaults.get(field, 0))
                # Apply any scaling
                if field in defaults and isinstance(defaults[field], tuple):
                    default_val, scale = defaults[field]
                    val = data.get(field, {}).get(code, default_val)
                    val = val * scale if val else default_val
                row.append(f"{val:.4f}" if isinstance(val, float) and val < 100 else f"{val:.0f}")
            w.writerow(row)
    print(f"  Written {path}")


def generate_technology_csv(countries):
    """Generate technology data."""
    print("Fetching technology indicators...")
    rd = fetch_indicator("GB.XPD.RSDV.GD.ZS")  # R&D % GDP
    internet = fetch_indicator("IT.NET.USER.ZS")  # Internet users %
    hi_tech = fetch_indicator("TX.VAL.TECH.MF.ZS")  # High-tech exports %

    path = os.path.join(OUTPUT_DIR, "technology.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "innovation_index", "rd_spending_gdp", "digital_infrastructure", "tech_workforce_ratio"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            r = (rd.get(code, 0.5)) / 100.0
            inet = (internet.get(code, 30.0)) / 100.0
            ht = (hi_tech.get(code, 5.0)) / 100.0

            # Innovation index: composite of R&D + internet + hi-tech
            innovation = min(max((r * 10 + inet * 0.3 + ht * 0.01) / 1.5, 0.05), 0.95)
            digital = min(max(inet, 0.05), 0.98)
            tech_workforce = min(max(r * 2 + ht * 0.005, 0.01), 0.20)

            w.writerow([name, f"{innovation:.2f}", f"{r:.4f}", f"{digital:.2f}", f"{tech_workforce:.2f}"])
    print(f"  Written {path}")


def generate_energy_csv(countries):
    """Generate energy data."""
    print("Fetching energy indicators...")
    fossil = fetch_indicator("EG.USE.COMM.FO.ZS")  # Fossil fuel %
    renewable = fetch_indicator("EG.FEC.RNEW.ZS")  # Renewable %
    energy_imp = fetch_indicator("EG.IMP.CONS.ZS")  # Energy imports %

    # Known major oil producers (barrels/day approximate)
    OIL_PROD = {
        "USA": 12800000, "SAU": 10500000, "RUS": 10200000, "CAN": 5700000,
        "IRQ": 4500000, "CHN": 4200000, "ARE": 4000000, "BRA": 3400000,
        "KWT": 2700000, "IRN": 3200000, "NOR": 1800000, "NGA": 1400000,
        "MEX": 1600000, "KAZ": 1800000, "QAT": 1300000, "AGO": 1100000,
        "DZA": 1000000, "GBR": 700000, "OMN": 1000000, "LBY": 1200000,
        "COL": 800000, "IND": 600000, "IDN": 600000, "EGY": 500000,
        "ARG": 600000, "MYS": 500000, "AUS": 300000, "THA": 200000,
        "VNM": 200000,
    }
    # Rough oil reserves (barrels)
    OIL_RESERVES = {
        "VEN": 300e9, "SAU": 260e9, "CAN": 170e9, "IRN": 210e9, "IRQ": 145e9,
        "RUS": 80e9, "KWT": 102e9, "ARE": 98e9, "USA": 36.5e9, "LBY": 48e9,
        "NGA": 37e9, "CHN": 26e9, "QAT": 25e9, "BRA": 13e9, "DZA": 12e9,
        "KAZ": 30e9, "NOR": 8e9, "AGO": 8e9, "MEX": 6e9, "ECU": 8e9,
    }

    path = os.path.join(OUTPUT_DIR, "energy.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "oil_production", "oil_reserves", "renewable_share",
                     "energy_independence", "energy_price_index"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            prod = OIL_PROD.get(code, 10000)  # default small producer
            reserves = OIL_RESERVES.get(code, 1e8)  # default small
            ren = (renewable.get(code, 15.0)) / 100.0
            imp = (energy_imp.get(code, 50.0)) / 100.0
            independence = min(max(1.0 - imp / 100.0, 0.05), 1.0)

            w.writerow([name, f"{prod:.0f}", f"{reserves:.0f}", f"{ren:.2f}",
                        f"{independence:.2f}", "1.00"])
    print(f"  Written {path}")


def generate_social_csv(countries):
    """Generate social data."""
    print("Fetching social indicators...")
    gini = fetch_indicator("SI.POV.GINI")  # Gini index
    gov_eff = fetch_indicator("GE.EST")
    voice = fetch_indicator("VA.EST")
    pol_stab = fetch_indicator("PV.EST")  # Political stability

    path = os.path.join(OUTPUT_DIR, "social.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "stability_index", "public_trust", "inequality_gini", "unrest_level"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            ps = pol_stab.get(code, 0.0)  # -2.5 to 2.5
            stability = min(max((ps + 2.5) / 5.0, 0.05), 0.98)

            ge = gov_eff.get(code, 0.0)
            trust = min(max((ge + 2.5) / 5.0, 0.05), 0.95)

            g = gini.get(code, 35.0) / 100.0
            g = min(max(g, 0.20), 0.70)

            va = voice.get(code, 0.0)
            unrest = min(max(0.3 - va * 0.15, 0.02), 0.60)

            w.writerow([name, f"{stability:.2f}", f"{trust:.2f}", f"{g:.2f}", f"{unrest:.2f}"])
    print(f"  Written {path}")


def generate_media_csv(countries):
    """Generate media data."""
    print("Generating media data...")
    voice = fetch_indicator("VA.EST")
    internet = fetch_indicator("IT.NET.USER.ZS")

    path = os.path.join(OUTPUT_DIR, "media.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "press_freedom", "disinformation_level", "internet_penetration", "state_media_control"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            va = voice.get(code, 0.0)
            inet = (internet.get(code, 30.0)) / 100.0

            press = min(max((va + 2.0) / 4.0, 0.05), 0.95)
            state_control = min(max(1.0 - press, 0.02), 0.95)
            disinfo = min(max(state_control * 0.6 + 0.1, 0.05), 0.80)
            inet = min(max(inet, 0.05), 0.99)

            w.writerow([name, f"{press:.2f}", f"{disinfo:.2f}", f"{inet:.2f}", f"{state_control:.2f}"])
    print(f"  Written {path}")


def generate_regulatory_csv(countries):
    """Generate regulatory data."""
    print("Fetching regulatory indicators...")
    rq = fetch_indicator("RQ.EST")  # Regulatory quality
    rl = fetch_indicator("RL.EST")  # Rule of law
    cc = fetch_indicator("CC.EST")  # Control of corruption
    trade_gdp = fetch_indicator("NE.TRD.GNFS.ZS")  # Trade % GDP

    path = os.path.join(OUTPUT_DIR, "regulatory.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "business_freedom", "trade_openness", "regulatory_quality", "corruption_index"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            r = rq.get(code, 0.0)
            business = min(max((r + 2.0) / 4.0, 0.1), 0.95)

            t = (trade_gdp.get(code, 60.0)) / 200.0  # normalize 0-200% to 0-1
            trade_open = min(max(t, 0.1), 0.95)

            reg_q = min(max((r + 2.5) / 5.0, 0.1), 0.95)

            c = cc.get(code, 0.0)
            corruption = min(max((c + 2.5) / 5.0, 0.05), 0.95)

            w.writerow([name, f"{business:.2f}", f"{trade_open:.2f}", f"{reg_q:.2f}", f"{corruption:.2f}"])
    print(f"  Written {path}")


def generate_finance_csv(countries):
    """Generate finance data."""
    print("Fetching finance indicators...")
    interest = fetch_indicator("FR.INR.RINR")  # Real interest rate
    reserves = fetch_indicator("FI.RES.TOTL.CD")  # Total reserves
    inflation = fetch_indicator("FP.CPI.TOTL.ZG")

    # Known central bank rates (approximate 2024)
    CB_RATES = {
        "USA": 0.0525, "GBR": 0.0525, "JPN": 0.001, "CHN": 0.035,
        "DEU": 0.0425, "FRA": 0.0425, "ITA": 0.0425, "ESP": 0.0425,
        "NLD": 0.0425, "BEL": 0.0425, "AUT": 0.0425, "FIN": 0.0425,
        "IRL": 0.0425, "PRT": 0.0425, "GRC": 0.0425, "SVK": 0.0425,
        "SVN": 0.0425, "CYP": 0.0425, "MLT": 0.0425, "LUX": 0.0425,
        "LVA": 0.0425, "LTU": 0.0425, "EST": 0.0425, "HRV": 0.0425,
        "IND": 0.065, "BRA": 0.1075, "RUS": 0.16, "TUR": 0.45,
        "ARG": 0.40, "MEX": 0.11, "IDN": 0.0625, "ZAF": 0.08,
        "KOR": 0.035, "AUS": 0.0435, "CAN": 0.05, "CHE": 0.0175,
        "SWE": 0.0375, "NOR": 0.045, "POL": 0.0575, "ISR": 0.045,
        "SAU": 0.06, "ARE": 0.0525, "EGY": 0.275, "NGA": 0.185,
        "PAK": 0.17, "BGD": 0.085, "VNM": 0.045, "THA": 0.025,
        "MYS": 0.03, "PHL": 0.065, "CHL": 0.075, "COL": 0.095,
        "PER": 0.055,
    }

    path = os.path.join(OUTPUT_DIR, "finance.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "interest_rate", "exchange_rate_index", "stock_market_index", "foreign_reserves"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            rate = CB_RATES.get(code)
            if rate is None:
                # Estimate from inflation
                inf = inflation.get(code, 5.0) / 100.0
                rate = max(inf + 0.01, 0.005)  # at least inflation + 1%

            res = reserves.get(code, 1e9)

            w.writerow([name, f"{rate:.4f}", "1.0000", "1.0000", f"{res:.0f}"])
    print(f"  Written {path}")


def generate_climate_csv(countries):
    """Generate climate data."""
    print("Fetching climate indicators...")
    co2 = fetch_indicator("EN.ATM.CO2E.KT")  # CO2 emissions (kt)
    co2_pc = fetch_indicator("EN.ATM.CO2E.PC")  # CO2 per capita

    path = os.path.join(OUTPUT_DIR, "climate.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "co2_emissions", "temperature_anomaly", "disaster_risk", "green_policy_score"])
        for code, info in sorted(countries.items(), key=lambda x: x[1]["name"]):
            name = info["name"]
            emissions = (co2.get(code, 1000)) * 1000  # kt to tonnes
            pc = co2_pc.get(code, 2.0)

            # Disaster risk: rough proxy from latitude/geography
            # Tropical nations have higher risk
            risk = 0.20  # default moderate

            # Green policy: proxy from renewables + governance
            green = 0.30  # default

            w.writerow([name, f"{emissions:.0f}", "1.20", f"{risk:.2f}", f"{green:.2f}"])
    print(f"  Written {path}")


if __name__ == "__main__":
    print("=" * 60)
    print("AISim World Data Generator")
    print("Pulling data from World Bank API for all nations")
    print("=" * 60)

    countries = get_countries()
    print(f"\nFound {len(countries)} economies")

    generate_nations_csv(countries)
    generate_profiles_csv(countries)
    generate_demographics_csv(countries)
    generate_military_csv(countries)
    generate_technology_csv(countries)
    generate_energy_csv(countries)
    generate_social_csv(countries)
    generate_media_csv(countries)
    generate_regulatory_csv(countries)
    generate_finance_csv(countries)
    generate_climate_csv(countries)
    generate_trade_csv(countries)
    generate_alliances_csv(countries)

    # Count total nations
    with open(os.path.join(OUTPUT_DIR, "nations.csv")) as f:
        nation_count = sum(1 for _ in f) - 1  # minus header

    print(f"\n{'=' * 60}")
    print(f"Done! Generated data for {nation_count} nations")
    print(f"Output directory: {OUTPUT_DIR}")
    print(f"{'=' * 60}")
