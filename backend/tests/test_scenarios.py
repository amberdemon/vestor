from dataclasses import replace
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction

import pytest

from test_ani import inputs
from test_employment import pay
from test_vest_valuation import evidence, rates, source, SECURITY
from vestor_domain.m2 import M2Inputs, VestInput, calculate_m2
from vestor_domain.primitives import InputError
from vestor_domain.scenarios import Baseline, Override, Scenario, apply_scenario
from vestor_domain.share_evidence import Sale


from test_benefits import benefit
from test_other_income import income
from test_pensions import adjustment, net_pay, sacrifice
from test_priority_matching import OPEN, buy, sell
from vestor_domain.fx import FxRate
from vestor_domain.settlement import BrokerTransfer
from vestor_domain.share_evidence import Fee, WithholdingLink


ON = date(2026, 4, 6)


def baseline():
    detail = evidence(basis_method="market_value", gross_usd=Decimal("1000"))
    detail = replace(detail, vest=replace(detail.vest, source=source("vest", "forecast")))
    vest = VestInput(**{k: v for k, v in vars(detail).items() if k != "grant"})
    return Baseline("revision-1", M2Inputs(inputs(), grants=(detail.grant,), vests=(vest,),
                                           rates=rates(status="forecast").rates))


def override(key, field, value):
    return Override(key, field, value, ON, "Synthetic scenario assumption")


def scenario(*changes, **kwargs):
    return Scenario("scenario", "revision-1", ON, tuple(changes), **kwargs)


def test_two_scenarios_keep_baseline_and_exact_independent_values():
    base = baseline()
    first = apply_scenario(base, scenario(override("vest", "fmv_usd_per_share", Decimal("12")),
        override("vest", "income_fx", Decimal("0.75")), override("vest", "basis_fx", Decimal("0.75"))))
    second = apply_scenario(base, scenario(override("vest", "fmv_usd_per_share", Decimal("8"))))
    assert calculate_m2(first.inputs).vests[0].employment_gbp == 900
    assert calculate_m2(first.inputs).vests[0].basis_gbp == 900
    assert calculate_m2(second.inputs).vests[0].employment_gbp == 640
    assert calculate_m2(base.inputs).vests[0].employment_gbp == 800
    assert first.baseline is base and second.baseline is base
    assert first.changes[0].original == Decimal("10")
    assert first.scenario.overrides[0].explanation == "Synthetic scenario assumption"
    assert first.rules.version == "uk-eng-ni-2026-27-v1"
    assert first.inputs.vests[0].gross_usd == 1200


@pytest.mark.parametrize("changes", [
    (override("absent", "fmv_usd_per_share", Decimal(12)),),
    (override("vest", "confirmed_payroll_gbp", Decimal(12)),),
    (override("vest", "fmv_usd_per_share", Decimal(12)),) * 2,
    (override("vest", "income_fx", Decimal(0)),),
])
def test_invalid_missing_incompatible_and_duplicate_overrides(changes):
    with pytest.raises(InputError):
        apply_scenario(baseline(), scenario(*changes))


def test_actual_and_replaced_forecasts_are_protected():
    base = baseline()
    forecast = base.inputs.vests[0]
    actual = replace(forecast, vest=replace(forecast.vest,
        source=replace(source("actual"), replaces_forecast_id="vest")))
    for vests, key in [((actual,), "actual"), ((forecast, actual), "vest")]:
        with pytest.raises(InputError):
            apply_scenario(replace(base, inputs=replace(base.inputs, vests=vests)),
                           scenario(override(key, "fmv_usd_per_share", Decimal(12))))


def test_payroll_and_independent_basis_remain_authoritative():
    base = baseline()
    forecast = base.inputs.vests[0]
    actual = replace(forecast, vest=replace(forecast.vest, source=source("actual")),
                     confirmed_payroll_gbp=Decimal(820), confirmed_basis_gbp=Decimal(810))
    base = replace(base, inputs=replace(base.inputs, vests=(actual, forecast)))
    applied = apply_scenario(base, scenario(override("vest", "fmv_usd_per_share", Decimal(12))))
    actual_value, forecast_value = calculate_m2(applied.inputs).vests
    assert actual_value.employment_gbp == 820 and actual_value.basis_gbp == 810
    assert forecast_value.employment_gbp == forecast_value.basis_gbp == 960


