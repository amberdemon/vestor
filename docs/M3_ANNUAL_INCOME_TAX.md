# M3.3 supported annual income tax

Issue [#52](https://github.com/amberdemon/vestor/issues/52) adds the pure Python `annual_income_tax` domain. It consumes `AniInputs` or an existing `AniResult` and separate `AnnualTaxEvidence`. It does not expose a new API/UI, calculate PAYE deductions, NI, pension recommendations or spendable cash. M3 integration and release acceptance remain later issues under [#49](https://github.com/amberdemon/vestor/issues/49).

## Supported rules and primary verification

Rules version **`uk-eng-ni-annual-income-tax-2026-27-v1`**, effective **6 April 2026–5 April 2027**, independently checked **28 November 2026**. Full-year UK residence, England/Northern Ireland and standard Personal Allowance treatment are required. Existing M1 ANI rules/version and their original verification dates are retained separately.

| Rule | 2026/27 interpretation | Primary source |
| --- | --- | --- |
| Annual calculation | Step 2 net-income deductions, Step 3 PA, then tax by component; additional reliefs/reducers/charges require explicit absence | [ITA2007 s23](https://www.legislation.gov.uk/ukpga/2007/3/section/23) |
| PA | Reuse M1: £12,570 minus half unrounded ANI over £100,000, floored at zero and ceiled to whole pounds | [ITA s35](https://www.legislation.gov.uk/ukpga/2007/3/section/35) |
| Beneficial deduction allocation | Deduct PA and supported Step 2 claims to minimise liability; sufficient income only and no duplicate relief | [ITA s25(2), (4)–(6)](https://www.legislation.gov.uk/ukpga/2007/3/section/25) |
| Future allocation restriction | Revised s25(3A) applies **2027/28 onwards** (F4 commencement annotation); it does not constrain this year's allocation | [ITA s25](https://www.legislation.gov.uk/ukpga/2007/3/section/25), [FA2026 s6(8)](https://www.legislation.gov.uk/ukpga/2026/11/section/6) |
| Ordering | Non-savings N, then savings S, then dividends D | [ITA s16](https://www.legislation.gov.uk/ukpga/2007/3/section/16) |
| Limits and rates | Basic taxable limit £37,700; higher £125,140. N/S 20%/40%/45%; D 10.75%/35.75%/39.35% | [HMRC current-year table](https://www.gov.uk/government/publications/rates-and-allowances-income-tax/income-tax-rates-and-allowances-current-and-past), [FA2026 ss2–4](https://www.legislation.gov.uk/ukpga/2026/11/part/1/crossheading/income-tax-charge-rates-and-allowances) |
| Savings nil rates | Starting-rate capacity max(0, £5,000−taxable N), then PSA £1,000/£500/£0 according to all taxable income and extended limits | [HMRC savings allowances](https://www.gov.uk/apply-tax-free-interest-on-savings/how-much-is-tax-free), [ITA ss12–12B](https://www.legislation.gov.uk/ukpga/2007/3/section/12A) |
| Dividend nil rate | First £500 of taxable dividends, occupying the relevant bands | [HMRC dividends](https://www.gov.uk/tax-on-dividends), [ITA s13A](https://www.legislation.gov.uk/ukpga/2007/3/section/13A) |
| RAS and Gift Aid | Existing gross qualifying amounts reduce ANI and extend **both** limits; they do not subtract N/S/D or receive duplicate personal basic-rate relief | [FA2004 s192(4)](https://www.legislation.gov.uk/ukpga/2004/12/section/192), [ITA s414](https://www.legislation.gov.uk/ukpga/2007/3/section/414) |
| Gross pension claims | Supported relief-on-claim and excess net-pay claims are Step 2 deductions. Ordinary net pay is employment-specific and already reconciled by M1 | [FA2004 s194](https://www.legislation.gov.uk/ukpga/2004/12/section/194), [s193(2), (4)–(8)](https://www.legislation.gov.uk/ukpga/2004/12/section/193), [HMRC PTM044240](https://www.gov.uk/hmrc-internal-manuals/pensions-tax-manual/ptm044240) |

No 2027/28 rate or allocation rule is applied early. Rates and sources are inspectable on the returned rules object; source checking does not introduce online calls into the calculator.

## Evidence and pension treatment

M1 owns employment, payroll-component reconciliation, pension reductions, actual forecast replacements, benefits/RSUs, taxable profits, exemptions, receipt dates, net income and ANI. This module classifies those reconciled lines with their original source IDs; it never reconstructs pay or deducts net pay/sacrifice a second time. Externally determined UK trading/property taxable profits enter N; supported gross interest enters S; dividends enter D. Explicit exemptions are omitted. Nil-rate savings/dividends remain income.

`AnnualTaxEvidence` retains its source ID, note, date and actual/forecast/unknown status. `reliefs_and_charges_absent=True` expressly declares complete annual coverage and absence of other reliefs, tax reducers and charges, including loss relief, property-finance reducers, HICBC, pension annual-allowance charges and overseas/other special treatment. False is unsupported; unknown/missing is incomplete. M1 income-category coverage confirmations are still independently required. The engine cannot establish an undeclared liability or independently establish sufficient tax for Gift Aid; qualifying M1 Gift Aid and this annual declaration remain externally confirmed facts.

Every included nonzero M1 `gross_pension` additionally needs a `GrossPensionClaim` naming that adjustment ID and either `fa2004_s194` or `fa2004_s193_6`. Its `conditions_and_unrelieved_amount_confirmed=True` attests the statutory claim entitlement/circumstances and that the **entire current linked M1 gross amount** qualifies and remains unrelieved through payroll, RAS or any other provision. For s193(6), this includes the excess/unavailable payroll-relief circumstances in s193(4); selecting the provision alone is insufficient. M1's qualifying flag also remains required. Missing confirmation blocks tax; false is unsupported. Unlinked/duplicate claims are input errors. Claims exceeding available total income are unsupported rather than generating negative taxable income. Both supported claim provisions give unrestricted Step 2 net-income deductions under the cited sections, so they may be jointly allocated with PA under s25; ordinary s193(2) net pay cannot use this route.

These declarations refer to the current call's evidence, not a durable approval. If the linked amount or claim circumstances change, the claim must be reconfirmed. Later #57 scenario orchestration must invalidate/reconfirm inherited declarations where changes could affect them. There is no new persistence or scenario orchestration in #52.

ANI remains inspectable when independent annual-tax evidence blocks tax. Unsupported residence/year/income or incomplete M1 evidence still suppresses dependent totals. Forecast M1 facts or a forecast annual declaration produce estimated tax. `confirmed` means the supplied evidence is actual and complete within this supported model; it does not claim tax-filing or payroll accuracy.

## Exact beneficial-allocation algorithm

Let reconciled gross categories be N/S/D, available deduction be qualifying Step 2 gross claims plus PA, and fixed post-deduction taxable total be T=max(0,N+S+D−deduction). Search in taxable coordinates n/s with d=T−n−s, bounded by 0≤n≤N, 0≤s≤S, 0≤d≤D. PSA is fixed by T and the extended basic/higher limits B/H, including nil-rate income.

Within each region between the following lines, exact tax is affine:

- n constant: 0, N, 5,000, B, H, B−PSA, H−PSA;
- s constant: 0, S, PSA;
- n+s constant: T, T−D, B, H, 5,000, 5,000+PSA, B−500, H−500, T−500.

Bounds create the feasible polygon. n=5,000 switches savings starting-rate capacity; below it the end of starting rate plus PSA is fixed at 5,000+PSA, and above it the nil end is n+PSA. Thus n=B−PSA/H−PSA and n+s=5,000+PSA include the savings tax/band kinks. n+s=B−500/H−500 and T−500 cover dividend nil-rate/band/exhaustion kinks. Some extra lines are redundant but harmless. Pairwise intersections of the three line families contain every region vertex; filter them for feasibility, evaluate exact liability and choose the minimum. This is bounded breakpoint minimisation, independent of income size/precision, not a penny grid or a fixed employment-first rule.

Equal liabilities select lexicographically smallest taxable (n,s,d), meaning the largest total deduction to N, then S. For each chosen aggregate deduction, assign supported Step 2 relief first in N/S/D order and PA to the remainder. Because those qualifying claims are unrestricted, this partitions the same optimal total without changing liability. Returned `allocation_candidates` retain every considered feasible taxable triple and liability so the choice can be audited.

Each income category is stacked, with starting-rate, PSA and dividend-allowance slices retained at zero rates and split across bands. Return gross categories, separate Step 2/PA allocations and unused PA, ANI and its PA calculation, band extension, both extended limits, nil-rate capacities/slices, taxable totals, exact tax, effective rate and unused basic band. The last is max(0,B−T), suitable for later scenario-derived CGT evidence; this issue does not change the M2 CGT API or its independent coverage gates.

All arithmetic is `Fraction` over validated decimal inputs. No intermediate annual tax rounding occurs. GBP display uses existing half-up pennies; each row and the total retain exact numerators/denominators and the displayed-row discrepancy. Dimensionless slice/effective rates have exact ratio fields without GBP labels. Effective rate denominator is the reconciled gross taxable income **before Step 2 deductions and PA**, already after payroll salary-sacrifice/net-pay treatment. Zero gross income returns no effective rate.

## Independent examples and verification

The [M3 contract fixtures M3-01–11 and M3-25](M3_SCENARIOS_PENSIONS_CASH.md#8-independent-worked-fixtures) are encoded in `backend/tests/test_annual_income_tax.py`, including all pension methods and no duplicate relief. Three allocation examples are particularly material:

| Inputs N/S/D | Selected PA to N/S/D | Independent tax |
| --- | --- | --- |
| £50,000 / £1,000 / £0 | £12,300 / £270 / £0 | £37,700×20% + (£730−£500)×40% = **£7,632** |
| £49,770 / £0 / £2,000 | £12,070 / £0 / £500 | £37,700×20% + (£1,500−£500)×35.75% = **£7,897.50** |
| £10,000 / £5,000 / £5,000 | £10,000 / £0 / £2,570 | N0; S£5,000 at starting rate; (£2,430−£500)×10.75% = **£207.475**, displayed **£207.48** |

The first example has multiple equal minima; the documented tie-break selects the stated allocation. A fixed N-first rule gives £7,686/£7,976.25 in the first two cases and therefore fails.

An independent reviewer reconstructed 28 additional cases using integer-rate arithmetic and **9,929,796 feasible £10 deduction splits**, without importing this module's helpers/constants. Those synthetic cases place every tax kink on the £10 lattice, making exhaustive minima a valid independent oracle for those cases. Their exact expected taxes are committed as parametrised fixtures. Separate rational cases cover non-penny amounts and Decimal contexts 2/28/50. Tests also cover whole-pound PA ceiling/taper, extended PSA thresholds, zero denominator, nil-rate band occupancy/CGT band, 5/6 April allocation, actual replacements, reconciled payroll/benefit/RSU source IDs, all pension methods, explicit claim conditions and missing/unsupported evidence. The final PR's exact-head review and canonical Docker checks provide release evidence for this issue; this note does not declare M3 complete.

Supported limitations remain the [M3 contract](M3_SCENARIOS_PENSIONS_CASH.md): no other years/jurisdictions, residence/foreign/trust complexities, loss/other relief computation, property finance reducers, additional tax charges, PAYE tax codes, NI, optimiser or cash result. Financial eligibility declarations are externally confirmed, not inferred from income level. Core calculation is local/offline with no new dependency.
