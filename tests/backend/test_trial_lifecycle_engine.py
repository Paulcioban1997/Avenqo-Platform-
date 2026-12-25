"""Clock-controlled temporal test suite for the Phase 8 Free Trial Lifecycle Engine.

Covers exact founder timeline (America/Toronto):
  Activation:              2027-01-10 14:32:18 EST
  96h Reminder:            2027-01-14 14:32:18 EST
  Last Day Pop-up:         2027-01-17 (until 23:59:59 EST)
  Grace Period Start:      2027-01-18 00:00:00 EST (read-only)
  Grace Period End:        2027-01-24 23:59:59 EST
  Access Expired:          2027-01-25 00:00:00 EST (no fake Stripe cancellation)
Plus DST transitions, leap year, multi-timezone, idempotency, Stripe webhook activation,
and Super Admin MRR/ARR exclusion.
"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models.base import Base, CompanyStatus
from backend.app.models.billing import BillingAccount
from backend.app.models.company import Company
from backend.app.services.trial_lifecycle_service import (
    ACCESS_EXPIRED,
    SUBSCRIPTION_ACTIVE,
    TRIAL_ACTIVE,
    TRIAL_GRACE_PERIOD,
    TrialLifecycleService,
    compute_trial_schedule,
    is_counted_in_paid_mrr,
)


def _make_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _make_company(db, tz: str = "America/Toronto", slug: str = "atlas-qa") -> Company:
    company = Company(
        name="Atlas QA",
        slug=slug,
        email=f"owner@{slug}.example",
        country="Canada",
        timezone=tz,
        industry="Transport",
        subscription_plan="professional",
        status=CompanyStatus.ACTIVE,
    )
    db.add(company)
    db.commit()
    return company


def test_exact_founder_timeline_to_the_second():
    tz = ZoneInfo("America/Toronto")
    activated_local = datetime(2027, 1, 10, 14, 32, 18, tzinfo=tz)
    activated_utc = activated_local.astimezone(timezone.utc)

    db = _make_db()
    company = _make_company(db, "America/Toronto")
    svc = TrialLifecycleService(db)
    svc.activate_trial_idempotent(company.id, activated_at_utc=activated_utc, plan_code="professional")

    # 1. Exactly 1 second BEFORE 96h -> NO popup
    s1 = svc.sync_state(company.id, now_utc=datetime(2027, 1, 14, 14, 32, 17, tzinfo=tz).astimezone(timezone.utc))
    assert s1["lifecycle_state"] == TRIAL_ACTIVE
    assert s1["active_popup"] is None
    assert s1["counted_in_mrr"] is False

    # 2. Exactly AT 96h -> Pop-up #1 fires
    s2 = svc.sync_state(company.id, now_utc=datetime(2027, 1, 14, 14, 32, 18, tzinfo=tz).astimezone(timezone.utc))
    assert s2["active_popup"] == "reminder_96h"
    assert s2["display_local"]["activation"] == "2027-01-10 14:32:18"
    assert s2["display_local"]["trial_ends"] == "2027-01-17 23:59:59"
    assert s2["display_local"]["grace_started"] == "2027-01-18 00:00:00"
    assert s2["display_local"]["grace_ends"] == "2027-01-24 23:59:59"
    assert s2["display_local"]["access_expires"] == "2027-01-25 00:00:00"

    # Dismissing Pop-up #1 prevents repeating it
    s2_ack = svc.acknowledge_popup(company.id, "reminder_96h", now_utc=datetime(2027, 1, 14, 15, 0, 0, tzinfo=tz).astimezone(timezone.utc))
    assert s2_ack["active_popup"] is None

    # 3. Last day of trial (2027-01-17 09:00:00 & 23:59:59) -> TRIAL_ACTIVE + Pop-up #2
    s3 = svc.sync_state(company.id, now_utc=datetime(2027, 1, 17, 9, 0, 0, tzinfo=tz).astimezone(timezone.utc))
    assert s3["lifecycle_state"] == TRIAL_ACTIVE
    assert s3["active_popup"] == "last_day"
    assert s3["operational_access_allowed"] is True

    s3_end = svc.sync_state(company.id, now_utc=datetime(2027, 1, 17, 23, 59, 59, tzinfo=tz).astimezone(timezone.utc))
    assert s3_end["lifecycle_state"] == TRIAL_ACTIVE
    assert s3_end["ai_allowed"] is True

    # 4. Midnight next day (2027-01-18 00:00:00) -> TRIAL_GRACE_PERIOD (read-only, AI/connectors suspended)
    s4 = svc.sync_state(company.id, now_utc=datetime(2027, 1, 18, 0, 0, 0, tzinfo=tz).astimezone(timezone.utc))
    assert s4["lifecycle_state"] == TRIAL_GRACE_PERIOD
    assert s4["read_only_mode"] is True
    assert s4["operational_access_allowed"] is False
    assert s4["ai_allowed"] is False
    assert s4["connectors_allowed"] is False
    assert s4["active_popup"] == "grace_period"
    assert s4["grace_days_remaining"] == 7

    # Still grace at 2027-01-24 23:59:59
    s4_end = svc.sync_state(company.id, now_utc=datetime(2027, 1, 24, 23, 59, 59, tzinfo=tz).astimezone(timezone.utc))
    assert s4_end["lifecycle_state"] == TRIAL_GRACE_PERIOD
    assert s4_end["grace_days_remaining"] == 1

    # 5. Midnight after grace (2027-01-25 00:00:00) -> ACCESS_EXPIRED, NO data deleted, NO fake Stripe cancellation
    s5 = svc.sync_state(company.id, now_utc=datetime(2027, 1, 25, 0, 0, 0, tzinfo=tz).astimezone(timezone.utc))
    assert s5["lifecycle_state"] == ACCESS_EXPIRED
    assert s5["operational_access_allowed"] is False
    assert s5["data_deleted_on_expiration"] is False
    assert s5["has_stripe_subscription"] is False
    assert s5["counted_in_mrr"] is False


def test_idempotency_timezone_edit_cannot_extend_trial():
    db = _make_db()
    company = _make_company(db, "America/Toronto")
    svc = TrialLifecycleService(db)
    t0 = datetime(2027, 1, 10, 19, 32, 18, tzinfo=timezone.utc)
    acc1 = svc.activate_trial_idempotent(company.id, activated_at_utc=t0, tz_name="America/Toronto")
    orig_end = acc1.trial_ends_at

    # Attempt to re-activate with a later date and different timezone -> IGNORED!
    acc2 = svc.activate_trial_idempotent(company.id, activated_at_utc=datetime(2027, 6, 1, 0, 0, 0, tzinfo=timezone.utc), tz_name="Pacific/Honolulu")
    assert acc2.trial_ends_at == orig_end
    assert acc2.trial_timezone == "America/Toronto"


def test_dst_and_leap_year_and_multi_timezone():
    # Spring forward in America/Toronto (2027-03-14 DST change)
    sched_dst = compute_trial_schedule(datetime(2027, 3, 10, 15, 0, 0, tzinfo=timezone.utc), "America/Toronto")
    assert sched_dst.trial_ends_at_utc.astimezone(ZoneInfo("America/Toronto")).strftime("%Y-%m-%d %H:%M:%S") == "2027-03-17 23:59:59"

    # Leap year 2028-02-24 -> +7 days = 2028-03-02
    sched_leap = compute_trial_schedule(datetime(2028, 2, 24, 12, 0, 0, tzinfo=timezone.utc), "UTC")
    assert sched_leap.trial_ends_at_utc.strftime("%Y-%m-%d %H:%M:%S") == "2028-03-02 23:59:59"
    assert sched_leap.grace_ends_at_utc.strftime("%Y-%m-%d %H:%M:%S") == "2028-03-09 23:59:59"

    # Tokyo timezone
    sched_jp = compute_trial_schedule(datetime(2027, 1, 10, 16, 0, 0, tzinfo=timezone.utc), "Asia/Tokyo")  # Jan 11 01:00 JST
    assert sched_jp.trial_ends_at_utc.astimezone(ZoneInfo("Asia/Tokyo")).strftime("%Y-%m-%d %H:%M:%S") == "2027-01-18 23:59:59"


def test_stripe_webhook_activation_and_mrr_exclusion():
    db = _make_db()
    company = _make_company(db, "America/Toronto", slug="atlas-stripe")
    svc = TrialLifecycleService(db)
    svc.activate_trial_idempotent(company.id, activated_at_utc=datetime(2027, 1, 10, 19, 0, 0, tzinfo=timezone.utc))

    acc = db.query(BillingAccount).filter_by(company_id=company.id).one()
    assert is_counted_in_paid_mrr(acc) is False

    # Activate during grace period via verified Stripe webhook
    paid_at = datetime(2027, 1, 20, 12, 0, 0, tzinfo=timezone.utc)
    next_ren = datetime(2027, 2, 20, 12, 0, 0, tzinfo=timezone.utc)
    svc.confirm_paid_subscription(
        company.id,
        stripe_subscription_id="sub_test_123",
        confirmed_at_utc=paid_at,
        period_start_utc=paid_at,
        period_end_utc=next_ren,
        plan_code="professional",
    )
    st = svc.sync_state(company.id, now_utc=datetime(2027, 1, 21, 0, 0, 0, tzinfo=timezone.utc))
    assert st["lifecycle_state"] == SUBSCRIPTION_ACTIVE
    assert st["operational_access_allowed"] is True
    assert st["ai_allowed"] is True
    assert st["active_popup"] is None
    assert st["counted_in_mrr"] is True
    assert st["next_renewal_at"] == next_ren.isoformat()