def test_shared_forecast_fx_is_cloned_for_one_event_only():
    base = baseline()
    other = replace(base.inputs.vests[0], vest=replace(base.inputs.vests[0].vest, source=source("other", "forecast")))
    base = replace(base, inputs=replace(base.inputs, vests=(*base.inputs.vests, other)))
    result = apply_scenario(base, scenario(override("vest", "income_fx", Decimal("0.75"))))
    assert [v.employment_gbp for v in calculate_m2(result.inputs).vests] == [750, 800]
    assert result.inputs.rates[:2] == base.inputs.rates


def test_actual_fx_cannot_be_overridden():
    base = baseline()
    base = replace(base, inputs=replace(base.inputs, rates=rates().rates))
    with pytest.raises(InputError):
        apply_scenario(base, scenario(override("vest", "income_fx", Decimal("0.75"))))


def test_recomputed_sale_gross_is_exact_even_under_low_decimal_precision():
    base = baseline()
    sale = Sale(source("sale", "forecast"), SECURITY, ON, Decimal("1.23"), Decimal("2.46"),
                "GBP", "voluntary", price_per_share=Decimal(2))
    base = replace(base, inputs=replace(base.inputs, sales=(sale,)))
    price = Decimal("12345678901234567890123456789.123456789")
    with localcontext() as context:
        context.prec = 4
        result = apply_scenario(base, scenario(override("sale", "price_per_share", price)))
    assert Fraction(result.inputs.sales[0].gross_amount) == Fraction("1.23") * Fraction(price)


def test_bonus_cross_year_target_buffer_and_revision_validation():
    base = baseline()
    bonus = pay("bonus", "1000", "2027-04-05", source="forecast")
    base = replace(base, inputs=replace(base.inputs, ani=replace(base.inputs.ani, bonuses=(bonus,))))
    applied = apply_scenario(base, scenario(override("bonus", "on", date(2027, 4, 6)),
                                          target_gbp=Decimal(99000), buffer_gbp=Decimal(500)))
    assert calculate_m2(applied.inputs).ani.ani_gbp == 80800
    assert applied.effective_target_gbp == 98500
    assert base.inputs.ani.bonuses[0].money.on == date(2027, 4, 5)
    with pytest.raises(InputError):
        apply_scenario(base, replace(scenario(), baseline_revision="other"))


def test_benefit_renewal_and_gross_interest_dividends_reuse_ani():
    raw = M2Inputs(inputs(benefits=(benefit(),), other_income=(
        income("interest", source="forecast"),
        income("dividend", "500", source="forecast", category="dividends"),
    )))
    base = Baseline("revision-1", raw)
    result = apply_scenario(base, scenario(
        override("annual", "taxable_gbp", Decimal(3000)),
        override("interest", "amount_gbp", Decimal(2000)),
        override("dividend", "amount_gbp", Decimal(700)),
    ))
    assert calculate_m2(result.inputs).ani.ani_gbp == 85700
    assert calculate_m2(base.inputs).ani.ani_gbp == 83900


@pytest.mark.parametrize("kind,expected", [("relief_at_source", 78000), ("gross_pension", 78400)])
def test_personal_pension_amount_and_payment_year(kind, expected):
    base = Baseline("revision-1", M2Inputs(inputs(adjustments=(
        adjustment("personal", kind, "800", source="forecast", qualifies=True),))))
    applied = apply_scenario(base, scenario(override("personal", "amount_gbp", Decimal(1600))))
    assert calculate_m2(applied.inputs).ani.ani_gbp == expected
    moved = apply_scenario(base, scenario(override("personal", "on", date(2027, 4, 6))))
    assert calculate_m2(moved.inputs).ani.ani_gbp == 80000
    assert base.inputs.ani.adjustments[0].money.amount_gbp == 800


@pytest.mark.parametrize("method", ["salary_sacrifice", "net_pay"])
def test_pension_percentage_requires_explicit_eligible_base_and_recomputes(method):
    bonus = pay("bonus", "10000", source="forecast")
    reduction = (sacrifice("pension", "bonus", amount="1000", election="2026-04-07", effective="2026-04-08")
                 if method == "salary_sacrifice" else
                 replace(net_pay("pension", "bonus", "1000", base="full_pay"), source_status="forecast"))
    base = Baseline("revision-1", M2Inputs(inputs(bonuses=(bonus,), payroll_reductions=(reduction,))))
    changes = (override("pension", "fixed_gbp", None), override("pension", "percent", Decimal(20)))
    with pytest.raises(InputError):
        apply_scenario(base, scenario(*changes))
    result = apply_scenario(base, scenario(*changes, override("pension", "base", "stated_amount"),
        override("pension", "eligible_gbp", Decimal(10000))))
    assert calculate_m2(result.inputs).ani.ani_gbp == 88000
    fixed = apply_scenario(base, scenario(override("pension", "fixed_gbp", Decimal(1500))))
    assert calculate_m2(fixed.inputs).ani.ani_gbp == 88500


