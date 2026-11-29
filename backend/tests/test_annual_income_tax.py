"""Independent synthetic 2026/27 M3 annual-tax examples (contract M3-01–11/25)."""
from dataclasses import replace
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction

import pytest

from test_ani import inputs
from test_benefits import benefit
from test_employment import pay, payroll
from test_other_income import income
from test_pensions import adjustment, net_pay, sacrifice
from test_rsu import vest
from vestor_domain.ani import calculate_ani
from vestor_domain.employment import PayrollComponent
from vestor_domain.annual_income_tax import AnnualTaxEvidence, GrossPensionClaim, calculate_annual_income_tax
from vestor_domain.primitives import InputError


def evidence(**kwargs):
    return AnnualTaxEvidence(**(dict(source_id="annual-tax-scope", as_of=date(2026, 11, 28),
        source_status="actual", source_note="Synthetic complete annual tax declaration",
        reliefs_and_charges_absent=True) | kwargs))


def calculate(n, s="0", d="0", **kwargs):
    return calculate_annual_income_tax(inputs(n, other_income=(income(amount=s),
        income("dividends", d, category="dividends")), **kwargs), evidence())


@pytest.mark.parametrize("n,s,d,tax", [
    ("105000", "0", "0", "30432"), ("99500", "0", "0", "27232"),
    ("80000", "0", "0", "19432"), ("79000", "0", "0", "19032"),
    ("110000", "0", "0", "33432"), ("150000", "0", "0", "53703"),
    ("125140", "0", "0", "42516"), ("15000", "5000", "0", "772"),
    ("50000", "1000", "0", "7632"), ("49770", "0", "2000", "7897.50"),
    ("10000", "5000", "5000", "207.475"), ("0", "0", "0", "0"),
])
def test_independent_contract_examples(n, s, d, tax):
    result = calculate(n, s, d)
    assert result.status == ("confirmed" if n == "0" else "estimated")
    assert result.tax_gbp == Fraction(tax)
    assert sum(row.tax_gbp for row in result.slices) == result.tax_gbp
    assert sum(row.amount_gbp for row in result.slices) == result.taxable_total_gbp


@pytest.mark.parametrize("n,s,d,allocation", [
    ("50000", "1000", "0", (12300, 270, 0)),
    ("49770", "0", "2000", (12070, 0, 500)),
    ("10000", "5000", "5000", (10000, 0, 2570)),
])
def test_most_beneficial_pa_allocation(n, s, d, allocation):
    result = calculate(n, s, d)
    assert result.personal_allowance_allocation_gbp == allocation
    assert result.tax_gbp == min(candidate.tax_gbp for candidate in result.allocation_candidates)


@pytest.mark.parametrize("n,net,expected", [("80000", "800", 19232), ("110000", "8000", 29432)])
def test_ras_extends_bands_without_subtracting_income(n, net, expected):
    result = calculate(n, adjustments=(adjustment("ras", "relief_at_source", net, qualifies=True),))
    assert result.tax_gbp == expected
    assert result.band_extension_gbp == Fraction(net) * 5 / 4
    assert result.gross_categories_gbp == (Fraction(n), 0, 0)


def test_m3_25_nil_slices_preserve_cgt_band_occupancy():
    result = calculate("40000", "1000", "500")
    assert result.taxable_total_gbp == 28930
    assert result.unused_basic_band_gbp == 8770
    candidate = calculate("40000", "1000", "500", adjustments=(
        adjustment("ras", "relief_at_source", "800", qualifies=True),))
    assert candidate.taxable_total_gbp == 28930
    assert candidate.unused_basic_band_gbp == 9770


def test_tax_coverage_blocks_tax_but_retains_known_ani():
    raw = inputs("105000")
    for confirmed, status in [(None, "incomplete"), (False, "unsupported")]:
        result = calculate_annual_income_tax(raw, evidence(reliefs_and_charges_absent=confirmed))
        assert result.status == status
        assert result.ani.ani_gbp == 105000
        assert result.tax_gbp is result.taxable_total_gbp is None


def test_explicit_unsupported_tax_case_wins_over_unknown_source_status():
    result = calculate_annual_income_tax(inputs("105000"), evidence(
        source_status="unknown", reliefs_and_charges_absent=False))
    assert result.status == "unsupported"
    assert {warning.status for warning in result.warnings} == {"incomplete", "unsupported"}
    assert result.ani.ani_gbp == 105000
    assert result.tax_gbp is None


def test_fractional_taper_and_rounding_are_context_independent():
    with localcontext() as context:
        context.prec = 2
        assert calculate("100000.01").ani.personal_allowance_gbp == 12570
        assert calculate("100002.01").ani.personal_allowance_gbp == 12569
        result = calculate("10000", "5000", "5000")
        assert result.to_wire()["tax_gbp"]["display_gbp"] == "207.48"


