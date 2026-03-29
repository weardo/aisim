# AISim Cross-Domain Wiring — Mathematical Interdependence

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire 11 domains with real mathematical relationships. After this, a sanction cascades through trade → GDP → unemployment → unrest → instability → military posturing. THIS is the core value.

**Architecture:** Add equations to `update_continuous` methods reading cross-domain components. No engine changes.

**Key principle:** Coefficients from published research. All effects annualized (÷365 × dt). Scale guards prevent runaway.

**Research:** `RESEARCH-equations-and-trends.md`

---

## The 25 Links (reviewed, corrected)

### Tier 1: Economy as hub (GDP effects)

| # | From → To | Equation (per tick) | Annual Effect | Source |
|---|-----------|---------------------|---------------|--------|
| 1 | Military.spending → GDP | `growth -= 0.002 * max(spending_ratio - 0.02, 0) * gdp * dt/365` | -0.2pp per 1pp above 2% | Dunne-Tian |
| 2 | Military.conflicts → GDP | `growth -= 0.01 * conflicts * gdp * dt/365` | -1% per active conflict | RAND |
| 3 | Energy.price → Inflation | `inflation += 0.003 * max(price_index - 1.0, 0) * dt/365` | +0.3pp per 10% price rise, annualized adjustment | IMF |
| 4 | Social.unrest → GDP | `growth -= 0.02 * unrest * gdp * dt/365` | -2% per 1.0 unrest | Alesina-Perotti |
| 5 | Social.stability → GDP | `growth -= 0.03 * max(0.5 - stability, 0) * gdp * dt/365` | -3% when stability < 0.5 | Barro |
| 6 | Tech.innovation × R&D → GDP | `growth += 0.15 * innovation * rd_ratio * gdp * dt/365` | +0.15 elasticity | Griliches |
| 7 | Finance.rate → GDP | `growth -= 0.004 * max(rate - inflation - 0.01, 0) * gdp * dt/365` | -0.4pp per 1pp real rate above 1% | IS-LM |
| 8 | Climate.disaster → GDP | `growth -= 0.005 * disaster_risk * gdp * dt/365` | -0.5% per 1.0 risk | DICE |
| 9 | Regulatory.corruption → GDP | `growth -= 0.005 * max(0.5 - corruption_idx, 0) * gdp * dt/365` | -0.5pp when corrupt | Mauro |
| 10 | Regulatory.business_freedom → GDP | `growth += 0.005 * business_freedom * gdp * dt/365` | +0.5% at full freedom | Heritage |
| 11 | Tech.digital_infra → GDP | `growth += 0.001 * digital_infra * gdp * dt/365` | +0.1% at full infra | World Bank |
| 12 | Demographics.growth_rate → GDP | `growth += 0.5 * pop_growth * gdp * dt/365` | Labor force effect | Solow |
| 13 | Demographics.median_age → GDP | `growth -= 0.001 * max(median_age - 40, 0) * gdp * dt/365` | Aging drag | UN |

### Tier 2: Finance feedback

| # | From → To | Equation | Notes |
|---|-----------|----------|-------|
| 14 | Economy.inflation → Finance.rate | Taylor with smoothing: `target = max(0, inflation + 0.5*(inflation - 0.02) + 0.01)`, `rate = 0.95*rate + 0.05*target` per tick | rho=0.95 daily ≈ 0.80 monthly smoothing |
| 15 | Economy.trade_balance → Finance.exchange | `exchange -= 0.00005 * min(trade_balance/gdp, 0) * dt` | Deficit weakens currency |
| 16 | Finance.exchange → Economy.trade_balance | Deferred — J-curve needs lag tracking, implement in Task 2 with domain state |

### Tier 3: Social feedback

| # | From → To | Equation | Notes |
|---|-----------|----------|-------|
| 17 | Economy.unemployment → Social.unrest | `unrest += max(unemployment - 0.05, 0) * 0.15 * dt/365` | Already partially exists, strengthen |
| 18 | Economy.inflation → Social.unrest | `unrest += max(inflation - 0.10, 0) * 0.10 * dt/365` | High inflation drives unrest |
| 19 | Media.disinformation → Social.trust | `trust -= disinformation * 0.001 * dt` | Erosion |
| 20 | Finance.stock_market → Social.trust | `trust += (stock_index - 1.0) * 0.05 * dt/365` | Wealth effect |

