# TEM-TECH Backend — Security, Operations and Scalability

## 1. Role and authorization model

The backend recognizes exactly six roles: `customer`, `engineer`, `staff`, `manager`, `admin`, and `super_admin`.

- Public registration creates only a Customer account. Request payloads reject extra role fields.
- A Customer cannot promote themselves or choose a privileged role.
- Staff, Manager and Admin accounts are invited by Super Admin and activate their own accounts through a one-time invitation.
- Only Super Admin can create staff accounts, change privileged role assignments, and govern the role/permission model.
- Admin makes final engineer application decisions. Staff and Manager can screen applications but cannot approve them.
- Engineer role assignment is accepted only when the applicant has a final approved application. Suspension removes the Engineer role, revokes sessions and is audited.
- Super Admin endpoints perform an explicit `super_admin` role check in addition to checking the permission. The last active Super Admin cannot be demoted.
- Role changes and account deactivation revoke active sessions and clear refresh-token hashes.
- Permission assignments are synchronized from version-controlled `ROLE_PERMISSIONS`; they are not editable through a normal staff/admin screen.

Sensitive permissions are deliberately separate. `payment:manage` and `finance:manage` are not implied by `finance:view`. Manager can view finance/payment reports but cannot initiate refunds or manage payment reconciliation. Staff cannot access finance totals or inventory acquisition costs.

## 2. Authentication and account security

- Argon2 password hashing; registration, staff activation and password reset require strong passwords.
- Short-lived access JWTs are bound to a database-backed session and token JTI.
- High-entropy refresh tokens are stored only as SHA-256 hashes in HttpOnly cookies, rotated on use, and checked for replay.
- Refresh sessions have an absolute expiry. Logout, logout-all, password reset, account deactivation and role changes revoke sessions.
- Email verification uses expiring six-digit codes, keyed hashes, bounded attempts and resend cooldowns; registration and resend queue email through the transactional outbox.
- Manager, Admin and Super Admin accounts must enroll in TOTP MFA before using protected endpoints. MFA secrets are encrypted at rest with `MFA_ENCRYPTION_KEY`; TOTP codes cannot be replayed in the same time step. One-time recovery codes are stored as hashes. A Super Admin can reset another privileged user's MFA, revoking that user's sessions; self-reset is not available.
- Password-reset links are one-time, expiring and HMAC-hashed; reset revokes active sessions.
- Login, registration, email verification, password reset and staff activation have shared Redis rate limits. Staging/production cannot start without Redis rate limiting configured to fail closed.
- Browser refresh/logout operations require a trusted configured origin. Production cookies must be Secure.
- Request IDs and security headers are attached to API responses. Production HSTS is enabled.

## 3. Payment and transaction controls

- Paystack is disabled by default. Enabling it requires `PAYSTACK_SECRET_KEY`.
- Production configuration rejects a test secret key; use a test key in staging.
- Payment amount and currency are calculated from the database order, not trusted from the browser.
- Paystack initialization creates a unique provider reference and requires a client idempotency key.
- The API independently verifies reference, provider success state, exact amount and currency before recording payment success.
- Paystack webhook signatures use HMAC-SHA512 over the raw body. Invalid signatures are rejected. Stored webhook payloads are minimized and exclude authorization/card metadata.
- Webhook events are persisted before acknowledgment and processed by a separate worker with bounded retries and a dead-letter state.
- A verified payment confirms an order only when its inventory reservations can be committed. If stock reservations expired or stock cannot be committed, the order enters `payment_review`; authorized inventory managers can resolve it after stock is available.
- A late payment for a cancelled/closed order is never silently reopened; it is held for review.
- Duplicate successful charges are audited for refund review.
- Refunds are initiated only by users with `payment:manage`, are idempotent, and remain pending/review until provider confirmation. Refunds are not automatically treated as returned physical stock.
- A browser redirect or success page never changes payment status.
- Refunds change payment/receipt state but do not automatically cancel fulfilment or restock inventory. A formal return/cancellation disposition must be recorded by authorized operations until the business return policy and physical inspection workflow are implemented. Do not treat a refund alone as proof that goods were returned to stock.

## 4. Orders and inventory

