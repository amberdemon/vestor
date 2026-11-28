"""Transient forecast overlays. Financial interpretation stays in the M1/M2 domains.

The M3 contract section 2 governs these assumptions; no new tax rule is added.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Any

from .ani import calculate_ani
from .events import _require_text
from .fx import FxPurpose, FxRate, FxRates
from .m2 import M2Inputs
from .primitives import InputError, Problem, display_gbp, validate_gbp
from .share_evidence import ShareSource, _date, _decimal
from .tax_year import TaxRules, select_tax_rules
from .vest_valuation import value_vest

Value = Decimal | date | str | None


@dataclass(frozen=True)
class Baseline:
    revision: str
    inputs: M2Inputs

    def __post_init__(self) -> None:
        _require_text(self.revision, "baseline_revision")


@dataclass(frozen=True)
class Override:
    source_id: str
    field: str
    value: Value
    assumed_on: date
    explanation: str
    status: str = "forecast"

    def __post_init__(self) -> None:
        _require_text(self.source_id, "source_id")
        _require_text(self.field, "field")
        _require_text(self.explanation, "explanation")
        if type(self.assumed_on) is not date or self.status != "forecast":
            raise InputError("override", "Date and label each override as a forecast assumption.")


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    baseline_revision: str
    as_of: date
    overrides: tuple[Override, ...] = ()
    target_gbp: Decimal | None = None
    buffer_gbp: Decimal = Decimal(0)

    def __post_init__(self) -> None:
        _require_text(self.scenario_id, "scenario_id")
        _require_text(self.baseline_revision, "baseline_revision")
        if type(self.as_of) is not date:
            raise InputError("as_of", "Supply a date-only as-of date.")
        if not isinstance(self.overrides, tuple) or any(not isinstance(item, Override) for item in self.overrides):
            raise InputError("overrides", "Supply an immutable tuple of named forecast overrides.")
        validate_gbp(self.target_gbp, field="target_gbp")
        validate_gbp(self.buffer_gbp, field="buffer_gbp")
        if self.buffer_gbp is None:
            raise InputError("buffer_gbp", "Supply an explicit nonnegative buffer.")


@dataclass(frozen=True)
class Change:
    override: Override
    original: Value


@dataclass(frozen=True)
class AppliedScenario:
    baseline: Baseline
    scenario: Scenario
    inputs: M2Inputs
    changes: tuple[Change, ...]
    rules: TaxRules | None
    effective_target_gbp: Fraction | None
    warnings: tuple[Problem, ...]


def _product(a: Decimal | None, b: Decimal | None) -> Decimal:
    """Multiply finite Decimal coefficients without the ambient Decimal context."""
    if a is None or b is None:
        raise InputError("gross_amount", "A price/quantity change requires both price and quantity.")
    _decimal(a, "price")
    _decimal(b, "quantity")
    aa, bb = a.as_tuple(), b.as_tuple()
    coefficient = int(''.join(map(str, aa.digits))) * int(''.join(map(str, bb.digits)))
    return Decimal((0, tuple(map(int, str(coefficient))), int(aa.exponent) + int(bb.exponent)))


def _records(raw: M2Inputs) -> tuple[dict[str, tuple[str, Any, str]], set[str]]:
    """Index only editable records; reject collisions with all other source IDs too."""
    index: dict[str, tuple[str, Any, str]] = {}
    seen: set[str] = set()
    owners: dict[str, int] = {}
    duplicated: set[str] = set()
    canonical_pairs = {}
    for detail in raw.vests:
        key = detail.vest.source.event_id
        linked = [item for item in raw.ani.rsu_events if item.money.event_id == key]
        if detail.manual_vest_id == key and len(linked) == 1:
            canonical_pairs[key] = {id(detail.vest.source), id(linked[0].money)}

    def visit(value: Any) -> None:
        if not is_dataclass(value):
            if isinstance(value, tuple):
                for item in value:
                    visit(item)
            return
        for field in fields(value):
            item = getattr(value, field.name)
            if field.name in ("event_id", "period_id", "reduction_id"):
                if item in seen:
                    if item in duplicated or {owners[item], id(value)} != canonical_pairs.get(item):
                        raise InputError("source_id", "Each source identifier must be unique except an explicitly linked canonical vest.")
                    duplicated.add(item)
                else:
                    owners[item] = id(value)
                seen.add(item)
            else:
                visit(item)
    visit(raw)
    for group in ("vests", "sales"):
        for record in getattr(raw, group):
            event = record.vest if group == "vests" else record
            index[event.source.event_id] = group, record, event.source.source_status
    for group in ("bonuses", "benefits", "other_income", "payroll_reductions", "adjustments"):
        for record in getattr(raw.ani, group):
            evidence = getattr(record, "money", record)
            key = getattr(evidence, "event_id", None) or getattr(record, "period_id", None) or record.reduction_id
            index[key] = group, record, evidence.source_status
    return index, seen


def _replaced(raw: M2Inputs) -> set[str]:
    replaced: set[str] = set()

    def visit(value: Any) -> None:
        if is_dataclass(value):
            for field in fields(value):
                item = getattr(value, field.name)
                if field.name.startswith("replaces_") and item is not None:
                    replaced.update(item if isinstance(item, tuple) else (item,))
                else:
                    visit(item)
        elif isinstance(value, tuple):
            for item in value:
                visit(item)
    visit(raw)
    return replaced


_ALLOWED = {
    "vests": {"fmv_usd_per_share", "income_fx", "basis_fx"},
    "sales": {"price_per_share", "quantity", "trade_on", "settlement_on", "sale_fx"},
    "bonuses": {"amount_gbp", "on"},
    "benefits": {"taxable_gbp"},
    "other_income": {"amount_gbp", "on"},
    "adjustments": {"amount_gbp", "on"},
    "payroll_reductions": {"fixed_gbp", "percent", "base", "eligible_gbp"},
}


def apply_scenario(baseline: Baseline, scenario: Scenario) -> AppliedScenario:
    """Project active forecasts, preserving originals and all explicit assumptions.

    Use calculate_m2(result.inputs) to recompute ANI, FX, disposal dates and full
    matching/coverage. This function never fabricates coverage, payroll or basis.
    """
    if scenario.baseline_revision != baseline.revision:
        raise InputError("baseline_revision", "Apply assumptions to their named baseline revision.")
    raw = baseline.inputs
    index, existing_ids = _records(raw)
    replaced = _replaced(raw)
    rates = FxRates(raw.rates)
    replaced_rates = {r.source.replaces_forecast_id for r in raw.rates if r.source.replaces_forecast_id}

    def forecast_quote(rate_id: str | None, on: date | None, purpose: FxPurpose) -> FxRate:
        quote = next((r for r in rates.rates if r.source.event_id == rate_id), None)
        if (quote is None or quote.source.source_status != "forecast" or rate_id in replaced_rates
                or on is None or quote.on != on or quote.purpose != purpose):
            raise InputError("fx", "Use an unreplaced forecast quote for this event date and purpose.")
        return quote
    changes: list[Change] = []
    grouped: dict[str, dict[str, Value]] = defaultdict(dict)
    for override in scenario.overrides:
        if override.assumed_on > scenario.as_of:
            raise InputError("assumed_on", "The assumption cannot postdate the scenario as-of date.")
        key, field = override.source_id, override.field
        if key not in index:
            raise InputError("source_id", "Target an active, supplied forecast source.")
        group, record, status = index[key]
        if key in replaced:
            # Benefit replacements apply to covered days, unlike whole-event replacements.
            resolved = calculate_ani(raw.ani).benefits if group == "benefits" else None
            if resolved is None or not any(line.source.period_id == key and line.covered is not None
                    and line.disposition != "replaced" for line in resolved.lines):
                raise InputError("source_id", "Target an active, supplied forecast source.")
        if status != "forecast" or field not in _ALLOWED[group] or field in grouped[key]:
            raise InputError("override", "Use one compatible override per forecast field.")
        if group == "other_income" and record.category not in ("interest", "dividends"):
            raise InputError("category", "Only interest and dividend assumptions are supported.")
        if group == "adjustments" and record.kind not in ("relief_at_source", "gross_pension"):
            raise InputError("kind", "Only personal pension assumptions are supported.")
        event = record.vest if group == "vests" else getattr(record, "money", record)
        if field.endswith("_fx"):
            rate_field = {"income_fx": "income_rate_id", "basis_fx": "basis_rate_id", "sale_fx": "rate_id"}[field]
            rate_id = getattr(event, rate_field)
            on = event.charge_on if field == "income_fx" else event.acquired_on if field == "basis_fx" else event.trade_on
            purpose: FxPurpose = {"income_fx": "vest_income", "basis_fx": "acquisition_basis", "sale_fx": "disposal_proceeds"}[field]  # type: ignore[assignment]
            quote = forecast_quote(rate_id, on, purpose)
            original = quote.gbp_per_usd
            _decimal(override.value, field, positive=True)  # type: ignore[arg-type]
            if override.value is None:
                raise InputError("fx", "Supply a positive forecast FX rate.")
        else:
            original = getattr(event, field)
            if field in ("on", "trade_on", "settlement_on"):
                _date(override.value, field)
                if override.value is None:
                    raise InputError(field, "Supply a date for a timing assumption.")
            elif field != "base":
                _decimal(override.value, field)  # type: ignore[arg-type]
                if override.value is None and field not in ("fixed_gbp", "percent", "eligible_gbp"):
                    raise InputError(field, "Supply an explicit forecast amount.")
        changes.append(Change(override, original))
        grouped[key][field] = override.value

    projected: dict[int, Any] = {}
    new_rates: list[FxRate] = []
    fees = list(raw.fees)

    def clone_rate(rate_id: str | None, old_on: date | None, on: date | None,
                   value: Value, key: str, field: str, purpose: FxPurpose) -> str:
        quote = forecast_quote(rate_id, old_on, purpose)
        new_id = f"scenario:{scenario.scenario_id}:{key}:{field}"
        if new_id in existing_ids:
            raise InputError("rate_id", "The generated scenario FX identity conflicts with source evidence.")
        existing_ids.add(new_id)
        new_rates.append(replace(quote, source=ShareSource(new_id, "forecast", f"Scenario {scenario.scenario_id}: {key} {field}"),
                                 on=on, gbp_per_usd=quote.gbp_per_usd if value is None else value))  # type: ignore[arg-type]
        return new_id

    for key, values in grouped.items():
        group, record, _ = index[key]
        values = dict(values)
        if group == "vests":
            event = record.vest
            if "income_fx" in values:
                values["income_rate_id"] = clone_rate(event.income_rate_id, event.charge_on, event.charge_on, values.pop("income_fx"), key, "income_fx", "vest_income")
            if "basis_fx" in values:
                values["basis_rate_id"] = clone_rate(event.basis_rate_id, event.acquired_on, event.acquired_on, values.pop("basis_fx"), key, "basis_fx", "acquisition_basis")
            event = replace(event, **values)
            record = replace(record, vest=event,
                # The reported total is cents; M2 still values the unrounded price × quantity.
                gross_usd=Decimal(display_gbp(Fraction(_product(event.quantity, event.fmv_usd_per_share))))
                if "fmv_usd_per_share" in values else record.gross_usd)
        elif group == "sales":
            old_date = record.trade_on
            on = values.get("trade_on", old_date)
            moved = on != old_date
            if "sale_fx" in values or (moved and record.currency == "USD"):
                if record.currency != "USD":
                    raise InputError("sale_fx", "Only USD proceeds require USD-to-GBP FX.")
                values["rate_id"] = clone_rate(record.rate_id, old_date, on, values.pop("sale_fx", None), key, "sale_fx", "disposal_proceeds")
            if moved:
                if any(link.sale_id == key for link in raw.withholding_links):
                    raise InputError("trade_on", "Reconcile linked withholding and cash evidence before moving this sale.")
                for i, fee in enumerate(fees):
                    if fee.transaction_id != key:
                        continue
                    if fee.source.source_status != "forecast" or fee.on != old_date or fee.source.event_id in replaced:
                        raise InputError("trade_on", "Reconcile incompatible or actual linked fee evidence before moving this sale.")
                    rate_id = fee.rate_id if fee.currency == "GBP" else clone_rate(fee.rate_id, old_date, on, None, fee.source.event_id, "fee_fx", "disposal_fee")
                    fees[i] = replace(fee, on=on, rate_id=rate_id)
            record = replace(record, **values)
            if "quantity" in values or "price_per_share" in values:
                record = replace(record, gross_amount=_product(record.quantity, record.price_per_share))
        elif group in ("bonuses", "other_income", "adjustments"):
            record = replace(record, money=replace(record.money, **values))
        else:
            if group == "payroll_reductions":
                if record.treatment != "apply":
                    raise InputError("treatment", "Cannot revise already reflected payroll deductions.")
                if record.method == "salary_sacrifice" and (
                    record.effective_on is None or record.effective_on <= scenario.as_of
                    or record.elected_on is None or record.elected_on < scenario.as_of
                ):
                    raise InputError("effective_on", "Do not revise an effective or retrospective sacrifice election.")
            record = replace(record, **values)
            if group == "payroll_reductions" and record.percent is not None and (
                record.base != "stated_amount" or record.eligible_gbp is None
            ):
                raise InputError("eligible_gbp", "A scenario percentage requires an explicit eligible compensation base.")
        projected[id(index[key][1])] = record

    manual = {item.money.event_id: item for item in raw.ani.rsu_events}
    for key, values in grouped.items():
        group, original, _ = index[key]
        if group != "vests" or not {"fmv_usd_per_share", "income_fx"}.intersection(values):
            continue
        detail = projected[id(original)]
        manual_id = detail.manual_vest_id
        if manual_id is None:
            continue
        record = manual.get(manual_id)
        if record is None or record.money.source_status != "forecast" or manual_id in replaced:
            raise InputError("manual_vest_id", "Project only an active linked manual forecast; preserve actual evidence.")
        grant = next((item for item in raw.grants if item.source.event_id == detail.vest.grant_id), None)
        if grant is None:
            raise InputError("grant_id", "Supply the linked grant for the forecast vest.")
        value = value_vest(detail.link_grant(grant), FxRates((*raw.rates, *new_rates)))
        # Explicit manual canonical records retain M2's entered-penny semantics.
        amount = None if value.employment_gbp is None else Decimal(display_gbp(value.employment_gbp))
        projected[id(record)] = replace(record, money=replace(record.money, amount_gbp=amount))

    def project(records: Any) -> tuple[Any, ...]:
        return tuple(projected.get(id(record), record) for record in records)

    ani = replace(raw.ani, rsu_events=project(raw.ani.rsu_events), bonuses=project(raw.ani.bonuses), benefits=project(raw.ani.benefits),
                  other_income=project(raw.ani.other_income), adjustments=project(raw.ani.adjustments),
                  payroll_reductions=project(raw.ani.payroll_reductions),
                  target_gbp=raw.ani.target_gbp if scenario.target_gbp is None else scenario.target_gbp)
    warnings: list[Problem] = []
    if scenario.overrides and (raw.transfers or raw.broker_balances or raw.payroll_entries or raw.withholding_links):
        warnings.append(Problem("incomplete", "settlement",
            "Original settlement evidence is retained; reconcile it with the changed scenario before cash planning."))
    annual = raw.annual
    if scenario.overrides and annual.band is not None:
        annual = replace(annual, band=None)
        warnings.append(Problem("incomplete", "annual.band", "Reconfirm or recompute annual CGT band evidence for the changed scenario."))
    selected = select_tax_rules(ani.start_year, ani.jurisdiction, standard_treatment=ani.standard_treatment)
    rules = None if isinstance(selected, Problem) else selected
    if isinstance(selected, Problem):
        warnings.append(selected)
    target = None if ani.target_gbp is None else Fraction(ani.target_gbp) - Fraction(scenario.buffer_gbp)
    return AppliedScenario(baseline, scenario, replace(raw, ani=ani, vests=project(raw.vests),
        sales=project(raw.sales), fees=tuple(fees), rates=(*raw.rates, *new_rates), annual=annual),
        tuple(changes), rules, target, tuple(warnings))
