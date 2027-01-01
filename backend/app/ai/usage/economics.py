"""Deterministic provider-cost and Avenqo credit economics simulation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from backend.app.ai.llm.health import ProviderHealthRegistry
from backend.app.ai.llm.model_registry import LLMModelSpec, LLMRateCard, model_spec
from backend.app.ai.llm.router import LLMRoutingContext, LLMTaskComplexity, LLMTaskType, SmartModelRouter
from backend.app.ai.llm.schemas import LLMUsage
from backend.app.ai.usage.service import credits_from_provider_cost
from backend.app.config.settings import Settings
from payments.plans import AICreditPack, AI_CREDIT_PACKS, PlanCode

MINIMUM_SAFE_GROSS_MARGIN = Decimal("0.70")


@dataclass(frozen=True, slots=True)
class WorkloadScenario:
    code: str
    requests: int
    task_type: LLMTaskType
    complexity: LLMTaskComplexity
    input_tokens: int
    output_tokens: int
    context_tokens: int
    tool_calls: int = 0
    fallback: bool = False


@dataclass(frozen=True, slots=True)
class WorkloadResult:
    code: str
    requests: int
    providers: tuple[str, ...]
    provider_cost_usd: Decimal
    avenqo_credits: int


@dataclass(frozen=True, slots=True)
class PackEconomics:
    code: str
    credits: int
    revenue_usd: Decimal
    maximum_provider_cost_usd: Decimal
    gross_contribution_usd: Decimal
    gross_margin: Decimal
    safe_to_sell: bool


@dataclass(frozen=True, slots=True)
class _RoutingCandidate:
    name: str
    supports_tool_calling: bool = True


DEFAULT_SCENARIOS: tuple[WorkloadScenario, ...] = (
    WorkloadScenario(
        "simple_1000",
        1_000,
        LLMTaskType.EXTRACTION,
        LLMTaskComplexity.SIMPLE,
        input_tokens=800,
        output_tokens=120,
        context_tokens=800,
    ),
    WorkloadScenario(
        "normal_1000",
        1_000,
        LLMTaskType.BUSINESS_QUESTION,
        LLMTaskComplexity.NORMAL,
        input_tokens=2_500,
        output_tokens=500,
        context_tokens=2_500,
    ),
    WorkloadScenario(
        "complex_100",
        100,
        LLMTaskType.BUSINESS_REASONING,
        LLMTaskComplexity.COMPLEX,
        input_tokens=8_000,
        output_tokens=1_500,
        context_tokens=8_000,
    ),
    WorkloadScenario(
        "long_context",
        1,
        LLMTaskType.BUSINESS_REASONING,
        LLMTaskComplexity.COMPLEX,
        input_tokens=180_000,
        output_tokens=1_000,
        context_tokens=180_000,
    ),
    WorkloadScenario(
        "tool_calling",
        1,
        LLMTaskType.TOOL_ORCHESTRATION,
        LLMTaskComplexity.NORMAL,
        input_tokens=8_000,
        output_tokens=1_600,
        context_tokens=4_000,
        tool_calls=2,
    ),
    WorkloadScenario(
        "fallback",
        1,
        LLMTaskType.BUSINESS_QUESTION,
        LLMTaskComplexity.NORMAL,
        input_tokens=2_000,
        output_tokens=500,
        context_tokens=2_000,
        fallback=True,
    ),
)

HEAVY_PROFESSIONAL_MULTIPLIERS: dict[str, int] = {
    "simple_1000": 5,
    "normal_1000": 5,
    "complex_100": 5,
    "long_context": 25,
    "tool_calling": 500,
    "fallback": 100,
}


def _registry(settings: Settings) -> tuple[dict[str, LLMModelSpec], LLMRateCard]:
    models: dict[str, str] = {
        "openai": settings.openai_model,
        "anthropic": settings.anthropic_model,
        "gemini": settings.gemini_model,
    }
    xai_model = getattr(settings, "xai_model", None)
    if xai_model:
        models["xai"] = str(xai_model)
    specs = {
        provider: model_spec(provider, model_id, settings.ai_model_rate_card)
        for provider, model_id in models.items()
    }
    return specs, LLMRateCard({
        (spec.provider, spec.model_id): spec
        for spec in specs.values()
    })


def simulate_workloads(settings: Settings) -> dict[str, WorkloadResult]:
    from collections.abc import Mapping
    from typing import Any, cast
    specs, rate_card = _registry(settings)
    router = SmartModelRouter(cast(Mapping[str | tuple[str, str], Any], specs), ProviderHealthRegistry())
    candidates = [_RoutingCandidate(provider) for provider in specs]
    results: dict[str, WorkloadResult] = {}

    for scenario in DEFAULT_SCENARIOS:
        context = LLMRoutingContext(
            task_type=scenario.task_type,
            complexity=scenario.complexity,
            context_tokens=scenario.context_tokens,
            expected_output_tokens=scenario.output_tokens,
            requires_tool_calling=scenario.tool_calls > 0,
            requires_structured_output=(
                scenario.task_type == LLMTaskType.EXTRACTION or scenario.tool_calls > 0
            ),
            requires_reasoning=scenario.complexity == LLMTaskComplexity.COMPLEX,
            plan_code="professional",
            remaining_credits=20_000,
            expected_tool_calls=scenario.tool_calls,
        )
        ranked = router.rank(candidates, context)  # type: ignore[arg-type]
        if not ranked:
            raise RuntimeError(f"No compatible model for scenario {scenario.code}")
        selected = ranked[:2] if scenario.fallback else ranked[:1]
        attempt_costs: list[Decimal] = []
        for index, candidate in enumerate(selected):
            output_tokens = scenario.output_tokens
            if scenario.fallback and index == 0:
                output_tokens = 0
            usage = LLMUsage(
                provider=candidate.name,
                model=specs[candidate.name].model_id,
                input_tokens=scenario.input_tokens,
                output_tokens=output_tokens,
                tool_calls=scenario.tool_calls if index == len(selected) - 1 else 0,
            )
            attempt_costs.append(rate_card.cost_for(usage))
        cost_per_request = sum(attempt_costs, start=Decimal("0"))
        credits_per_request = credits_from_provider_cost(
            cost_per_request,
            settings.avenqo_provider_cost_per_credit_usd,
        )
        results[scenario.code] = WorkloadResult(
            code=scenario.code,
            requests=scenario.requests,
            providers=tuple(candidate.name for candidate in selected),
            provider_cost_usd=cost_per_request * scenario.requests,
            avenqo_credits=credits_per_request * scenario.requests,
        )

    heavy_cost = Decimal("0")
    heavy_credits = 0
    heavy_requests = 0
    heavy_providers: list[str] = []
    for code, multiplier in HEAVY_PROFESSIONAL_MULTIPLIERS.items():
        result = results[code]
        heavy_cost += result.provider_cost_usd * multiplier
        heavy_credits += result.avenqo_credits * multiplier
        heavy_requests += result.requests * multiplier
        for provider in result.providers:
            if provider not in heavy_providers:
                heavy_providers.append(provider)
    results["heavy_professional"] = WorkloadResult(
        code="heavy_professional",
        requests=heavy_requests,
        providers=tuple(heavy_providers),
        provider_cost_usd=heavy_cost,
        avenqo_credits=heavy_credits,
    )
    return results


def professional_pack_economics(settings: Settings) -> dict[str, PackEconomics]:
    results: dict[str, PackEconomics] = {}
    for pack in AI_CREDIT_PACKS:
        if pack.plan_code != PlanCode.PROFESSIONAL:
            continue
        if not pack.code.startswith("professional_"):
            continue
        results[pack.code] = _pack_economics(
            pack,
            settings.avenqo_provider_cost_per_credit_usd,
        )
    return results


def _pack_economics(
    pack: AICreditPack,
    provider_cost_per_credit_usd: Decimal,
) -> PackEconomics:
    revenue = Decimal(pack.price_usd)
    maximum_cost = Decimal(pack.credits) * provider_cost_per_credit_usd
    contribution = revenue - maximum_cost
    margin = contribution / revenue
    return PackEconomics(
        code=pack.code,
        credits=pack.credits,
        revenue_usd=revenue,
        maximum_provider_cost_usd=maximum_cost,
        gross_contribution_usd=contribution,
        gross_margin=margin,
        safe_to_sell=margin >= MINIMUM_SAFE_GROSS_MARGIN,
    )


from payments.commercial_margin import FX_CAD_USD as _CANONICAL_FX_CAD_USD


def simulate_scale_profitability(
    *,
    provider_cost_per_credit_usd: Decimal = Decimal("0.00030"),
    cad_to_usd: Decimal = _CANONICAL_FX_CAD_USD,
    stripe_pct: Decimal = Decimal("0.029"),
    stripe_fixed_cad: Decimal = Decimal("0.30"),
    infra_per_company_cad: Decimal = Decimal("1.80"),
    storage_per_company_cad: Decimal = Decimal("0.50"),
    plan_mix: dict[str, Decimal] | None = None,
    utilization_rate: Decimal = Decimal("1.0"),
) -> list[dict[str, object]]:
    """Deterministic SaaS contribution-margin simulation at 10, 100, 1,000, and 10,000 companies.

    NOTE: Does NOT invent supplier rates — uses the configured `provider_cost_per_credit_usd`
    and separates direct AI costs, Stripe fees, hosting/storage, and contribution margin
    (never labeled 'net profit').
    """
    mix = plan_mix or {
        "base": Decimal("0.50"),
        "professional": Decimal("0.40"),
        "enterprise": Decimal("0.10"),
    }
    plan_specs = {
        "base": (Decimal("69.99"), Decimal("15000")),
        "professional": (Decimal("199.99"), Decimal("45000")),
        "enterprise": (Decimal("449.99"), Decimal("100000")),
    }
    usd_to_cad = Decimal("1") / cad_to_usd
    rows: list[dict[str, object]] = []
    for n_companies in (10, 100, 500, 1_000, 5_000, 10_000):
        revenue_cad = Decimal("0")
        total_credits = Decimal("0")
        for plan_key, share in mix.items():
            price_cad, credits = plan_specs[plan_key]
            count = Decimal(n_companies) * share
            revenue_cad += count * price_cad
            total_credits += count * credits * utilization_rate
        ai_cost_usd = total_credits * provider_cost_per_credit_usd
        ai_cost_cad = ai_cost_usd * usd_to_cad
        stripe_fees_cad = revenue_cad * stripe_pct + Decimal(n_companies) * stripe_fixed_cad
        infra_cad = Decimal(n_companies) * (infra_per_company_cad + storage_per_company_cad)
        contribution_cad = revenue_cad - ai_cost_cad - stripe_fees_cad - infra_cad
        margin_pct = (contribution_cad / revenue_cad * Decimal("100")) if revenue_cad > 0 else Decimal("0")
        ai_pct = (ai_cost_cad / revenue_cad * Decimal("100")) if revenue_cad > 0 else Decimal("0")
        rows.append({
            "companies": n_companies,
            "utilization_pct": float(round(utilization_rate * Decimal("100"), 1)),
            "revenue_cad": float(round(revenue_cad, 2)),
            "total_credits_used": int(total_credits),
            "ai_cost_usd": float(round(ai_cost_usd, 2)),
            "ai_cost_cad": float(round(ai_cost_cad, 2)),
            "ai_share_of_revenue_pct": float(round(ai_pct, 2)),
            "stripe_fees_cad": float(round(stripe_fees_cad, 2)),
            "infra_and_storage_cad": float(round(infra_cad, 2)),
            "contribution_margin_cad": float(round(contribution_cad, 2)),
            "contribution_margin_pct": float(round(margin_pct, 2)),
            "label_note": "Marge de contribution estimée avant salaires, frais fixes et impôts (pas un bénéfice net).",
        })
    return rows

