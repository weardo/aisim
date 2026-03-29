# Cross-Domain Equations & Current World Trends for Simulation

Research compiled 2026-03-29 from academic papers, IMF/World Bank data, SIPRI, Goldman Sachs, RAND, CSIS, and other sources.

---

## PART A: MATHEMATICAL MODELS WITH EMPIRICAL COEFFICIENTS

---

### 1. Military Spending Effect on GDP (Feder-Ram Model)

**Model name:** Feder-Ram two-sector model (Biswas & Ram 1986, adapted from Feder 1983)

**Equation:**

```
dY/Y = alpha * (I/Y) + beta * (dL/L) + gamma * (dM/M) * (M/Y) + delta * (dM/M)
```

Where:
- `dY/Y` = GDP growth rate
- `I/Y` = investment share of GDP
- `dL/L` = labor force growth rate
- `M/Y` = military expenditure share of GDP
- `dM/M` = growth rate of military expenditure
- `alpha` = marginal productivity of capital (~0.3-0.5, capital share)
- `beta` = labor elasticity (~0.5-0.7)
- `gamma` = externality/spillover effect of military sector on civilian sector
- `delta` = differential productivity between military and civilian sectors

**Empirical coefficient ranges:**
- `alpha` (capital share): 0.3 to 0.5 (standard Solow range)
- `gamma` (externality): typically -0.10 to +0.05 (often statistically insignificant)
- `delta` (productivity differential): -0.15 to +0.10 (highly contested, country-dependent)
- Net effect: most cross-country studies find the overall effect is near zero or slightly negative

**Practical simulation shortcut (from meta-analyses):**
- A 1 percentage point increase in military spending / GDP is associated with a -0.1 to -0.3 pp change in GDP growth (Dunne & Tian 2015 meta-analysis)
- Exception: countries below ~2% of GDP military spending may see positive spillover effects
- Countries at war see the negative effect amplified to -0.5 to -2.0 pp depending on conflict intensity

**Critical caveats:** The Feder-Ram model suffers from simultaneity bias (GDP growth determines military spending), lack of dynamics, and multicollinearity. Dunne, Smith & Willenbockel (2005) recommend avoiding the pure Feder-Ram specification in favor of augmented Solow or VAR approaches.

