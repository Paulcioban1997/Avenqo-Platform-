"""Pure-policy tests; do not substitute for RLS, ledger, RBAC or endpoint tests."""
from dataclasses import replace
from unittest import TestCase
from uuid import UUID

from backend.app.services.loyalty_policy import (
    CustomerPointsRule, LoyaltyEvent, LoyaltyProgram, LoyaltyProposalDenied,
    propose_customer_points, propose_subscriber_review,
)


class LoyaltyPolicyTests(TestCase):
    def setUp(self) -> None:
        self.company = UUID(int=1)
        self.customer = UUID(int=2)
        self.event = LoyaltyEvent(LoyaltyProgram.CUSTOMER, self.company, self.customer,
                                  "retail", "order-1", "verified_purchase")
        self.rule = CustomerPointsRule(self.company, UUID(int=3), 1, "verified_purchase",
                                       25, frozenset({"retail"}), True, True)

    def test_customer_is_proposal_only(self) -> None:
        proposal = propose_customer_points(self.event, self.rule)
        self.assertEqual(proposal.points, 25)
        self.assertFalse(proposal.granted)
        self.assertTrue(proposal.requires_review)

    def test_cross_tenant_denied(self) -> None:
        with self.assertRaises(LoyaltyProposalDenied):
            propose_customer_points(replace(self.event, company_id=UUID(int=4)), self.rule)

    def test_wrong_program_denied(self) -> None:
        with self.assertRaises(LoyaltyProposalDenied):
            propose_customer_points(replace(self.event, program=LoyaltyProgram.SUBSCRIBER), self.rule)
        with self.assertRaises(LoyaltyProposalDenied):
            propose_subscriber_review(self.event)

    def test_disabled_or_unreviewed_rule_denied(self) -> None:
        for rule in (replace(self.rule, enabled=False), replace(self.rule, sector_reviewed=False)):
            with self.subTest(rule=rule), self.assertRaises(LoyaltyProposalDenied):
                propose_customer_points(self.event, rule)

    def test_invalid_source_or_event_denied(self) -> None:
        for event in (replace(self.event, source="unverified"), replace(self.event, event_type="refund"),
                      replace(self.event, event_id=" ")):
            with self.subTest(event=event), self.assertRaises(LoyaltyProposalDenied):
                propose_customer_points(event, self.rule)

    def test_invalid_points_and_version_denied(self) -> None:
        for rule in (replace(self.rule, points=0), replace(self.rule, points=-1),
                     replace(self.rule, points=1_000_001), replace(self.rule, version=0)):
            with self.subTest(rule=rule), self.assertRaises(LoyaltyProposalDenied):
                propose_customer_points(self.event, rule)

    def test_replay_key_is_stable_across_rule_edits(self) -> None:
        first = propose_customer_points(self.event, self.rule)
        later = propose_customer_points(self.event, replace(self.rule, version=2, points=100))
        self.assertEqual(first.idempotency_key, later.idempotency_key)
        self.assertNotEqual(first.idempotency_key, propose_customer_points(
            replace(self.event, event_id="order-2"), self.rule).idempotency_key)

    def test_platform_reward_is_review_only(self) -> None:
        event = LoyaltyEvent(LoyaltyProgram.SUBSCRIBER, self.company, self.company,
                             "verified_platform_billing", "anniversary-1", "anniversary")
        proposal = propose_subscriber_review(event)
        self.assertEqual(proposal.program, LoyaltyProgram.SUBSCRIBER)
        self.assertEqual(proposal.points, 0)
        self.assertFalse(proposal.granted)
        self.assertTrue(proposal.requires_review)
        for bad in (replace(event, subject_id=self.customer), replace(event, source="retail"),
                    replace(event, event_type="discount")):
            with self.subTest(event=bad), self.assertRaises(LoyaltyProposalDenied):
                propose_subscriber_review(bad)