def test_ani_reuse_and_zero_effective_rate_denominator():
    raw = inputs("80000")
    assert calculate_annual_income_tax(calculate_ani(raw), evidence()).tax_gbp == 19432
    assert calculate("0").effective_tax_rate is None
    assert calculate("80000").effective_tax_rate == Fraction(19432, 80000)


@pytest.mark.parametrize("confirmed,status,tax", [(None, "incomplete", None),
    (False, "unsupported", None), (True, "estimated", 19032)])
@pytest.mark.parametrize("provision", ["fa2004_s194", "fa2004_s193_6"])
def test_gross_pension_requires_claim_conditions_and_unrelieved_amount(confirmed, status, tax, provision):
    raw = inputs("80000", adjustments=(adjustment("gross", "gross_pension", "1000", qualifies=True),))
    scope = evidence(gross_pension_claims=(GrossPensionClaim("gross", provision, confirmed),))
    result = calculate_annual_income_tax(raw, scope)
    assert result.ani.ani_gbp == 79000
    assert result.status == status
    assert result.tax_gbp == tax
    if tax is not None:
        assert result.band_extension_gbp == 0
        assert result.net_income_deduction_allocation_gbp == (1000, 0, 0)


def test_gross_claim_cannot_silently_duplicate_payroll_relief():
    raw = inputs("80000", adjustments=(adjustment("gross", "gross_pension", "1000", qualifies=True),))
    result = calculate_annual_income_tax(raw, evidence())
    assert result.tax_gbp is None
    assert result.ani.ani_gbp == 79000
    bad = evidence(gross_pension_claims=(GrossPensionClaim("unlinked", "fa2004_s194", True),))
    assert calculate_annual_income_tax(raw, bad).status == "input_error"


def test_joint_step2_and_pa_allocation_preserves_low_rate_savings():
    raw = inputs("10000", other_income=(income(amount="5000"), income("dividends", "6000", category="dividends")),
        adjustments=(adjustment("gross", "gross_pension", "1000", qualifies=True),))
    result = calculate_annual_income_tax(raw, evidence(gross_pension_claims=(GrossPensionClaim("gross", "fa2004_s194", True),)))
    assert result.tax_gbp == Fraction("207.475")
    assert result.taxable_categories_gbp == (0, 5000, 2430)
    assert result.net_income_deduction_allocation_gbp == (1000, 0, 0)
    assert result.personal_allowance_allocation_gbp == (9000, 0, 3570)


@pytest.mark.parametrize("method,expected", [("salary_sacrifice", 19032), ("net_pay", 19032),
                                           ("relief_at_source", 19232), ("gift_aid", 19232), ("employer", 19432)])
def test_pension_and_gift_aid_methods_are_not_double_relieved(method, expected):
    raw = replace(inputs(), salary_periods=(), salary_payments=(payroll(pay("pay", "80000"),
        "2026-04-06", "2027-04-05"),))
    if method == "salary_sacrifice":
        raw = replace(raw, payroll_reductions=(sacrifice("sac", "pay", amount="1000"),))
    elif method == "net_pay":
        raw = replace(raw, payroll_reductions=(net_pay("net", "pay", "1000", base="full_pay"),))
    else:
        raw = replace(raw, adjustments=(adjustment("adjust", method,
            "800" if method != "employer" else "1000", qualifies=True),))
    result = calculate_annual_income_tax(raw, evidence())
    assert result.tax_gbp == expected
    assert result.band_extension_gbp == (1000 if method in ("relief_at_source", "gift_aid") else 0)


def test_reflected_net_pay_is_already_in_income_and_ras_actual_replaces_forecast():
    raw = replace(inputs(), salary_periods=(), salary_payments=(payroll(
        pay("pay", "79000", basis="after_reductions"), "2026-04-06", "2027-04-05"),),
        payroll_reductions=(net_pay("net", "pay", "1000", treatment="reflected"),), adjustments=(
            adjustment("forecast", "relief_at_source", "800", qualifies=True, source="forecast"),
            adjustment("actual", "relief_at_source", "400", qualifies=True, replaces="forecast")))
    result = calculate_annual_income_tax(raw, evidence())
    assert result.gross_categories_gbp == (79000, 0, 0)
    assert result.band_extension_gbp == 500
    assert result.tax_gbp == 18932
    assert result.status == "confirmed"


@pytest.mark.parametrize("n,extension,psa", [("50270", "0", 1000), ("50270.01", "0", 500),
    ("51270", "800", 1000), ("51270.01", "800", 500),
    ("126140", "800", 500), ("126140.01", "800", 0)])
def test_psa_transitions_use_exact_extended_limits(n, extension, psa):
    adjustments = () if extension == "0" else (adjustment("ras", "relief_at_source", extension, qualifies=True),)
    result = calculate(n, adjustments=adjustments)
    assert result.personal_savings_allowance_gbp == psa


