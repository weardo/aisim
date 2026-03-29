# AISim Cross-Domain Wiring — Mathematical Interdependence

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire 11 domains together with real mathematical relationships from established economic models. Currently domains operate mostly independently. After this, a sanction cascades through trade → GDP → unemployment → social unrest → political instability → military posturing → more sanctions. THIS is the core value of the simulator.

**Architecture:** Each domain already has `reads` that lists what cross-domain components it can access. We add equations to `update_continuous` methods that read from other domains and apply established empirical coefficients. No engine changes needed.

**Key principle:** All coefficients from published research (Feder-Ram, Taylor Rule, DICE, Alesina-Perotti, etc.). See `RESEARCH-equations-and-trends.md` for sources.

---

## The Interdependence Map

```
                    ┌──────────┐
        ┌──────────→│ MILITARY │←──────────┐
        │           └────┬─────┘           │
        │ spending       │ war attrition   │ buildup
        │ drains GDP     │ kills people    │ from tension
        │                ↓                 │
   ┌────┴────┐     ┌──────────┐     ┌─────┴──────┐
   │ ECONOMY │←───→│ DEMOGR.  │     │ GEOPOLITICS│
   └────┬────┘     └──────────┘     └─────┬──────┘
        │ GDP growth                      │ tension
        │ unemployment                    │ sanctions
        ↓                                 ↓
   ┌─────────┐    ┌──────────┐     ┌──────────┐
   │ FINANCE │───→│ SOCIAL   │←────│  MEDIA   │
   └────┬────┘    └────┬─────┘     └──────────┘
        │ rates        │ unrest         ↑ disinfo
        │ reserves     │ trust          │ from unrest
        ↓              ↓                │
   ┌─────────┐    ┌──────────┐     ┌───┴──────┐
   │ REGULAT.│←───│ ENERGY   │────→│ CLIMATE  │
   └─────────┘    └──────────┘     └──────────┘
        ↑              ↑
        │              │
   ┌────┴────┐         │
   │  TECH   │─────────┘ innovation → energy efficiency
   └─────────┘
```

## 25 Cross-Domain Links (by priority)

### Tier 1: High-impact, well-established equations (implement first)

| # | From → To | Equation | Coefficient | Source |
|---|-----------|----------|-------------|--------|
| 1 | Military.spending → Economy.gdp | `gdp_drag = -0.2 * (mil_spend_ratio - 0.02) * gdp` | -0.2 pp per 1pp above 2% | Dunne-Tian meta |
| 2 | Energy.price_index → Economy.inflation | `inflation += 0.03 * (price_index - 1.0)` | 0.3pp per 10% price rise | IMF pass-through |
| 3 | Economy.unemployment → Social.unrest | `unrest += (unemployment - 0.05) * 0.15 * dt/365` | +0.15 per pp above 5% annual | Alesina-Perotti |
| 4 | Social.unrest → Economy.gdp | `gdp_drag = -0.02 * unrest * gdp * dt/365` | -2% GDP per 1.0 unrest annual | Alesina-Perotti |
| 5 | Technology.innovation → Economy.gdp | `gdp_boost = 0.15 * innovation * rd_ratio * gdp * dt/365` | +0.15 elasticity | Griliches R&D |
| 6 | Finance.interest_rate → Economy.gdp | `gdp_drag = -0.4 * (rate - 0.02) * gdp * dt/365` if rate > neutral | -0.4pp per 1pp above neutral | Taylor/IS-LM |
| 7 | Climate.disaster_risk → Economy.gdp | `gdp_hit = -0.005 * disaster_risk * gdp * dt/365` | -0.5% GDP per 1.0 risk annual | DICE-adapted |

### Tier 2: Important feedback loops

| # | From → To | Equation | Coefficient | Source |
|---|-----------|----------|-------------|--------|
| 8 | Economy.inflation → Finance.interest_rate | Taylor Rule: `rate_target = 0.02 + inflation + 0.5*(inflation-0.02)` | Standard Taylor | Taylor 1993 |
| 9 | Economy.trade_balance → Finance.exchange_rate | `exchange -= 0.00005 * (trade_balance/gdp) * dt` if deficit | Marshall-Lerner | IMF |
| 10 | Finance.exchange_rate → Economy.trade_balance | J-curve: improve after lag (track months since change) | +1-3% GDP over 2yr | Empirical |
| 11 | Regulatory.corruption → Economy.gdp | `gdp_drag = -0.005 * (1-corruption_index) * gdp * dt/365` | -0.5pp per 1-SD corruption | Mauro 1995 |
| 12 | Media.disinformation → Social.public_trust | `trust -= disinformation * 0.001 * dt` | Empirical correlation | RSF/Edelman |
| 13 | Social.stability → Economy.gdp | `gdp_drag = -0.03 * (1-stability) * gdp * dt/365` | -3% per unit instability | Barro |
| 14 | Demographics.dependency → Economy.gdp | `gdp_drag = -0.01 * old_age_proxy * gdp * dt/365` | -1pp per pp dependency | UN estimates |