@pytest.mark.parametrize("change", [dict(effective_on=ON), dict(elected_on=date(2026, 3, 1)),
                                  dict(treatment="reflected")])
def test_effective_or_reflected_sacrifice_cannot_be_revised(change):
    reduction = replace(sacrifice("pension", "bonus", amount="1000"), **change)
    base = Baseline("revision-1", M2Inputs(inputs(payroll_reductions=(reduction,))))
    with pytest.raises(InputError):
        apply_scenario(base, scenario(override("pension", "fixed_gbp", Decimal(1500))))


def sale_baseline():
    sale = replace(sell("sale", date(2027, 4, 5), 10), source=source("sale", "forecast"))
    purchase = replace(buy("later", date(2027, 4, 6), 4, 28), fees_confirmed=True)
    return Baseline("revision-1", M2Inputs(inputs(), opening_holdings=(OPEN,), purchases=(purchase,), sales=(sale,)))


def test_sale_timing_recomputes_cross_year_matching_and_coverage():
    base = sale_baseline()
    before = calculate_m2(base.inputs).share_gains.gains[0]
    assert before.disposal.tax_year_start == 2026 and before.gain_gbp == 42
    moved = apply_scenario(base, scenario(override("sale", "trade_on", date(2027, 4, 6))))
    after = calculate_m2(moved.inputs).share_gains.gains[0]
    assert after.disposal.tax_year_start == 2027 and after.gain_gbp == 42
    assert before.priority_segments[0].rule == "following_30_days"
    assert after.priority_segments[0].rule == "same_day"
    uncovered = apply_scenario(base, scenario(override("sale", "trade_on", date(2027, 5, 15))))
    result = calculate_m2(uncovered.inputs)
    assert result.share_gains.status == "incomplete"
    assert result.share_gains.gains[0].gain_gbp is None
    assert base.inputs.sales[0].trade_on == date(2027, 4, 5)


def test_sale_date_keeps_unlinked_transfer_and_moves_only_forecast_trade_fee():
    base = sale_baseline()
    transfer = BrokerTransfer(source("transfer"), "synthetic", ON, ON, Decimal(100),
                              Decimal(0), Decimal(0), Decimal(80), None)
    fee = Fee(source("fee", "forecast"), "sale", date(2027, 4, 5), Decimal(1), "GBP", category="eligible_dealing")
    base = replace(base, inputs=replace(base.inputs, transfers=(transfer,), fees=(fee,)))
    result = apply_scenario(base, scenario(override("sale", "trade_on", date(2027, 4, 6))))
    assert result.inputs.transfers == (transfer,)
    assert result.inputs.fees[0].on == date(2027, 4, 6)
    assert base.inputs.fees[0].on == date(2027, 4, 5)


def test_sale_price_quantity_fx_and_timing_are_exact_and_dated():
    base = sale_baseline()
    sale = replace(base.inputs.sales[0], currency="USD", rate_id="sale-rate")
    quote = FxRate(source("sale-rate", "forecast"), sale.trade_on, "disposal_proceeds", Decimal("0.8"), "GBP/USD")
    base = replace(base, inputs=replace(base.inputs, sales=(sale,), rates=(quote,)))
    result = apply_scenario(base, scenario(override("sale", "quantity", Decimal(5)),
        override("sale", "price_per_share", Decimal(12)), override("sale", "sale_fx", Decimal("0.75")),
        override("sale", "trade_on", date(2027, 4, 6))))
    disposal = calculate_m2(result.inputs).ledger.disposals[0]
    assert disposal.gross_gbp == 45
    assert result.inputs.rates[-1].on == date(2027, 4, 6)
    assert result.inputs.rates[0] == quote
    assert result.inputs.sales[0].gross_amount == 60


