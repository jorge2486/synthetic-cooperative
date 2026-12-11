# Synthetic Cooperative

A complete, synthetic financial institution built to answer one question: **where does a lender make and lose money without knowing it?**

This repository generates a realistic Mexican savings and credit cooperative from scratch (members, loans, payment schedules, deposits, transactions, staff and costs) and then runs a full profitability engine on top of it: profit and loss by product, branch, customer segment and channel.

Everything is synthetic. No client data is used anywhere. The point is to be able to publish real analysis, with real method, on an institution nobody has to anonymise.

The group lending results feed the public simulator at [jorgehernandezp.com/simulador](https://jorgehernandezp.com/simulador).

## Why build a fake institution

Profitability work in financial services is hard to show. The data is confidential, the findings belong to the client, and the interesting part (which product, which branch, which customer really earns the margin) never leaves the building.

A synthetic institution solves that, but only if it holds up under scrutiny from someone who knows the sector. So the design rule here is strict: the institution has to be physically and commercially coherent, not just statistically plausible.

## The institution

| | |
|---|---|
| Type | Savings and credit cooperative, Mexico |
| Members | 45,000 |
| Branches | 18 in three states (6 urban, 7 semi-urban, 5 rural) |
| Products | Group loans, individual loans, sight savings, term deposits, debit card |
| Channels | Branch, agents, mobile app, ATM, external card network |
| History | Loan originations over 4 years, balances over 24 months, transactions over 12 months |

It is designed as a deposit-heavy cooperative with thin returns: it gives value back to members through prices, and it carries more funding than it can lend. That is deliberate, and it is where the findings come from.

## What is in here

**1. Data generators** (`gen_*.py`, `build_bloque_*.py`)
Reproducible Python scripts with a fixed seed per table. They produce the member master, the full loan tape with payment schedules and arrears, deposits, funding, monthly balances, the transaction history by channel, operating expenses, collections and recoveries.

**2. Validator** (`validador.py`)
63 gates, zero failures. It checks that totals reconcile to the financial statements, that every key is unique, that every foreign key resolves, that no date contradicts another, and that front-line payroll equals, to the cent, the cost assigned by activity plus idle capacity.

**3. Profitability engine** (`b4a_*.py` to `b4d_*.py`)
- Funds transfer pricing and financial margin by product, branch and segment.
- Net risk cost, split into losses on the current book and recoveries from past cohorts.
- Direct costs through time-driven activity-based costing of front-line staff.
- Overhead allocated by drivers (members, transactions, headcount, balances), with idle capacity and unallocated corporate cost shown as their own lines instead of being spread.
- The result: a profit and loss for every product, branch and segment that adds up to the institution's total to the cent.

**4. Analysis views** (`b4d_vistas.py`)
Flat tables ready to chart: the full margin waterfall by dimension, cost per transaction by channel, and the bridge from advertised to effective yield in group lending.

## A few results

These are outputs of the engine, not conclusions. The written analysis comes later.

- **Advertised versus real yield.** The group loan is priced at 40%. After the on-time payment bonus and penalties, the effective yield is 33.84%.
- **Cost per transaction by channel** (MXN): ATM 24.78, mobile app 17.31, agents 14.48, external card network 1.70.
- **Products that lose money.** The debit card and term deposits end in the red once they carry their full cost.
- **Branches.** Five small branches are loss-making.
- **Institution level.** Return on assets 0.23%, efficiency ratio 85.0%, cost of risk 3.20%, net interest margin 13.46%.

## How to run it

Requires Python 3.11 or later.

```bash
pip install -r requirements.txt

# 1. Generate the institution (writes CSV files and a SQLite database to data/)
python build_bloque_a.py        # dimensions and member master
python build_bloque_b.py        # loan portfolio and payment schedules
python build_bloque_c.py        # deposits, funding, transactions, expenses, collections
python derive_seg_relacion.py   # customer relationship segments

# 2. Validate it
python validador.py             # 63 gates

# 3. Run the profitability engine
python b4a_margen_financiero.py
python b4b_riesgo_directos.py
python b4c_overhead_pnl.py
python b4d_vistas.py
```

The generated data is not committed: it is about 400 MB and is fully reproducible from the scripts.

## Design rules

1. **No hand-typed data.** Every number comes from a reproducible script with a fixed seed.
2. **No silent assumptions.** Every parameter has a value, a justification and a source. A parameter without a benchmark is marked as a gap and decided by a person, not filled in.
3. **Margin is always a result.** Profitability is calculated from costs. It is never typed in, and no parameter is adjusted to hit a target ratio.
4. **Sanity bands are gates, not objectives.** The institution has to land inside realistic ranges for return on assets, efficiency and cost of risk. When it does not, the least-anchored assumption is revisited. The ratio is never chased.

## How it was built

I designed the institution and set every assumption from my own experience in profitability work with banks, cooperatives and payment providers. The code was written with Claude Code, working in closed blocks: design, assumptions, generators, validation, engine. Each block was reviewed and signed off before the next one started.

Two things made that work. The validator, which caught three real defects in the generators and forced them to be fixed at the source instead of patched. And the rule against silent assumptions, which kept the model from inventing plausible numbers where a decision was needed.

## Limitations

- It is one institution, of one type, in one country. The method travels; the calibration does not.
- Code, comments and column names are in Spanish.
- Activity times for front-line staff are expert estimates, not time studies.
- The written analysis of findings is not in this repository yet.

## Author

Jorge Hernández. Strategy and profitability for banks, payments and fintech.
[jorgehernandezp.com](https://jorgehernandezp.com) · [linkedin.com/in/jorgehernandezp](https://www.linkedin.com/in/jorgehernandezp)
