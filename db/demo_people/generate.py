"""Generate the three-person Aqua banking demo database as one psql script.

Why: the presentation needs believable personal and business banking history
for three named demo users, and it must prove that the AI only ever sees the
signed-in person's rows. Every owned row carries an ``owner_id`` and PostgreSQL
row-level security compares it with the verified sign-in email that the backend
sets per transaction (``aqua.user_email``). The model never supplies that value.

The table names deliberately match the reviewed bank manifest
(``nl2sql.metadata_policy.BANK_TABLES``) so the existing validator, schema
loader and allowlist work unchanged.

Usage (run against a NEW, empty database as its owner):

    python db/demo_people/generate.py > demo_people.sql
    psql -X -v ON_ERROR_STOP=1 --dbname=aqua_bank_demo --file=demo_people.sql

Output is deterministic: the same arguments always produce the same rows.
"""

from __future__ import annotations

import argparse
import calendar
import random
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

START = date(2020, 12, 1)
END = date(2026, 12, 5)
CENT = Decimal("0.01")


def money(value: float) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Person:
    owner_id: str
    full_name: str
    email: str
    birth_date: date
    district_id: int
    employer: str
    net_paycheck: float  # per paycheck in the first year
    rent: float
    rent_payee: str
    lifestyle: float  # scales discretionary spending


@dataclass
class Account:
    account_id: int
    owner_id: str
    district_id: int
    opened: date
    account_name: str
    account_type: str
    business_name: str | None = None
    balance: Decimal = Decimal("0.00")
    rows: list = field(default_factory=list)


DISTRICTS = [
    (1, "San Antonio", "Texas"),
    (2, "Austin", "Texas"),
    (3, "Houston", "Texas"),
]

PEOPLE = {
    "ben": Person(
        "AQ-0001",
        "Ben Spear",
        "spear.g.benjamin@gmail.com",
        date(2004, 3, 14),
        1,
        "Spear Ventures LLC (owner draw)",
        2350.0,
        1450.0,
        "Alamo Heights Apartments",
        1.15,
    ),
    "audie": Person(
        "AQ-0002",
        "Audie Ploe",
        "audie.ploe@example.com",
        date(2003, 7, 22),
        2,
        "Riverwalk Analytics",
        2450.0,
        1325.0,
        "Barton Creek Residences",
        1.0,
    ),
    "drew": Person(
        "AQ-0003",
        "Drew Velazquez",
        "drewsdisc@gmail.com",
        date(2003, 11, 2),
        3,
        "Alamo Data Systems",
        2250.0,
        1390.0,
        "Heights Lofts",
        0.95,
    ),
}

# Personal spending: (category, merchants, monthly visits, typical amount, spread)
PERSONAL_SPEND = [
    ("Groceries", ["H-E-B", "Whole Foods Market", "Trader Joe's", "Costco"], 7, 68, 0.45),
    ("Dining", ["Chipotle", "Torchy's Tacos", "Starbucks", "Whataburger", "Local Bistro", "Pho Saigon"], 11, 22, 0.6),
    ("Gas", ["Shell", "Valero", "Buc-ee's", "Exxon"], 4, 46, 0.3),
    ("Shopping", ["Amazon", "Target", "Best Buy", "Nike", "Walmart"], 5, 58, 0.8),
    ("Entertainment", ["AMC Theatres", "Ticketmaster", "Steam", "Topgolf", "Dave & Buster's"], 2, 42, 0.7),
    ("Healthcare", ["CVS Pharmacy", "Walgreens", "Family Dental", "Urgent Care"], 0.7, 55, 0.8),
    ("Personal Care", ["Great Clips", "Ulta Beauty", "Planet Fitness Store"], 1, 35, 0.5),
    ("Transportation", ["Uber", "Lyft", "Parking Meter", "Toll Road Authority"], 2.5, 19, 0.6),
]

