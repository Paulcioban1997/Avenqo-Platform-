from datetime import date
from uuid import uuid4

import pytest

from backend.app.services.finance_bank_matching import BankEvidence, LedgerEvidence, propose_matches


def test_exact_unique_reference_only_proposes():
    c, s, line = uuid4(), uuid4(), uuid4()
    bank = BankEvidence(c,s,"row",date(2027,1,3),"CAD",-1200,"REF-12")
    ledger = LedgerEvidence(c,line,date(2027,1,2),"CAD",-1200,"ref-12")
    result = propose_matches(company_id=c,bank_rows=[bank],journal_lines=[ledger])
    assert result[0]["status"] == "strong_proposal"
    assert result[0]["requires_human_approval"] is True
    assert result[0]["candidate_line_ids"] == [str(line)]


def test_currency_sign_date_reference_and_tenant_guard():
    c, s = uuid4(), uuid4()
    b = BankEvidence(c,s,"row",date(2027,1,3),"CAD",-1200,"ref")
    rows = [LedgerEvidence(c,uuid4(),date(2027,1,3),"USD",-1200,"ref"),
            LedgerEvidence(c,uuid4(),date(2027,1,3),"CAD",1200,"ref"),
            LedgerEvidence(c,uuid4(),date(2027,1,15),"CAD",-1200,"ref"),
            LedgerEvidence(c,uuid4(),date(2027,1,3),"CAD",-1200,"other")]
    assert propose_matches(company_id=c,bank_rows=[b],journal_lines=rows)[0]["status"] == "unmatched"
    with pytest.raises(ValueError,match="tenant_scope_mismatch"):
        propose_matches(company_id=c,bank_rows=[b],journal_lines=[LedgerEvidence(uuid4(),uuid4(),b.day,"CAD",-1200,"ref")])


def test_many_to_one_and_missing_reference_never_strong():
    c,s,l=uuid4(),uuid4(),uuid4()
    d=date(2027,1,2)
    rows=[BankEvidence(c,s,"one",d,"CAD",100),BankEvidence(c,s,"two",d,"CAD",100)]
    ledger=[LedgerEvidence(c,l,d,"CAD",100)]
    assert [x["status"] for x in propose_matches(company_id=c,bank_rows=rows,journal_lines=ledger)] == ["ambiguous","ambiguous"]
    assert propose_matches(company_id=c,bank_rows=rows[:1],journal_lines=ledger)[0]["status"] == "manual_review"
    with pytest.raises(ValueError,match="duplicate_evidence_id"):
        propose_matches(company_id=c,bank_rows=rows[:1]*2,journal_lines=ledger)

def test_repetitive_amounts_are_bounded_without_losing_ambiguity():
    c,s=uuid4(),uuid4()
    d=date(2027,1,2)
    rows=[BankEvidence(c,s,str(i),d,"CAD",100) for i in range(1000)]
    lines=[LedgerEvidence(c,uuid4(),d,"CAD",100) for _ in range(1000)]
    result=propose_matches(company_id=c,bank_rows=rows,journal_lines=lines)
    assert len(result)==1000
    assert all(x["status"]=="ambiguous" and x["candidate_count"]==1000 and len(x["candidate_line_ids"])==20 for x in result)