**Sources:**
- [Dunne - Assessing Effects of Military Expenditure on Growth (Oxford Handbook)](https://sites.socsci.uci.edu/~mrgarfin/OUP/papers/Dunne.pdf)
- [Dunne, Smith & Willenbockel - Models of Military Expenditure and Growth: Critical Review](https://www.tandfonline.com/doi/full/10.1080/10242690500167791)

---

### 2. Energy/Oil Prices Effect on Inflation (Pass-Through Coefficients)

**Model name:** Oil-augmented Phillips Curve

**Equation:**

```
pi_t = pi_e + beta * (Y_t - Y*)/Y* + gamma * d(log P_oil) + epsilon_t
```

Where:
- `pi_t` = inflation rate at time t
- `pi_e` = expected inflation (often lagged inflation)
- `(Y_t - Y*)/Y*` = output gap
- `d(log P_oil)` = percentage change in oil price
- `gamma` = oil price pass-through coefficient

**Empirical coefficient ranges (pass-through gamma):**
- **Headline CPI pass-through:** A 10% increase in oil prices raises headline inflation by 0.1 to 0.8 pp
  - US: ~0.2 to 0.4 pp
  - Japan: ~0.2 pp
  - Canada: ~0.8 pp
  - Euro area: ~0.3 to 0.5 pp
  - Emerging markets: 0.4 to 1.0 pp
- **Core CPI pass-through:** Much smaller, ~0.02 to 0.1 pp per 10% oil price increase
  - The Fed estimates oil price plunge "shaved off approximately two tenths of a percentage point from core inflation" in 2015-2016
- **Second-round effects:** Generally 0.01-0.05 pp per 10% oil price change (advanced economies); larger in EM

**Key determinants of pass-through magnitude:**
- Transport share in CPI basket (most robust determinant)
- Monetary policy credibility (higher credibility = lower pass-through)
- Exchange rate regime (floating = lower pass-through)
- Trade openness
- Oil import dependency

**Time-varying nature:** Pass-through declined from the 1970s to 2000s, but has partially recovered since mid-2000s. Central banks respond more to demand-driven (3.26x) than supply-driven (0.77x) oil price shocks.

**Sources:**
- [IMF WP/17/196 - Oil Prices and Inflation Dynamics](https://www.imf.org/-/media/files/publications/wp/2017/wp17196.pdf)
- [Federal Reserve - Oil Price Pass-Through into Core Inflation](https://www.federalreserve.gov/econres/notes/feds-notes/oil-price-pass-through-into-core-inflation-20171019.html)
- [Federal Reserve - Second-Round Effects of Oil Prices](https://www.federalreserve.gov/econres/notes/feds-notes/second-round-effects-of-oil-prices-on-inflation-in-the-advanced-foreign-economies-20231215.html)
- [Dallas Fed - Oil Price Shocks and Inflation](https://www.dallasfed.org/-/media/documents/research/papers/2023/wp2312.pdf)

---

### 3. R&D Spending Effect on GDP Growth (Romer / Solow Residual)

**Model name:** Romer Endogenous Growth (1990) + Griliches R&D-Productivity Framework

**Romer production function:**

```
Y = A * K^alpha * L^(1-alpha)
dA/A = phi * (R&D/Y)^lambda * A^(theta-1)
```

Where:
- `A` = technology level (TFP)
- `phi` = research productivity parameter
- `lambda` = R&D intensity elasticity
- `theta` = standing-on-shoulders parameter (typically < 1, implying diminishing returns to knowledge stock)

**Simplified empirical form (Griliches framework):**

```
log(Y) = alpha * log(K) + beta * log(L) + gamma * log(R&D_stock) + epsilon
```

Or in growth rates:

```
dY/Y = alpha * dK/K + beta * dL/L + gamma * dR&D/R&D
```

**Empirical coefficient ranges:**
- `gamma` (output elasticity with respect to R&D stock): **0.05 to 0.20**
  - Firm-level estimates: ~0.07 to 0.10 (Griliches, Hall)
  - Industry-level estimates: ~0.10 to 0.20 (due to spillovers)
  - Country-level estimates: ~0.10 to 0.15
  - Central tendency: **0.10 to 0.15**
- **Social rate of return to R&D:** 30% or higher (Jones & Williams 1998)
  - Private rate of return: ~15-25%
  - Social rate exceeds private by factor of 2-4x (spillover effects)
- **Implication:** Optimal R&D investment is 2 to 4 times actual investment levels (most countries underinvest)

**Practical simulation rule:**
- A sustained 1 pp increase in R&D/GDP raises long-run GDP growth by ~0.1 to 0.2 pp per year
- Effects are cumulative through knowledge stock: takes 5-15 years for full impact
- Diminishing returns: Jones (1995) showed that doubling R&D inputs does NOT double TFP growth (semi-endogenous growth)

**Sources:**
- [IMF WP/04/185 - R&D, Innovation, and Economic Growth](https://www.imf.org/external/pubs/ft/wp/2004/wp04185.pdf)
- [Jones & Williams - Measuring the Social Return to R&D](https://web.stanford.edu/~chadj/JonesWilliamsQJE.pdf)
- [Federal Reserve - Measuring the Social Return to R&D](https://www.federalreserve.gov/pubs/feds/1997/199712/199712pap.pdf)
- [CBO - R&D and Productivity Growth](https://www.cbo.gov/sites/default/files/109th-congress-2005-2006/reports/06-17-r-d.pdf)

---

### 4. Political Instability Effect on GDP (Alesina-Perotti)

**Model name:** Alesina-Perotti two-equation SPI model (1996)

**Two-equation system:**

Equation 1 (Investment):
```
INV/Y = alpha_0 + alpha_1 * SPI + alpha_2 * GDP_pc + alpha_3 * EDU + controls + epsilon
```

Equation 2 (Socio-Political Instability Index):
```
SPI = beta_0 + beta_1 * GINI + beta_2 * GDP_pc + beta_3 * EDU + controls + nu
```

Where:
- `INV/Y` = investment as share of GDP
- `SPI` = Socio-Political Instability index (constructed from assassinations, coups, revolutions, political violence)
- `GINI` = income inequality measure
- `GDP_pc` = GDP per capita
- `EDU` = education/human capital proxy

**Related (Aisen & Veiga 2013, IMF WP/11/12):**

```
g_i,t = alpha * g_i,t-1 + beta * PI_i,t + gamma * X_i,t + mu_i + lambda_t + epsilon
```

Where `PI` = political instability measure, `X` = controls.

**Empirical coefficient ranges:**
- **Cabinet changes:** One additional cabinet change per year reduces annual GDP growth by **2.39 pp** (highly significant)
- **Government crises:** Each additional government crisis reduces growth by ~1.0 to 1.5 pp
- **Coups d'etat:** A coup reduces growth by ~2.0 to 3.0 pp in the year of occurrence
- **SPI on investment:** A one-standard-deviation increase in SPI reduces investment/GDP by ~2 to 3 pp
- **Income inequality channel:** Higher GINI increases SPI, which reduces investment, which reduces growth

**Practical simulation coefficients (from Aisen & Veiga meta):**
- Low instability (e.g., stable democracy): growth penalty = 0 pp
- Moderate instability (protests, frequent elections, minor violence): growth penalty = -0.5 to -1.5 pp
- High instability (coups, civil unrest, government collapse): growth penalty = -2.0 to -4.0 pp
- Civil war: growth penalty = -5 to -15 pp (Collier estimates; separate from pure political instability)

**Sources:**
- [Alesina & Perotti - Income Distribution, Political Instability, and Investment](https://ideas.repec.org/a/eee/eecrev/v40y1996i6p1203-1228.html)
- [IMF WP/11/12 - How Does Political Instability Affect Economic Growth?](https://www.imf.org/external/pubs/ft/wp/2011/wp1112.pdf)
- [Alesina et al. - Political Instability and Economic Growth](https://link.springer.com/article/10.1007/BF00138862)

---

### 5. Corruption Effect on Growth (Mauro 1995)

**Model name:** Mauro cross-country corruption-investment-growth model

**Equation (two-stage):**

Stage 1 (Investment channel):
```
INV/GDP = alpha + beta * CORRUPTION_INDEX + gamma * GDP_pc_initial + controls + epsilon
```

Stage 2 (Growth):
```
g = alpha + beta * INV/GDP + gamma * GDP_pc_initial + controls + epsilon
```

**Combined reduced form:**
```
g = alpha + beta * CORRUPTION_INDEX + controls + epsilon
```

Where `CORRUPTION_INDEX` is from Business International (BI), scored 0-10 (10 = least corrupt).

**Empirical coefficient ranges (Mauro 1995):**
- **Corruption on investment:** A one-standard-deviation improvement in the corruption index (2.38 points on 0-10 scale) is associated with a **4 to 5 pp increase in investment/GDP**
- **Corruption on growth:** A one-standard-deviation improvement raises annual per capita GDP growth by **approximately 0.5 pp**
- **Key finding:** After controlling for investment, the direct corruption-growth link becomes insignificant -- corruption hurts growth **primarily through reduced investment**

**Extended estimates (Mauro 2004, IMF):**
- Corruption has persistent, long-lasting effects on growth
- "Corruption traps" can emerge where low growth and high corruption reinforce each other
- A country moving from highly corrupt (index = 3) to moderately corrupt (index = 6) can expect ~1.0-1.5 pp higher annual growth, primarily through the investment channel

**Practical simulation mapping (CPI scale 0-100, Transparency International):**
- CPI > 70 (clean): no growth penalty
- CPI 50-70 (moderate): growth penalty ~0.2-0.5 pp
- CPI 30-50 (significant corruption): growth penalty ~0.5-1.0 pp
- CPI < 30 (highly corrupt): growth penalty ~1.0-2.0 pp

**Sources:**
- [Mauro - Corruption and Growth (QJE 1995)](https://academic.oup.com/qje/article-abstract/110/3/681/1859244)
- [Mauro - The Persistence of Corruption and Slow Economic Growth (IMF 2002)](https://www.imf.org/external/pubs/ft/wp/2002/wp02213.pdf)
- [Mauro - Effects of Corruption on Growth, Investment, and Government Expenditure](https://www.piie.com/publications/chapters_preview/12/4iie2334.pdf)

---

### 6. Climate Damage on GDP (Nordhaus DICE Model)

**Model name:** DICE (Dynamic Integrated model of Climate and the Economy), Nordhaus

**Damage function (DICE-2016R2 / DICE-2023):**

```
Omega(t) = 1 / (1 + pi_2 * T_AT(t)^2)
```

Or equivalently, damage as fraction of output:
```
D(t) = pi_2 * T_AT(t)^2
```

**Net output after damages:**
```
Y_net(t) = (1 - Omega(t)) * (1 - Lambda(t)) * A(t) * K(t)^gamma * L(t)^(1-gamma)
```

Where:
- `T_AT(t)` = atmospheric temperature increase above pre-industrial (Celsius)
- `pi_2` = damage coefficient
- `Lambda(t)` = abatement cost fraction
- `Omega(t)` = damage fraction (0 to 1)

**Empirical coefficient values:**
- **DICE-2016R2:** `pi_2 = 0.00236` (quadratic coefficient)
  - At +2.0C: damage = 0.94% of GDP
  - At +2.5C: damage = 1.47% of GDP (calibration target: ~1.7%)
  - At +3.0C: damage = 2.12% of GDP
  - At +4.0C: damage = 3.78% of GDP
  - At +6.0C: damage = 8.50% of GDP

- **DICE-2013R:** `pi_2 = 0.00267`

- **DICE-2023 (Barrage & Nordhaus):** Updated coefficients, somewhat higher damages

**Alternative damage functions (higher estimates):**
- **Howard & Sterner (2017):** `pi_2 = 0.00574` (roughly 2.5x Nordhaus), implying ~7.2% GDP loss at +3C
- **Weitzman (2012):** Adds fat-tail term: `D(T) = 1 - 1/(1 + (T/20.46)^2 + (T/6.081)^6.754)`
  - This captures catastrophic damages at high temperatures (>4C)
- **Burke, Hsiang, Miguel (2015):** Non-linear panel estimates suggest 23% GDP loss by 2100 under business-as-usual, far exceeding DICE

**Practical simulation recommendation:**
- Use `pi_2` in range 0.00236 to 0.01 depending on risk appetite
- Add a higher-order term for T > 4C to capture tipping points
- Country-specific damages vary enormously: tropical/poor countries face 2-10x the average damage coefficient

**Sources:**
- [Barrage & Nordhaus - DICE-2023 Results (NBER)](https://www.nber.org/system/files/working_papers/w31112/w31112.pdf)
- [DICE Model - Wikipedia](https://en.wikipedia.org/wiki/DICE_model)
- [Exploring Economics - Climate Economics and the DICE Model](https://www.exploring-economics.org/en/discover/climate-economics-and-the-dice-model/)

---

### 7. Demographics / Dependency Ratio on GDP

**Model name:** Augmented Solow convergence model with demographic terms

**Equation:**

```
g_i = alpha + beta_1 * log(Y_0) + beta_2 * (s_K) + beta_3 * (n + g + delta) + beta_4 * DEPENDENCY_RATIO + beta_5 * d(DEPENDENCY_RATIO)/dt + controls + epsilon
```

Or simplified:

```
dY/Y_pc = f(...) + beta * d(WORKING_AGE_SHARE)/dt
```

Where:
- `DEPENDENCY_RATIO` = (population < 15 + population > 64) / working-age population
- `WORKING_AGE_SHARE` = working-age population / total population
- `n` = population growth rate
- `s_K` = savings/investment rate

**Empirical coefficient ranges:**
- **Working-age share elasticity:** A 1 pp increase in working-age population share raises GDP per capita growth by **1.1 to 1.6 pp** (Bloom, Canning & Sevilla; various studies)
- **Demographic dividend range:** Estimates of the demographic dividend range from **0.3% to 3.5%** of annual growth, depending on complementary policies
- **Old-age dependency effect:** A 1 pp increase in old-age dependency ratio reduces GDP growth by **0.5 to 1.0 pp** (OECD estimates)
- **Youth dependency effect:** Mixed -- high youth dependency drags current growth but boosts future growth if educated

**Phase-specific effects:**
- **Phase 1 (Pre-dividend):** High fertility, high dependency, growth drag ~-0.5 to -1.0 pp
- **Phase 2 (Dividend):** Falling fertility, expanding workforce, growth boost ~+1.0 to +2.0 pp (East Asia 1960-2000)
- **Phase 3 (Aging):** Rising old-age dependency, growth drag ~-0.5 to -1.5 pp (Japan since 2000, Europe/China upcoming)

**Japan case study:** Demographic headwinds reduce Japanese GDP growth by an estimated 0.5 to 1.0 pp annually compared to steady-state demographics.

**Sources:**
- [Cambridge Core - Estimating the Growth Effect of the Demographic Dividend](https://www.cambridge.org/core/journals/macroeconomic-dynamics/article/estimating-the-growth-effect-of-the-demographic-dividend/87EDAC61182F396417D5138A16798696)
- [ScienceDirect - Demographic Structure and Economic Growth: Evidence from China](https://www.sciencedirect.com/science/article/abs/pii/S014759671000065X)

---

### 8. Taylor Rule for Interest Rates

**Model name:** Taylor Rule (Taylor 1993)

**Equation (original):**

```
i_t = r* + pi_t + alpha_pi * (pi_t - pi*) + alpha_y * (Y_t - Y*)/Y*
```

Or equivalently:
```
i_t = r* + pi* + (1 + alpha_pi) * (pi_t - pi*) + alpha_y * output_gap
```

Where:
- `i_t` = nominal federal funds rate (or policy rate)
- `r*` = equilibrium real interest rate (~2% historically, currently debated: 0.5-2.5%)
- `pi_t` = current inflation rate
- `pi*` = inflation target (typically 2%)
- `(Y_t - Y*)/Y*` = output gap
- `alpha_pi` = inflation response coefficient
- `alpha_y` = output gap response coefficient

**With inertia/smoothing (common empirical variant):**
```
i_t = rho * i_{t-1} + (1 - rho) * [r* + pi_t + alpha_pi * (pi_t - pi*) + alpha_y * output_gap]
```

**Empirical coefficient ranges:**

| Coefficient | Taylor 1993 | Post-Volcker empirical | Range in literature |
|-------------|-------------|----------------------|---------------------|
| `alpha_pi` (inflation) | 0.5 | 0.38-0.50 | 0.3 to 1.5 |
| `alpha_y` (output gap) | 0.5 | 0.85-1.35 | 0.3 to 1.5 |
| `r*` (real rate) | 2.0% | 0.5-2.5% | 0-3% |
| `rho` (smoothing) | 0 | 0.75-0.85 | 0.5-0.9 |

**Key empirical findings:**
- The "Taylor principle" requires `(1 + alpha_pi) > 1`, i.e., raising rates more than one-for-one with inflation. Violation leads to instability.
- Central banks respond more strongly to demand-driven inflation (coefficient ~3.26) than supply-driven inflation (~0.77) -- a fourfold difference (BIS 2024)
- Most central banks exhibit significant interest rate smoothing (rho ~0.80), adjusting gradually

**Sources:**
- [Taylor Rule - Wikipedia](https://en.wikipedia.org/wiki/Taylor_rule)
- [Atlanta Fed - Taylor Rule Utility](https://www.atlantafed.org/cqer/research/taylor-rule)
- [BIS - Targeted Taylor Rules](https://www.bis.org/publ/work1234.pdf)
- [SF Fed - Taylor Rule Estimation by OLS](https://www.frbsf.org/wp-content/uploads/wp2018-11.pdf)

---

### 9. Sanctions GDP Reduction (Hufbauer / Neuenkirch-Neumeier Data)

**Model name:** Neuenkirch & Neumeier (2015) sanctions-growth panel model, building on Hufbauer et al. dataset

**Equation:**

```
g_i,t = alpha + beta * SANCTIONS_i,t + gamma * X_i,t + mu_i + lambda_t + epsilon_i,t
```

Where `SANCTIONS` can be coded as binary, categorical (mild/moderate/severe), or by sender (UN vs. US).

**Empirical coefficient ranges (Neuenkirch & Neumeier 2015, 68 countries, 1976-2012):**

| Sanction Type | Annual GDP Growth Reduction | Duration | Cumulative GDP Loss |
|---|---|---|---|
| **UN sanctions (all)** | **-2.0 pp or more** | ~10 years | ~25.5% of GDP per capita |
| UN mild (targeted) | -1.68 pp | ~7 years | ~12% |
| UN moderate (fuel embargo) | -3.43 pp | ~10 years | ~30% |
| UN comprehensive (full embargo) | -5.30 pp | ~10+ years | ~40%+ |
| **US sanctions (all)** | **-0.75 to -1.0 pp** | ~7 years | ~13.4% of GDP per capita |
| US partial sanctions | -0.5 to -0.75 pp | ~5 years | ~5-8% |
| US comprehensive | -1.0 to -2.0 pp | ~10 years | ~15-20% |

**Additional findings:**
- Sanctions reduce both consumption and investment growth
- FDI and trade are significantly negatively affected
- Multilateral sanctions (UN) are roughly 2-3x more damaging than unilateral (US) sanctions
- Sanctions are most effective against smaller, less diversified economies

**For simulation:**
- Model sanctions as a growth rate penalty applied for the sanction duration
- Include a recovery phase: post-sanctions growth bounce-back of ~1.0-2.0 pp for 3-5 years
- Russia-specific (post-2022): early estimates suggest 1-2 pp growth reduction from Western sanctions, partially offset by war spending fiscal stimulus

**Sources:**
- [ScienceDirect - Impact of UN and US Sanctions on GDP Growth](https://www.sciencedirect.com/science/article/abs/pii/S0176268015000816)
- [PIIE - Economic Sanctions Reconsidered (Hufbauer et al.)](https://www.piie.com/bookstore/economic-sanctions-reconsidered-3rd-edition-paper)
- [RAND - The Cost of the Ukraine War for Russia](https://www.rand.org/pubs/research_reports/RRA2421-1.html)

---

### 10. Trade-GDP Elasticity

**Model name:** Gravity model + Frankel-Romer instrumental variables

**Gravity equation:**

```
log(Trade_ij) = alpha + beta_1 * log(GDP_i) + beta_2 * log(GDP_j) + beta_3 * log(Distance_ij) + controls + epsilon
```

**Trade-Income relationship (Frankel & Romer 1999):**

```
log(Y_pc) = alpha + beta * (Trade/GDP) + controls + epsilon
```

**Empirical coefficient ranges:**

| Relationship | Coefficient | Range |
|---|---|---|
| GDP elasticity in gravity model (beta_1, beta_2) | ~1.0 | 0.8 to 1.2 |
| Distance elasticity (beta_3) | ~-1.0 | -0.7 to -1.5 |
| **Trade share on income (Frankel-Romer IV)** | **+2.0%** | 1.0 to 3.0% income gain per 1 pp trade/GDP |
| Trade openness on bilateral trade | +1.3% per 1% openness increase | 0.8 to 1.5 |
| Income elasticity of trade (global) | ~1.5 | 1.0 to 2.0 |
| Long-run trade-GDP elasticity | ~1.5 | 1.0 to 2.5 (trade grows faster than GDP) |

**Trade-growth relationship (meta-analysis):**
- **Elasticity of output with respect to openness:** ~0.5 (across wide variety of studies)
- High-income country import elasticity: ~1.4
- Low-income country import elasticity: ~0.65
- **Practical rule:** A 1 pp increase in trade/GDP raises GDP per capita by 0.5-2.0% in the long run

**Sources:**
- [Frankel & Romer - Does Trade Cause Growth? (AER 1999)](https://eml.berkeley.edu/~dromer/papers/AER_June99.pdf)
- [NBER - The Gravity Equation in International Trade](https://www.nber.org/system/files/working_papers/w19285/w19285.pdf)
- [World Bank - Trade Elasticities in Aggregate Models](https://documents1.worldbank.org/curated/en/099524306202324085/pdf/IDU01ba09ebe0931f04f070a11c0471fc38ea0e2.pdf)

---

### 11. Exchange Rate and Trade Balance (Marshall-Lerner Condition)

**Model name:** Marshall-Lerner condition + J-curve

**Core condition:**

```
|epsilon_x| + |epsilon_m| > 1   =>   depreciation improves trade balance
```

**Trade balance response to exchange rate:**

```
dTB/de = M * (epsilon_x + epsilon_m - 1)
```

Where:
- `epsilon_x` = price elasticity of export demand (absolute value)
- `epsilon_m` = price elasticity of import demand (absolute value)
- `e` = exchange rate (domestic currency per unit foreign)
- `M` = import volume
- `TB` = trade balance

**Empirical elasticity estimates:**

| Country/Group | Export Elasticity | Import Elasticity | Sum | ML Satisfied? |
|---|---|---|---|---|
| US | 0.5 - 1.0 | 0.3 - 0.6 | ~1.0 | Borderline |
| Japan | 0.8 - 1.3 | 0.5 - 0.9 | ~1.5 | Yes |
| UK | 0.4 - 0.8 | 0.5 - 0.8 | ~1.2 | Yes |
| France | 0.5 - 1.0 | 0.4 - 0.8 | ~1.3 | Yes |
| Germany | 0.7 - 1.1 | 0.4 - 0.7 | ~1.3 | Yes |
| Middle East/Central Asia EM | 0.67 | 0.66 | 1.33 | Yes |
| Low-income countries | 0.3 - 0.6 | 0.3 - 0.5 | ~0.8 | Often not |
| Typical consensus | 0.5 - 1.0 | 0.5 - 1.0 | ~1.0-1.5 | Usually yes (long run) |

**J-Curve dynamics:**
- Short-run (0-6 months): Trade balance typically worsens after depreciation (contracts already set in foreign currency)
- Medium-run (6-18 months): Trade balance begins to improve as quantities adjust
- Long-run (18+ months): ML condition generally satisfied; trade balance improves

**Practical simulation approach:**
- Apply a 6-12 month lag before depreciation improves trade balance
- Short-run elasticities are roughly half of long-run elasticities
- For a 10% real depreciation, expect trade balance improvement of 1-3% of GDP after 2 years

**Sources:**
- [Marshall-Lerner Condition - Wikipedia](https://en.wikipedia.org/wiki/Marshall%E2%80%93Lerner_condition)
- [IMF WP/08/216 - Trade Elasticities in the Middle East](https://www.imf.org/external/pubs/ft/wp/2008/wp08216.pdf)
- [Springer - Empirical Tests of Marshall-Lerner: Egypt-BRICS](https://link.springer.com/article/10.1186/s43093-024-00408-3)

---

## PART B: CURRENT WORLD TRENDS (2025-2026) WITH QUANTITATIVE ESTIMATES

---

### 1. AI Impact on Economy and Military

**GDP/Productivity Impact:**
- AI contributed **"basically zero"** to US GDP growth in 2025 (Goldman Sachs chief economist Jan Hatzius)
- Direct AI spending = ~0.2% of measured GDP level; true GDP impact = 0.3-0.4% (treating AI training chips as investment)
- AI infrastructure spending projected to reach **~$700 billion in 2026** (hyperscaler capex)
- Goldman projects measurable GDP/productivity effects starting **2027**, with AI potentially boosting US productivity growth by **+1.5 pp annually** over a 10-year adoption period
- 70% of firms actively using AI, but ~80% report no measurable productivity impact yet
- US GDP growth estimated at 2.6% in 2026 (above 2.0% consensus), partly driven by AI investment spending

**Labor Market:**
- Goldman Sachs: AI will displace ~**6-7% of US workforce** (~11 million workers) over ~10 years
- WEF Future of Jobs 2025: **92 million roles displaced** by 2030, but **170 million new roles emerge** (net +78 million)
- **300 million full-time jobs** globally affected by generative AI (Goldman)
- McKinsey: current AI could theoretically automate **~57% of US work hours**
- Near-term: ~3.9% of US workers (~5-6 million) sit at intersection of high AI exposure and low adaptive capacity
- Unemployment rate impact: ~+0.6 pp if displacement occurs over a decade (Goldman base case)
- **86% of highly exposed, low-adaptive workers are women** (clerical/administrative concentration)

**Military AI:**
- Pentagon FY2026 request: **$14.2 billion for AI/autonomous systems** (record)
  - $13.4 billion for AI systems specifically
  - $9 billion for military data centers
  - $3.1 billion for counter-UAS
- "Replicator" program: $1 billion in 2025 for thousands of autonomous drones and surface vessels
- Global military AI spending: doubled from **$4.6B to $9.2B** (2022-2023), projected **$38.8B by 2028**
- China's PLA integrating DeepSeek for autonomous combat decision-making (2025 papers describe fully autonomous urban combat as development goal)
- US has ~5,426 data centers vs. China's ~449

**Sources:**
- [Goldman Sachs - AI Economy Impact](https://www.cxotech.com/ai-impact-us-gdp-2025-goldman-sachs/)
- [Goldman Sachs - AI Workforce Impact](https://www.goldmansachs.com/insights/articles/how-will-ai-affect-the-us-labor-market)
- [Nanonets - AI Arms Race Pentagon vs China 2026](https://nanonets.com/blog/ai-warfare-operation-epic-fury-2026/)
- [DefenseScoop - Pentagon FY26 Budget Autonomy](https://defensescoop.com/2025/06/26/dod-fy26-budget-request-autonomy-unmanned-systems/)
- [WEF Future of Jobs Report 2025](https://www.weforum.org/stories/2025/05/costs-climate-disasters-145-billion-nature-climate-news/)

---

### 2. Ongoing Wars and Regional Conflicts

**Russia-Ukraine War (2025-2026):**
- Russia military spending: **7.3-7.5% of GDP in 2025** (~$198B), planned drop to **6.3% in 2026** (~$217B including security)
- Total war/security spending: **38% of Russia's 2026 budget** (up from 24% in 2021)
- Russian GDP growth: slowing from 4%+ (2023-2024) to **~1% or below** (2025-2026); IMF forecasts 0.6% in 2025, 1.0% in 2026
- Oil/gas revenue collapse: **-34% YoY** (Nov 2025), December receipts potentially **-49%** below 2024 (~$5.1B, lowest since pandemic)
- Ukraine GDP: collapsed ~30% in 2022, partial recovery; reconstruction estimated at **$486B+** (World Bank)

**Israel-Gaza / Regional:**
- Red Sea shipping: Suez Canal traffic **down 70%** by mid-2024 due to Houthi attacks
- Rerouting cost: additional 8,000 nautical miles, ~**$2M extra per voyage**
- Container rates Asia-Mediterranean: increased up to **100%** (CMA CGM, Jan 2025)
- Eilat port losses: ~**$3 billion** in direct economic damages
- Brent crude driven up **>50%** by conflict
- 2026 escalation risk: Houthis threatening resumed attacks linked to Iran tensions and Gaza fighting

**Sudan Civil War:**
- GDP decline: **-32% to -42%** (moderate to extreme scenarios) by end of 2025
- Displacement: **12 million+ forcibly displaced** (9M internal, 3.5M refugees) -- one of the largest displacement crises globally
- Recovery: projected slow recovery to ~+1.2% in 2026, +3.2% by 2027

**Myanmar:**
- Economic outlook "bleak" -- civil war disrupting all economic sectors since 2021 coup
- Resistance groups control **>40% of territory** (Jan 2025)
- Activity "sluggish" through 2025-2026

**Taiwan Strait Risk Scenarios:**
- Full invasion scenario: global GDP loss of **up to $10.6 trillion** (~9.6% of global GDP) in first year (extreme)
- Blockade/quarantine scenario: **$2+ trillion** in trade disruption
- WEF estimate: **0.5-0.75% global GDP loss** ($500-750B) in first year
- ASEAN economies: 1-2% GDP loss from prolonged conflict
- Taiwan produces **~50% of global chips**, **~80% of advanced chips** (7nm and under)
- Vulnerability window: before 2027, before TSMC diversification matures

**Sources:**
- [SIPRI - Russia's 2026 Military Budget](https://www.sipri.org/publications/2026/sipri-insights-peace-and-security/budget-fifth-year-war-military-spending-russias-budget-2026)
- [RAND - Cost of Ukraine War for Russia](https://www.rand.org/pubs/research_reports/RRA2421-1.html)
- [Moscow Times - Russia's Economy in 2026](https://www.themoscowtimes.com/2026/01/02/russias-economy-in-2026-more-war-slower-growth-and-higher-taxes-a91579)
- [CSIS - Global Economic Consequences of Red Sea Attacks](https://www.csis.org/analysis/global-economic-consequences-attacks-red-sea-shipping-lanes)
- [CSIS - Taiwan Economic Disruptions](https://www.csis.org/analysis/scared-strait-understanding-economic-and-financial-impacts-taiwan-crisis)
- [Rhodium Group - Global Economic Disruptions from Taiwan Conflict](https://rhg.com/research/taiwan-economic-disruptions/)

---

### 3. Defense Transformation: Drones, Autonomous Weapons, Cyber

**Drone Warfare Cost Revolution:**
- FPV attack drones: **$200-$5,000** per unit
- Switchblade-600 loitering munition: **$170,000** per unit
- Cost asymmetry: **100:1 to 1000:1** (drone attack vs. interceptor defense)
  - A $30,000 drone forces a $3 million interceptor = 100:1
  - Swarm of 50 drones ($1.5M) vs. $150M defensive response
- This asymmetry threatens "Alliance cohesion and deterrence credibility"
- Pentagon FY2026: **$179 billion for RDT&E** -- 27% YoY increase (largest in history)
- Navy autonomy investment: **$5.3 billion** across all systems ($2.2B above FY2025)
- Drone warfare market: **$29.2 billion** (2025) projected to **$75.8 billion by 2035** (10% CAGR)

**Cyber Warfare Costs:**
- Global cybercrime cost: **$1.2-1.5 trillion** annually (2025)
- Broader projection: **$15.6 trillion by 2029**
- Average industrial breach cost: **$5.56 million** (18% YoY increase)
- Unplanned downtime: up to **$125,000 per hour**
- Major incidents (2025): Jaguar Land Rover (~$2.4B), M&S (~$900M market cap loss)
- Nation-state actors (China, Russia, Iran, North Korea) embedding in critical infrastructure
- Shift from ransomware toward nation-state infrastructure attacks (Waterfall 2026 report)

**Sources:**
- [GlobalX - Drones in Defense Economics](https://www.globalxetfs.com/articles/drones-in-defense-reshaping-modern-warfare-and-its-economics)
- [DefenseScoop - Pentagon FY26 Budget](https://defensescoop.com/2025/06/26/dod-fy26-budget-request-autonomy-unmanned-systems/)
- [Cyber Defense Magazine - True Cost of Cybercrime](https://www.cyberdefensemagazine.com/the-true-cost-of-cybercrime-why-global-damages-could-reach-1-2-1-5-trillion-by-end-of-year-2025/)

---

### 4. Dedollarization, BRICS, Global Debt

**Dollar Status:**
- Dollar share of global FX reserves: **~58%** (2025), down from ~85% in 1970s
- Dollar's share of global trade transactions: **~85%**
- Gradual decline but no imminent collapse

**BRICS De-dollarization Progress:**
- **>25% of intra-BRICS trade** now settled in local currencies (2025 estimate)
- Russia-India bilateral trade: **~90% in local currencies**
- BRICS Unit pilot: launched Oct 2025 (100 units backed by 40% gold + 60% BRICS currencies, backed by 6,000+ tonnes gold reserves)
- BUT: Rio summit (July 2025) produced no concrete common currency or coordinated de-dollarization strategy
- Trump threatened **100% tariff** on BRICS exports to US if they bypass dollar
- Reality check: dollar's network effects, deep capital markets, and rule of law make replacement extremely difficult

**Global Debt:**
- Global debt: **>235% of GDP** (2024, IMF)
- Government debt-to-GDP: **94.7%** (2025), projected to exceed **100% by 2029** (highest since 1948)
- **80% of global economy** has debt that's both higher than pre-pandemic AND rising faster
- **42% of sovereign debt** matures by 2027 -- repricing risk at higher rates
- Interest spending: rising to **2.9% of GDP** (2025) from 2.0% (2020)
- Key national debt/GDP: Japan 230%, US ~125%, France 117%, China ~83%

**Semiconductor Geopolitics:**
- Global semiconductor market could contract by **up to 34%** by 2026 if US-China escalation continues
- CHIPS Act: **>$50 billion** for domestic US manufacturing, R&D, workforce
- China retaliating with rare-earth export controls (oxides, metals, magnet products)
- Tentative one-year suspension agreed at Busan consultations (late 2025)
- Trump administration shifted to case-by-case licensing + 25% tariff on advanced computing chips (Jan 2026)

**Sources:**
- [J.P. Morgan - De-dollarization](https://www.jpmorgan.com/insights/global-research/currencies/de-dollarization)
- [IMF - Global Debt Above 235% of GDP](https://www.imf.org/en/blogs/articles/2025/09/17/global-debt-remains-above-235-of-world-gdp)
- [IMF - Debt Higher and Rising Faster](https://www.imf.org/en/blogs/articles/2025/05/29/debt-is-higher-and-rising-faster-in-80-percent-of-global-economy)
- [CSIS - Limits of Chip Export Controls](https://www.csis.org/analysis/limits-chip-export-controls-meeting-china-challenge)

---

### 5. Climate Disasters

**2025 Global Damage:**
- **55 billion-dollar weather disasters** globally in 2025
- Global economic losses: **$311 billion** (USD 2026, Climate Central)
- Cascading/ecosystem costs: **>$2.3 trillion annually** (broader measure)
- Asia losses: ~$73 billion (only $9B insured)
- US: **23 billion-dollar disasters**, $115 billion total, 276 fatalities
  - LA wildfires: ~$61 billion alone

**Climate-attributed costs:**
- **0.05% to 0.82% of global GDP annually** attributable to climate change-driven extreme weather
- ~$143 billion/year of extreme event costs directly attributable to climate change
- Cumulative US disaster costs (through 2025): **$3.1 trillion** across 426 billion-dollar events

**DICE model projections vs. reality:**
- DICE predicts ~1-2% GDP damage at current ~1.3C warming
- Recent empirical work (Burke et al.) suggests damages may be **5-10x larger** than DICE estimates
- Particularly severe for tropical developing nations

**Sources:**
- [Yale Climate Connections - 55 Billion-Dollar Disasters in 2025](https://yaleclimateconnections.org/2026/01/earth-was-hit-by-55-billion-dollar-weather-disasters-in-2025/)
- [NOAA - Billion-Dollar Weather and Climate Disasters](https://www.ncei.noaa.gov/access/billions/)
- [Nature Communications - Global Costs of Climate-Attributable Extreme Weather](https://www.nature.com/articles/s41467-023-41888-1)

---

### 6. Migration and Displacement

**Global Forced Displacement:**
- **117.3 million** forcibly displaced worldwide (mid-2025), down 5% from 2024 peak
- **42.5 million refugees** globally
- Top-5 source countries: Afghanistan, Syria, Sudan, Ukraine, Venezuela

**US Migration Reversal:**
- Net migration likely **close to zero or negative** in calendar year 2025 -- first time in half a century
- Range: -295,000 to -10,000 net flows
- Reduced immigration dampens GDP by **$60-110 billion combined** over 2025-2026
- Implies weaker employment, GDP, and consumer spending growth

**Humanitarian System Stress:**
- UNHCR budget cut by **25%**; ~5,000 staff laid off
- World Food Program reducing staff by **>25%** (~6,000 posts)
- These cuts coincide with record-high displacement needs

**Sudan displacement:** 12 million displaced (9M internal + 3.5M refugees) -- among worst in recent history

**Sources:**
- [Brookings - Macroeconomic Implications of Immigration Flows](https://www.brookings.edu/articles/macroeconomic-implications-of-immigration-flows-in-2025-and-2026-january-2026-update/)
- [UNHCR - Mid-Year Trends](https://www.unhcr.org/us/publications/mid-year-trends)
- [IMF - Spillovers from Migration and Refugee Policies](https://www.imf.org/-/media/Files/Publications/WEO/2025/April/English/ch3.ashx)

---

## APPENDIX: QUICK REFERENCE TABLE FOR SIMULATION

| Domain | Key Variable | Effect on GDP Growth (pp/year) | Lag |
|---|---|---|---|
| Military spending (+1pp GDP) | dMil/GDP | -0.1 to -0.3 | 1-2 yr |
| Oil price (+10%) | dP_oil | -0.02 to -0.08 (via inflation) | 0-1 yr |
| R&D spending (+1pp GDP) | dR&D/GDP | +0.1 to +0.2 | 5-15 yr |
| Political instability (cabinet change) | Cabinet changes | -2.39 per change | 0-1 yr |
| Corruption (1-SD improvement) | CPI improvement | +0.5 | 3-5 yr |
| Climate damage (+1C) | Temperature | -0.2 to -1.0 at 2C | Cumulative |
| Working-age share (+1pp) | Demographics | +1.1 to +1.6 | 1-5 yr |
| Interest rate (+1pp above Taylor) | Policy rate | -0.3 to -0.5 GDP | 1-2 yr |
| Sanctions (UN comprehensive) | Sanction dummy | -5.3 | 1-10 yr |
| Trade openness (+1pp Trade/GDP) | Trade/GDP | +0.5 to +2.0% income level | 5-10 yr |
| Currency depreciation (10%) | Real exchange rate | +1 to +3% trade balance/GDP | 1-3 yr |