def test_bad_fx_date_and_purpose_are_rejected():
    base = baseline()
    for change in [dict(on=date(2026, 5, 1)), dict(purpose="disposal_proceeds")]:
        raw = replace(base.inputs, rates=(replace(base.inputs.rates[0], **change), *base.inputs.rates[1:]))
        with pytest.raises(InputError):
            apply_scenario(replace(base, inputs=raw), scenario(override("vest", "income_fx", Decimal("0.75"))))


@pytest.mark.parametrize("value", [Decimal(-1), Decimal("NaN"), 1.2, "12", None])
def test_invalid_financial_values_are_rejected(value):
    with pytest.raises(InputError):
        apply_scenario(baseline(), scenario(override("vest", "fmv_usd_per_share", value)))


def test_duplicate_baseline_source_ids_and_mutable_override_list_are_rejected():
    base = baseline()
    with pytest.raises(InputError):
        apply_scenario(replace(base, inputs=replace(base.inputs, vests=base.inputs.vests * 2)), scenario())
    with pytest.raises(InputError):
        Scenario("scenario", "revision-1", ON, [])


def test_exact_vest_product_retains_cent_total_without_losing_fractional_value():
    base = baseline()
    vest = replace(base.inputs.vests[0], vest=replace(base.inputs.vests[0].vest, quantity=Decimal("1.23")))
    base = replace(base, inputs=replace(base.inputs, vests=(vest,)))
    with localcontext() as context:
        context.prec = 3
        result = apply_scenario(base, scenario(override("vest", "fmv_usd_per_share", Decimal("1.23456789"))))
        calculated = calculate_m2(result.inputs)
    assert calculated.vests[0].employment_gbp == Fraction("1.23") * Fraction("1.23456789") * Fraction("0.8")
    assert result.inputs.vests[0].gross_usd == Decimal("1.52")


def test_replaced_forecast_quote_and_generated_id_collisions_are_protected():
    base = baseline()
    old = base.inputs.rates[0]
    actual = replace(old, source=replace(source("actual-quote"), replaces_forecast_id=old.source.event_id))
    raw = replace(base.inputs, rates=(*base.inputs.rates, actual))
    with pytest.raises(InputError):
        apply_scenario(replace(base, inputs=raw), scenario(override("vest", "income_fx", Decimal("0.75"))))
    other = replace(base.inputs.grants[0], source=source("scenario:scenario:vest:income_fx"))
    raw = replace(base.inputs, grants=(*base.inputs.grants, other))
    with pytest.raises(InputError):
        apply_scenario(replace(base, inputs=raw), scenario(override("vest", "income_fx", Decimal("0.75"))))


def test_sale_move_rejects_linked_actual_fee_and_withholding_evidence():
    base = sale_baseline()
    link = WithholdingLink(source("link"), "vest", "sale", date(2027, 4, 7))
    fee = Fee(source("fee"), "sale", date(2027, 4, 5), Decimal(1), "GBP", category="eligible_dealing")
    for changes in [dict(withholding_links=(link,)), dict(fees=(fee,))]:
        with pytest.raises(InputError):
            apply_scenario(replace(base, inputs=replace(base.inputs, **changes)),
                           scenario(override("sale", "trade_on", date(2027, 4, 6))))


def test_changed_scenario_clears_external_cgt_band_and_retains_original_evidence():
    from vestor_domain.annual_cgt import BandEvidence
    base = sale_baseline()
    band = BandEvidence(source("band"), unused_basic_band_gbp=Decimal(1000))
    base = replace(base, inputs=replace(base.inputs, annual=replace(base.inputs.annual, band=band)))
    result = apply_scenario(base, scenario(override("sale", "price_per_share", Decimal(12))))
    assert result.inputs.annual.band is None
    assert base.inputs.annual.band is band
    assert result.warnings[0].field == "annual.band"
    assert calculate_m2(result.inputs).ani.ani_gbp == calculate_m2(base.inputs).ani.ani_gbp


@pytest.mark.parametrize("kwargs", [dict(target_gbp=Decimal(-1)), dict(buffer_gbp=Decimal(-1)),
                                    dict(buffer_gbp=None), dict(buffer_gbp=1.0)])
def test_invalid_target_buffer(kwargs):
    with pytest.raises(InputError):
        scenario(**kwargs)


def manual_baseline(amount="800", key="manual"):
    from test_rsu import vest
    base = baseline()
    manual = vest(key, amount, ON.isoformat(), "forecast", label="Original synthetic label")
    return replace(base, inputs=replace(base.inputs,
        ani=replace(base.inputs.ani, rsu_events=(manual,)),
        vests=(replace(base.inputs.vests[0], manual_vest_id=key),)))