# Fixed monthly bills: (category, merchant, day, amount)
PERSONAL_BILLS = [
    ("Utilities", "CPS Energy", 12, 118.0),
    ("Utilities", "City Water Utility", 15, 46.0),
    ("Phone & Internet", "Spectrum Internet", 8, 69.99),
    ("Phone & Internet", "T-Mobile", 21, 75.0),
    ("Insurance", "State Farm Auto Insurance", 5, 132.0),
    ("Subscriptions", "Netflix", 9, 15.49),
    ("Subscriptions", "Spotify", 17, 10.99),
    ("Subscriptions", "Planet Fitness", 2, 24.99),
]

TRAVEL = ["Southwest Airlines", "American Airlines", "Marriott", "Airbnb", "Hilton"]

# Ben's business, Spear Ventures LLC.
BUSINESS_CLIENTS = [
    "Lone Star Freight", "Hill Country Builders", "Mission Retail Group",
    "Gulf Coast Supply", "Riverbend Medical", "Pecan Valley Foods",
]
# (category, merchants, monthly visits, base amount, spread)
BUSINESS_SPEND = [
    ("Fuel", ["Pilot Flying J", "Love's Travel Stop", "Buc-ee's"], 9, 310, 0.35),
    ("Vehicle Maintenance", ["Rush Truck Centers", "Discount Tire", "Jiffy Lube"], 1.2, 640, 0.7),
    ("Software", ["Google Workspace", "QuickBooks Online", "Microsoft 365", "Samsara"], 4, 62, 0.4),
    ("Office Supplies", ["Office Depot", "Staples", "Amazon Business"], 2, 115, 0.6),
    ("Marketing", ["Google Ads", "Meta Ads", "Vistaprint"], 2, 420, 0.5),
    ("Travel", ["Southwest Airlines", "Hampton Inn", "Enterprise Rent-A-Car"], 0.6, 520, 0.6),
    ("Meals", ["Texas de Brazil", "Panera Bread", "Jason's Deli"], 3, 85, 0.6),
]
BUSINESS_BILLS = [
    ("Rent", "Brooks City Base Office Suites", 1, 2400.0),
    ("Insurance", "Progressive Commercial", 6, 860.0),
    ("Utilities", "CPS Energy Business", 14, 310.0),
    ("Phone & Internet", "AT&T Business", 18, 189.0),
    ("Professional Services", "Martinez CPA Group", 25, 450.0),
]
# Seasonality by month (1..12): logistics work peaks in Q3 and before holidays.
SEASON = {1: 0.82, 2: 0.86, 3: 0.95, 4: 1.0, 5: 1.04, 6: 1.1,
          7: 1.2, 8: 1.24, 9: 1.18, 10: 1.08, 11: 1.12, 12: 0.96}


def months(start: date, end: date):
    year, month = start.year, start.month
    while date(year, month, 1) <= end:
        yield year, month
        month += 1
        if month == 13:
            year, month = year + 1, 1


