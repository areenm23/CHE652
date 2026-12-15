# CHE652 - Global MRI machine supply chain (rebuilt model)

A mixed-integer **linear** program that decides, for one MRI machine design:

* where each of the 12 parts is made,
* where final assembly happens,
* which country supplies each of the 87 (component, part) lines plus the magnet and helium,
* whether every international shipment goes by air or sea,

so that the landed cost of delivering machines to the market (India by default) is as low
as possible, optionally under a delivery-time limit.

Solver: **HiGHS** (free, open source) through PuLP 2.x. No licence needed.

```powershell
pip install "pulp>=2.8,<3" highspy plotly matplotlib openpyxl
python run_baseline.py      # base case + rule-of-thumb comparison  -> results/baseline, results/rule_of_thumb
python experiments.py       # all scenario sweeps (15-25 min)        -> results/experiments/*.csv
python plots.py             # charts                                 -> results/figures/*.png
python test_model.py        # sanity tests
```

| File | What it is |
|---|---|
| `data.py` | All input data, from `Copy of aup_652(1).xlsx`, with corrections listed at the top |
| `model.py` | The optimisation model (`Scenario` = everything you can change) |
| `report.py` | Independent cost re-computation + validity checks, CSV/JSON output, Sankey |
| `run_baseline.py`, `experiments.py`, `plots.py` | Runs, sweeps, charts |
| `test_model.py` | Tests (incl. proof that variable pruning does not change the optimum) |
| `legacy/` | The original submission code and its output, kept for reference |
| `data_2025.py`, `DATA_AUDIT.md` | Inputs corrected against public sources (Dec 2026), and why |
| `report/` | The revised report (LaTeX + PDF); it uses the corrected data |

## Two data versions

The workbook data turned out to have errors (duty figures include reclaimable VAT/GST, India's
risk factor 1.00 contradicts the OECD rating, freight and helium far off); see `DATA_AUDIT.md`.

| | Workbook data (default) | Corrected data (`CHE652_DATA=2025`) |
|---|---|---|
| Output folder | `results/` | `results_2025/` |
| Best plan, India market | everything in India, $86,658.30 | parts and assembly in India, 42 of 89 items abroad, $147,289.99 |
| Saving vs cheapest-list-price rule | 14.7% | 1.2% |
| Next best assembly site | Indonesia +20.2% | Peru +3.7% |
| Other markets | Indonesia (USA: India) | Peru (China: China) |

```powershell
$env:CHE652_DATA = "2025"; python run_baseline.py; python experiments.py; python plots.py
```

The report uses the corrected data. The sections below describe the **workbook-data** runs.

## Results (workbook data)

All numbers below are USD per machine, from runs in `results/` that HiGHS proved optimal
(gap <= 0.0001% for the base case, <= 0.01% for the sweeps) and that passed the independent cost check.

### 1. Base case: build everything in India - $86,658.30 per machine

| Cost | USD | Share |
|---|---:|---:|
| Purchase (incl. insurance, set-up, logistics, risk) | 67,158.13 | 77.5% |
| Labour (parts + final assembly) | 10,286.64 | 11.9% |
| Assembly setup | 7,040.00 | 8.1% |
| Packaging | 2,173.53 | 2.5% |
| Freight | 0.00 | 0% |
| Import duty | 0.00 | 0% |

All 12 parts, final assembly and all 89 order lines (87 BOM lines + magnet + helium) are in India.
That is the honest optimum of the team's data, for three reasons:

1. **India is the market.** Assembling anywhere else means the finished machine pays India's
   26.85% import duty, the highest-but-one rate in the data.
2. **India's wages are among the lowest**: lowest of the 16 countries for unskilled and
   semi-skilled work, second to Indonesia for skilled and highly skilled.
3. **India's risk factor is 0 in the workbook**; every other country carries a 6-40% risk premium.

A rule of thumb without a model, "buy every component where its list price is lowest
(China for everything), build in India", costs **$101,575.50**. The optimum saves
**$14,917 (14.7%)**, and almost all of it is import duty: cheap Chinese list prices do not survive
a 30% risk premium plus 26.85% duty (`results/figures/cost_breakdown.png`).

### 2. How much worse is every other assembly site? (`assembly_sites.png`)

Forcing final assembly into each country and re-optimising everything else:
India $86,658 < Indonesia $104,168 (+20.2%) < Peru $113,705 (+31.2%) < China $115,981 (+33.8%)
< ... < UK $155,971 (+80.0%) < Germany $159,931 (+84.6%). India is not a close call.

### 3. Is it only because India's risk factor is 0? (`india_risk.png`)

No. Giving India the **average** risk premium of the other 15 countries (x1.21) raises the
cost to $95,195.53 (+9.9%), but assembly, all 12 parts and 85 of the 89 order lines stay in
India. Only the magnet (to Japan, by sea) and the capacitors for three parts (to China)
move abroad. The magnet is the first thing to go: it moves at a premium of 1.15.

### 4. Different market (`experiments/market.csv`)

