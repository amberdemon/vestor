"""Supported annual 2026/27 income tax; no PAYE, NI or cash settlement.

Primary sources and exact allocation proof: docs/M3_ANNUAL_INCOME_TAX.md.
ITA2007 ss23/25/16, FA2004 ss192–194 and ITA s414, checked 28 November 2026.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from fractions import Fraction
from typing import Any, Literal, cast

from .ani import AniInputs, AniResult, _wire, calculate_ani
from .events import ResultStatus, SourceStatus, _require_text, _source_status
from .pensions import _employment_id
from .primitives import DateRange, InputError, Problem, rounded_pennies

Category = Literal["non_savings", "savings", "dividends"]
Amounts = tuple[Fraction, Fraction, Fraction]
ZERO = Fraction(0)


@dataclass(frozen=True)
class AnnualIncomeTaxRules:
    version: str = "uk-eng-ni-annual-income-tax-2026-27-v1"
    tax_year: DateRange = DateRange(date(2026, 4, 6), date(2027, 4, 5))
    verified_on: date = date(2026, 11, 28)
    basic_limit_gbp: Fraction = Fraction(37700)
    higher_limit_gbp: Fraction = Fraction(125140)
    starting_rate_limit_gbp: Fraction = Fraction(5000)
    dividend_allowance_gbp: Fraction = Fraction(500)
    ordinary_rates: Amounts = (Fraction(1, 5), Fraction(2, 5), Fraction(9, 20))
    dividend_rates: Amounts = (Fraction(1075, 10000), Fraction(3575, 10000), Fraction(3935, 10000))
    source_urls: tuple[str, ...] = (
        "https://www.gov.uk/government/publications/rates-and-allowances-income-tax/income-tax-rates-and-allowances-current-and-past",
        "https://www.legislation.gov.uk/ukpga/2026/11/part/1/crossheading/income-tax-charge-rates-and-allowances",
        "https://www.legislation.gov.uk/ukpga/2007/3/section/25",
        "https://www.legislation.gov.uk/ukpga/2007/3/section/16",
        "https://www.gov.uk/apply-tax-free-interest-on-savings/how-much-is-tax-free",
        "https://www.gov.uk/tax-on-dividends",
        "https://www.legislation.gov.uk/ukpga/2004/12/section/192",
        "https://www.legislation.gov.uk/ukpga/2004/12/section/193",
        "https://www.legislation.gov.uk/ukpga/2004/12/section/194",
        "https://www.legislation.gov.uk/ukpga/2007/3/section/414",
    )


RULES = AnnualIncomeTaxRules()


@dataclass(frozen=True)
class GrossPensionClaim:
    """Identify the unrelieved statutory Step 2 claim for an M1 gross_pension.

    Eligibility/qualifying amount remains M1 evidence. This distinguishes
    relief on claim from an already relieved payroll or RAS contribution.
    """
    adjustment_id: str
    provision: Literal["fa2004_s194", "fa2004_s193_6"]
    # Confirms the statutory entitlement/circumstances and that the full M1
    # gross amount remains qualifying and unrelieved under every other route.
    conditions_and_unrelieved_amount_confirmed: bool | None = None

    def __post_init__(self) -> None:
        _require_text(self.adjustment_id, "adjustment_id")
        if self.provision not in ("fa2004_s194", "fa2004_s193_6"):
            raise InputError("provision", "Identify supported relief on claim or excess net-pay relief.")
        if (self.conditions_and_unrelieved_amount_confirmed is not None
                and type(self.conditions_and_unrelieved_amount_confirmed) is not bool):
            raise InputError("conditions_and_unrelieved_amount_confirmed", "Confirm qualifying claim conditions and the unrelieved amount.")


@dataclass(frozen=True)
class AnnualTaxEvidence:
    source_id: str
    as_of: date
    source_status: SourceStatus
    source_note: str
    # Includes other reliefs, property finance reducers, HICBC and pension charges.
    reliefs_and_charges_absent: bool | None = None
    gross_pension_claims: tuple[GrossPensionClaim, ...] = ()

    def __post_init__(self) -> None:
        _require_text(self.source_id, "source_id")
        _require_text(self.source_note, "source_note")
        _source_status(self.source_status)
        if type(self.as_of) is not date:
            raise InputError("as_of", "Use a date-only evidence date.")
        if self.reliefs_and_charges_absent is not None and type(self.reliefs_and_charges_absent) is not bool:
            raise InputError("reliefs_and_charges_absent", "Confirm absence of additional reliefs and charges.")
        if not isinstance(self.gross_pension_claims, tuple) or any(
            not isinstance(claim, GrossPensionClaim) for claim in self.gross_pension_claims
        ):
            raise InputError("gross_pension_claims", "Supply supported gross-pension claim evidence.")
        ids = [claim.adjustment_id for claim in self.gross_pension_claims]
        if len(set(ids)) != len(ids):
            raise InputError("gross_pension_claims", "Identify each gross pension claim once.")


@dataclass(frozen=True)
class IncomeTaxSource:
    category: Category
    amount_gbp: Fraction
    source_id: str
    evidence_path: str


@dataclass(frozen=True)
class TaxSlice:
    category: Category
    treatment: str
    band: str
    stack_start_gbp: Fraction
    amount_gbp: Fraction
    rate: Fraction
    tax_gbp: Fraction


@dataclass(frozen=True)
class AllocationCandidate:
    taxable_categories_gbp: Amounts
    tax_gbp: Fraction


@dataclass(frozen=True)
class AnnualIncomeTaxResult:
    status: ResultStatus
    ani: AniResult
    evidence: AnnualTaxEvidence
    warnings: tuple[Problem, ...]
    rules: AnnualIncomeTaxRules | None = None
    income_sources: tuple[IncomeTaxSource, ...] = ()
    gross_categories_gbp: Amounts | None = None
    net_income_deduction_gbp: Fraction | None = None
    net_income_deduction_allocation_gbp: Amounts | None = None
    personal_allowance_allocation_gbp: Amounts | None = None
    unused_personal_allowance_gbp: Fraction | None = None
    band_extension_gbp: Fraction | None = None
    extended_basic_limit_gbp: Fraction | None = None
    extended_higher_limit_gbp: Fraction | None = None
    taxable_categories_gbp: Amounts | None = None
    taxable_total_gbp: Fraction | None = None
    starting_rate_capacity_gbp: Fraction | None = None
    personal_savings_allowance_gbp: Fraction | None = None
    dividend_allowance_gbp: Fraction | None = None
    slices: tuple[TaxSlice, ...] = ()
    allocation_candidates: tuple[AllocationCandidate, ...] = ()
    tax_gbp: Fraction | None = None
    effective_tax_rate: Fraction | None = None
    unused_basic_band_gbp: Fraction | None = None
    rounding_discrepancy_gbp: Fraction | None = None
    assumptions: tuple[str, ...] = (
        "Full-year UK residence, England/Northern Ireland, standard Personal Allowance; 2026/27 only.",
        "M1 taxable employment already reflects salary sacrifice/net pay once; RAS/Gift Aid extend both limits, not income deductions.",
        "Qualifying gross pension Step 2 claims and PA are allocated jointly for minimum annual liability under ITA s25(2); s25(3A) starts 2027/28.",
        "Savings/dividend nil-rate slices consume bands. Tax displays round half-up pennies only after exact calculation, not Self Assessment/PAYE rounding.",
        "Effective tax denominator is gross taxable income before Step 2 deductions and PA; withholding, NI, CGT and cash are separate.",
    )

    def to_wire(self) -> dict[str, Any]:
        return cast(dict[str, Any], _wire(self, ratio_fields=frozenset((
            "rate", "effective_tax_rate", "ordinary_rates", "dividend_rates"))))


def _tax_slices(amounts: Amounts, basic: Fraction, higher: Fraction, psa: Fraction) -> tuple[TaxSlice, ...]:
    n, s, d = amounts
    starting = min(s, max(ZERO, RULES.starting_rate_limit_gbp - n))
    savings_nil = min(s - starting, psa)
    dividend_nil = min(d, RULES.dividend_allowance_gbp)
    segments = (
        ("non_savings", "taxable", ZERO, n, RULES.ordinary_rates),
        ("savings", "starting_rate", n, n + starting, (ZERO, ZERO, ZERO)),
        ("savings", "personal_savings_allowance", n + starting, n + starting + savings_nil, (ZERO, ZERO, ZERO)),
        ("savings", "taxable", n + starting + savings_nil, n + s, RULES.ordinary_rates),
        ("dividends", "dividend_allowance", n + s, n + s + dividend_nil, (ZERO, ZERO, ZERO)),
        ("dividends", "taxable", n + s + dividend_nil, n + s + d, RULES.dividend_rates),
    )
    rows = []
    for category, treatment, start, end, rates in segments:
        for band, lower, upper, rate in zip(("basic", "higher", "additional"),
                (ZERO, basic, higher), (basic, higher, end), rates):
            left, right = max(start, lower), min(end, upper)
            if right > left:
                amount = right - left
                rows.append(TaxSlice(cast(Category, category), treatment, band, left, amount, rate, amount * rate))
    return tuple(rows)


def _allocation_candidates(gross: Amounts, deduction: Fraction, basic: Fraction,
                           higher: Fraction, psa: Fraction) -> tuple[AllocationCandidate, ...]:
    """Exact vertices of the piecewise-affine tax function on a bounded polygon.

    n=taxable non-savings, s=taxable savings, d=T-n-s. Break lines are
    n=constant, s=constant, n+s=constant. Pairwise intersections include all
    vertices, so one minimises the continuous function (no penny search).
    Starting-rate + PSA and nil-slice band edges are included explicitly.
    """
    N, S, D = gross
    total = max(ZERO, N + S + D - deduction)
    vertical = {ZERO, N, RULES.starting_rate_limit_gbp, basic, higher, basic - psa, higher - psa}
    horizontal = {ZERO, S, psa}
    diagonal = {total, total - D, basic, higher, RULES.starting_rate_limit_gbp,
                RULES.starting_rate_limit_gbp + psa,
                basic - RULES.dividend_allowance_gbp, higher - RULES.dividend_allowance_gbp,
                total - RULES.dividend_allowance_gbp}
    points = ({(n, s) for n in vertical for s in horizontal}
        | {(n, u - n) for n in vertical for u in diagonal}
        | {(u - s, s) for s in horizontal for u in diagonal})
    candidates = []
    for n, s in sorted(points):
        d = total - n - s
        if ZERO <= n <= N and ZERO <= s <= S and ZERO <= d <= D:
            amounts = n, s, d
            tax = sum((row.tax_gbp for row in _tax_slices(amounts, basic, higher, psa)), ZERO)
            candidates.append(AllocationCandidate(amounts, tax))
    return tuple(candidates)


def calculate_annual_income_tax(raw: AniInputs | AniResult, evidence: AnnualTaxEvidence) -> AnnualIncomeTaxResult:
    """Reuse reconciled M1 facts, then require independent complete annual-tax scope."""
    ani = calculate_ani(raw) if isinstance(raw, AniInputs) else raw
    warnings = list(ani.warnings)
    if evidence.source_status == "unknown" or evidence.reliefs_and_charges_absent is None:
        warnings.append(Problem("incomplete", evidence.source_id, "Confirm complete annual relief/tax-reducer/charge coverage or their absence."))
    if evidence.reliefs_and_charges_absent is False:
        warnings.append(Problem("unsupported", evidence.source_id, "Additional reliefs, tax reducers or income-tax charges need separately verified rules."))
    claims = {claim.adjustment_id for claim in evidence.gross_pension_claims}
    expected = set() if ani.pensions is None else {
        line.source.money.event_id for line in ani.pensions.adjustment_lines
        if line.source.kind == "gross_pension" and line.disposition == "included" and line.gross_gbp != 0}
    if expected - claims:
        warnings.append(Problem("incomplete", "gross_pension_claims", "Identify each qualifying gross pension's unrelieved Step 2 claim provision; do not duplicate payroll/RAS relief."))
    if claims - expected:
        warnings.append(Problem("input_error", "gross_pension_claims", "Link claims only to included, nonzero M1 gross-pension deductions."))
    for claim in evidence.gross_pension_claims:
        if claim.conditions_and_unrelieved_amount_confirmed is not True:
            warnings.append(Problem("unsupported" if claim.conditions_and_unrelieved_amount_confirmed is False else "incomplete",
                claim.adjustment_id, "Confirm statutory claim conditions and that the full qualifying M1 gross amount remains unrelieved elsewhere."))
    status = ani.status
    for blocking in ("incomplete", "unsupported", "input_error"):
        if any(w.status == blocking for w in warnings):
            status = blocking
    result = AnnualIncomeTaxResult(status, ani, evidence, tuple(warnings), RULES if ani.rules else None)
    if status not in ("confirmed", "estimated"):
        return result
    assert ani.pensions is not None and ani.other_income is not None
    assert ani.rsu is not None and ani.benefits is not None
    assert ani.personal_allowance_gbp is not None and ani.net_income_gbp is not None
    sources = []
    for pay in ani.pensions.employment_lines:
        if pay.employment.disposition == "included" and pay.taxable_gbp is not None:
            sources.append(IncomeTaxSource("non_savings", pay.taxable_gbp,
                _employment_id(pay.employment), "ani.pensions.employment_lines"))
    for vest in ani.rsu.lines:
        if vest.disposition == "included" and vest.amount_gbp is not None:
            sources.append(IncomeTaxSource("non_savings", vest.amount_gbp,
                vest.source.money.event_id, "ani.rsu.lines"))
    for benefit in ani.benefits.lines:
        if benefit.disposition == "included" and benefit.amount_gbp is not None:
            sources.append(IncomeTaxSource("non_savings", benefit.amount_gbp,
                benefit.source.period_id, "ani.benefits.lines"))
    for line in ani.other_income.lines:
        if line.disposition == "included" and line.amount_gbp is not None:
            category: Category = ("savings" if line.source.category == "interest" else
                                  "dividends" if line.source.category == "dividends" else "non_savings")
            sources.append(IncomeTaxSource(category, line.amount_gbp, line.source.money.event_id, "ani.other_income.lines"))
    gross = cast(Amounts, tuple(sum((line.amount_gbp for line in sources if line.category == category), ZERO)
                               for category in ("non_savings", "savings", "dividends")))
    gross_deduction = ani.pensions.net_income_deduction_gbp
    extension = ani.pensions.ani_deduction_gbp
    assert gross_deduction is not None and extension is not None
    if ani.net_income_gbp < 0:
        return replace(result, status="unsupported", warnings=result.warnings + (
            Problem("unsupported", "gross_pension_claims", "Step 2 deduction exceeds available income; excess relief is outside supported annual tax."),))
    basic, higher = RULES.basic_limit_gbp + extension, RULES.higher_limit_gbp + extension
    taxable_total = max(ZERO, ani.net_income_gbp - ani.personal_allowance_gbp)
    psa = Fraction(1000 if taxable_total <= basic else 500 if taxable_total <= higher else 0)
    candidates = _allocation_candidates(gross, gross_deduction + ani.personal_allowance_gbp, basic, higher, psa)
    best = min(candidates, key=lambda candidate: (candidate.tax_gbp, candidate.taxable_categories_gbp))
    amounts = best.taxable_categories_gbp
    # Divide the jointly optimal reduction into Step 2 then PA. Category order
    # here only selects between equivalent partitions of the same deduction.
    available_gross = gross_deduction
    deduction_allocation = []
    allowance_allocation = []
    for original, taxable in zip(gross, amounts):
        used = min(original - taxable, available_gross)
        available_gross -= used
        deduction_allocation.append(used)
        allowance_allocation.append(original - taxable - used)
    slices = _tax_slices(amounts, basic, higher, psa)
    status = "estimated" if ani.status == "estimated" or evidence.source_status == "forecast" else "confirmed"
    return replace(result, status=status, income_sources=tuple(sources), gross_categories_gbp=gross,
        net_income_deduction_gbp=gross_deduction,
        net_income_deduction_allocation_gbp=cast(Amounts, tuple(deduction_allocation)),
        personal_allowance_allocation_gbp=cast(Amounts, tuple(allowance_allocation)),
        unused_personal_allowance_gbp=ani.personal_allowance_gbp - sum(allowance_allocation, ZERO),
        band_extension_gbp=extension, extended_basic_limit_gbp=basic, extended_higher_limit_gbp=higher,
        taxable_categories_gbp=amounts, taxable_total_gbp=taxable_total,
        starting_rate_capacity_gbp=max(ZERO, RULES.starting_rate_limit_gbp - amounts[0]),
        personal_savings_allowance_gbp=psa, dividend_allowance_gbp=RULES.dividend_allowance_gbp,
        slices=slices, allocation_candidates=candidates, tax_gbp=best.tax_gbp,
        effective_tax_rate=best.tax_gbp / sum(gross) if sum(gross) else None,
        unused_basic_band_gbp=max(ZERO, basic - taxable_total),
        rounding_discrepancy_gbp=Fraction(rounded_pennies(best.tax_gbp)
            - sum(rounded_pennies(row.tax_gbp) for row in slices), 100))