@pytest.mark.parametrize("raw,status", [
    (replace(inputs(), jurisdiction="scotland"), "unsupported"),
    (replace(inputs(), jurisdiction="wales"), "unsupported"),
    (replace(inputs(), jurisdiction="northern_ireland"), "estimated"),
    (replace(inputs(), standard_treatment=False), "unsupported"),
    (replace(inputs(), start_year=2027), "unsupported"),
    (replace(inputs(), other_income_coverage_confirmed=False), "incomplete"),
    (replace(inputs(), benefit_coverage_confirmed=False), "incomplete"),
    (replace(inputs(), other_income=(income(amount=None),)), "incomplete"),
    (replace(inputs(), other_income=(income(category="other"),)), "unsupported"),
])
def test_annual_tax_inherits_material_m1_gates(raw, status):
    result = calculate_annual_income_tax(raw, evidence())
    assert result.status == status
    if status not in ("confirmed", "estimated"):
        assert result.tax_gbp is result.effective_tax_rate is result.unused_basic_band_gbp is None


def test_tax_year_dates_and_explicit_exemption():
    raw = inputs("40000", other_income=(income("last", "1000", on="2027-04-05"),
        income("next", "9000", on="2027-04-06"),
        income("isa", "99999", treatment="exempt", exemption_reason="ISA")), adjustments=(
            adjustment("ras", "relief_at_source", "800", on="2027-04-05", qualifies=True),
            adjustment("next-ras", "relief_at_source", "8000", on="2027-04-06", qualifies=True)))
    result = calculate_annual_income_tax(raw, evidence())
    assert result.gross_categories_gbp == (40000, 1000, 0)
    assert result.band_extension_gbp == 1000
    assert result.tax_gbp == 5486
    assert result.rules.tax_year.start == date(2026, 4, 6)
    assert result.rules.tax_year.end == date(2027, 4, 5)
    assert {source.source_id for source in result.income_sources}.isdisjoint({"isa", "next"})


def test_declared_unsupported_annual_reliefs_preserve_profit_ani():
    raw = inputs("40000", other_income=(income("rent", "10000", category="uk_property",
        basis="tax_year", assessment_year=2026), income("trade", "5000", category="uk_trading",
        basis="tax_year", assessment_year=2026)))
    assert calculate_annual_income_tax(raw, evidence()).tax_gbp == 9432
    result = calculate_annual_income_tax(raw, evidence(reliefs_and_charges_absent=False))
    assert result.ani.ani_gbp == 55000
    assert result.tax_gbp is None


@pytest.mark.parametrize("change", [{"reliefs_and_charges_absent": 1}, {"as_of": "2026-11-28"},
    {"gross_pension_claims": [GrossPensionClaim("gross", "fa2004_s194", True)]},
    {"gross_pension_claims": (GrossPensionClaim("gross", "fa2004_s194", True),) * 2}])
def test_tax_evidence_rejects_invalid_runtime_data(change):
    with pytest.raises(InputError):
        evidence(**change)


def test_claim_conditions_reject_non_boolean_data():
    with pytest.raises(InputError):
        GrossPensionClaim("gross", "fa2004_s194", "yes")


@pytest.mark.parametrize("n,pa", [("99999", 12570), ("100000", 12570), ("100000.01", 12570),
    ("100002", 12569), ("100002.01", 12569), ("125139.99", 1), ("125140", 0)])
def test_allowance_uses_unrounded_ani_and_statutory_whole_pound_ceiling(n, pa):
    result = calculate(n)
    assert result.ani.personal_allowance_gbp == pa
    assert sum(result.personal_allowance_allocation_gbp) == pa


def test_excess_step2_deduction_blocks_tax_and_uses_no_negative_income():
    raw = inputs("500", adjustments=(adjustment("gross", "gross_pension", "1000", qualifies=True),))
    result = calculate_annual_income_tax(raw, evidence(gross_pension_claims=(
        GrossPensionClaim("gross", "fa2004_s194", True),)))
    assert result.status == "unsupported"
    assert result.ani.net_income_gbp == -500
    assert result.tax_gbp is None


def test_forecast_scope_never_produces_confirmed_tax():
    raw = replace(inputs(), salary_periods=(), salary_payments=(payroll(pay("pay", "80000"),
        "2026-04-06", "2027-04-05"),))
    assert calculate_annual_income_tax(raw, evidence()).status == "confirmed"
    assert calculate_annual_income_tax(raw, evidence(source_status="forecast")).status == "estimated"


