"""Reviewed provider metadata for existing demo datasets; no runtime value sampling.

Bank annotations describe the three-person demo bank in db/demo_people/.
Changes to this dictionary require review; database comments are not exported.
"""

VERSION = "approved-metadata-v1"
BANK_TABLES = frozenset(
    {"district", "account", "client", "disp", "card", "loan", "order", "trans"}
)
PAGILA_TABLES = frozenset(
    {
        "actor",
        "address",
        "category",
        "city",
        "country",
        "customer",
        "film",
        "film_actor",
        "film_category",
        "inventory",
        "language",
        "payment",
        "rental",
        "staff",
        "store",
    }
)
COMMENTS = {
    # Three-person demo bank (db/demo_people/generate.py). Amounts are US dollars.
    # Row-level security returns only the signed-in person's rows, so questions
    # about "my" data need no owner filter.
    "account": "Bank accounts of the signed-in customer only: checking, savings, "
    "credit card and (for business owners) business checking. Rows are already "
    "limited to the signed-in customer, so never filter by a person or business "
    "name; 'my business' means account_type = 'business_checking'.",
    "account.account_name": "Display name, for example Personal Checking, "
    "High-Yield Savings, Aqua Rewards Credit Card, Business Checking.",
    "account.account_type": "checking, savings, credit_card or business_checking. "
    "Personal questions (my spending, my income) use the other types; business, "
    "company or quarterly financials questions use business_checking only. "
    "Business revenue is category Revenue; business expenses are every other "
    "debit on business_checking.",
    "account.business_name": "Business that owns a business_checking account; "
    "NULL for personal accounts.",
    "account.date": "Date the account was opened.",
    "account.frequency": "Statement frequency.",
    "account.owner_id": "Unique customer ID that owns the account.",
    "card": "Payment cards issued on an account.",
    "card.type": "debit, credit or business debit.",
    "client": "The signed-in customer's profile (one row). Never filter on "
    "full_name; every table is already limited to this customer.",
    "client.full_name": "Customer name.",
    "client.owner_id": "Unique customer ID.",
    "disp": "Links customers to the accounts they own.",
    "disp.type": "OWNER = account owner.",
    "district": "Home city of each customer.",
    "district.a2": "City name.",
    "district.a3": "State.",
    "loan": "Loans held by the customer. Amounts in US dollars (USD).",
    "loan.duration": "Loan length in months.",
    "loan.loan_type": "auto, student or equipment.",
    "loan.payments": "Monthly payment.",
    "loan.status": "running or paid_off.",
    "order": "Standing monthly payment orders (recurring bills). Amounts in US "
    "dollars (USD).",
    "order.day_of_month": "Day of the month the payment is sent.",
    "trans": "Account transactions, December 2020 to December 2026. Amounts in "
    "US dollars (USD); amount is always positive and type says the direction. "
    "Every row already belongs to the signed-in person: never join client or disp "
    "and never filter by a name, email or client_id to find 'my' rows. "
    "For any chart, graph or 'my finances' overview, return a few grouped totals "
    "(SUM(amount) GROUP BY category, or by month), never individual transactions. "
    "A pie chart shows at most 10 slices: ORDER BY the total DESC LIMIT 10.",
    "trans.balance": "Account balance after the transaction (amount owed for a "
    "credit card).",
    "trans.category": "Income or spending category. Business accounts use "
    "Revenue for income and Payroll, Fuel, Rent and similar for expenses.",
    "trans.description": "Short transaction description.",
    "trans.merchant": "Merchant, payee or payer.",
    "trans.operation": "How the money moved, for example Credit card purchase, "
    "Direct deposit, Bill pay, ACH transfer, ATM withdrawal.",
    "trans.owner_id": "Unique customer ID that owns the transaction.",
    "trans.type": "credit = money in, debit = money out (spending or expense), "
    "transfer = money moved between the customer's own accounts such as card "
    "payments and savings transfers; leave transfer out of spending and "
    "income totals.",
}
# Static code dictionaries, not observations of rows. Person names are absent.
VALUES = {
    ("account", "account_type"): (
        "checking",
        "savings",
        "credit_card",
        "business_checking",
    ),
    ("disp", "type"): ("OWNER",),
    ("card", "type"): ("debit", "credit", "business debit"),
    ("loan", "status"): ("running", "paid_off"),
    ("loan", "loan_type"): ("auto", "student", "equipment"),
    ("trans", "type"): ("credit", "debit", "transfer"),
    ("trans", "category"): (
        "Income",
        "Revenue",
        "Rent",
        "Groceries",
        "Dining",
        "Gas",
        "Shopping",
        "Entertainment",
        "Healthcare",
        "Personal Care",
        "Transportation",
        "Utilities",
        "Phone & Internet",
        "Insurance",
        "Subscriptions",
        "Travel",
        "Cash Withdrawal",
        "Taxes",
        "Interest",
        "Payroll",
        "Payroll Taxes",
        "Fuel",
        "Vehicle Maintenance",
        "Software",
        "Office Supplies",
        "Marketing",
        "Meals",
        "Professional Services",
        "Equipment",
        "Bank Fees",
        "Owner Draw",
        "Owner Investment",
        "Opening Deposit",
        "Credit Card Payment",
        "Savings Transfer",
    ),
}
ENUMS = {"mpaa_rating": ("G", "PG", "PG-13", "R", "NC-17")}
DOMAINS = {"year": "integer"}