### Tier 3: Secondary effects

| # | From → To | Equation | Coefficient | Source |
|---|-----------|----------|-------------|--------|
| 15 | Military.active_conflicts → Social.unrest | `unrest += 0.0003 * conflicts * dt` | Already exists, keep |  |
| 16 | Energy.renewable_share → Climate.co2_emissions | `emissions *= (1 - 0.3 * renewable_share_delta)` | -30% per full renewable | IEA |
| 17 | Technology.digital_infra → Economy.gdp | `gdp_boost = 0.001 * digital_infra * gdp * dt/365` | Broadband-growth link | World Bank |
| 18 | Social.unrest → Media.disinformation | `disinfo += unrest * 0.0001 * dt` | Already exists, keep |  |
| 19 | Regulatory.business_freedom → Economy.gdp | `gdp_boost = 0.005 * business_freedom * gdp * dt/365` | Heritage Foundation | Empirical |
| 20 | Finance.stock_market → Social.public_trust | `trust += (stock_index - 1.0) * 0.0001 * dt` | Wealth effect | Empirical |
| 21 | Demographics.population_growth → Economy.gdp | `gdp_boost = 0.5 * growth_rate * gdp * dt/365` | Labor force effect | Solow |
| 22 | Climate.green_policy → Regulatory | `regulatory_quality += green_policy * 0.0001 * dt` | Policy spillover | Empirical |
| 23 | Energy.independence → Geopolitics.tension | Low independence + high tension → vulnerability | Strategic risk | RAND |
| 24 | Military.strength → Geopolitics | Deterrence effect: high strength reduces tension | Deterrence theory | RAND |
| 25 | Technology.innovation → Military.strength | Tech advantage: `strength += 0.0001 * innovation * dt` | Force multiplier | DOD studies |

---

## Implementation: 4 Tasks

### Task 1: Economy reads all domains (links 1-7, 11, 13-14, 17, 19, 21)

Modify `aisim/domains/economics.py` `update_continuous` to read Military, Energy, Social, Technology, Finance, Climate, Regulatory, Demographics and apply the equations from the table above to GDP growth.

This is the biggest single change — Economy becomes the hub that every domain affects.

### Task 2: Finance reads Economy (links 8-10)

Modify `aisim/domains/finance.py` `update_continuous`:
- Taylor Rule: interest rate targets inflation
- Trade deficit pressures exchange rate
- Exchange rate improvement with lag (J-curve: track `_months_since_depreciation`)

### Task 3: Social reads Economy, Media, Finance (links 3, 12, 15, 20)

Modify `aisim/domains/social.py` `update_continuous`:
- Unemployment → unrest (strengthen existing)
- Disinformation → trust erosion
- Stock market → trust (wealth effect)
- Keep existing conflict → unrest

### Task 4: Climate, Media, Tech, Military secondary links (links 16, 18, 24, 25)

Modify:
- `climate.py`: emissions reduced by renewable share
- `media.py`: unrest feeds disinformation (already exists, verify)
- `military.py`: tech innovation boosts strength, high strength reduces tension (via geopolitics)
- `technology.py`: verify innovation flows correctly

### Each task:
1. Read the domain file
2. Add imports for cross-domain components
3. Add equations to `update_continuous` with coefficients from research
4. Add tests verifying cross-domain effects
5. Run full suite
6. Commit

---

## Coefficient Calibration Strategy

All coefficients are from published research but need tuning for our daily-tick simulation:

1. **Annual → Daily**: Most coefficients are annual effects. Divide by 365 and multiply by dt.
2. **Scale guards**: All cross-domain effects should be < 0.1% of GDP per day to prevent runaway. Clamp if needed.
3. **Sign verification**: Run a 365-day baseline, verify directions are correct (military spending should reduce GDP, not increase it).
4. **Magnitude verification**: Run calibration against initial data after 30 days. Most fields should drift < 10%.

---

## Testing Strategy

For each cross-domain link:
1. Set up 2-entity world with known component values
2. Run one domain update (dt=30)
3. Assert the target field changed in the expected direction
4. Assert the magnitude is within expected range

Integration test: run full 365-day baseline, compare GDP growth rates to real-world 2024 data. Most nations should be within ±5pp of reality.
