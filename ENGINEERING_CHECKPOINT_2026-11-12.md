# TEM-TECH Backend — Engineering Release Candidate

**Status:** Backend implementation checkpoint — not production-certified  
**Source basis:** Sanitized `tem-tech-backend-review(1).zip` supplied for engineering work. The original `.env`, real tokens, credentials and private uploads were intentionally not included.  
**Migration head:** `9f1c6b8d2a40`  
**Source inventory:** 183 files; 26 Alembic migration scripts; 127 test functions.

## 1. Product scope implemented in the backend

The backend is being developed as the operating system for TEM-TECH Communication, not only as a product catalogue API. It preserves the existing FastAPI, SQLAlchemy, PostgreSQL and Alembic architecture.

Implemented backend areas include:

- Authentication, email verification, password recovery, database-backed sessions, refresh-token rotation and revocation.
- Six separate roles: Customer, Engineer, Staff, Manager, Admin and Super Admin.
- Server-enforced permissions, protected role governance and Super Admin-only privileged account creation/role assignment.
- Mandatory TOTP MFA for Manager, Admin and Super Admin, encrypted MFA secrets, replay protection, one-time recovery codes and audited Super Admin MFA reset for another privileged user.
- Engineer applications, Staff screening, Admin/Super Admin final decisions and approved-engineer price eligibility.
- Product management, optional engineer pricing, costed initial stock receipts, product image validation and public/internal response separation.
- FIFO inventory batches, stock receipts, reservations, configurable unpaid reservation duration, stock movements and audited manual adjustments.
- Persistent server-side carts, server-calculated prices/stock, idempotent checkout, atomic cart clearing/order creation and order snapshots.
- Order lifecycle, payment status separation, stock allocation and payment-review handling when stock cannot be committed.
- Paystack initialization, server-side verification, raw-body webhook signature validation, durable webhook events, retry/dead-letter processing, refunds and reconciliation foundations.
- Customer-visible delivery tracking, private operational tracking events, delivery quotes/zones and dispatch controls.
- Customer, Engineer, Staff, Manager, Admin and Super Admin dashboard data endpoints.
- Finance reports, expense records, payment/refund totals and inventory reports.
- Enquiries, contact messages, repair requests, in-app notifications and transactional email outbox workers.
- Website analytics ingestion, bounded batch ingestion, hashed visitor/session identifiers, referral domains and date-grouped reports.
- Audit-event records, readiness/liveness checks, configurable database pool/timeouts, Redis-backed rate limits and Docker/Compose deployment scaffolding.

## 2. Security boundaries

- Public registration creates a Customer only. A request cannot choose its role.
- Only Super Admin can create privileged staff accounts and change privileged role assignments.
- Staff and Manager can screen engineer applications; Admin/Super Admin make final decisions.
- Engineer price access requires both the Engineer role and a final approved application.
- Manager, Admin and Super Admin must enroll in MFA before protected endpoints are available.
- Staff dashboard data excludes finance totals. Finance visibility, finance management, payment viewing and payment management are separate permissions.
- Customer order schemas omit COGS/gross profit. Public catalogue responses omit engineer pricing, internal low-stock thresholds, supplier details and acquisition costs.
- Private engineer evidence is not served from public static storage.
- Payment success is based on server verification, never a browser redirect.
- Public analytics cannot submit a server-confirmed `order_paid` event.

## 3. Product, inventory and checkout rules

- Product selling prices and engineer eligibility are resolved by the backend.
- Inventory is recorded as costed batches; FIFO is used for order allocations.
- Cart records store product IDs and quantities, not trusted prices.
- Checkout requires a delivery quote and idempotency key. Order creation, reservations and cart clearing share a database transaction.
- New orders begin pending/unpaid. Payment state remains separate from order state.
- A verified payment advances fulfilment only after inventory allocations are committed. Otherwise the order is held for authorized review.
- The unpaid inventory reservation period is configurable; the initial default remains 30 minutes.
- A refund does not automatically mean the goods were physically returned. Physical inspection, return disposition and restocking remain an explicit operational step.

## 4. Scalability and timeouts

The API is designed to be stateless and horizontally scalable behind a load balancer. Redis is shared for rate limiting and short-lived coordination. PostgreSQL connection pool sizes, overflow, connection timeout, pool wait timeout, statement timeout and recycling are configurable.

**Important:** pool sizes are per worker process. Total possible connections must be calculated across all replicas and workers. PgBouncer or managed connection pooling is expected for larger deployments. The application cannot independently make a managed PostgreSQL server autoscale; the hosting/database provider must be configured for database compute, storage/IOPS, replicas and autoscaling. No capacity claim for one million simultaneous requests is made without tests on the actual infrastructure.

## 5. Verification performed in this environment

| Check | Result |
|---|---|
| Python `compileall` across app, scripts, migrations and tests | Passed |
| Focused schema, permissions, security policy, upload and MFA tests | 43 passed |
| Static migration graph check in focused tests | Passed; one head and no missing parent revisions |
| Full pytest suite | Not run to completion: PostgreSQL driver `psycopg` is unavailable in this environment |
| Full application import/OpenAPI smoke test | Blocked by unavailable runtime dependencies |
| PostgreSQL migration upgrade/rollback | Not run; no PostgreSQL server available |
| Redis multi-instance/rate-limit integration | Not run; no Redis server available |
| Docker image build/Compose startup | Not run; Docker runtime unavailable |
| Paystack staging verification | Deferred until merchant test credentials are supplied |
| Concurrency/load test | Not run; no representative deployed topology available |

The runtime and development dependency manifests are included. Install `requirements-dev.txt` to run the full suite in a suitable environment. The test suite currently contains 127 test functions; the 43 passing tests are focused checks, not the full suite.

## 6. Remaining release gates

The source implementation is substantially complete, but it is not yet certified for production. Before calling the backend production-ready, the following must be completed:

1. Install the manifests in a clean environment and run the full pytest suite against an isolated PostgreSQL 15 database.
2. Apply every migration from the supplied current schema; verify constraints, indexes, rollback/restore and migration repeatability.
3. Run API import/OpenAPI smoke tests and Docker/Compose startup.
4. Run concurrency tests for simultaneous login, FIFO stock reservation, checkout idempotency, duplicate webhooks, refunds, role changes and session revocation.
5. Run security regression tests for IDOR, role escalation, MFA, CSRF/CORS, rate limits, private-file access, upload abuse and financial-data exposure.
6. Configure Redis, HTTPS origins/hosts, secure cookies, object storage/CDN, monitoring, backups and restore procedures in staging.
7. Run Paystack test-mode initialize/success/failure/duplicate-webhook/invalid-signature/amount-mismatch/delayed-webhook/refund/reconciliation scenarios.
8. Load-test increasing traffic against the real hosting and database tiers; measure p50/p95/p99 latency, throughput, error rates, pool wait, DB connections/locks, Redis latency and worker queue lag.
9. Connect the frontend to the role dashboard, cart/checkout, MFA, payment, tracking and other API contracts. Frontend integration is a separate next phase.

## 7. Credentials and archive boundary

This release candidate contains `.env.example`, not `.env`. Real Paystack/Resend credentials, JWT secrets, MFA encryption keys, database passwords, refresh tokens and private application documents must be restored only through the local secret/environment process or a hosting secret manager. Never copy them into source code, Git or a shared ZIP.

This archive is derived from the sanitized review source supplied for development. When backend acceptance is complete, merge the reviewed source changes into the user's original working project while preserving their real environment file and private assets outside the release archive.
