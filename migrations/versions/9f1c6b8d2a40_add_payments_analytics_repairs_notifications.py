"""add payments analytics repairs and notifications

Revision ID: 9f1c6b8d2a40
Revises: 8e4b1a7d3c60
Create Date: 2026-11-12
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "9f1c6b8d2a40"
down_revision: str | Sequence[str] | None = "8e4b1a7d3c60"
branch_labels = None
depends_on = None

JSONB = postgresql.JSONB(astext_type=sa.Text())

def upgrade() -> None:
    op.create_table(
        "payment_transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(30), server_default="paystack", nullable=False),
        sa.Column("provider_reference", sa.String(100), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(3), server_default="NGN", nullable=False),
        sa.Column("status", sa.String(30), server_default="initialized", nullable=False),
        sa.Column("authorization_url", sa.Text(), nullable=True),
        sa.Column("provider_transaction_id", sa.String(100), nullable=True),
        sa.Column("channel", sa.String(50), nullable=True),
        sa.Column("provider_response", JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("failure_reason", sa.String(500), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('initialized', 'pending', 'success', 'failed', 'abandoned', 'refunded', 'partially_refunded', 'review')", name="ck_payment_transactions_status"),
        sa.CheckConstraint("amount > 0", name="ck_payment_transactions_amount_positive"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["customer_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("provider_reference", name="uq_payment_transactions_provider_reference"),
        sa.UniqueConstraint("idempotency_key", name="uq_payment_transactions_idempotency_key"),
    )
    op.create_index("ix_payment_transactions_order_id", "payment_transactions", ["order_id"])
    op.create_index("ix_payment_transactions_customer_id", "payment_transactions", ["customer_id"])
    op.create_index("ix_payment_transactions_order_created", "payment_transactions", ["order_id", "created_at"])
    op.create_index("ix_payment_transactions_status_created", "payment_transactions", ["status", "created_at"])

    op.create_table(
        "payment_webhook_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(30), server_default="paystack", nullable=False),
        sa.Column("event_key", sa.String(64), nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.String(1000), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('pending', 'processing', 'processed', 'failed', 'ignored', 'dead_letter')", name="ck_payment_webhook_events_status"),
        sa.UniqueConstraint("event_key", name="uq_payment_webhook_events_event_key"),
    )
    op.create_index("ix_payment_webhook_events_status_created", "payment_webhook_events", ["status", "received_at"])

    op.create_table(
        "payment_refunds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("requested_by_id", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(20), server_default="requested", nullable=False),
        sa.Column("provider_refund_id", sa.String(100), nullable=True),
        sa.Column("provider_response", JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_payment_refunds_amount_positive"),
        sa.CheckConstraint("status IN ('requested', 'pending', 'processed', 'failed', 'review')", name="ck_payment_refunds_status"),
        sa.ForeignKeyConstraint(["payment_id"], ["payment_transactions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["requested_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("idempotency_key", name="uq_payment_refunds_idempotency_key"),
    )
    op.create_index("ix_payment_refunds_payment_id", "payment_refunds", ["payment_id"])
    op.create_index("ix_payment_refunds_requested_by_id", "payment_refunds", ["requested_by_id"])
    op.create_index("ix_payment_refunds_payment_created", "payment_refunds", ["payment_id", "created_at"])
    op.create_index("ix_payment_refunds_created_status", "payment_refunds", ["created_at", "status"])

    op.create_table(
        "analytics_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_id", sa.String(64), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("path", sa.String(500), nullable=False),
        sa.Column("visitor_hash", sa.String(64), nullable=True),
        sa.Column("session_hash", sa.String(64), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("referrer_domain", sa.String(255), nullable=True),
        sa.Column("campaign_source", sa.String(100), nullable=True),
        sa.Column("campaign_medium", sa.String(100), nullable=True),
        sa.Column("campaign_name", sa.String(100), nullable=True),
        sa.Column("metadata_json", JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("event_type IN ('page_view', 'product_view', 'search', 'add_to_cart', 'begin_checkout', 'click', 'session_start', 'order_created', 'order_paid', 'registration_completed', 'engineer_application_submitted')", name="ck_analytics_events_event_type"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("event_id", name="uq_analytics_events_event_id"),
    )
    op.create_index("ix_analytics_events_visitor_hash", "analytics_events", ["visitor_hash"])
    op.create_index("ix_analytics_events_type_created", "analytics_events", ["event_type", "created_at"])
    op.create_index("ix_analytics_events_visitor_created", "analytics_events", ["visitor_hash", "created_at"])
    op.create_index("ix_analytics_events_product_created", "analytics_events", ["product_id", "created_at"])

    op.create_table(
        "repair_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reference", sa.String(40), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(30), nullable=False),
        sa.Column("device_type", sa.String(100), nullable=False),
        sa.Column("device_model", sa.String(150), nullable=False),
        sa.Column("issue_description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(30), server_default="submitted", nullable=False),
        sa.Column("assigned_to_id", sa.Integer(), nullable=True),
        sa.Column("internal_notes", sa.Text(), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('submitted', 'reviewing', 'awaiting_device', 'in_repair', 'ready_for_collection', 'completed', 'cancelled')", name="ck_repair_requests_status"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assigned_to_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("reference", name="uq_repair_requests_reference"),
    )
    op.create_index("ix_repair_requests_user_id", "repair_requests", ["user_id"])
    op.create_index("ix_repair_requests_email", "repair_requests", ["email"])
    op.create_index("ix_repair_requests_reference", "repair_requests", ["reference"])
    op.create_index("ix_repair_requests_status_created", "repair_requests", ["status", "created_at"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("notification_type", sa.String(60), nullable=False),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("data", JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"])
    op.create_index("ix_notifications_user_read_created", "notifications", ["user_id", "read_at", "created_at"])

    op.create_table(
        "email_outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("recipient", sa.String(255), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("text_body", sa.Text(), nullable=False),
        sa.Column("html_body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(1000), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'sending', 'sent', 'failed', 'dead_letter')", name="ck_email_outbox_status"),
    )
    op.create_index("ix_email_outbox_status_next_attempt", "email_outbox", ["status", "next_attempt_at"])

    op.create_table(
        "inventory_movements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("inventory_batch_id", sa.Integer(), nullable=True),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("movement_type", sa.String(30), nullable=False),
        sa.Column("quantity_delta", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=True),
        sa.Column("reference", sa.String(100), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("movement_type IN ('receipt', 'sale', 'adjustment', 'reservation_commit', 'return_restock')", name="ck_inventory_movements_type"),
        sa.CheckConstraint("quantity_delta <> 0", name="ck_inventory_movements_quantity_nonzero"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["inventory_batch_id"], ["inventory_batches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_inventory_movements_product_id", "inventory_movements", ["product_id"])
    op.create_index("ix_inventory_movements_inventory_batch_id", "inventory_movements", ["inventory_batch_id"])
    op.create_index("ix_inventory_movements_order_id", "inventory_movements", ["order_id"])
    op.create_index("ix_inventory_movements_actor_user_id", "inventory_movements", ["actor_user_id"])
    op.create_index("ix_inventory_movements_product_created", "inventory_movements", ["product_id", "created_at"])
    op.create_index("ix_inventory_movements_batch_created", "inventory_movements", ["inventory_batch_id", "created_at"])

    op.create_table(
        "expenses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(3), server_default="NGN", nullable=False),
        sa.Column("expense_date", sa.Date(), nullable=False),
        sa.Column("reference", sa.String(100), nullable=True),
        sa.Column("status", sa.String(20), server_default="recorded", nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=False),
        sa.Column("voided_by_id", sa.Integer(), nullable=True),
        sa.Column("void_reason", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_expenses_amount_positive"),
        sa.CheckConstraint("status IN ('recorded', 'voided')", name="ck_expenses_status"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["voided_by_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_expenses_category", "expenses", ["category"])
    op.create_index("ix_expenses_date_status", "expenses", ["expense_date", "status"])

    op.add_column("users", sa.Column("mfa_enabled", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("users", sa.Column("mfa_secret_encrypted", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("mfa_last_used_step", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("mfa_recovery_codes", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.add_column("user_sessions", sa.Column("mfa_verified_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("orders", sa.Column("checkout_idempotency_key", sa.String(100), nullable=True))
    op.create_unique_constraint("uq_orders_checkout_idempotency_key", "orders", ["checkout_idempotency_key"])

    op.create_table(
        "carts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", name="uq_carts_user_id"),
    )
    op.create_index("ix_carts_user_id", "carts", ["user_id"])

    op.create_table(
        "cart_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cart_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_cart_items_quantity_positive"),
        sa.ForeignKeyConstraint(["cart_id"], ["carts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("cart_id", "product_id", name="uq_cart_items_cart_product"),
    )
    op.create_index("ix_cart_items_cart_id", "cart_items", ["cart_id"])
    op.create_index("ix_cart_items_product_id", "cart_items", ["product_id"])
    op.create_index("ix_cart_items_cart_updated", "cart_items", ["cart_id", "updated_at"])

    op.create_table(
        "contact_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reference", sa.String(40), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("subject", sa.String(180), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(30), server_default="open", nullable=False),
        sa.Column("assigned_to_id", sa.Integer(), nullable=True),
        sa.Column("internal_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('open', 'in_progress', 'resolved', 'closed')", name="ck_contact_messages_status"),
        sa.ForeignKeyConstraint(["assigned_to_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("reference", name="uq_contact_messages_reference"),
    )
    op.create_index("ix_contact_messages_email", "contact_messages", ["email"])
    op.create_index("ix_contact_messages_status_created", "contact_messages", ["status", "created_at"])

    # Backfill a truthful opening movement history for inventory already in the database.
    op.execute("""
        INSERT INTO inventory_movements
            (product_id, inventory_batch_id, movement_type, quantity_delta, unit_cost, reference, note, created_at)
        SELECT product_id, id, 'receipt', quantity_received, unit_cost, reference,
               'Historical inventory receipt backfill', received_at
        FROM inventory_batches
        WHERE quantity_received > 0
    """)
    op.execute("""
        INSERT INTO inventory_movements
            (product_id, inventory_batch_id, order_id, movement_type, quantity_delta, unit_cost, reference, note, created_at)
        SELECT oi.product_id, a.inventory_batch_id, oi.order_id, 'sale', -SUM(a.quantity),
               a.unit_cost, o.order_number, 'Historical FIFO order allocation backfill', o.created_at
        FROM order_item_batch_allocations a
        JOIN order_items oi ON oi.id = a.order_item_id
        JOIN orders o ON o.id = oi.order_id
        GROUP BY oi.product_id, a.inventory_batch_id, oi.order_id, a.unit_cost, o.order_number, o.created_at
    """)
    op.execute("""
        WITH sold AS (
            SELECT inventory_batch_id, SUM(quantity) AS quantity_sold
            FROM order_item_batch_allocations
            GROUP BY inventory_batch_id
        )
        INSERT INTO inventory_movements
            (product_id, inventory_batch_id, movement_type, quantity_delta, unit_cost, reference, note, created_at)
        SELECT b.product_id, b.id, 'adjustment',
               -(b.quantity_received - b.quantity_remaining - COALESCE(s.quantity_sold, 0)),
               b.unit_cost, 'HISTORICAL',
               'Historical stock deduction without a linked order allocation; original reason unavailable', now()
        FROM inventory_batches b
        LEFT JOIN sold s ON s.inventory_batch_id = b.id
        WHERE b.quantity_received - b.quantity_remaining - COALESCE(s.quantity_sold, 0) > 0
    """)


def downgrade() -> None:
    op.drop_index("ix_cart_items_cart_updated", table_name="cart_items")
    op.drop_index("ix_cart_items_product_id", table_name="cart_items")
    op.drop_index("ix_cart_items_cart_id", table_name="cart_items")
    op.drop_table("cart_items")
    op.drop_index("ix_carts_user_id", table_name="carts")
    op.drop_table("carts")
    op.drop_column("user_sessions", "mfa_verified_at")
    op.drop_column("users", "mfa_recovery_codes")
    op.drop_column("users", "mfa_last_used_step")
    op.drop_column("users", "mfa_secret_encrypted")
    op.drop_column("users", "mfa_enabled")
    op.drop_constraint("uq_orders_checkout_idempotency_key", "orders", type_="unique")
    op.drop_column("orders", "checkout_idempotency_key")
    op.drop_index("ix_contact_messages_status_created", table_name="contact_messages")
    op.drop_index("ix_contact_messages_email", table_name="contact_messages")
    op.drop_table("contact_messages")
    op.drop_index("ix_expenses_date_status", table_name="expenses")
    op.drop_index("ix_expenses_category", table_name="expenses")
    op.drop_table("expenses")
    op.drop_index("ix_inventory_movements_batch_created", table_name="inventory_movements")
    op.drop_index("ix_inventory_movements_product_created", table_name="inventory_movements")
    op.drop_index("ix_inventory_movements_actor_user_id", table_name="inventory_movements")
    op.drop_index("ix_inventory_movements_order_id", table_name="inventory_movements")
    op.drop_index("ix_inventory_movements_inventory_batch_id", table_name="inventory_movements")
    op.drop_index("ix_inventory_movements_product_id", table_name="inventory_movements")
    op.drop_table("inventory_movements")
    op.drop_index("ix_email_outbox_status_next_attempt", table_name="email_outbox")
    op.drop_table("email_outbox")
    op.drop_index("ix_notifications_user_read_created", table_name="notifications")
    op.drop_index("ix_notifications_user_created", table_name="notifications")
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_repair_requests_status_created", table_name="repair_requests")
    op.drop_index("ix_repair_requests_reference", table_name="repair_requests")
    op.drop_index("ix_repair_requests_email", table_name="repair_requests")
    op.drop_index("ix_repair_requests_user_id", table_name="repair_requests")
    op.drop_table("repair_requests")
    op.drop_index("ix_analytics_events_product_created", table_name="analytics_events")
    op.drop_index("ix_analytics_events_visitor_created", table_name="analytics_events")
    op.drop_index("ix_analytics_events_type_created", table_name="analytics_events")
    op.drop_index("ix_analytics_events_visitor_hash", table_name="analytics_events")
    op.drop_table("analytics_events")
    op.drop_index("ix_payment_refunds_created_status", table_name="payment_refunds")
    op.drop_index("ix_payment_refunds_payment_created", table_name="payment_refunds")
    op.drop_index("ix_payment_refunds_requested_by_id", table_name="payment_refunds")
    op.drop_index("ix_payment_refunds_payment_id", table_name="payment_refunds")
    op.drop_table("payment_refunds")
    op.drop_index("ix_payment_webhook_events_status_created", table_name="payment_webhook_events")
    op.drop_table("payment_webhook_events")
    op.drop_index("ix_payment_transactions_status_created", table_name="payment_transactions")
    op.drop_index("ix_payment_transactions_order_created", table_name="payment_transactions")
    op.drop_index("ix_payment_transactions_customer_id", table_name="payment_transactions")
    op.drop_index("ix_payment_transactions_order_id", table_name="payment_transactions")
    op.drop_table("payment_transactions")
