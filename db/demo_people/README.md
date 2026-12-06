# Three-person banking demo (Ben, Audie, Drew)

Synthetic personal and business banking history for three demo users. It replaces
the 1,056,320-row Berka (Czech bank) dataset, whose Tiger Cloud host no longer
resolves. The data runs from **December 1, 2020 to December 5, 2026**: six years.

| Unique ID | Person | Accounts | Transactions |
| --- | --- | --- | --- |
| `AQ-0001` | Ben Spear | Personal Checking, High-Yield Savings, Aqua Rewards Credit Card, **Spear Ventures LLC Business Checking** | 7,369 |
| `AQ-0002` | Audie Ploe | Personal Checking, High-Yield Savings, Aqua Rewards Credit Card | 4,189 |
| `AQ-0003` | Drew Velazquez | Personal Checking, High-Yield Savings, Aqua Rewards Credit Card | 4,038 |

The data covers paychecks, rent, bills, groceries, dining, gas, shopping, travel,
subscriptions, ATM cash, savings interest, tax refunds, card payments and loans.
Ben's business has client revenue, payroll, payroll taxes, fuel, rent, insurance,
software, marketing, quarterly estimated taxes, equipment purchases and Q3
seasonality. All amounts are USD and every name, merchant and figure is fictional.

## Each person only sees their own rows

Every owned row carries `owner_id`. PostgreSQL row-level security on `client`,
`account`, `disp`, `card`, `loan`, `order` and `trans` returns only the rows whose
`owner_id` matches the signed-in person:

1. The backend reads the account's **verified primary email** from app storage.
   It never comes from the question or the model.
2. In each read-only transaction, the backend runs
   `set_config('aqua.user_email', <email>, true)` just before the generated SQL
   (`backend/nl2sql/execute.py`).
3. The policy calls `aqua_private.current_owner_id()`, a `SECURITY DEFINER`
   lookup in `aqua_private.data_owner`. The reader can call the lookup but
   cannot read the email-to-ID table.
4. An unknown or missing email matches no rows. A query that filters on another
   person's `owner_id` returns nothing.
5. Generated SQL cannot call `set_config`, `current_setting` or anything in
   `aqua_private`; the validator rejects them.

These checks were run against PostgreSQL 16 with the real backend
`execute()` path. With no identity the reader saw 0 rows. Ben saw only
`AQ-0001` and Audie only `AQ-0002`. Ben filtering on `AQ-0002` got 0 rows. Reading
the identity map, writing and switching identity were all refused.

## Load it

Use a **new, empty database**. Run the script as that database's owner (an
administrator), never as the app's reader. Pass the real sign-in emails for Audie
and Drew; Ben's defaults to `spear.g.benjamin@gmail.com`.

```powershell
python db/demo_people/generate.py --reader nl2sql_reader `
  --audie-email AUDIE_SIGNIN_EMAIL --drew-email DREW_SIGNIN_EMAIL > demo_people.sql
createdb aqua_bank_demo
psql -X -v ON_ERROR_STOP=1 --dbname=aqua_bank_demo --file=demo_people.sql
psql -X --dbname=aqua_bank_demo --command "\password nl2sql_reader"
```

`--reader` must be the login in the backend's `DATABASE_URL`. If that login
doesn't exist yet, the script creates it read-only with a 10 s statement
timeout. Then point the backend's `DATABASE_URL` at
`postgresql://nl2sql_reader:...@HOST:PORT/aqua_bank_demo` and restart it. The
schema is cached per process.

To add another person later, insert the person into `aqua_private.data_owner`
(owner ID, lowercase email, name) and their rows with that `owner_id`.

Each of the three app accounts also needs a dataset grant to ask questions. Add
their emails to `AUTH_ALLOWED_EMAILS`; it seeds the grant on the next sign-in.

## Demo questions

Signed in as Ben:

- What was my transaction history last month?
- Show a line chart of my spending by month over the last year.
- What did I spend the most money on in 2025? Break it down by category as a pie chart.
- What were my business's Q3 2026 revenue and expenses? Show a bar chart.
- Show my business's revenue and expenses by quarter for 2025.

To show isolation, ask the same question signed in as Audie or Drew. Each gets
only their own numbers, and a business question returns no business rows.
Reference values for Q3 2026 at Spear Ventures LLC: revenue $252,001.78 and
expenses $167,359.26.
