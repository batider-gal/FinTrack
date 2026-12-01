
# FinTrack

A personal finance management portfolio web application, built with Python, FastAPI, SQLAlchemy, SQLite, HTML, CSS and JavaScript.

## Live Demo

[Launch FinTrack](https://fintrack-zu51.onrender.com)

The application is hosted on Render. The initial loading time may be longer after periods of inactivity due to the free hosting plan.

## Features

- User registration, Argon2 password hashing, JWT bearer authentication and revocable sessions.
- Account-specific categories, transaction CRUD and financial summaries.
- Integer-cent monetary amounts and input validation.
- Monthly financial analytics, category budgets, spending warnings and transaction filters.
- API responses use no-store caching and basic browser security headers.
- Interactive dashboard, browser registration and login, transaction management, interactive API documentation and automated tests.

## Screenshots

### Login Page

![Login Page](screenshots/login.png)

### Financial Dashboard

![Financial Dashboard](screenshots/dashboard.png)

### Transaction Management

![Transaction Management](screenshots/transactions.png)

### Budget Management

![Budget Management](screenshots/budgets.png)

## Setup (Windows PowerShell)

From the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Open http://127.0.0.1:8000/ for the dashboard or http://127.0.0.1:8000/docs for API documentation. Startup creates the new auth_sessions table without deleting existing data. The original demo account remains disabled; new accounts have six default categories and no transactions.

## Authentication

In Swagger, execute POST /api/auth/register and then POST /api/auth/login with the same JSON body, for example:

```json
{"email":"student@example.com","password":"FinTrackTest123!"}
```

Use fictional credentials for local testing. Copy the access_token value (without quotes), click Authorize, paste the token without a Bearer prefix, and confirm. GET /api/auth/me returns your account. POST /api/auth/logout revokes the current token; Swagger's Authorize dialog can also clear its local token.

## REST API

- Public: GET /api/health, GET /api/database/health, POST /api/auth/register, POST /api/auth/login.
- Protected: GET /api/auth/me, POST /api/auth/logout, GET /api/categories, GET /api/summary, GET and POST /api/transactions, GET/PATCH/DELETE /api/transactions/{transaction_id}.
- Use GET /api/categories to find a category ID belonging to your account. Example create body (replace category_id with your expense category ID):

```json
{"category_id":3,"kind":"expense","amount_cents":1500,"transaction_date":"2026-11-27","description":"Sample lunch"}
```

- PATCH accepts a nonempty subset of create fields; amounts are positive integer cents. Unauthorized requests return 401; other accounts' transactions return 404.

## Tests

```powershell
python -m pytest
```

## Development limitations

Portfolio demonstration only; do not use real financial information or reused passwords. JWTs expire after one hour. Local mode uses a random startup key unless FINTRACK_SECRET_KEY is configured. Hosted mode requires a strong signing key and enables a process-wide authentication throttle. No distributed rate limiting, email verification, password reset, or production security audit. The browser stores its access token in memory only; refreshing requires login again. Use a single worker and HTTPS on the hosting platform.

## Browser interface

Open http://127.0.0.1:8000/ and create an account with a fictional email and password of at least 12 characters. Sign in, add an income or expense, edit or delete it, and verify the totals update. The transaction list is paginated. Sign out when finished. Refreshing the page clears the in-memory token; use Sign out to revoke the server session before leaving.

## Financial analytics

The overview includes a month selector, monthly income and expenses, net savings, savings rate, six-month cash flow, category spending, and cumulative month-end balances. The authenticated `GET /api/analytics?month=2026-11` endpoint returns account-specific aggregates in integer cents. Savings rate is unavailable when monthly income is zero. Charts use native SVG and CSS without external services.

## Budgets and transaction filtering

Open Budgets in the sidebar, select a month and expense category, and save a positive USD limit. Saving the same category and month updates its existing limit. Spending is calculated from that month's transactions; deleting a budget does not delete transactions. The Transactions view supports description search, type, category, and inclusive date-range filters with pagination. All queries are account-specific.

Protected API additions: GET /api/budgets?month=YYYY-MM, PUT /api/budgets (category_id, month, limit_cents), DELETE /api/budgets/{budget_id}, GET /api/transaction-count. GET /api/transactions and the count endpoint support search, kind, category_id, start, and end filters.

## Hosted portfolio demo (Render)

Create a Python web service from the GitHub main branch. Build: `pip install -r requirements.txt`. Start: `python -m uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1`. Health check: `/api/health`. Set `FINTRACK_HOSTED=1` and a randomly generated `FINTRACK_SECRET_KEY` of at least 32 bytes in the hosting dashboard, never in Git. Free hosting has ephemeral SQLite storage; accounts and records may disappear on restart or redeploy. For persistent storage, attach a paid disk at `/opt/render/project/src/storage` and set `FINTRACK_DB_PATH=/opt/render/project/src/storage/fintrack.db`. Never upload your local database. Use fictional data only.

Architecture: browser (HTML/CSS/JavaScript) → FastAPI REST endpoints → SQLAlchemy → SQLite.