| Market | Cost | Assembly | Notes |
|---|---:|---|---|
| India | 86,658 | India | everything local |
| USA | 86,783 | India | USA charges 0% duty, so build in India and ship by sea (+$125) |
| Japan | 93,345 | Indonesia | |
| China | 95,260 | Indonesia | |
| Germany | 99,202 | Indonesia | |
| Brazil | 108,487 | Indonesia | Brazil's duty (33.4%) is the highest in the data |

For markets other than India and the USA, the machine pays the market's duty wherever it is
built, so India's home advantage disappears. Indonesia then wins: parts and assembly move
there, 83 order lines are still bought in India and exported, and the magnet comes from Japan.
For Germany, forcing assembly back into India costs $100,890, which is $1,688 more. Indonesia's
11% import duty (vs India's 26.85%) makes the cheaper Japanese magnet worth importing, and its
wages are slightly lower; that outweighs its higher setup cost ($7,920 vs $7,040).

### 5. Disruptions (`experiments/disruption.csv`)

| Scenario | Cost | Change | What the model does |
|---|---:|---:|---|
| none | 86,658 | - | all India |
| no Chinese suppliers | 86,658 | 0 | nothing (China was not used) |
| no Indian suppliers | 97,519 | +12.5% | still build in India; magnet from Japan, rest mostly Indonesia, Germany, China; $14,815 duty |
| no Indian or Chinese suppliers | 97,556 | +12.6% | China's lines go to Australia: only $37 more |
| no Indian factories or assembly | 104,168 | +20.2% | build in Indonesia from Indian components + Japanese magnet |
| India unavailable for anything (still the market) | 104,898 | +21.0% | build in Indonesia, buy in Japan/Indonesia/Germany |

### 6. Speed vs cost (`leadtime_tradeoff.png`)

With Indian suppliers unavailable (so goods must cross borders), limit the time from a
component leaving its supplier to the machine reaching the customer:

* **No limit to 12 days: ~$97,500.** Everything except helium goes by sea; lead time 22 days
  with no limit, 12.9 days for only $84 more.
* **10 days: $101,152.** The Japanese magnet is too slow by sea; a Chinese one is used.
* **8 days: $124,662** with the workbook's air rate. Flying a 3.5-tonne magnet at $0.0035/kg/km
  is so expensive that the model buys the dearer Indonesian magnet, the only one close enough by sea.
* **6 days or less: $132,425.** Everything flies; freight jumps from ~$300 to $30,659.
  Parts are now made in **Indonesia**, not India: copper, aluminium and 316 steel may not fly
  (workbook rule) and no sea leg into India arrives within 6 days, so parts are made next to
  the metal suppliers and the finished parts fly to India.
* With a market-like air rate ($0.0005/kg/km, ~7x cheaper) the same 6-day network costs
  $106,146. **The air-rate assumption only matters for limits under ~10 days.**

### 7. Sensitivity, +/-20% one at a time (`tornado.png`)

| Parameter | Base case | No Indian suppliers |
|---|---:|---:|
| Component prices | +/-13,432 | +/-15,556 |
| Import duty | 0 | +/-2,964 |
| Wages | +/-2,057 | +/-2,057 |
| Assembly setup | +/-1,408 | +/-1,408 |
| Air freight rate | 0 | +/-40 |
| Sea freight rate | 0 | +/-8 |

No +/-20% change moved the assembly site or any part. Component prices dominate.

**Freight is tiny whenever goods can go by sea**: at most 0.35% of cost in every run where less
than 5% of the internationally moved weight flies. It becomes big only when something heavy
must fly. That happens with a lead-time limit of 6 days or less (23% of cost), or when assembly
is forced into landlocked Kazakhstan, which has no sea route to India, so the 3.8-tonne machine
flies (23%). This contradicts the old report's claim that transport is one of the largest costs.

### 8. Volume (`experiments/volume.csv`)

The network does not change with volume; the $7,040 assembly setup is shared:
1 machine $86,658, 5 machines $81,026, 20 machines $79,970, 100 machines $79,689 per machine.

### Model size and speed

Base case: 9,357 variables (9,331 binary), 2,030 constraints, proven optimal in about 5 s on a laptop
CPU. The tightest lead-time cases take 1-3 minutes.


## What was wrong with the original code (`legacy/final.py`)

The old run reported a total cost of **$66,114.80**. That is roughly one magnet + 200 L of
helium + India's assembly setup fee. Every other cost was zero, because of these bugs:

| # | Bug | Effect |
|---|---|---|
| 1 | Bill-of-materials constraint: the `for` loops only assign a variable; `addConstr` sits **outside** them (lines 1783-1789) | Exactly one BOM constraint was created (Galvanized steel / RF Shielding / South Korea, the odd line in the log). No part ever bought its components. |
| 2 | `labour_prod <= num_labours * num_days`, with no lower bound tying it to the work done | A minimiser sets `labour_prod = 0`: labour and assembly-labour cost were always 0. |
| 3 | Component shipping amounts not linked to what is bought | Component freight was always 0. |
| 4 | Each part "ships 1 unit" to India; India-to-India distance is 0 | Part freight 0. |
| 5 | Packaging variables appear in no constraint | Packaging cost 0. |
| 6 | Import duty defined twice, added to the objective never | Duty 0. |
| 7 | `use_air_to_india` / `use_sea_to_india` unconstrained | Their costs 0. |
| 8 | Binary "route used" variables for routes carrying **0 kg** are free, so the solver left hundreds of them at 1 | The output lists 372 part routes and 672 component routes "on", all empty. The report read these as real flows ("shipped by air and sea from 16 countries"); that is where the "equal from every end" picture came from. |
| 9 | Products like `y * y_BINARY` and `workers * days * binary` | Needed `NonConvex=2`; the report's "linearisation" (Z x Y, section 4.2) is still a product of two variables. |
| 10 | Data | Prices invented for items the workbook marks unavailable (Saudi/Chile/Peru magnets 80,000; Saudi niobium 90,000; niobium 800 and capacitors 8 in 11 countries); a 4,000 km India-Kazakhstan sea route that the workbook says does not exist; kg conversions and air/sea rules in the workbook ignored. |

The report's case study (5 countries, 3 parts), its 12% saving and its sensitivity
percentages were not produced by this code.

## The model

### Decisions (all binary)

| Variable | Meaning |
|---|---|
| `z[b,a]` | part *b* is made in country *a* |
| `w[h]` | final assembly in country *h* |
| `f[e,b,s,a,m]` | component *e* for part *b* bought in *s*, moved to factory *a* by mode *m* |
| `g[b,a,h,m]` | part *b* moved from factory *a* to assembly *h* by mode *m* |
| `fa[e,s,h,m]` | magnet / helium bought in *s*, moved to *h* by *m* |
| `k[h,m]` | finished machines moved from *h* to the market by *m* |

*m* is `local` when origin = destination, otherwise `air` or `sea` where allowed.

### Constraints

* every part made in exactly one country, one assembly site: `sum_a z[b,a] = 1`, `sum_h w[h] = 1`
* every BOM line bought once and delivered to where its part is made: `sum_{s,m} f[e,b,s,a,m] = z[b,a]` for all *a*
* every part leaves its factory and reaches the assembly site: `sum_{h,m} g[b,a,h,m] = z[b,a]`, `sum_{a,m} g[b,a,h,m] = w[h]`
* magnet and helium reach the assembly site: `sum_{s,m} fa[e,s,h,m] = w[h]`; machines reach the market: `sum_m k[h,m] = w[h]`
* only real options exist: no variable for a seller that does not sell the item, helium never by sea, Cu/Al/316 steel never by air, no sea leg where there is no sea route
* optional lead time *T*: for every part, slowest component leg + part leg + delivery leg <= *T*; magnet/helium leg + delivery leg <= *T*. Leg time = handling (air 1 d, sea 3 d) + distance / speed (900 / 35 km/h).

### Objective (USD, *N* machines)

For each arc the cost is a known number times its binary, so the objective is linear:

* **purchase** = N x qty x price[s] x (1 + insurance% + set-up% + internal-logistics% + (risk uplift - 1))
* **freight** = kg x km x rate (air $0.0035, sea $0.00000155 per kg-km, from the workbook)
* **packaging** = kg x cheapest suitable packaging (USD/kg) in the dispatching country
* **import duty** = importing country's rate x customs value, on every border crossing: components into the factory country, parts into the assembly country, finished machines into the market
* **labour** = hours by skill x wage, for each part and for final assembly
* **assembly setup** = fixed cost of the chosen assembly site

Duty on parts and machines is the only product of decisions (the rate depends on *where*
assembly is, the value depends on *what was bought*). It is linearised **exactly**:
`duty_b >= rate[h] x value_b - M_b (1 - w[h] + z[b,h])` for every *h*, with *M_b* the
largest possible customs value of part *b*. Minimisation makes `duty_b` equal the true duty.

### Making it fast without changing the answer

Before building variables, every (seller, mode) option for a BOM line is compared with the
others for the same destination; an option is dropped if another one is no more expensive,
no slower and carries no more customs value. Swapping the dropped option for the better one
can never break a constraint or raise the cost, so the optimum is unchanged
(`test_pruning_is_exact` solves with and without pruning and gets the same objective).
This takes the base model from 41,874 to 9,357 variables.

### Every result is checked

`report.evaluate()` re-computes the cost of the solver's plan from the raw data with separate
code and checks that the plan is valid (each BOM line bought once from a real seller, allowed
modes, lead time). Every run in `results/` passed: solver objective = re-computed cost.

## Assumptions (ours, not in the workbook)

* Customs value = list price of the goods (+ labour for parts and machines), not including freight.
* Duty is charged on every border crossing and never refunded (no duty drawback / free-trade agreements).
* The workbook's "import duty" column is used as the importing country's rate (several values look like VAT/GST).
* Packaging suitability groups (`PACKAGING_BY_GROUP` in `data.py`).
* Handling time per international leg: air 1 day, sea 3 days. Manufacturing time is not modelled.
* India's risk factor is 0 in the workbook (every other country 6-40%); we keep it but test it (see results).
* Overtime wages and normal working hours are in the data but unused: there is no capacity or time-of-production constraint that would make overtime worth paying for.
