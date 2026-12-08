# TEM-TECH Communication — Backend

FastAPI + PostgreSQL backend for the TEM-TECH online store and business operations platform.

## Technology

- Python 3.12
- FastAPI and Pydantic v2
- PostgreSQL 15
- SQLAlchemy 2 and Alembic
- JWT access tokens with database-backed rotating refresh sessions
- Argon2 password hashing
- Redis-backed shared rate limiting
- Server-priced persistent carts, idempotent checkout, Paystack payment initialization, independent verification, signed webhook ingestion, refunds and reconciliation
- Durable database-backed email and payment webhook workers

## Important security note

This is a **sanitized review-source release candidate**. It contains no `.env`, real API keys, JWT secrets, database passwords, refresh tokens, or private engineer application files. Put real credentials only in your local `.env` or hosting provider's secret manager. Never commit `.env` or upload it into a source archive.

## Local setup — Windows PowerShell

1. Install Python 3.12 and PostgreSQL 15. Redis is required when shared rate limiting is enabled.
2. Open PowerShell in this backend folder.
3. Create and activate a virtual environment:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install -r requirements-dev.txt
   ```

4. Create your local environment file:

   ```powershell
   Copy-Item .env.example .env
   ```

5. Edit `.env`. Set a strong `DB_PASSWORD`, generate a unique `JWT_SECRET_KEY` of at least 32 random bytes, and set a separate stable `MFA_ENCRYPTION_KEY`. Keep real Paystack and Resend keys out of source control. For local development, leave `PAYMENTS_ENABLED=false` until you have a Paystack test key. Staging/production requires `MFA_ENCRYPTION_KEY` and it must never be rotated without a planned MFA-secret migration.
6. Create the PostgreSQL database and application user matching `.env`.
7. Apply migrations and synchronize the canonical roles and permissions:

   ```powershell
   alembic upgrade head
   python -m scripts.seed_roles_permissions
   ```

8. Create the first Super Admin once:

   ```powershell
   python -m scripts.bootstrap_super_admin
   ```

   This is a one-time bootstrap. Do not use it to create additional Super Admins.

9. Start the API:

   ```powershell
   uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```

10. Open `http://127.0.0.1:8000/docs` in development. Readiness is at `/health/ready` and liveness is at `/health/live`.

## Background processes

Run each long-lived worker in a separate terminal/process:

```powershell
python -m scripts.run_payment_worker
python -m scripts.run_email_worker
```

Run the reservation/session/token maintenance job every minute using Windows Task Scheduler or your hosting provider's scheduler:

```powershell
python -m scripts.run_maintenance
```

The payment worker needs `PAYMENTS_ENABLED=true` and a real Paystack secret to verify webhook events. The email worker needs a valid Resend API key and verified sender. These are intentionally not included in the archive.

## Privileged-account MFA

Manager, Admin and Super Admin accounts must enroll in TOTP MFA before accessing protected endpoints. An unenrolled privileged login returns `mfa_setup_required: true`; use `/api/v1/auth/mfa/setup`, add the account to an authenticator app, and confirm through `/api/v1/auth/mfa/confirm`. Save the one-time recovery codes securely. Later logins require `mfa_code`. Production/staging must use a separate, stable `MFA_ENCRYPTION_KEY`. A Super Admin can reset another privileged user's MFA; the target's sessions are revoked and the user must enroll again. There is no self-service MFA disable endpoint.

## Shopping cart and checkout

Customer and approved Engineer accounts use the authenticated `/api/v1/cart` endpoints. The backend stores product IDs and quantities only; it recalculates current eligible prices and stock availability when the cart is read and again during checkout. `POST /api/v1/orders/checkout` requires a delivery quote ID and idempotency key, creates the order/reservations and clears the cart in the same database transaction. The client never submits trusted prices. Role dashboards are available through `/api/v1/dashboards/me`; public contact/repair forms and customer-visible delivery tracking are also supported.

## Paystack configuration

- Keep `PAYMENTS_ENABLED=false` until the merchant account is ready.
- Use a Paystack test secret in staging and a live secret only in production.
- Configure the webhook URL as `https://YOUR_API_HOST/api/v1/payments/webhooks/paystack` in the Paystack dashboard.
- The webhook verifies Paystack's HMAC-SHA512 signature against the raw request body, persists a minimal sanitized event, and lets the payment worker independently verify the transaction.
- The browser return page must call the authenticated server verification endpoint. A frontend success screen is never proof of payment.
- Payment initialization and refunds use idempotency keys. Uncertain provider outcomes are held for reconciliation rather than blindly retried.

## Tests

Run focused tests that do not require a live PostgreSQL server:

```powershell
pytest -q tests/test_backend_completion_contracts.py tests/test_security_policy.py tests/test_public_file_storage.py tests/test_private_file_storage_security.py tests/test_mfa_service.py
```

Run the complete suite after installing `requirements-dev.txt` and configuring an isolated PostgreSQL test database:

```powershell
pytest -q
```

Do not point automated tests at the production database. PostgreSQL integration, migration execution, concurrency tests, Paystack staging verification and load testing remain mandatory release gates.

## Docker (optional)

A Dockerfile and local `compose.yaml` are included. Docker is optional; the PowerShell installation above does not require Docker. Copy `.env.example` to `.env`, fill local-only credentials, then run `docker compose up --build`. The Compose file is for local development, not a production deployment blueprint.

## Current migration head

`9f1c6b8d2a40` — adds payment transactions/webhook events/refunds, analytics events, repair/contact records, notifications/email outbox, inventory movement ledger, expenses, persistent carts/idempotent checkout and privileged-account MFA fields.

See `OPERATIONS_SCALABILITY_SECURITY.md` for security controls, role boundaries, database sizing, deployment and acceptance requirements.