def day_in(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def growth(on: date, yearly: float) -> float:
    return (1 + yearly) ** ((on - START).days / 365.25)


def post(acct: Account, on: date, kind: str, operation: str, amount: Decimal,
         category: str, merchant: str, description: str) -> None:
    if on > END or on < acct.opened:
        return
    acct.rows.append((on, kind, operation, amount, category, merchant, description))


def sized(rng: random.Random, base: float, spread: float, scale: float) -> Decimal:
    value = base * scale * rng.lognormvariate(0, spread)
    return max(money(value), Decimal("1.25"))


def spend(rng, acct, year, month, catalog, scale, operation="Debit card purchase"):
    last = calendar.monthrange(year, month)[1]
    for category, merchants, visits, base, spread in catalog:
        count = int(visits) + (1 if rng.random() < visits - int(visits) else 0)
        count = max(0, count + rng.choice([-1, 0, 0, 1])) if visits >= 2 else count
        for _ in range(count):
            on = date(year, month, rng.randint(1, last))
            post(acct, on, "debit", operation, sized(rng, base, spread, scale),
                 category, rng.choice(merchants), f"{category} purchase")


def personal(person: Person, rng: random.Random, accounts: list[Account], next_id) -> None:
    checking = Account(next_id(), person.owner_id, person.district_id, START, "Personal Checking", "checking")
    savings = Account(next_id(), person.owner_id, person.district_id, START, "High-Yield Savings", "savings")
    credit = Account(next_id(), person.owner_id, person.district_id, START, "Aqua Rewards Credit Card", "credit_card")
    accounts += [checking, savings, credit]
    opening = money(3200 + rng.random() * 2500)
    post(checking, START, "credit", "Deposit", opening, "Opening Deposit", "Aqua Bank", "Opening deposit")
    post(savings, START, "credit", "Deposit", money(6000 + rng.random() * 4000), "Opening Deposit", "Aqua Bank", "Opening deposit")
    for year, month in months(START, END):
        first = date(year, month, 1)
        pay = growth(first, 0.045)
        prices = growth(first, 0.035)
        for day in (1, 15):
            on = day_in(year, month, day)
            amount = money(person.net_paycheck * pay * (1 + rng.uniform(-0.01, 0.01)))
            post(checking, on, "credit", "Direct deposit", amount, "Income", person.employer, "Payroll direct deposit")
        post(checking, day_in(year, month, 1), "debit", "Bill pay", money(person.rent * growth(first, 0.04)),
             "Rent", person.rent_payee, "Monthly rent")
        for category, merchant, day, amount in PERSONAL_BILLS:
            jitter = 1 + (rng.uniform(-0.18, 0.22) if category == "Utilities" else 0)
            summer = 1.45 if merchant == "CPS Energy" and month in (6, 7, 8, 9) else 1
            post(credit if category == "Subscriptions" else checking, day_in(year, month, day), "debit",
                 "Recurring payment" if category == "Subscriptions" else "Bill pay",
                 money(amount * prices * jitter * summer), category, merchant, f"{category} bill")
        holiday = 1.6 if month in (11, 12) else 1.0
        spend(rng, credit, year, month, PERSONAL_SPEND, person.lifestyle * prices * holiday, "Credit card purchase")
        if rng.random() < 0.4:
            spend(rng, checking, year, month, PERSONAL_SPEND[:2], person.lifestyle * prices * 0.5)
        if rng.random() < 0.55:
            post(checking, date(year, month, rng.randint(3, 27)), "debit", "ATM withdrawal",
                 money(rng.choice([40, 60, 80, 100, 120])), "Cash Withdrawal", "Aqua ATM", "ATM cash withdrawal")
        if month in (3, 7, 11) or rng.random() < 0.06:
            trip = date(year, month, rng.randint(2, 20))
            post(credit, trip, "debit", "Credit card purchase", sized(rng, 340, 0.4, person.lifestyle * prices),
                 "Travel", rng.choice(TRAVEL[:2]), "Airfare")
            post(credit, trip + timedelta(days=1), "debit", "Credit card purchase", sized(rng, 420, 0.4, person.lifestyle * prices),
                 "Travel", rng.choice(TRAVEL[2:]), "Lodging")
        # Pay the card in full from checking, then save part of what is left.
        card_total = sum(r[3] for r in credit.rows if r[0].year == year and r[0].month == month and r[1] == "debit")
        due = calendar_end(year, month)
        post(checking, due, "debit", "Transfer", card_total, "Credit Card Payment", "Aqua Rewards Credit Card", "Card payment")
        post(credit, due, "credit", "Transfer", card_total, "Credit Card Payment", "Personal Checking", "Payment received")
        save = money(rng.choice([150, 200, 250, 300, 400]) * pay)
        post(checking, day_in(year, month, 16), "debit", "Transfer", save, "Savings Transfer", "High-Yield Savings", "Transfer to savings")
        post(savings, day_in(year, month, 16), "credit", "Transfer", save, "Savings Transfer", "Personal Checking", "Transfer from checking")
        rate = 0.0005 if year < 2022 else 0.012 if year == 2022 else 0.04
        interest = money(float(sum(r[3] if r[1] == "credit" else -r[3] for r in savings.rows)) * rate / 12)
        if interest > 0:
            post(savings, calendar_end(year, month), "credit", "Interest", interest, "Interest", "Aqua Bank", "Monthly interest")
        if month == 4:
            refund = rng.random() < 0.7
            amount = sized(rng, 650 if refund else 380, 0.5, 1)
            post(checking, date(year, month, rng.randint(10, 28)), "credit" if refund else "debit", "ACH transfer",
                 amount, "Taxes", "IRS Treas 310", "Federal tax refund" if refund else "Federal tax payment")


def calendar_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def business(owner: Person, rng: random.Random, accounts: list[Account], next_id) -> None:
    name = "Spear Ventures LLC"
    opened = date(2020, 12, 1)
    biz = Account(next_id(), owner.owner_id, owner.district_id, opened, "Business Checking", "business_checking", name)
    accounts.append(biz)
    post(biz, opened, "credit", "Deposit", money(25000), "Owner Investment", owner.full_name, "Initial capital")
    for year, month in months(opened, END):
        first = date(year, month, 1)
        scale = growth(first, 0.16) * SEASON[month]
        last = calendar.monthrange(year, month)[1]
        invoices = 9 + rng.randint(-2, 2)
        for _ in range(invoices):
            amount = sized(rng, 4300, 0.4, growth(first, 0.11) * SEASON[month])
            post(biz, date(year, month, rng.randint(1, last)), "credit", rng.choice(["ACH transfer", "Wire", "Check deposit"]),
                 amount, "Revenue", rng.choice(BUSINESS_CLIENTS), "Client invoice payment")
        staff = 2 if year < 2022 else 3 if year < 2024 else 4 if year < 2026 else 5
        for day in (5, 20):
            gross = money(staff * 2150 * growth(first, 0.04))
            post(biz, day_in(year, month, day), "debit", "ACH transfer", gross, "Payroll", "Gusto Payroll", f"Payroll for {staff} employees")
            post(biz, day_in(year, month, day + 1), "debit", "ACH transfer", money(float(gross) * 0.0765),
                 "Payroll Taxes", "EFTPS", "Employer payroll tax")
        for category, merchant, day, amount in BUSINESS_BILLS:
            bump = 1.0 if category != "Rent" or year < 2024 else 1.35  # moved to a bigger suite in 2024
            post(biz, day_in(year, month, day), "debit", "Bill pay", money(amount * bump * growth(first, 0.03)),
                 category, merchant, f"{category} bill")
        spend(rng, biz, year, month, BUSINESS_SPEND, growth(first, 0.12) * SEASON[month], "Business card purchase")
        for day in (1, 15):
            post(biz, day_in(year, month, day), "debit", "Transfer", money(owner.net_paycheck * growth(first, 0.045)),
                 "Owner Draw", owner.full_name, "Owner draw to personal checking")
        if month in (1, 4, 6, 9):
            post(biz, day_in(year, month, 15), "debit", "ACH transfer", sized(rng, 3800, 0.15, growth(first, 0.14)),
                 "Taxes", "IRS EFTPS", "Quarterly estimated tax")
        if month == 3 and year in (2022, 2024):
            post(biz, day_in(year, month, 10), "debit", "Wire", money(18500 if year == 2022 else 26500),
                 "Equipment", "Rush Truck Centers", "Box truck purchase")
        post(biz, calendar_end(year, month), "debit", "Fee", money(15), "Bank Fees", "Aqua Bank", "Monthly business account fee")


# Money moved between a person's own accounts is not spending or income.
INTERNAL = frozenset({"Credit Card Payment", "Savings Transfer"})


def sql_text(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (int, Decimal)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def rows_sql(table: str, columns: list[str], rows: list[tuple], batch: int = 500) -> list[str]:
    out = []
    head = f"INSERT INTO public.{table} ({', '.join(columns)}) VALUES\n"
    for start in range(0, len(rows), batch):
        chunk = rows[start:start + batch]
        out.append(head + ",\n".join("(" + ", ".join(sql_text(v) for v in row) + ")" for row in chunk) + ";")
    return out


SCHEMA = """
CREATE TABLE public.district (
    district_id integer PRIMARY KEY,
    a2 text NOT NULL,
    a3 text NOT NULL
);
CREATE TABLE public.client (
    client_id integer PRIMARY KEY,
    owner_id text NOT NULL,
    district_id integer NOT NULL REFERENCES public.district,
    full_name text NOT NULL,
    birth_date date NOT NULL
);
CREATE TABLE public.account (
    account_id integer PRIMARY KEY,
    owner_id text NOT NULL,
    district_id integer NOT NULL REFERENCES public.district,
    account_name text NOT NULL,
    account_type text NOT NULL,
    business_name text,
    frequency text NOT NULL,
    date date NOT NULL
);
CREATE TABLE public.disp (
    disp_id integer PRIMARY KEY,
    owner_id text NOT NULL,
    account_id integer NOT NULL REFERENCES public.account,
    client_id integer NOT NULL REFERENCES public.client,
    type text NOT NULL
);
CREATE TABLE public.card (
    card_id integer PRIMARY KEY,
    owner_id text NOT NULL,
    disp_id integer NOT NULL REFERENCES public.disp,
    type text NOT NULL,
    issued date NOT NULL
);
CREATE TABLE public.loan (
    loan_id integer PRIMARY KEY,
    owner_id text NOT NULL,
    account_id integer NOT NULL REFERENCES public.account,
    loan_type text NOT NULL,
    date date NOT NULL,
    amount numeric(12,2) NOT NULL,
    duration integer NOT NULL,
    payments numeric(12,2) NOT NULL,
    status text NOT NULL
);
CREATE TABLE public."order" (
    order_id integer PRIMARY KEY,
    owner_id text NOT NULL,
    account_id integer NOT NULL REFERENCES public.account,
    payee text NOT NULL,
    amount numeric(12,2) NOT NULL,
    category text NOT NULL,
    day_of_month integer NOT NULL
);
CREATE TABLE public.trans (
    trans_id integer PRIMARY KEY,
    owner_id text NOT NULL,
    account_id integer NOT NULL REFERENCES public.account,
    date date NOT NULL,
    type text NOT NULL,
    operation text NOT NULL,
    amount numeric(12,2) NOT NULL CHECK (amount > 0),
    balance numeric(14,2) NOT NULL,
    category text NOT NULL,
    merchant text NOT NULL,
    description text NOT NULL
);
CREATE INDEX trans_owner_date ON public.trans (owner_id, date);
CREATE INDEX trans_account_date ON public.trans (account_id, date);
CREATE INDEX trans_category ON public.trans (category);
"""

COMMENTS = {
    "district": "Home city of each customer.",
    "district.a2": "City name.",
    "district.a3": "State.",
    "client": "Bank customers. Each signed-in person sees only their own row.",
    "client.owner_id": "Unique customer ID that owns this row.",
    "account": "Bank accounts: checking, savings, credit card and business checking.",
    "account.account_type": "checking, savings, credit_card or business_checking.",
    "account.business_name": "Business that owns a business_checking account; NULL for personal accounts.",
    "account.frequency": "Statement frequency.",
    "account.date": "Date the account was opened.",
    "trans": "Account transactions in US dollars. amount is always positive; type says whether money came in (credit) or went out (debit).",
    "trans.type": "credit = money in, debit = money out (spending), transfer = money moved between "
    "the customer's own accounts (card payments, savings transfers); exclude transfer from spending totals.",
    "trans.category": "Spending or income category, for example Groceries, Dining, Rent, Revenue, Payroll.",
    "trans.balance": "Account balance after the transaction.",
    "loan": "Loans held by the customer, amounts in US dollars.",
    "order": "Standing monthly payment orders.",
}


def build(reader: str) -> str:
    rng = random.Random(20261206)
    counter = iter(range(1, 10_000))
    next_id = lambda: next(counter)  # noqa: E731
    accounts: list[Account] = []
    for key in ("ben", "audie", "drew"):
        personal(PEOPLE[key], random.Random(f"{key}-personal"), accounts, next_id)
    business(PEOPLE["ben"], random.Random("ben-business"), accounts, next_id)

    trans_rows = []
    trans_id = 0
    for acct in accounts:
        acct.rows.sort(key=lambda r: (r[0], 0 if r[1] == "credit" else 1))
        balance = Decimal("0.00")
        for on, kind, operation, amount, category, merchant, description in acct.rows:
            if acct.account_type == "credit_card":
                balance += amount if kind == "debit" else -amount  # amount owed
            else:
                balance += amount if kind == "credit" else -amount
            trans_id += 1
            shown = "transfer" if category in INTERNAL else kind
            trans_rows.append((trans_id, acct.owner_id, acct.account_id, on.isoformat(), shown,
                               operation, amount, balance, category, merchant, description))

    people = list(PEOPLE.values())
    clients = [(i + 1, p.owner_id, p.district_id, p.full_name, p.birth_date.isoformat()) for i, p in enumerate(people)]
    client_of = {p.owner_id: i + 1 for i, p in enumerate(people)}
    account_rows = [(a.account_id, a.owner_id, a.district_id, a.account_name, a.account_type, a.business_name,
                     "monthly", a.opened.isoformat()) for a in accounts]
    disp_rows = [(a.account_id, a.owner_id, a.account_id, client_of[a.owner_id], "OWNER") for a in accounts]
    card_rows = []
    for a in accounts:
        if a.account_type in ("checking", "credit_card", "business_checking"):
            kind = {"checking": "debit", "credit_card": "credit", "business_checking": "business debit"}[a.account_type]
            card_rows.append((len(card_rows) + 1, a.owner_id, a.account_id, kind, a.opened.isoformat()))
    checking_of = {a.owner_id: a.account_id for a in accounts if a.account_type == "checking"}
    biz_id = next(a.account_id for a in accounts if a.account_type == "business_checking")
    loan_rows = [
        (1, "AQ-0001", checking_of["AQ-0001"], "auto", "2022-08-15", Decimal("28500.00"), 60, Decimal("552.40"), "running"),
        (2, "AQ-0001", biz_id, "equipment", "2024-03-01", Decimal("60000.00"), 48, Decimal("1435.10"), "running"),
        (3, "AQ-0002", checking_of["AQ-0002"], "student", "2021-09-01", Decimal("24000.00"), 120, Decimal("254.60"), "running"),
        (4, "AQ-0003", checking_of["AQ-0003"], "auto", "2021-05-20", Decimal("19800.00"), 48, Decimal("455.75"), "paid_off"),
    ]
    order_rows = []
    for p in people:
        for category, merchant, day, amount in [("Rent", p.rent_payee, 1, p.rent)] + PERSONAL_BILLS[:5]:
            order_rows.append((len(order_rows) + 1, p.owner_id, checking_of[p.owner_id], merchant,
                               money(amount), category, day))
    for category, merchant, day, amount in BUSINESS_BILLS:
        order_rows.append((len(order_rows) + 1, "AQ-0001", biz_id, merchant, money(amount), category, day))

    out = [
        "-- Generated by db/demo_people/generate.py. Synthetic demo data for three Aqua demo users.",
        "\\set ON_ERROR_STOP on",
        "BEGIN;",
        "SET LOCAL statement_timeout = 0;",
        SCHEMA,
    ]
    for key, text in COMMENTS.items():
        target = f'COLUMN public.{key.replace("order.", chr(34) + "order" + chr(34) + ".")}' if "." in key else (
            'TABLE public."order"' if key == "order" else f"TABLE public.{key}")
        out.append(f"COMMENT ON {target} IS {sql_text(text)};")
    out += rows_sql("district", ["district_id", "a2", "a3"], DISTRICTS)
    out += rows_sql("client", ["client_id", "owner_id", "district_id", "full_name", "birth_date"], clients)
    out += rows_sql("account", ["account_id", "owner_id", "district_id", "account_name", "account_type",
                                "business_name", "frequency", "date"], account_rows)
    out += rows_sql("disp", ["disp_id", "owner_id", "account_id", "client_id", "type"], disp_rows)
    out += rows_sql("card", ["card_id", "owner_id", "disp_id", "type", "issued"], card_rows)
    out += rows_sql("loan", ["loan_id", "owner_id", "account_id", "loan_type", "date", "amount", "duration",
                             "payments", "status"], loan_rows)
    out += rows_sql('"order"', ["order_id", "owner_id", "account_id", "payee", "amount", "category",
                                "day_of_month"], order_rows)
    out += rows_sql("trans", ["trans_id", "owner_id", "account_id", "date", "type", "operation", "amount",
                              "balance", "category", "merchant", "description"], trans_rows)
    owners = ",\n".join(f"({sql_text(p.owner_id)}, {sql_text(p.email.lower())}, {sql_text(p.full_name)})" for p in people)
    out.append(RLS.replace("{owners}", owners).replace("{reader}", reader))
    out.append("COMMIT;")
    return "\n".join(out) + "\n"


# The identity map lives in a private schema the reader cannot read. The policy
# calls a SECURITY DEFINER lookup keyed by the verified sign-in email that the
# backend sets per transaction; an unknown or missing email matches no rows.
RLS = """
CREATE SCHEMA aqua_private;
CREATE TABLE aqua_private.data_owner (
    owner_id text PRIMARY KEY,
    email text NOT NULL UNIQUE CHECK (email = lower(email)),
    full_name text NOT NULL
);
INSERT INTO aqua_private.data_owner (owner_id, email, full_name) VALUES
{owners};

CREATE FUNCTION aqua_private.current_owner_id() RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog
AS $$
    SELECT o.owner_id FROM aqua_private.data_owner o
    WHERE o.email = lower(nullif(current_setting('aqua.user_email', true), ''))
$$;
REVOKE ALL ON FUNCTION aqua_private.current_owner_id() FROM PUBLIC;

DO $roles$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{reader}') THEN
        CREATE ROLE "{reader}" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
    END IF;
END
$roles$;

GRANT USAGE ON SCHEMA aqua_private TO "{reader}";
GRANT EXECUTE ON FUNCTION aqua_private.current_owner_id() TO "{reader}";
GRANT USAGE ON SCHEMA public TO "{reader}";
GRANT SELECT ON public.district, public.client, public.account, public.disp, public.card,
    public.loan, public."order", public.trans TO "{reader}";

-- Hide owner_id so the model cannot write owner filters; RLS still scopes rows.
DO $hide$
DECLARE t text; cols text;
BEGIN
    FOREACH t IN ARRAY ARRAY['client','account','disp','card','loan','order','trans'] LOOP
        EXECUTE format('REVOKE SELECT ON public.%I FROM %I', t, '{reader}');
        SELECT string_agg(quote_ident(attname), ', ' ORDER BY attnum) INTO cols
          FROM pg_attribute
         WHERE attrelid = format('public.%I', t)::regclass AND attnum > 0
           AND NOT attisdropped AND attname <> 'owner_id';
        EXECUTE format('GRANT SELECT (%s) ON public.%I TO %I', cols, t, '{reader}');
    END LOOP;
END $hide$;

DO $policies$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['client','account','disp','card','loan','order','trans'] LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY own_rows_only ON public.%I FOR SELECT TO %I '
            'USING (owner_id = aqua_private.current_owner_id())', t, '{reader}');
    END LOOP;
END
$policies$;

ALTER ROLE "{reader}" SET default_transaction_read_only = on;
ALTER ROLE "{reader}" SET statement_timeout = '10s';
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reader", default="nl2sql_reader",
                        help="Read-only login the Aqua backend uses (DATABASE_URL user).")
    for key in ("audie", "drew", "ben"):
        parser.add_argument(f"--{key}-email", default=PEOPLE[key].email,
                            help=f"Sign-in email for {PEOPLE[key].full_name}.")
    args = parser.parse_args()
    if not args.reader.replace("_", "").isalnum():
        parser.error("--reader must be a plain role name")
    for key in ("audie", "drew", "ben"):
        person = PEOPLE[key]
        PEOPLE[key] = Person(**{**person.__dict__, "email": getattr(args, f"{key}_email").strip().lower()})
    sys.stdout.write(build(args.reader))


if __name__ == "__main__":
    main()