### Tier 4: Secondary effects

| # | From → To | Equation | Notes |
|---|-----------|----------|-------|
| 21 | Energy.renewable → Climate.emissions | `emissions *= (1 - 0.003 * renewable_delta * dt/90)` | Per climate tick |
| 22 | Social.unrest → Media.disinformation | Already exists in media.py, verify | — |
| 23 | Tech.innovation → Military.strength | `strength += 0.0001 * innovation * dt` | Force multiplier |
| 24 | Military.strength → Geopolitics.tension | `tension_decay_bonus = strength * 0.005 * dt` | Deterrence |
| 25 | Energy.independence → vulnerability | Nations with independence < 0.3 get +0.1 tension during energy crises | Event-driven |

---

## Implementation: 5 Tasks

### Task 1: Economy reads all domains (links 1-13)

Modify `aisim/domains/economics.py`:
- Add imports for Military, Energy, Social, Technology, Finance, Climate, Regulatory, Demographics
- In `update_continuous`, after baseline growth and trade effects, add 13 cross-domain GDP effects
- Each effect adds/subtracts from `growth` variable before final `econ.gdp = old_gdp + growth`
- Guard each with `component is not None` check
- **Scale guard**: clamp total cross-domain effect to ±1% of GDP per day (`max_daily = 0.01 * gdp`)

Tests: Create `tests/test_cross_domain.py`:
- `test_military_spending_drags_gdp`: High spending_ratio → lower GDP growth
- `test_war_drags_gdp`: active_conflicts > 0 → lower GDP
- `test_innovation_boosts_gdp`: High innovation + R&D → higher GDP
- `test_unrest_drags_gdp`: High unrest → lower GDP
- `test_high_rates_drag_gdp`: Interest rate above inflation → lower GDP

### Task 2: Finance reads Economy (links 14-16)

Modify `aisim/domains/finance.py`:
- Taylor Rule with smoothing (rho=0.95 per tick)
- Trade deficit → exchange rate pressure
- Add `_depreciation_start: dict[int, float]` instance state for J-curve tracking
- J-curve: if exchange rate dropped > 5% from start, begin improving trade_balance after 180 days

Tests:
- `test_taylor_rule_raises_rate_with_inflation`
- `test_trade_deficit_weakens_currency`

### Task 3: Social reads Economy, Media, Finance (links 17-20)

Modify `aisim/domains/social.py`:
- Read Economy for unemployment + inflation
- Read Media for disinformation
- Read Finance for stock market
- Strengthen existing equations, add inflation → unrest

Tests:
- `test_unemployment_drives_unrest`
- `test_inflation_drives_unrest`
- `test_disinformation_erodes_trust`

### Task 4: Secondary links (links 21-25)

Modify climate.py, military.py, geopolitics.py:
- Climate: renewable share reduces emissions
- Military: tech innovation boosts strength
- Geopolitics: military strength provides deterrence (tension decays faster for strong nations)

Tests for each.

### Task 5: Integration test + calibration verification

Run full 365-day baseline with all wiring active:
- Verify no nation GDP goes negative or hits bounds
- Verify GDP growth rates are within ±10pp of real 2024 data
- Verify feedback loops don't spiral (unrest stays bounded, rates stay bounded)
- Calibrate any coefficients that produce unrealistic results

---

## Coefficient Safety

**Daily scale guard in economics.py:**
```python
# After computing all cross-domain effects:
max_daily_effect = 0.01 * econ.gdp  # max 1% GDP change per day from cross-domain
cross_domain_total = sum of all effects
cross_domain_total = max(-max_daily_effect, min(max_daily_effect, cross_domain_total))
growth += cross_domain_total
```

This prevents any combination of extreme inputs from blowing up GDP in a single tick.

---

## Deferred

- **J-curve full implementation**: Track depreciation history, apply lagged trade improvement. Complex state management.
- **Sanctions persistence**: Active sanctions registry with ongoing trade effects. Separate feature.
- **AI-specific modeling**: ai_capability field in Technology component. After wiring stabilizes.
- **War capital destruction**: War destroys physical capital → GDP. Modeled partially through conflict GDP drag (link 2).
