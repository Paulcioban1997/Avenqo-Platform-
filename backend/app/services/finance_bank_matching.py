"""Conservative read-only matching of bank statement evidence to posted journal lines.

This pure service does not initiate bank connections, create journal entries,
or mark anything reconciled. Only a unique, same-currency, exact signed amount
and shared reference can become a strong proposal. Human approval and
persistent source evidence remain separate integration requirements.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from uuid import UUID


@dataclass(frozen=True)
class BankEvidence:
    company_id: UUID
    source_id: UUID
    row_id: str
    day: date
    currency: str
    signed_minor: int
    reference: str | None = None


@dataclass(frozen=True)
class LedgerEvidence:
    company_id: UUID
    line_id: UUID
    day: date
    currency: str
    signed_minor: int
    reference: str | None = None


def _normalized_ref(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().casefold()
    return cleaned if cleaned else None


def _validate(row: BankEvidence | LedgerEvidence) -> None:
    if type(row.signed_minor) is not int or not row.signed_minor or abs(row.signed_minor) > 10**15:
        raise ValueError("invalid_bank_amount")
    if len(row.currency) != 3 or not row.currency.isascii() or not row.currency.isalpha() or not row.currency.isupper() or row.currency == "XXX":
        raise ValueError("invalid_bank_currency")


def propose_matches(*, company_id: UUID, bank_rows: list[BankEvidence],
                    journal_lines: list[LedgerEvidence], date_tolerance_days: int = 3) -> list[dict]:
    if not 0 <= date_tolerance_days <= 7:
        raise ValueError("invalid_date_tolerance")
    if len(bank_rows) > 100_000 or len(journal_lines) > 100_000:
        raise ValueError("batch_too_large")
    for row in [*bank_rows, *journal_lines]:
        if row.company_id != company_id:
            raise ValueError("tenant_scope_mismatch")
        _validate(row)
    bank_ids = [(r.source_id, r.row_id) for r in bank_rows]
    line_ids = [r.line_id for r in journal_lines]
    if len(set(bank_ids)) != len(bank_ids) or len(set(line_ids)) != len(line_ids):
        raise ValueError("duplicate_evidence_id")
    # Index dates and references rather than materializing the Cartesian match
    # set for repetitive amounts (e.g. 100,000 identical daily transactions).
    by_key: dict[tuple[str, int, int], list[LedgerEvidence]] = defaultdict(list)
    by_ref: dict[tuple[str, int, int, str | None], list[LedgerEvidence]] = defaultdict(list)
    bank_counts: Counter[tuple[str, int, int]] = Counter()
    bank_ref_counts: Counter[tuple[str, int, int, str | None]] = Counter()
    for line in journal_lines:
        key = (line.currency, line.signed_minor, line.day.toordinal())
        by_key[key].append(line)
        by_ref[(*key, _normalized_ref(line.reference))].append(line)
    for bank in bank_rows:
        key = (bank.currency, bank.signed_minor, bank.day.toordinal())
        bank_counts[key] += 1
        bank_ref_counts[(*key, _normalized_ref(bank.reference))] += 1

    result = []
    for bank in bank_rows:
        matches: list[LedgerEvidence] = []
        count = 0
        ref = _normalized_ref(bank.reference)
        for delta in range(-date_tolerance_days, date_tolerance_days + 1):
            key = (bank.currency, bank.signed_minor, bank.day.toordinal()+delta)
            buckets = [by_key.get(key, [])] if ref is None else [
                by_ref.get((*key, None), []), by_ref.get((*key, ref), [])]
            for bucket in buckets:
                count += len(bucket)
                matches.extend(bucket[:max(0, 20-len(matches))])
        competing = 0
        if count == 1:
            line = matches[0]
            line_ref = _normalized_ref(line.reference)
            for delta in range(-date_tolerance_days, date_tolerance_days + 1):
                key = (line.currency, line.signed_minor, line.day.toordinal()+delta)
                competing += bank_counts[key] if line_ref is None else (
                    bank_ref_counts[(*key, None)] + bank_ref_counts[(*key, line_ref)])
        if count == 0:
            status = "unmatched"
        elif count != 1 or competing != 1:
            status = "ambiguous"
        elif ref and ref == _normalized_ref(matches[0].reference):
            status = "strong_proposal"
        else:
            status = "manual_review"
        result.append({"source_id": str(bank.source_id), "bank_row_id": bank.row_id,
            "currency": bank.currency, "signed_minor": str(bank.signed_minor),
            "status": status, "candidate_line_ids": [str(line.line_id) for line in matches],
            "candidate_count": count, "requires_human_approval": True})
    return result