@pytest.mark.parametrize("field,value,expected", [
    ("fmv_usd_per_share", Decimal(12), Fraction(960)),
    ("income_fx", Decimal("0.75"), Fraction(750)),
    ("fmv_usd_per_share", Decimal("10.00001"), Fraction("800.0008")),
])
@pytest.mark.parametrize("key", ["manual", "vest"])
def test_linked_manual_forecast_is_projected_with_canonical_pennies(field, value, expected, key):
    from vestor_domain.primitives import display_gbp
    base = manual_baseline(key=key)
    assert calculate_m2(base.inputs).ani.ani_gbp == 80800
    with localcontext() as context:
        context.prec = 3
        applied = apply_scenario(base, scenario(override("vest", field, value)))
        result = calculate_m2(applied.inputs)
    assert result.ani.ani_gbp == 80000 + Fraction(display_gbp(expected))
    assert result.vests[0].employment_gbp == expected
    manual = applied.inputs.ani.rsu_events[0]
    assert manual.taxable_gbp == Fraction(display_gbp(expected))
    assert manual.money.event_id == key and manual.label == "Original synthetic label"
    assert base.inputs.ani.rsu_events[0].taxable_gbp == 800
    assert applied.baseline is base


@pytest.mark.parametrize("status,replaced", [("actual", False), ("forecast", True)])
def test_actual_or_replaced_linked_manual_evidence_is_protected(status, replaced):
    from test_rsu import vest
    base = manual_baseline()
    manual = base.inputs.ani.rsu_events[0]
    manual = replace(manual, money=replace(manual.money, source_status=status))
    records = (manual,)
    if replaced:
        records += (vest("confirmed", "820", ON.isoformat(), replaces="manual"),)
    base = replace(base, inputs=replace(base.inputs, ani=replace(base.inputs.ani, rsu_events=records)))
    with pytest.raises(InputError):
        apply_scenario(base, scenario(override("vest", "fmv_usd_per_share", Decimal(12))))
    assert base.inputs.ani.rsu_events[0].money.amount_gbp == 800


def test_noop_price_keeps_fractional_manual_canonical_penny_contract():
    base = manual_baseline("0.01")
    detail = replace(base.inputs.vests[0], gross_usd=Decimal("0.01"), vest=replace(
        base.inputs.vests[0].vest, quantity=Decimal(1), fmv_usd_per_share=Decimal("0.00625")))
    base = replace(base, inputs=replace(base.inputs, vests=(detail,)))
    before = calculate_m2(base.inputs)
    result = calculate_m2(apply_scenario(base, scenario(
        override("vest", "fmv_usd_per_share", Decimal("0.00625")))).inputs)
    assert before.ani.ani_gbp == result.ani.ani_gbp == Fraction("80000.01")
    assert before.vests[0].employment_gbp == result.vests[0].employment_gbp == Fraction("0.005")


def test_partial_benefit_actual_keeps_future_forecast_editable():
    from test_benefits import actual
    forecast = benefit()
    confirmed = actual(start="2026-04-06", end="2026-10-31", taxable_gbp=Decimal(1400))
    base = Baseline("revision-1", M2Inputs(inputs(benefits=(forecast, confirmed))))
    applied = apply_scenario(base, scenario(override("annual", "taxable_gbp", Decimal(3000))))
    assert calculate_m2(base.inputs).ani.ani_gbp == Fraction(6017080, 73)
    assert calculate_m2(applied.inputs).ani.ani_gbp == Fraction(6035800, 73)
    assert applied.inputs.ani.benefits[1] is confirmed
    fully_confirmed = replace(confirmed, dates=forecast.dates)
    base = replace(base, inputs=replace(base.inputs, ani=replace(base.inputs.ani,
        benefits=(forecast, fully_confirmed))))
    with pytest.raises(InputError):
        apply_scenario(base, scenario(override("annual", "taxable_gbp", Decimal(3000))))


def test_equal_canonical_ids_do_not_allow_unrelated_third_collision():
    base = manual_baseline(key="vest")
    assert apply_scenario(base, scenario()).inputs == base.inputs
    extra = replace(base.inputs.grants[0], source=source("vest", "forecast"))
    base = replace(base, inputs=replace(base.inputs, grants=(*base.inputs.grants, extra)))
    with pytest.raises(InputError):
        apply_scenario(base, scenario())
