# Vestor — Functional and Financial Rules Specification

**Status:** M1.2 app scaffold, M1.3 tax-year and dated GBP primitives, M1.4 salary and bonus domain, M1.5 pension and Gift Aid domain, M1.6 taxable benefits domain, M1.7 manual GBP RSU income domain, M1.8 other-income domain, and M1.9 combined ANI engine and M1.10 local calculator/API implemented
**Implemented M1 jurisdiction:** full-year UK resident employee, England/Northern Ireland, standard Personal Allowance; other jurisdictions/years are explicitly unsupported
**Initial tax year:** 2026/27 (6 April 2026–5 April 2027)  
**Document owner:** product / engineering; review financial rules before code merges  
**Priority:** deterministic, explainable calculations over feature breadth

Clean-checkout Docker checks, desktop/mobile browser scenarios and 34 independent financial scenarios passed on 9 November 2026. Acceptance is established by the reviewed, passing merge of [release PR #23](https://github.com/amberdemon/vestor/pull/23); the final commit and CI verdict are recorded in [#12](https://github.com/amberdemon/vestor/issues/12). See the [release evidence](M1_RELEASE_VERIFICATION.md).

## 1. Goal and calculation contract

M1 answers question 1. M2 adds the supported RSU valuation, gain and evidenced settlement parts of question 3. Pension planning and spendable-cash projections in questions 2–4 remain M3 scope.
1. **Adjusted net income (ANI):** What is the projected ANI for a UK tax year and the shortfall/excess relative to a configured target?
2. **Pension planning:** What gross additional qualifying pension contribution or valid salary sacrifice would reduce ANI to the requested target, subject to the scheme constraints and available compensation?
3. **RSU proceeds:** What was taxable when shares vested, what is potentially taxable when shares are sold, what cash is actually receivable, and what remains owed?
4. **Scenario analysis:** How do different future vesting prices, sale prices, FX rates, benefit renewals and bonus values affect ANI, estimated tax and available cash?

**Never collapse** taxable income, taxable gains, payroll withholding and cash proceeds into a single number. CGT proceeds are **not** employment income and gains are **not** added to ANI merely because shares are sold. Paying employment tax does **not** reduce employment income.

## 2. Inputs and data model

Dated inputs carry `source_status` (`actual`, `forecast` or `unknown`), `source_note` and an effective date. An actual or forecast source can still have an unknown value. Distinguish a manually entered value from one imported from payroll in future.

### TaxYear
- `start_date`, `end_date`, `tax_residence`, `income_tax_jurisdiction`.
- M1 versions the standard Personal Allowance taper, basic pension/Gift Aid relief rate and validation sources. Income-tax bands, CGT and NI rates are future scope.
- **No silent fallback** to the latest tax year when a year has no verified rule set.

### Employment
- Salary periods have inclusive effective dates, annual GBP rate, source evidence and optional pay frequency. Dated salary payments separately identify their covered service days, taxable receipt timing, payroll composition and pension reduction basis.
- Bonuses have a stable event ID, payment or confirmed taxable receipt date, entitlement evidence, GBP amount, source status and pension reduction basis. A confirmed record can explicitly link to the forecast it supersedes.
- Pension: employer and employee funding separately; methods `salary_sacrifice|net_pay|relief_at_source|other`, contribution bases, percentage or amount, effective dates, gross-up where applicable.
- Benefit: stable benefit and period IDs, category, inclusive effective periods, taxable status (`yes|no|unknown`), and annual taxable forecast or confirmed payroll/P11D value. Annual premium, payer and employee contributions are separate evidence. Use explicit actual replacement links and named payroll links for amounts already included in entered pay. See the [M1.6 benefit contract](M1_FINANCIAL_CONTRACT.md#m16-taxable-benefit-domain).
- Other income: gross taxable interest/dividends and manually determined nonnegative taxable UK trading/property profits. Explicit exemption reasons and unknown treatment remain separate. Dated receipts or stated assessment-year totals identify covered income streams; overlapping summaries/components block the subtotal. Generic other income is unsupported. Qualifying adjustments remain solely in the M1.5 contract. See the [M1.8 contract](M1_FINANCIAL_CONTRACT.md#m18-other-income-domain).

### RSU and transactions
- Vest: identifier, date, grant reference, shares acquired, gross vest FMV per share / total in USD, **confirmed GBP taxable payroll amount** when available, event-date FX rate/source, scheme notes.
- Employee NIC / income tax on vest: liability estimate, actual payroll withholding or separate repayment, currency and settlement status.
- Sale: trade date, shares and security/class, price, gross proceeds, fee detail and fee eligibility, date-specific FX conversion, settlement date, broker account, cash received.
- Sell-to-cover: record as actual share disposal(s) and withholding/remittance separately; shares sold, price, fees and timing can differ from vest price.
- Holdings: same share class and beneficial capacity, acquisition and disposal history, validated opening Section 104 pool or imported historical lots.
- Transfer: Wise/broker FX execution, fee, conversion rate and date; transfer cost is a cash movement, not automatically CGT-allowable.
- Rate: date, GBP per 1 USD, source, status and purpose. **No reuse of a single FX rate for unrelated dates by default.**

### Scenario
- Named scenario, baseline actual events, future assumptions/overrides, tax year, rate-set version, calculated timestamp and warnings.
- Scenario overrides must not mutate source actuals.

M1 implementation and acceptance details: [M1 Compensation & ANI milestone](M1_COMPENSATION_ANI.md) · [GitHub tracker #1](https://github.com/amberdemon/vestor/issues/1).

## 3. ANI engine — M1

The [M1.1 financial contract](M1_FINANCIAL_CONTRACT.md) defines the supported 2026/27 rules, source verification, planning conventions and worked regression fixtures.

### Tax-year inclusion
- Use actual taxable payroll dates and amounts when known. Where only an annual rate and effective dates are known, use the documented calendar-day forecast.
- Allocate ordinary cash bonuses to the taxable receipt date under employment rules, including earlier entitlement where applicable.
- RSU vest value belongs to the relevant employment income event even when shares were withheld or sold to cover.
- Employer-funded taxable benefits are included at their **taxable benefit value** (payrolled or P11D as appropriate), not mechanically at displayed employer premiums if a different valuation applies.
- For annual taxable values changing on renewal, time-apportion only when appropriate to the benefit's taxable valuation method. Label estimates and prefer payroll facts.
- Include applicable other taxable income even if the tax on it is reduced by savings/dividend allowances.
- M1.7 accepts manual gross GBP vest events with confirmed ordinary award treatment and charge dates. Explicit actual links supersede forecasts before tax-year filtering. Named payroll components reconcile the included gross amount in both directions; unresolved inclusion suppresses the RSU subtotal. Sold-to-cover percentages are informational only. See the [M1.7 contract](M1_FINANCIAL_CONTRACT.md#m17-manual-gbp-rsu-income-domain).
- CGT is separate and excluded from ANI.

### Pension methods (do not double count)
- **Salary sacrifice:** valid contractual reduction decreases taxable salary or eligible bonus before employment income is counted. Do *not* also subtract it as a personal contribution in ANI.
- **Net pay arrangement:** contributions reduce taxable pay through payroll, subject to applicable rules; do not deduct twice.
- **Relief at source:** gross up eligible personal contributions for basic-rate relief and use appropriate ANI adjustment; do not mislabel the net payment as gross.
- **Ordinary employer pension contributions** are funding evidence, not an employee ANI deduction. An annual allowance view is future scope.
- M1.5 applies payroll reductions to linked employment lines using an explicit before/after basis per method and the eligible pay base. Effective-dated salary sacrifice schedules use the calendar-day convention. Dated payroll reductions use the known or expected payroll evidence.
- Eligible gross pension paid without prior relief, relief-at-source pension, and qualifying cash Gift Aid produce separate dated deductions. Ordinary employer contributions remain visible as funding evidence. See the [M1.5 domain contract](M1_FINANCIAL_CONTRACT.md#m15-pensions-and-gift-aid-domain) for supported inputs and remaining constraints.

### Core outputs
- `employment_income_gbp`, `other_relevant_income_gbp`, `adjustments_gbp`, `ani_gbp`.
- Personal Allowance taper: for the initial 2026/27 rule set, subtract half the ANI excess above £100,000 from £12,570, floor at zero and round the remaining allowance up to a whole pound.
- `headroom = target_ani - projected_ani`; can be negative.
- **Planned M3, not an M1 output:** `extra_qualifying_gross_pension_needed = max(0, projected_ani - target_ani + configured_buffer)` *only for a qualifying contribution that reduces ANI pound-for-pound*. Show feasibility against annual allowance, earnings, employer restrictions, bonus amount, deadlines and method.
- Tax bands, income tax and NI estimates are a later verified capability, **not** inferred from one effective rate when projected income crosses the taper.
- Preserve decimal precision, document final rounding and tax-year reporting rules.

## 4. RSU taxation and share matching — M2

### Vesting
- In the ordinary UK employee RSU case, gross taxable employment benefit is the **full market value of shares delivered at vest**, subject to award scheme and payroll facts. A 45% sell-to-cover withholding does **not** make 55% of vest value taxable.
- Prefer the company's reported GBP payroll taxable amount. If unavailable, compute an indicative GBP value from USD vest FMV and date-specific rate, prominently labelled estimated.
- Validate `shares × per-share FMV = total FMV` within an explicit tolerance; discrepancy triggers investigation rather than silently preferring one number.
- A payroll tax repayment is a settlement of tax already due; do not deduct it from ANI or treat it as share acquisition cost without a justified rule.

### Share disposals
- Gain/loss must be calculated in **GBP**, converting allowable acquisition cost at acquisition-date rate and disposal proceeds at disposal-date rate.
- Document eligible incidental disposal/acquisition costs; distinguish broker sale fees from remittance FX fees, which are not automatically allowable.
- Apply share identification in proper chronological ordering for same class/capacity: **same-day acquisitions**, acquisitions within the **following 30 calendar days** (subject to conditions), then the **Section 104 pool**.
- Handle partial quantities, multiple sales and acquisitions, sale-before-vest and same-day sell-to-cover. **Do not assume** that all later acquired shares are available for the earlier disposal: same-day disposals can absorb same-day acquisitions first.
- The Section 104 pool tracks quantity and GBP allowable cost. Its updates need deterministic tests.
- Resolve matching across tax-year boundaries and disposal dates; identify losses and potentially deferred or restricted loss rules where relevant. Flag unsupported share classes, corporate actions, jointly held shares, options and nonstandard RSUs.
- Treat the 30-day rule as a matching rule, **not an exemption or penalty**.
- Tax-year CGT estimates require other gains/losses and the annual exempt amount, rate bands, and correct interaction with taxable income. Do not present a reliable CGT bill without these inputs; output a bounded or qualified estimate if incomplete.

### Withholding and cash
- Keep distinct:
  1. gross vest value (employment-income basis);
  2. withholding / payroll tax and NI paid or owed;
  3. gross share disposal proceeds;
  4. broker transaction fees;
  5. actual cash received;
  6. transfers / conversion fees;
  7. estimated/unpaid CGT and any later income tax reconciliation;
  8. **spendable cash** net of all remaining obligations.
- Do not subtract withholding twice when computing the proceeds from retained shares.
- Prevent tax withheld as shares from being misrepresented as an ordinary share-sale fee.

## 5. Scenarios and pension optimiser — M3

The normative [M3 financial contract](M3_SCENARIOS_PENSIONS_CASH.md) specifies planned supported annual income-tax and period NI rules, immutable overrides, pension feasibility, exact optimisation, cash settlement accounting and independent worked examples. [Tracker #49](https://github.com/amberdemon/vestor/issues/49) governs implementation; these remain planned capabilities until the corresponding issues and release verification are accepted.


Inputs: projected share/FX prices per event, sale timing, bonuses, benefits, savings interest, pension amounts/percentages, target ANI and buffer. Optimiser should:
- calculate gross qualifying reduction required (not presume bonus sacrifice is always available);
- split eligible March bonus sacrifice versus monthly sacrifice versus relief-at-source personal contributions;
- respect employer election deadlines and employer-specific rules as provided by the user;
- provide **after-tax cash foregone** and additional pension invested, with clear employee NI differences;
- explicitly treat pension annual allowance, taper and carry-forward as eligibility checks / warning flags unless fully supported and verified;
- compare net spendable cash and post-sacrifice ANI with the *same* tax-year assumptions;
- avoid stock-price predictions and investment advice.

## 6. Worked examples / required regression fixtures

**These are fictional examples, not user financial data.** All money is GBP unless explicitly marked USD; exact statutory tax calculations are to be verified against tax-year rules.

### F1 — Salary and salary sacrifice
- Annual salary £80,000; valid 2% base salary sacrifice for full year; no other inputs.
- Taxable salary / ANI component = £78,400. Do not deduct £1,600 a second time.

### F2 — Bonus sacrifice
- Baseline ANI excluding bonus £95,000; gross bonus £10,000.
- Without sacrifice ANI = £105,000; with valid £5,500 bonus sacrifice ANI = £99,500.
- Pension amount is £5,500, and remaining **gross taxable** bonus is £4,500 (net bonus requires tax/NI engine).

### F3 — Renewing benefit
- Confirmed annual taxable benefit cost £2,400 from 6 April through 31 October, £3,000 from 1 November to 5 April, where pro-rating is valid.
- Use calendar-day allocation where appropriate, producing £2,656.44 in 2026/27. Prefer actual payroll values for confirmed coverage.

### F4 — Vest versus sale
- 100 RSUs vest with taxable total $1,000 at USD/GBP 0.80; original acquisition GBP basis £800.
- They later sell for total $1,200 at USD/GBP 0.75 with £10 eligible broker selling costs.
- Estimated GBP gain = (£900 − £10) − £800 = **£90**. RSU employment income remains **£800**, separate from gain; payroll withholding does not reduce either income figure.

### F5 — Same-day sell-to-cover and 30-day matching
- 100 existing shares (pool basis £500) sold on 20 November.
- On 15 December, 40 shares acquired at vest and 20 of those disposed on the same day for withholding.
- Validate same-day match of 20 December acquisitions with 20 December disposals before matching eligible remainder to November sale; derive quantity and GBP basis under documented chronological matching algorithm, not a naive 'all 40 new shares' shortcut.

### F6 — FX movement without USD stock gain
- Acquire 10 shares at $10 with GBP/USD conversion 0.70 GBP per USD; sell at $10 with rate 0.80.
- Even without USD share-price movement, GBP gain before fees = £10.

### F7 — Pension methods
- Compare £1,000 valid bonus salary sacrifice vs £800 personal contribution under relief-at-source grossed to £1,000.
- Both can reduce ANI by £1,000 under applicable conditions, but salary sacrifice can additionally change NI; no duplicate tax relief.

### F8 — Personal Allowance taper
- ANI £99,999, £100,000, £100,002, £125,140 for an eligible individual in a rule set with a £12,570 standard Personal Allowance and £100k taper threshold.
- Test boundary, fractional pound rounding and allowance floor.

### F9 — Missing confidence
- Missing RSU vest-date FX or taxable payroll GBP value must produce a missing-data warning, not a confident number.
- Unsupported residence/tax treatment must not generate an unqualified personalised tax recommendation.

### F10 — Year boundaries
- Bonus paid on 31 March and next on 6 April: fall in different tax years.
- RSU vest and sale on different tax years remain separate dated events.

## 7. Architecture, interfaces and security

- Calculations are pure functions over immutable input DTOs and a versioned rules object, with `Decimal` or exact minor-unit/rational representations; no binary float for money or FX.
- Return `value`, `status` (confirmed/estimated/incomplete/unsupported), `breakdown`, `warnings`, `source_events` and `rule_version`.
- M1 exposes a strict transient calculation API and health check; all inputs are validated server-side. Persisted event CRUD and scenario APIs remain planned.
- M1 stores no financial records. Local SQLite persistence, migrations, export/import and explicit backup semantics remain M4 scope.
- No telemetry or remote stock/FX calls necessary. Third-party price integrations are future opt-in features.
- Deployment via Docker Compose bound to loopback by default. No authentication is acceptable only for local-only deployment.
- Tax records are sensitive: anonymised test fixtures, no real employee/payroll data in public repository, logs or screenshots.

## 8. Definition of done / verification

Every behaviour-changing issue:
- adds fixture-based deterministic unit tests including relevant edge cases;
- links its financial rule to this document and a source of authority;
- documents rounding/FX assumptions and unsupported cases;
- keeps output explainable;
- includes an independent worked-example review for financial changes;
- does not silently expand later milestone scope.

A milestone must finish with an integration/verification issue, manual scenarios and a signed-off limitations list.

The [M1 release verification report](M1_RELEASE_VERIFICATION.md) maps acceptance to tests, independent arithmetic, release checks and explicit unsupported cases. The [M2 release verification report](M2_RELEASE_VERIFICATION.md) records the completed F4–F6 checks and the remaining supported-case boundaries.

## 9. Implementation decisions

The [M2 financial contract](M2_RSU_FX_CGT.md) defines supported RSU valuation, GBP conversion, share matching, qualified CGT and settlement evidence. Its worked cases expand F4–F6 for M2 implementation.

The [M1.1 financial contract](M1_FINANCIAL_CONTRACT.md) records the financial decisions. The [M1.2 architecture decision](M1_APP_ARCHITECTURE.md) records the shipped local shell, health endpoint and test pipeline. The [M1.3 domain primitives](M1_COMPENSATION_ANI.md#implemented-m13-primitives) implement inclusive year membership, scope selection and dated GBP event evidence. Date-specific FX and cash availability rules belong to M2 and M3 respectively.

## 10. Authoritative references for implementation review

Check official current tax-year guidance before coding or releasing changes:
- HMRC [Adjusted net income](https://www.gov.uk/guidance/adjusted-net-income)
- HMRC [Tax on your private pension](https://www.gov.uk/tax-on-your-private-pension/pension-tax-relief)
- HMRC [Salary sacrifice for employers](https://www.gov.uk/guidance/salary-sacrifice-and-the-effects-on-paye)
- HMRC [Capital Gains Tax on shares](https://www.gov.uk/tax-sell-shares)
- HMRC [HS284 shares and Capital Gains Tax](https://www.gov.uk/government/publications/shares-and-capital-gains-tax-hs284-self-assessment-helpsheet)
- HMRC [Expenses and benefits: medical or dental treatment and insurance](https://www.gov.uk/expenses-and-benefits-medical-treatment)
- HMRC [Income Tax rates and allowances](https://www.gov.uk/income-tax-rates)

These are reference entry points, **not** confirmation that every described edge case is currently verified. Implementers must verify the applicable tax year and relevant HMRC manual or legislation section.

## Implemented M1.9 ANI engine

`vestor_domain.ani.calculate_ani(AniInputs(...))` is the pure entry point for raw typed component evidence. It selects verified rules and invokes employment, pension, benefits, RSU and other-income domains before producing a source-linked waterfall. Coverage or explicit absence is required for every category. The input evidence, all component dates, replacement decisions, warnings and rules metadata remain inspectable; M1.10 supplies the strict API and local UI that consume the same result.

The waterfall reports salary and bonus after payroll reductions, gross RSUs, taxable benefits, other taxable income, qualifying gross pension at the net-income step, then gross Gift Aid and relief-at-source deductions at the ANI step. Already included payroll components contribute once. Source IDs must be unique across categories; component references are links to the original evidence. The remaining standard Personal Allowance is rounded up to whole pounds from **unrounded ANI**. Signed headroom is optional target minus ANI; it is not a pension recommendation.

Results use exact rational amounts and a deterministic `to_wire()` representation containing exact numerator/denominator strings and half-up GBP displays. The `rounding_discrepancy_gbp` field is displayed ANI minus the sum of independently rounded signed waterfall rows; a nonzero difference must be disclosed by consumers. It is informational and does not change the financial result status. Incomplete/unsupported results suppress ANI, allowance and headroom while retaining known component evidence. No full income-tax, NI, CGT, cash or optimisation result is provided. See the [financial contract](M1_FINANCIAL_CONTRACT.md#m19-combined-ani-domain).

## Implemented M1.10 local calculator

The React calculator now exposes repeatable M1 record forms for effective-dated salary, dated payroll/component reconciliation, bonus, salary-sacrifice/net-pay reductions, personal pensions and Gift Aid, benefits/renewals, manual GBP RSU vest income and supported other income. Actual/forecast changes preserve source identity; separately linked actual records retain replaced forecasts. All categories require explicit coverage/absence confirmation. Native labelled date/value controls, keyboard operation, error summaries, status announcements and responsive layout support desktop and mobile use.

A thin strict JSON API reconstructs the existing domain inputs and calls `calculate_ani`; React performs no financial arithmetic. GBP/percentage inputs remain decimal strings, date-only values retain their dates and booleans are never coerced. Results preserve domain status, source-linked expandable waterfall, dated evidence, rule version, unrounded calculation/rounding disclosures, target headroom, £100,000 threshold and standard Personal Allowance. Material unknown/unsupported cases show warnings without final numbers. Input and failed-request values are not logged or echoed in errors.

Inputs are **not saved — data lost on refresh**. Editing clears stale results; service failure preserves entries. No persistence, tax/NI bill, FX, CGT or pension optimisation is added. Automated route, input/label and real-browser desktop/mobile tests cover the supported integration. The [release verification report](M1_RELEASE_VERIFICATION.md) records supported limitations and acceptance through [release PR #23](https://github.com/amberdemon/vestor/pull/23). See [calculator usage and checks](../README.md#using-the-m1-calculator).

## Implemented M2.2 share evidence

The share evidence domain accepts immutable grants, vests, purchases, sales, expense and withholding references, and dated opening holdings. It retains original records and applies explicit compatible actual-over-forecast replacements before checking active links. Share identity uses issuer, class, owner and capacity. Exact decimal quantities retain fractional shares, and daily physical inventory counts all same-day acquisitions without borrowing from later days.

Each share identity with transactions needs an evidenced opening snapshot, including explicit zero quantity and cost for a complete history from zero. The snapshot represents close of its stated date. The user asserts reconciled prehistory and supplies coverage through the end of each sale’s 30-day window, including across tax years. Missing evidence produces a warning. This slice validates evidence and physical holdings. FX, tax matching, gains and tax calculations are separate implementation issues.

## Implemented M2.3 dated FX

Manual USD conversion selects a rate by explicit ID, GBP per one USD, date and purpose. Vest income uses the charge date, acquisition basis and acquisition fees use the acquisition date for supported same-day fees, and disposal proceeds and supported trade-day fees use the disposal date. Cash settlement uses separately evidenced rates on the execution date. A cash quote cannot be used to value a tax fee. The conversion itself leaves expense eligibility to the transaction domain. [HMRC CG78310](https://www.gov.uk/hmrc-internal-manuals/capital-gains-manual/cg78310).

Original quotes remain available after explicit actual-over-forecast replacement. Replacement requires the same date and purpose. Missing or unknown evidence suppresses the converted GBP amount. A forecast rate or event yields an estimate. Compute price times quantity and conversion as exact fractions. Apply half-up penny rounding only to display and expose the signed difference between the display and the exact converted amount.

## Implemented M2.4 vest valuation and ANI bridge

The vest valuation domain uses gross vested shares times USD FMV. If the source also supplies gross USD, it must agree with the model rounded half-up to cents. An explicit USD inconsistency blocks the vest income calculation pending reconciliation and retains original payroll evidence. The FX estimate retains exact precision. Confirmed actual employer taxable GBP takes precedence for employment income, with both values and their difference retained. Sell-to-cover is a distinct event and leaves gross employment income unchanged.

Acquisition evidence is independently scoped. The market-value method can use separately evidenced acquisition-date FMV and FX or a confirmed GBP basis. For a supported nil-price Chapter 5 RSU, an actual vest requires the independently evidenced qualifying section 119A amount. A forecast can model that amount from acquisition-date FMV where the supported award assumptions hold. [HMRC ERSM20194](https://www.gov.uk/hmrc-internal-manuals/employment-related-securities/ersm20194), [CG56321](https://www.gov.uk/hmrc-internal-manuals/capital-gains-manual/cg56321), [CG56384](https://www.gov.uk/hmrc-internal-manuals/capital-gains-manual/cg56384).

The domain adapter passes gross employment income and explicit payroll component identity to the existing ANI engine. It can reuse an explicitly linked compatible manual vest or replace a specifically identified forecast. An explicitly linked canonical manual record retains its entered penny value, including a manual forecast whose pennies agree with the model display. When the model supplies the canonical income, ANI uses its unrounded exact value. M1 request fields and existing calculations are compatible. Unknown charge timing blocks year allocation.

## Implemented M2.5 disposal ledger

Cover and voluntary sales use the contract trade date for tax year, proceeds FX and trade-day incidental costs. Quantity times unit price gives exact gross proceeds. A reported total can agree exactly or at half-up cent precision. Settlement dates and separately linked payroll remittance evidence remain visible and do not alter the trade calculation.

The ledger shows gross GBP, qualifying trade costs, net tax proceeds and broker proceeds after identified trade charges. A fee requires explicit classification and coverage. A transfer charge stays in the source evidence and cannot reduce either trade result. Missing fee classification blocks net values while known gross remains visible. Unknown non-deductible broker expenses block broker net only. These are trade amounts. The settlement domain owns received cash. [HMRC CG14250](https://www.gov.uk/hmrc-internal-manuals/capital-gains-manual/cg14250), [CG15250](https://www.gov.uk/hmrc-internal-manuals/capital-gains-manual/cg15250).

An explicit actual cancellation can replace a forecast sale. The cancelled sale and its projected linked expenses and remittance entries remain in the original sources and leave active inventory. Actual child records still require reconciliation. Matching must inspect ledger-wide coverage and validation as well as the individual trade outputs.

## Implemented M2.6 first-priority share identification

The priority matcher groups active transactions by issuer, class, owner, capacity and calendar date. It reserves all same-day matches first, then processes disposal days from oldest to newest against residual acquisitions on days 1–30, using earliest acquisitions first. A purchase after 5 April can match a sale in the preceding year. Disposal year still comes from the trade date. [TCGA 1992 ss105–106A](https://www.legislation.gov.uk/ukpga/1992/12/part/IV/chapter/I/crossheading/share-pooling-identification-of-securities-and-indexation), [HMRC CG51560](https://www.gov.uk/hmrc-internal-manuals/capital-gains-manual/cg51560).

Match segments apportion shares across original sale and acquisition rows by their fractions of the respective day totals. Each acquisition row contributes its exact proportional allowable GBP basis. The matcher retains exact residual shares for Section 104. Missing basis keeps the quantity trace with incomplete cost. Unresolved ledger history or unsupported acquisition residence blocks qualified matching. A forecast trade in an identity makes that identity’s allocation provisional.

## Implemented M2.7 Section 104 and per-disposal gains

The full matcher takes exact allowable GBP acquisition evidence and the dated disposal ledger. After reserving same-day and following-30-day shares, it credits only residual acquisitions to the relevant Section 104 pool. Each remaining sale uses the fraction of pool cost corresponding to the fraction of shares it consumes. Opening, credit and debit rows retain source IDs, dates and exact quantity and cost before and after. Missing basis blocks dependent results while preserving known quantities. [HMRC CG51575](https://www.gov.uk/hmrc-internal-manuals/capital-gains-manual/cg51575).

Each disposed row retains its original trade date and tax year, priority segments, pool debit, allowable costs and signed exact GBP gain. A pool shortfall blocks the affected result. The exceptional later-acquisition fallback is outside this release. Annual aggregation and rates remain separate.

## Implemented M2.8 qualified annual CGT

The annual calculation returns exact known share gain and loss subtotals for the disposal tax year, including matches to acquisitions in a later year. It requires complete share-disposal coverage, supported 2026/27 treatment, full exemption eligibility, other ordinary gains and allowable losses, claimed brought-forward loss availability, and externally confirmed basic-rate-band evidence. An explicit zero provides evidence of absence. ANI never supplies taxable income or the available band.

Current-year losses offset gross gains first. Brought-forward losses reduce the balance only down to the £3,000 annual exemption. The remaining taxable gain uses 18% up to the externally established unused basic-rate band and 24% above it. The calculation returns each deduction and rate allocation separately from employment income and cash. Incomplete or unsupported evidence suppresses the annual estimate and leaves independently known disposal gains visible. [2026/27 rates](https://www.gov.uk/government/publications/budget-2026-overview-of-tax-legislation-and-rates-ootlar/annex-a-rates-and-allowances), [HMRC losses](https://www.gov.uk/capital-gains-tax/losses), [HMRC band mechanics](https://www.gov.uk/hmrc-internal-manuals/capital-gains-manual/cg21204).

## Implemented M2.9 payroll and broker settlement evidence

Payroll settlement entries link a dated vest and liability to withheld, repaid and separately reported outstanding amounts. Settled payments require unique references and explicitly evidenced status. Cover remittances also require a dated link to the sale. Amounts reconcile only within the liability currency. The signed difference compares reported liability, settled payments and the reported balance. It never creates or updates a tax liability.

Cash settlement shows source broker balances, trade values, transfer execution and receipt dates, USD/GBP fixed fees, execution FX, optional reference-rate spread and reported GBP received. The exact receipt difference remains visible. A receipt equal to the rounded execution calculation reconciles at half-up penny precision. Forecast replacements retain their original inputs. The cover remainder is limited to confirmed GBP trades and remittances with reconciled coverage. Withholding, transfer and settlement evidence never changes ANI, CGT basis or disposal gain.

## Implemented M2.10 calculation API

`POST /api/v2/calculate` accepts one JSON object containing `ani` (the M1 request shape), share evidence, dated rate evidence, annual CGT evidence and payroll and broker settlement records. `POST /api/calculate` remains the M1 route. The versioned route uses the ANI tax year and jurisdiction for annual CGT. It validates recognised fields, exact plain decimal strings up to 64 digits, and ISO dates. Actual replacements and canonical manual evidence use explicit identifiers.

The response returns evidence and independent calculation statuses for ANI, vest valuation, disposal ledger, acquisitions, share gains, annual CGT and settlements. Exact values use decimal strings or numerator and denominator strings. Computed GBP rationals also include a half-up penny display. Exact rollups can differ from the sum of rounded displays. Acquisition expenses only enter basis with documented coverage and dated support. A supplied confirmed GBP vest basis is the total allowable basis, including any already evidenced expenses.

Invalid input responses use field paths with no submitted values or source notes. Incomplete and unsupported results remain available with warnings and applicable known evidence. The local route uses no persistence or external calls.

## Implemented M2.11 share ledger interface

Enable **Include share ledger and CGT** to enter linked share records and local FX evidence alongside ordinary ANI inputs. Sharing the issuer, class, owner and capacity identifies the holding. Source IDs link grant, vest, cover sale, fee, remittance and payroll evidence. Use the existing ANI component controls for named payroll inclusion, or explicitly link or replace a manual vest to reconcile it with an M2 vest.

The results show gross RSU income, per-disposal GBP proceeds and basis, priority and Section 104 trace, exact rates, annual CGT evidence, and payroll and broker settlement details. Incomplete annual CGT can coexist with an inspectable disposal gain. The interface uses the API’s displayed GBP values, preserves entered decimals as text and clears stale results after edits. Entries are unsaved and refresh discards them. The local endpoint provides all calculations.

## M2 release evidence

The [M2 verification report](M2_RELEASE_VERIFICATION.md) records the independent synthetic calculations, clean-checkout tests, disconnected runtime evidence and supported limitations.

## Implemented M3.2 immutable scenario overlays

`Baseline(revision, M2Inputs)` retains all original source records. A frozen `Scenario` names that revision, an as-of date, an immutable tuple of forecast `Override` values, and optional ANI target/nonnegative buffer. Overrides identify a source record and allowed field, assumption date and explanation. `apply_scenario` returns projected inputs, the original baseline, the original field values, selected M1 rule provenance and exact effective target (target minus buffer). Year/jurisdiction and all existing M2 rule/evidence provenance remain in the inputs and recomputed outputs. No new tax rule is introduced; the financial interpretation and primary sources remain those of M1/M2 and [M3 contract section 2](M3_SCENARIOS_PENSIONS_CASH.md#2-evidence-dates-and-immutable-scenarios).

Supported fields are forecast vest FMV and independently qualified income/basis FX; sale price, quantity, trade/settlement dates and proceeds FX; dated bonuses; taxable benefit-period/renewal values; gross interest/dividend amounts and dates; personal pension amounts/payment dates; and payroll pension fixed amount, percentage and explicitly stated eligible base. A percentage override requires an explicit eligible compensation amount. Effective/retrospective sacrifice elections and already reflected payroll deductions are protected. New pension eligibility/capacity rules belong to later M3 issues.

Actual, unknown-status, missing, ambiguous and fully replaced source IDs, conflicting duplicate field overrides, incompatible FX dates/purposes and invalid values are rejected. A partially replaced benefit forecast remains editable only through the existing day-level resolution: confirmed actual slices are preserved. A canonical manual M1 vest may share its explicitly linked M2 vest ID; unrelated source collisions remain invalid. Event FX is cloned under a collision-checked scenario ID, preserving shared quotes and unrelated events. Price/quantity products remain exact independently of Decimal context; the recomputed vest reported USD total is rounded to cents for the existing evidence schema, while M2 values the unrounded product. Confirmed actual payroll and acquisition basis keep existing precedence. A changed forecast vest also projects its linked active manual GBP forecast through the existing vest valuation. That manual record retains its identity, metadata and canonical penny precision; model valuation and acquisition basis retain their exact fractions. Actual or replaced manual records cannot be projected. Date changes clone dated proceeds/trade-fee FX and move only compatible forecast trade fees; actual fee/withholding links require explicit reconciliation. Unlinked transfers retain their independent execution/receipt dates.

Call `calculate_m2(applied.inputs)` to recalculate ANI, valuations, trade-year allocation and complete same-day/30-day/Section 104 matching. Original opening-history and future-coverage confirmations are preserved, so moving outside their supported window blocks qualified gains. Any changed event invalidates inherited external annual-CGT band evidence; original band evidence remains in the baseline. Existing settlement evidence is retained with an explicit reconciliation warning. This layer does not calculate replacement band evidence, tax/NI, executable pension recommendations or cash forecasts. No API/UI or durable storage is added by #51.

## Implemented M3.3 supported annual income tax

`calculate_annual_income_tax(AniInputs | AniResult, AnnualTaxEvidence)` calculates pure annual 2026/27 England/Northern Ireland N/S/D income tax from reconciled M1 lines. ANI and its statutory whole-pound PA ceiling are reused, with exact beneficial PA allocation under ITA2007 s25(2). Starting-rate savings, PSA and dividend nil rates retain their band occupancy; RAS/Gift Aid extend both limits without subtracting income again. Returned evidence includes original source IDs/dates through ANI, versioned rules, exact/display tax slices, allocation candidates, separate Step 2/PA allocation, taxable total, effective tax and unused basic band for later CGT composition.

Annual relief/reducer/charge absence must be explicit. Nonzero M1 gross-pension deductions additionally require per-source statutory claim provision and confirmation of the entire current qualifying unrelieved amount and claim conditions. Missing or unsupported annual evidence blocks annual tax while retaining independently known ANI. Other-year/jurisdiction, residence, income and pension gates remain in force. Gross taxable income before Step 2/PA is the effective-rate denominator; zero returns no rate. Dimensionless fractions carry no GBP display label. GBP displays retain half-up pennies with exact totals and row discrepancy. [Detailed verified sources, proof, examples and limitations](M3_ANNUAL_INCOME_TAX.md) specify the behavior.

This domain is not yet exposed through the API/UI or composed into scenarios. Employee NI, pension eligibility/optimisation, scenario-derived annual CGT evidence, spendable cash and M3 verification remain later issues. M1/M2 endpoints and their contracts are unchanged.
