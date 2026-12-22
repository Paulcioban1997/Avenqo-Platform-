"""Sandbox candidate: pure loyalty proposal policy, not an award executor.

Callers must derive the company, permission and source identity from verified
server context, never from an arbitrary request. A future transactional ledger
must enforce uniqueness, RLS and an explicit approval workflow before grants.
No Stripe, credit service, customer records or writes are reachable here.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class LoyaltyProgram(StrEnum):
    CUSTOMER = "tenant_customer"
    SUBSCRIBER = "avenqo_subscriber"


class LoyaltyProposalDenied(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class LoyaltyEvent:
    program: LoyaltyProgram
    company_id: UUID
    subject_id: UUID  # Opaque internal customer ID or subscriber company ID.
    source: str
    event_id: str
    event_type: str


@dataclass(frozen=True, slots=True)
class CustomerPointsRule:
    company_id: UUID
    rule_id: UUID
    version: int
    event_type: str
    points: int
    permitted_sources: frozenset[str]
    sector_reviewed: bool = False
    enabled: bool = False


@dataclass(frozen=True, slots=True)
class LoyaltyProposal:
    program: LoyaltyProgram
    company_id: UUID
    subject_id: UUID
    points: int
    idempotency_key: str
    requires_review: bool = True
    # No grant occurs here; neither currency discounts nor credits are changed.
    granted: bool = False


def _key(event: LoyaltyEvent, rule_id: str) -> str:
    if not event.source.strip() or not event.event_id.strip() or not event.event_type.strip():
        raise LoyaltyProposalDenied("Verified event identity required")
    # Exclude mutable amount/version from key: replays cannot gain a new identity
    # by editing the reward rule. A durable UNIQUE index is still required.
    payload = json.dumps(
        [event.program.value, str(event.company_id), str(event.subject_id),
         event.source, event.event_id, rule_id],
        separators=(",", ":"), ensure_ascii=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def propose_customer_points(event: LoyaltyEvent, rule: CustomerPointsRule) -> LoyaltyProposal:
    """Evaluate a tenant rule only; this function does not award points."""
    if event.program is not LoyaltyProgram.CUSTOMER or event.company_id != rule.company_id:
        raise LoyaltyProposalDenied("Program or company mismatch")
    if not rule.enabled or not rule.sector_reviewed:
        raise LoyaltyProposalDenied("Rule not explicitly enabled and sector-reviewed")
    if event.event_type != rule.event_type or event.source not in rule.permitted_sources:
        raise LoyaltyProposalDenied("Source or event type not permitted")
    if type(rule.version) is not int or rule.version <= 0:
        raise LoyaltyProposalDenied("Invalid rule version")
    if type(rule.points) is not int or not 0 < rule.points <= 1_000_000:
        raise LoyaltyProposalDenied("Invalid points")
    return LoyaltyProposal(
        event.program, event.company_id, event.subject_id, rule.points,
        _key(event, str(rule.rule_id)),
    )


def propose_subscriber_review(event: LoyaltyEvent) -> LoyaltyProposal:
    """Create a review-only reference for Platform Admin; not a financial benefit."""
    if event.program is not LoyaltyProgram.SUBSCRIBER or event.subject_id != event.company_id:
        raise LoyaltyProposalDenied("Subscriber domain or subject mismatch")
    if event.source != "verified_platform_billing" or event.event_type not in {
        "anniversary", "qualified_referral",
    }:
        raise LoyaltyProposalDenied("Not an eligible platform event")
    return LoyaltyProposal(
        event.program, event.company_id, event.subject_id, 0,
        _key(event, "platform_review"),
    )
