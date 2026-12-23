"""CSV exports of platform statistics. Aggregates and SaaS inventory only.

Every export starts with its view label and revenue rule so a downloaded file
can never be mistaken for a different cohort. Company names are the only free
text; they are neutralised against spreadsheet formula injection.
"""

from __future__ import annotations

import csv
import io
from typing import Any, Literal

ReportKind = Literal["summary", "monthly", "companies"]
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _cell(value: object) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def _amount(values: list[dict[str, Any]]) -> str:
    return " | ".join(f"{item['currency']} {item['amount_minor'] / 100:.2f}" for item in values)


def export_csv(overview: dict[str, Any], view: str, kind: ReportKind) -> str:
    statistics = overview["statistics"]
    selected = statistics["views"][view]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["view", selected["key"], selected["label_en"]])
    writer.writerow(["revenue_rule", statistics["revenue_rule"]])
    writer.writerow(["generated_at", overview["generated_at"]])
    writer.writerow([])
    if kind == "summary":
        money = selected["money"]
        writer.writerow(["metric", "value"])
        writer.writerow(["companies", selected["companies"]["total"]])
        for key, count in selected["subscriptions"].items():
            writer.writerow([f"subscriptions.{key}", count])
        for key in (
            "revenue_commercial_live",
            "cashed_live_non_commercial",
            "stripe_test_mode",
            "unknown_mode",
        ):
            writer.writerow([f"money.{key}", _amount(money[key])])
        ai = selected["ai_credits"]
        writer.writerow(["ai_credits.used", ai["used"] if ai["used"] is not None else "unavailable"])
        writer.writerow(["ai_credits.status", ai["status"]])
        if selected["counts_as_commercial_revenue"]:
            recurring = statistics["recurring"]
            writer.writerow(["commercial_mrr", _amount(recurring["mrr"]) or recurring["status"]])
            writer.writerow(["commercial_arr", _amount(recurring["arr"]) or recurring["status"]])
            writer.writerow(["historical_revenue.all_time", _amount(statistics["historical_revenue"]["all_time"])])
        for module in selected["modules"]["by_module"]:
            writer.writerow([f"modules.{module['code']}", module["companies"]])
    elif kind == "monthly":
        writer.writerow([
            "month", "currency", "revenue_commercial_live", "revenue_subscriptions",
            "revenue_credit_packs", "cashed_live_non_commercial", "stripe_test_mode", "unknown_mode",
        ])
        for row in selected["monthly"]:
            writer.writerow([
                row["month"], row["currency"], row["revenue_commercial_live"],
                row["revenue_subscriptions"], row["revenue_credit_packs"],
                row["cashed_live_non_commercial"], row["stripe_test_mode"], row["unknown_mode"],
            ])
    else:
        classes = set(selected["classes"])
        writer.writerow([
            "company", "country", "city", "classification", "plan", "billing_status",
            "enabled_modules", "ai_credits_current_period", "diagnostics",
        ])
        for company in overview["companies"]:
            if company["classification"] not in classes:
                continue
            writer.writerow([
                _cell(company["name"]), _cell(company["country"]), _cell(company["city"]),
                company["classification"], _cell(company["plan"]), company["billing_status"],
                len(company["enabled_modules"]),
                "" if company["ai_credits_used"] is None else company["ai_credits_used"],
                ";".join(company["diagnostics"]),
            ])
    return buffer.getvalue()