- Order status and payment status are separate.
- The intended fulfilment sequence is `pending` → `confirmed` → `processing` → `ready_for_dispatch` → `dispatched` → `delivered`. Cancellation/expiry/review states are handled separately.
- Only orders with a verified payment balance (`paid` or `partially_refunded`) and committed inventory allocations can enter processing.
- Customer/engineer price is chosen by the backend from the user's approved status. Product price snapshots remain on the order.
- Persistent carts store only product IDs and quantities. Prices and stock are recalculated by the backend. Cart-to-order checkout uses a client idempotency key and clears the cart in the same transaction as order creation.
- Engineer price is optional and, when present, must be below the customer price.
- Inventory is recorded in costed batches. FIFO allocation uses row locks and reservation-aware availability.
- Initial stock and later receipts create inventory batches and receipt movements. Verified sales and manual write-offs create distinct movement records.
- Manual stock deductions require a reason and are adjustments, not fake sales. Sales must use the order/payment workflow.
- Unpaid reservation duration is configurable in system settings (initial default 30 minutes), not hardcoded. Expiry and release operations are idempotent and use `SKIP LOCKED` for worker concurrency.
- Historical inventory movements are backfilled from batch receipts, known order allocations and unclassified historical deductions during migration. The migration explicitly labels deductions whose original reason is unavailable.

## 5. Customer data and private files

- Customer-facing order schemas must not expose COGS or gross profit.
- Public catalogue responses omit engineer-only prices, internal low-stock thresholds, supplier details and acquisition costs.
- Inventory batch costs and supplier information require `inventory:cost_view`.
- Engineer selfie, optional business logo and supporting evidence are stored outside public static media. Download routes require engineer-review permission, return attachment responses, and audit downloads.
- Private image uploads are decoded, dimension-limited, re-encoded to WebP and stripped of EXIF metadata. Evidence files are size-limited; PDFs are served as attachments, not embedded from a public URL.
- Public product images use generated filenames and WebP re-encoding. In multi-instance production, use shared persistent object storage (S3-compatible) and a CDN rather than per-container local disk.

## 6. Finance and reporting

- Finance totals distinguish verified receipts, processed refunds, product COGS, gross profit and recorded expenses.
- Expenses are recorded in NGN until an FX conversion/revaluation model is implemented; mixed-currency expense totals are rejected.
- Finance reports are restricted by `finance:view`; expense creation/voiding requires `finance:manage`. Finance dashboards default to a rolling 30-day period and accept bounded custom date ranges to avoid unbounded dashboard scans.
- Voiding is audited; expense rows are not physically deleted.
- Inventory reporting is paginated and distinguishes sales from stock adjustments.
- Analytics distinguishes visitor/page/product/cart/checkout events from server-confirmed order-paid events. Public ingestion cannot claim `order_paid`; only backend payment verification creates that event. Visitor/session identifiers are hashed, and raw IP addresses are not stored in analytics events.

## 7. Database connection and horizontal scaling

`DB_POOL_SIZE` and `DB_MAX_OVERFLOW` apply **per API worker process**, not globally. Maximum API connections are approximately:

`instance_count × workers_per_instance × (DB_POOL_SIZE + DB_MAX_OVERFLOW)`

Also reserve PostgreSQL connections for payment/email/maintenance workers, migrations, monitoring and administration.

Do not create one PostgreSQL connection per active visitor and do not set the pool to 1,000 because 1,000 people are online. Use a bounded SQLAlchemy pool and PgBouncer/managed connection pooling when running multiple API instances. Size the pooler against PostgreSQL `max_connections`.

Application capacity can scale horizontally through the hosting platform's autoscaler (CPU, memory, request concurrency or queue depth). PostgreSQL capacity must be scaled independently through the managed database tier, storage/IOPS configuration, replicas and connection pooler. A normal application cannot safely make PostgreSQL expand itself just by changing a connection-pool number. Configure the hosting/database provider's autoscaling or scaling policy explicitly.

For future very high traffic, the next scale stages are:

