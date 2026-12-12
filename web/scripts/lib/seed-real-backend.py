"""Seed a LOCAL development backend with a Superstore-shaped dataset for Enterprise Intelligence validation.

Usage (against a local SQLite/PostgreSQL backend only, never a deployed environment):
  DATABASE_URL=... python web/scripts/lib/seed-real-backend.py [--base http://127.0.0.1:8000] [--out /tmp/ei-session.json]

It registers a throw-away company, marks its owner e-mail as verified straight in the local database, logs in and
imports a CSV through the real upload endpoint. The CSV has the Superstore column layout (Order ID, Order Date,
Customer ID, Region, State, Category, Sub-Category, Product Name, Sales, Quantity, Discount, Profit); the rows are
generated here from a fixed random seed (the repository fixture only holds 35 rows from 2017), so every figure the
module later shows is computed by the real backend from this synthetic file. Nothing here contains a secret.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import secrets
import random
import sys
from datetime import date, datetime, timedelta, timezone

import httpx

REGIONS = {
    "West": ["California", "Washington", "Oregon"],
    "East": ["New York", "Pennsylvania", "Massachusetts"],
    "Central": ["Texas", "Illinois", "Ohio"],
    "South": ["Florida", "Georgia", "Kentucky"],
}
CATEGORIES = {
    "Furniture": [("Chairs", 180, 520), ("Tables", 250, 900), ("Bookcases", 120, 450)],
    "Office Supplies": [("Binders", 8, 60), ("Paper", 6, 45), ("Storage", 25, 160)],
    "Technology": [("Phones", 150, 1100), ("Accessories", 15, 140), ("Copiers", 400, 2400)],
}


def build_csv(seed: int = 20261212, rows: int = 1400) -> str:
    rng = random.Random(seed)
    end = date(2026, 12, 8)
    start = end - timedelta(days=560)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Row ID", "Order ID", "Order Date", "Ship Date", "Ship Mode", "Customer ID", "Customer Name", "Segment", "Country", "City", "State", "Postal Code", "Region", "Product ID", "Category", "Sub-Category", "Product Name", "Sales", "Quantity", "Discount", "Profit"])
    customers = [f"CG-{12000 + i}" for i in range(220)]
    row_id = 1
    order_number = 100000
    while row_id <= rows:
        order_number += 1
        day = start + timedelta(days=rng.randrange((end - start).days + 1))
        weekly = 1 + 0.35 * ((day - start).days / 560)
        if rng.random() > 0.75 * weekly:
            continue
        customer = rng.choice(customers)
        region = rng.choices(list(REGIONS), weights=[34, 28, 22, 16])[0]
        state = rng.choice(REGIONS[region])
        for _ in range(rng.choice([1, 1, 2, 3])):
            if row_id > rows:
                break
            category = rng.choices(list(CATEGORIES), weights=[26, 52, 22])[0]
            sub, low, high = rng.choice(CATEGORIES[category])
            quantity = rng.randint(1, 6)
            discount = rng.choice([0, 0, 0, 0.1, 0.2])
            sales = round(rng.uniform(low, high) * quantity * (1 - discount), 2)
            profit = round(sales * rng.uniform(-0.08, 0.32), 2)
            writer.writerow([
                row_id, f"CA-{day.year}-{order_number}", day.strftime("%m/%d/%Y"), (day + timedelta(days=3)).strftime("%m/%d/%Y"),
                rng.choice(["Standard Class", "Second Class", "First Class"]), customer, f"Customer {customer[-3:]}",
                rng.choice(["Consumer", "Corporate", "Home Office"]), "United States", f"{state} City", state, 10000 + rng.randrange(80000), region,
                f"{category[:3].upper()}-{sub[:2].upper()}-{10000000 + row_id}", category, sub, f"{sub} item {row_id}", sales, quantity, discount, profit,
            ])
            row_id += 1
    return out.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--out", default="/tmp/ei-session.json")
    args = parser.parse_args()
    if "avenqo.ca" in args.base or "railway.app" in args.base:
        print("Refusing to seed a deployed environment.", file=sys.stderr)
        return 2

    suffix = datetime.now(timezone.utc).strftime("%H%M%S")
    email = f"ei.fixture.{suffix}@example.com"
    password = "Aa1!" + secrets.token_urlsafe(18)
    client = httpx.Client(base_url=args.base, timeout=120)
    register = client.post("/api/v1/auth/register", json={
        "company_name": f"EI Superstore Local {suffix}", "company_email": email, "first_name": "Alex", "last_name": "Local", "email": email,
        "password": password, "country": "Canada", "city": None, "industry": "Retail", "sector_code": "retail", "preferred_language": "fr",
        "currency_code": "CAD", "plan_code": "professional", "selected_modules": ["retail"],
    })
    if register.status_code not in (200, 201):
        print("register failed", register.status_code, register.text[:300], file=sys.stderr)
        return 1

    from backend.app.database import SessionLocal
    from backend.app.models.user import User

    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email.lower()).first()
        user.email_verified_at = datetime.now(timezone.utc)
        db.commit()

    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    if login.status_code != 200:
        print("login failed", login.status_code, login.text[:300], file=sys.stderr)
        return 1
    cookies = {name: value for name, value in client.cookies.items()}
    token = cookies.get("avenqo_access_token")
    headers = {"Authorization": f"Bearer {token}"}

    csv_text = build_csv()
    upload = client.post("/api/v1/datasets/upload", headers=headers, data={"module_code": "retail"}, files={"file": ("superstore-shaped-local.csv", csv_text.encode(), "text/csv")})
    print("upload", upload.status_code, upload.text[:300])
    if upload.status_code not in (200, 201):
        return 1
    dataset = upload.json()
    json.dump({"email": email, "password": password, "cookies": cookies, "dataset": dataset.get("dataset_id") or dataset.get("id"), "rows": csv_text.count("\n") - 1}, open(args.out, "w"))
    print("seeded", email, "rows", csv_text.count("\n") - 1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