def test_wire_distinguishes_money_and_dimensionless_rates():
    wire = calculate("80000").to_wire()
    assert wire["tax_gbp"]["display_gbp"] == "19432.00"
    assert wire["effective_tax_rate"] == {"numerator": "2429", "denominator": "10000"}
    assert wire["slices"][0]["rate"] == {"numerator": "1", "denominator": "5"}
    assert wire["rules"]["dividend_rates"][0] == {"numerator": "43", "denominator": "400"}


def test_classification_reuses_source_linked_payroll_rsu_and_benefit_reconciliation():
    raw = replace(inputs(), salary_periods=(), salary_payments=(payroll(
        pay("pay", "100000", basis="after_reductions"), "2026-04-06", "2027-04-05",
        components=(PayrollComponent("bonus", "bonus", Decimal("10000")),
                    PayrollComponent("vest", "rsu", Decimal("8000")),
                    PayrollComponent("medical", "benefit", Decimal("2000")))),),
        bonuses=(pay("bonus", "10000", basis="after_reductions"),),
        benefits=(benefit("medical", basis="payrolled", taxable_gbp=Decimal("2000"),
            source_status="actual", included_in_payroll=True, payroll_ids=("pay",)),),
        rsu_events=(vest("vest", "8000", included_in_payroll=True, payroll_ids=("pay",)),),
        payroll_reductions=(net_pay("net", "pay", "1000", treatment="reflected"),))
    result = calculate_annual_income_tax(raw, evidence())
    assert result.tax_gbp == 27432
    assert result.gross_categories_gbp == (100000, 0, 0)
    assert {row.source_id: row.amount_gbp for row in result.income_sources} == {
        "pay": 80000, "bonus": 10000, "vest": 8000, "medical": 2000}


# Independent integer oracle: 9,929,796 exhaustive feasible £10 allocations.
# Every kink is on that grid for these inputs; see rule note for methodology.
@pytest.mark.parametrize("n,s,d,extension,gross,tax", [
    ("50000", "1000", "0", "0", "0", "7632"),
    ("49770", "0", "2000", "0", "0", "15795/2"),
    ("10000", "5000", "5000", "0", "0", "8299/40"),
    ("0", "25000", "25000", "0", "0", "15679/4"),
    ("1000", "20000", "30000", "0", "0", "15759/4"),
    ("10000", "6000", "35000", "0", "0", "146749/40"),
    ("15000", "5000", "0", "0", "0", "772"),
    ("12570", "6000", "35000", "0", "0", "18535/4"),
    ("20000", "20000", "10000", "0", "0", "25229/4"),
    ("30000", "10000", "20000", "0", "0", "39659/4"),
    ("37700", "10000", "10000", "0", "0", "39219/4"),
    ("37700", "40000", "20000", "0", "0", "101133/4"),
    ("90000", "10000", "10000", "0", "0", "130513/4"),
    ("50000", "50000", "10000", "0", "0", "130513/4"),
    ("10000", "90000", "10000", "0", "0", "128857/4"),
    ("10000", "10000", "90000", "0", "0", "110703/4"),
    ("50000", "50000", "50000", "0", "0", "5105121/100"),
    ("50000", "1000", "0", "1000", "0", "7486"),
    ("49770", "0", "2000", "1000", "0", "30905/4"),
    ("10000", "5000", "5000", "1000", "0", "8299/40"),
    ("50000", "25000", "25000", "10000", "0", "95963/4"),
    ("100000", "20000", "20000", "40000", "0", "136813/4"),
    ("20000", "40000", "80000", "40000", "0", "121459/4"),
    ("50000", "1000", "0", "0", "1000", "7286"),
    ("49770", "0", "2000", "0", "1000", "30105/4"),
    ("10000", "5000", "5000", "0", "1000", "3999/40"),
    ("40000", "10000", "5000", "1000", "2000", "31609/4"),
    ("100000", "10000", "10000", "10000", "10000", "114513/4"),
])
def test_independently_exhausted_allocation_cases(n, s, d, extension, gross, tax):
    adjustments = []
    claims = ()
    if extension != "0":
        adjustments.append(adjustment("ras", "relief_at_source", str(Decimal(extension) * Decimal("0.8")), qualifies=True))
    if gross != "0":
        adjustments.append(adjustment("gross", "gross_pension", gross, qualifies=True))
        claims = (GrossPensionClaim("gross", "fa2004_s194", True),)
    raw = inputs(n, other_income=(income(amount=s), income("dividends", d, category="dividends")),
        adjustments=tuple(adjustments))
    result = calculate_annual_income_tax(raw, evidence(gross_pension_claims=claims))
    assert result.tax_gbp == Fraction(tax)
    assert sum(result.taxable_categories_gbp) == result.taxable_total_gbp
    assert sum(result.personal_allowance_allocation_gbp) + result.unused_personal_allowance_gbp == result.ani.personal_allowance_gbp
    assert sum(result.net_income_deduction_allocation_gbp) == Fraction(gross)