1. Multiple stateless API instances behind a load balancer.
2. Shared Redis for rate limits/cache/short-lived coordination.
3. PgBouncer or managed connection pooling; monitor pool wait time and database active connections.
4. Object storage + CDN for images and downloads.
5. Background workers for email, payment webhooks, analytics rollups and slow business tasks.
6. Read replicas for read-heavy reporting where consistency requirements permit.
7. Partition/roll up high-volume analytics events and archive raw events by retention policy.
8. Add caching for stable catalogue and dashboard aggregates only with clear invalidation rules.

No claim is made that one database configuration will automatically handle one million simultaneous requests. That target requires load tests on the actual hosting topology, database tier, Redis, worker count, Argon2 cost and network.

## 8. Timeouts and dashboard responsiveness

- `DB_CONNECT_TIMEOUT_SECONDS`: PostgreSQL connection establishment.
- `DB_POOL_TIMEOUT_SECONDS`: wait for an available pooled connection.
- `DB_STATEMENT_TIMEOUT_MS`: PostgreSQL statement execution ceiling.
- `DB_POOL_RECYCLE_SECONDS`: connection recycle interval.
- `pool_pre_ping`: detects stale pooled connections.
- Dashboard counters use aggregate queries rather than one query per displayed counter.
- List APIs, cart product lookup and inventory reports are bounded/paginated. Do not return all customers, orders, inventory movements or analytics events in a single request.
- Customer, Engineer, Staff, Manager, Admin and Super Admin dashboard endpoints are separate; Staff dashboard payloads contain no finance totals. `/api/v1/dashboards/me` selects the appropriate dashboard after checking the account's actual role.
- Public contact and repair forms are stored as backend records and rate-limited; delivery tracking exposes only customer-visible events and does not expose recipient addresses or phone numbers.
- Public analytics supports batches of up to 50 events per request. Event IDs are idempotent, visitor/session identifiers are hashed, paths have query strings stripped, and metadata is allow-listed to reduce accidental PII collection.
- Use `/health/live` for process liveness and `/health/ready` for database plus configured Redis readiness.
- The reverse proxy/load balancer must have upstream connect/read timeouts aligned with measured API response times. Do not hide a slow query by only increasing the browser timeout; inspect query plans, indexes, locks and pool wait time.
- `/api/v1/dashboards/me` currently uses aggregate database queries; it is not a proof of capacity at any traffic level. Benchmark it against production-like data before setting autoscaling thresholds.

## 9. Workers and deployment

One-off release steps:

1. Provision PostgreSQL 15, Redis and persistent/object storage.
2. Put secrets in the hosting secret manager.
3. Run `alembic upgrade head` once as a release job.
4. Run `python -m scripts.seed_roles_permissions` after migrations and whenever the version-controlled permission matrix changes.
5. Bootstrap the first Super Admin once using the protected bootstrap script.
6. Deploy stateless API instances.
7. Run the payment webhook worker and email outbox worker as separate processes.
8. Run `scripts.run_maintenance` every minute.
9. Verify health endpoints, logs, database backups and restore procedure.

Do not run schema migrations concurrently from every web worker/replica in production. The included Compose command is a local-development convenience only.

## 10. Release gates not yet proven by source-only checks

The sanitized source archive cannot prove live infrastructure behavior. Before production, perform:

- PostgreSQL 15 migration upgrade from the current schema and rollback/restore rehearsal.
- Full pytest suite against an isolated PostgreSQL test database.
- Concurrency tests for FIFO reservations, simultaneous checkout, payment webhook duplicates, refunds and role/session revocation.
- Security regression tests for IDOR, role escalation, private file access, CSRF, CORS, upload abuse and financial data exposure.
- Paystack staging tests with real test credentials: initialize, success, failure, duplicate webhook, invalid signature, amount mismatch, delayed webhook, refund and reconciliation.
- Redis failure tests and rate-limit behavior across multiple API instances.
- Load tests at increasing concurrency, including 1,000 simultaneous login attempts and representative browsing/checkout traffic. Measure p50/p95/p99 latency, throughput, 4xx/5xx rate, CPU, memory, pool wait, database connections, lock waits, Redis latency and queue lag.
- Backup/restore test, monitoring/alerts, secret rotation and production rollback plan.

A source ZIP and passing unit tests are not equivalent to production certification.
