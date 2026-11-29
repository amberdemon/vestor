# Vestor — Project Overview

## 1. Vision

Vestor is a **local-first, single-user UK compensation and tax planning application** for people who receive salary, bonuses, employer share awards (particularly US-listed RSUs), taxable benefits and pension contributions.

Headline question:

> **How much extra cash can I safely spend from my compensation, and what pension contribution gets me to my desired adjusted net income?**

The complete product vision is to model compensation across a UK tax year, change future share prices, FX rates and bonus amounts, and show:
- projected **adjusted net income (ANI)**, with headroom to a user-defined target (initially £100,000);
- additional gross pension contribution or salary sacrifice needed to reach that target;
- estimated spendable proceeds from RSU sales and net bonuses;
- the separate treatment of employment income at RSU vest and CGT on subsequent share sales;
- uncertainty, unsupported cases and data yet to be confirmed.

This is a planning tool, **not** a payroll engine, tax filing service, personal investment adviser or successor to Payday. Payday answers cash-flow questions; Vestor answers compensation, tax and pension-scenario questions.

**Implemented M1 scope:** a transient local calculator for supported 2026/27 England/Northern Ireland ANI, standard Personal Allowance and signed target headroom. M2 adds manually supplied share prices, FX and disposal calculations to this foundation. Spendable-cash planning and pension recommendations remain future scope. [M1 release evidence and limitations](docs/M1_RELEASE_VERIFICATION.md) record supported scope and acceptance through [release PR #23](https://github.com/amberdemon/vestor/pull/23).

Clean-checkout Docker checks, desktop/mobile browser scenarios and 34 independent financial scenarios passed on 9 November 2026. Acceptance is established by the reviewed, passing merge of [release PR #23](https://github.com/amberdemon/vestor/pull/23); the final commit and CI verdict are recorded in [#12](https://github.com/amberdemon/vestor/issues/12). See the [release evidence](docs/M1_RELEASE_VERIFICATION.md).

## 2. Non-negotiable product principles

1. **Financial correctness first.** Deterministic, versioned tax rules, decimal arithmetic, explicit rounding, comprehensive worked examples, and traceable calculations.
2. **Actual vs forecast.** Actual taxable GBP payroll figures supersede modelled FX approximations. Future events are always labelled assumptions.
3. **Different taxes, different bases.** Vesting is usually employment income; subsequent disposal can generate CGT. A tax-withholding sale is not a reduction in vest income.
4. **No double-counting.** Payrolled benefits, RSU amounts and salary-sacrifice deductions must not be added or deducted twice.
5. **Local-first and private.** No login, cloud account, telemetry or third-party data feed required for core features. Local data is not checked into Git.
6. **Explain all outputs.** Every figure should expose events, dates, taxable bases, FX source/rate, tax-year rule version and assumptions.
7. **Tax-year precision.** UK tax years run 6 April through 5 April. Never treat a calendar-year boundary as a tax-year boundary.
8. **Conservative uncertainty.** Unsupported tax cases surface warnings or are blocked; never silently apply a guessed rule.
9. **User control.** Editing a scenario must never rewrite actual events or source records.
10. **Issue-sized development.** Each milestone has documented acceptance criteria; code agents work from focused GitHub issues.

## 3. Planned full-product experience

- A **tax-year dashboard** presents salary, RSUs, bonus, employer benefits, pension, other income, projected ANI and progress against the target.
- A **compensation calendar** shows actual and predicted vestings, bonus dates, sales and pension elections.
- An **RSU ledger** lists grants/vest lots, sale transactions, sell-to-cover, fees and FX conversions, with links to the underlying calculations.
- A **scenario planner** compares share price, bonus and pension choices side by side: current plan versus optimistic and conservative cases.
- A **pension planner** works backwards from a chosen ANI target, with configurable buffer and practical bounds such as available bonus and scheme restrictions.
- A **cash view** distinguishes gross pay/share value, tax withheld or owed, fees, pension contributions, cash actually received, tax still potentially payable and spendable cash.
- Each screen distinguishes **confirmed / estimated / unknown** input values.

## 4. Scope and boundaries

### M1 — Compensation and ANI foundation
- Tax-year configuration and effective-dated UK rules (initially 2026/27; personal tax residence/jurisdiction explicit).
- Base salary and effective-dated salary-sacrifice changes.
- Bonus events: expected versus confirmed, taxable period, optional bonus sacrifice.
- Pension methods: salary sacrifice, net pay, relief at source; model each correctly and avoid duplicate relief.
- Taxable employer benefits with renewal and effective dates; payrolled/P11D reconciliation flags.
- Other income inputs relevant to ANI, including interest and dividends, with correct gross-income distinctions.
- Adjusted net income calculation and £100k Personal Allowance taper.
- Transparent explanation, input validation and worked-example unit tests.
- M1 **does not** claim to calculate full UK tax bills or RSU CGT.
- [M1 detailed milestone specification](docs/M1_COMPENSATION_ANI.md) · [M1 live issue tracker](https://github.com/amberdemon/vestor/issues/1).

### M2 — RSU, FX and CGT

The [M2 financial contract](docs/M2_RSU_FX_CGT.md) defines the supported scope, verified sources and worked examples.

Implemented domain foundations include immutable share evidence, exact per-event manual USD-to-GBP conversion, a vest valuation bridge into M1 ANI, a disposal ledger for trade proceeds and fees, full supported share identification with Section 104 and per-disposal GBP gains, a qualified annual CGT calculation, and payroll and broker settlement evidence. The optional share ledger in the local calculator uses the versioned API to show those results alongside ANI. The [M2 release evidence](docs/M2_RELEASE_VERIFICATION.md) records the tested scope and acceptance gates.
- Actual and forecast vest schedules, number of shares and vest FMV, original payroll taxable GBP amount.
- Employee share events: vest/acquisition, same-day sell-to-cover disposal and voluntary share sales.
- USD/GBP conversion by event date; separate vest-income, acquisition cost, disposal proceeds and fee basis.
- UK share identification: same-day, qualifying 30-day acquisitions, Section 104 pool, with chronological ordering and partial lots.
- CGT tax-year allowance/rates and provisional CGT, with explicit scope constraints.
- Actual and expected withholding/repayment tracked independently from taxable vest income.
- M2 **does not** import broker files automatically or handle every kind of employee equity arrangement.

### M3 — Scenarios and pension optimisation

The [M3 financial contract](docs/M3_SCENARIOS_PENSIONS_CASH.md), governed by [tracker #49](https://github.com/amberdemon/vestor/issues/49), defines planned 2026/27 tax/NI, scenario, pension-feasibility and cash rules and independent fixtures. It is an implementation contract, not a claim that M3 features have shipped.

- Variable vest/sale share prices and FX assumptions, bonus variations, pension rates and target ANI.
- Scenario comparison with effective income tax/NI and marginal benefit where implemented and supported.
- Minimum additional gross contribution needed to meet ANI target, with configurable buffer.
- Bonus-only versus monthly sacrifice and fallback personal pension contribution paths; eligibility and deadlines surfaced.
- Compare **spendable cash**, **pension contribution** and **outstanding tax provision** separately.
- Restrict optimisation by user-entered contribution eligibility/allowances and employer scheme rules; flag rather than silently assume.

### M4 — Local persistence and product polish
- Durable local scenarios and actual event history, editing with audit details, JSON/CSV export and restore.
- Accessible dashboard, mobile layout and print-friendly calculation report.
- Dockerised, loopback-only operation, SQLite persistence with migration/testing strategy.
- No accounts, bank access or cloud sync by default.

## 5. Engineering direction

**Implemented M1 architecture:** a pure Python `Decimal`/exact-rational domain, a thin FastAPI calculation bridge and a React/TypeScript/Vite calculator. FastAPI serves the built UI and health endpoint on one loopback-only Docker Compose port. pytest, mypy, TypeScript and Vitest run in Docker and PR CI. See the [architecture decision](docs/M1_APP_ARCHITECTURE.md) and [local commands](README.md#run-locally). SQLite remains planned for M4.

For early M1, a minimal functional interface is acceptable. Prioritise the deterministic engine; avoid premature microservices, user login, real-time quote providers, background jobs, bank connectors, Kubernetes and an AI tax-calculation layer. No automatic fetching of historical tax or FX rates is required for core use: user-entered rates must work offline.

## 6. Domain language

- **Tax year:** 6 April to next 5 April, named by start/end year.
- **Employment income:** taxable pay and value of taxable benefits, including gross taxable RSU value at vest.
- **ANI:** HMRC-defined adjusted net income; not identical to gross salary or payslip taxable pay.
- **RSU vest:** shares delivered at vest; FMV is employment-income basis in typical UK arrangements, subject to scheme facts.
- **Acquisition cost:** GBP allowable cost used for CGT; may differ from display-only USD cost basis.
- **Withholding:** tax/NI paid or earmarked through payroll/sell-to-cover, not automatically a deductible expense.
- **Disposal:** sale or other disposal generating proceeds and a potential gain/loss.
- **Share matching:** UK statutory ordering for same class in same capacity: same day, following 30 days, then Section 104 pool, subject to precise statutory conditions.
- **Scenario:** an immutable set of assumptions layered onto source events; cannot overwrite actuals.
- **Spendable cash:** actual or projected received cash net of sale costs, withholding, tax liabilities/repayments, transfers and chosen pension sacrifice, with already-paid versus outstanding taxes separate.

## 7. Quality and safety requirements

- Currency amounts, FX conversion, quantities and tax computations cannot use binary floating point.
- Version tax rules by tax year and jurisdiction. Show rules version and a verification date.
- Display figures in GBP with clear rounding conventions; retain high precision for interim steps.
- Make assumptions editable, not hidden. Never assert the current market price or exchange rate without a dated source.
- Do not provide false precision for a tax-year projection. Label withholding as estimated where not confirmed.
- Explicitly exclude or warn for unsupported situations (non-UK residence, cross-border tax, split-year residence, complex pension annual allowances/taper/carry-forward, share options, jointly held or mixed-class shares, corporate actions).
- Test negative gains, multi-lot RSUs, sell-to-cover matching, 30-day matching, GBP exchange gains, benefits rate changes, pension methods and the Personal Allowance taper.
- Avoid storing credentials, tax identifiers or statements in logs. No analytics.
- Human review needed for tax rule changes; cite source legislation/HMRC guidance in the financial spec.

## 8. Definition of done for milestones

A milestone is complete only when:
1. user-facing functions in its scope operate locally;
2. acceptance tests and worked examples pass;
3. source figures, assumptions, limitations and output breakdowns are inspectable;
4. `PROJECT.md`, `docs/SPEC.md` and relevant documentation reflect shipped behaviour;
5. an integration/verification issue documents supported and unsupported cases.

## 9. Implementation and release evidence

The [M1 verification report](docs/M1_RELEASE_VERIFICATION.md) and [M2 verification report](docs/M2_RELEASE_VERIFICATION.md) record the shipped behavior, linked issues and tests. Use the [local development commands](README.md#run-all-tests-and-type-checks) for changes.

**Implemented foundations.** The M1.2 scaffold provides local startup and health checks. M1.3 adds versioned 2026/27 rules, inclusive UK tax-year dates and dated GBP evidence in the Python domain. M1.4 adds effective-dated salary and dated bonus calculations in the Python domain, with payroll provenance and an explicit pension reduction basis. M1.5 adds payroll pension reductions, separate personal pension and Gift Aid deductions, and ordinary employer contribution evidence in the Python domain. M1.6 adds taxable benefit periods, forecast renewals and payroll reconciliation in the Python domain. M1.7 adds manual gross GBP RSU vest income, explicit actual replacement and payroll reconciliation in the Python domain. M1.8 adds supported other-income evidence, assessment-year profit totals and explicit exemptions in the Python domain. M1.9 adds the combined pure ANI waterfall, statutory Personal Allowance and signed target headroom with source evidence and exact arithmetic. M1.10 adds the transient local calculator UI and strict API bridge; M1.11 release evidence and acceptance are recorded in [the verification report](docs/M1_RELEASE_VERIFICATION.md).

## Implemented M1.10 local calculator

The React calculator now exposes repeatable M1 record forms for effective-dated salary, dated payroll/component reconciliation, bonus, salary-sacrifice/net-pay reductions, personal pensions and Gift Aid, benefits/renewals, manual GBP RSU vest income and supported other income. Actual/forecast changes preserve source identity; separately linked actual records retain replaced forecasts. All categories require explicit coverage/absence confirmation. Native labelled date/value controls, keyboard operation, error summaries, status announcements and responsive layout support desktop and mobile use.

A thin strict JSON API reconstructs the existing domain inputs and calls `calculate_ani`; React performs no financial arithmetic. GBP/percentage inputs remain decimal strings, date-only values retain their dates and booleans are never coerced. Results preserve domain status, source-linked expandable waterfall, dated evidence, rule version, unrounded calculation/rounding disclosures, target headroom, £100,000 threshold and standard Personal Allowance. Material unknown/unsupported cases show warnings without final numbers. Input and failed-request values are not logged or echoed in errors.

Inputs are **not saved — data lost on refresh**. Editing clears stale results; service failure preserves entries. No persistence, tax/NI bill, FX, CGT or pension optimisation is added. Automated route, input/label and real-browser desktop/mobile tests cover the supported integration. The [release verification report](docs/M1_RELEASE_VERIFICATION.md) records supported limitations and acceptance through [release PR #23](https://github.com/amberdemon/vestor/pull/23). See [calculator usage and checks](README.md#using-the-m1-calculator).

## Implemented M3.2 scenario domain

The pure `scenarios` domain layers named forecast overrides over an immutable, revision-identified M2 baseline. It supports event-specific vest/sale prices and USD-to-GBP assumptions, sale dates/quantities, bonuses, taxable benefit renewals, interest/dividends, payroll/personal pension amounts and explicit percentage bases, and ANI target/buffer. Each change retains the original value, assumption date and explanation; the complete original baseline remains available. Recalculation uses existing M1/M2 functions, including cross-year matching and coverage gates. Actuals and fully replaced forecasts cannot be overridden; partial benefit replacements preserve confirmed slices while revaluing the remaining forecast days. Linked manual vest forecasts update consistently with the model while retaining their canonical penny precision.

This is a transient domain foundation for #51. The local API/UI does not expose scenarios yet. Employee NI, pension feasibility/optimisation and spendable-cash projections remain later M3 issues. Changed scenarios invalidate inherited external annual-CGT band evidence until reconfirmed or recomputed; settlement evidence is retained with a reconciliation warning.

## Implemented M3.3 annual income-tax domain

The pure `annual_income_tax` domain reuses M1 ANI and reconciled evidence for supported 2026/27 England/Northern Ireland non-savings, savings and dividend income tax. It allocates PA and qualifying gross-pension claims for the lowest exact liability, preserves nil-rate band occupancy, extends both limits for RAS/Gift Aid and returns source-linked slices, effective tax and unused basic band. Independent annual relief/charge coverage and per-record gross-pension claim confirmation gate tax separately from known ANI. [Rules, primary verification, allocation proof and limitations](docs/M3_ANNUAL_INCOME_TAX.md) document the domain.

This #52 foundation has no new API/UI or scenario orchestration. NI, eligibility, optimisation, qualified scenario CGT/cash composition and M3 release verification remain planned.
