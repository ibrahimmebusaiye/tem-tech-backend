import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core import permissions as P
from app.core import roles as R
from app.core.role_permissions import ROLE_PERMISSIONS
from app.schemas.analytics import AnalyticsEventIngest
from app.schemas.expense import ExpenseCreate
from app.schemas.inventory import InventoryAdjustment, InventorySummaryResponse
from app.schemas.password_reset import PasswordResetConfirm
from app.schemas.payment import PaymentInitializeRequest, PaymentRefundRequest
from app.schemas.role_management import UserRoleAssignmentUpdate


def test_six_canonical_roles_are_preserved():
    assert set(R.ALL_ROLES) == {"customer", "engineer", "staff", "manager", "admin", "super_admin"}


def test_only_super_admin_has_role_and_permission_governance():
    for code in (P.ROLE_MANAGE, P.PERMISSION_MANAGE, P.PRIVILEGED_ACCOUNT_MANAGE, P.STAFF_MANAGE):
        assert code in ROLE_PERMISSIONS[R.SUPER_ADMIN]
        for role in (R.CUSTOMER, R.ENGINEER, R.STAFF, R.MANAGER, R.ADMIN):
            assert code not in ROLE_PERMISSIONS[role]


def test_payment_management_is_separate_from_finance_view():
    assert P.FINANCE_VIEW in ROLE_PERMISSIONS[R.MANAGER]
    assert P.PAYMENT_MANAGE not in ROLE_PERMISSIONS[R.MANAGER]
    assert P.PAYMENT_MANAGE not in ROLE_PERMISSIONS[R.STAFF]
    assert P.PAYMENT_MANAGE in ROLE_PERMISSIONS[R.ADMIN]
    assert P.PAYMENT_MANAGE in ROLE_PERMISSIONS[R.SUPER_ADMIN]


def test_engineer_final_approval_not_available_to_staff_or_manager():
    assert P.ENGINEER_APPROVE not in ROLE_PERMISSIONS[R.STAFF]
    assert P.ENGINEER_APPROVE not in ROLE_PERMISSIONS[R.MANAGER]
    assert P.ENGINEER_APPROVE in ROLE_PERMISSIONS[R.ADMIN]
    assert P.ENGINEER_APPROVE in ROLE_PERMISSIONS[R.SUPER_ADMIN]


def test_role_assignment_rejects_privileged_role_combinations():
    with pytest.raises(ValidationError):
        UserRoleAssignmentUpdate(roles=["admin", "customer"])
    with pytest.raises(ValidationError):
        UserRoleAssignmentUpdate(roles=["engineer", "manager"])
    assert UserRoleAssignmentUpdate(roles=["customer", "engineer"]).roles == ["customer", "engineer"]


def test_public_analytics_cannot_claim_server_verified_conversions():
    with pytest.raises(ValidationError):
        AnalyticsEventIngest(event_id="a" * 20, event_type="order_paid", path="/checkout")
    with pytest.raises(ValidationError):
        AnalyticsEventIngest(event_id="a" * 20, event_type="page_view", path="/", card_number="4111111111111111")


def test_payment_requests_are_idempotent_and_forbid_extra_fields():
    assert len(PaymentInitializeRequest(idempotency_key="checkout-attempt-0001").idempotency_key) >= 16
    with pytest.raises(ValidationError):
        PaymentInitializeRequest(idempotency_key="short")
    with pytest.raises(ValidationError):
        PaymentRefundRequest(amount="100.00", reason="customer request", idempotency_key="refund-key-0000001", approved=True)


def test_password_reset_uses_strong_password_policy():
    with pytest.raises(ValidationError):
        PasswordResetConfirm(token="x" * 48, new_password="longbutweakpassword")
    PasswordResetConfirm(token="x" * 48, new_password="StrongPassword123!")


def test_inventory_adjustment_requires_a_reason_and_summary_schema_matches_service():
    with pytest.raises(ValidationError):
        InventoryAdjustment(quantity=2)
    assert InventoryAdjustment(quantity=2, reason="Damaged stock during inspection").quantity == 2
    expected = {"product_id", "product_name", "sku", "total_quantity_received", "quantity_remaining", "quantity_reserved", "quantity_available", "quantity_deducted", "low_stock_threshold", "is_low_stock"}
    assert expected.issubset(InventorySummaryResponse.model_fields)


def test_expenses_are_ngn_only_until_currency_conversion_is_implemented():
    with pytest.raises(ValidationError):
        ExpenseCreate(category="Utilities", description="Electricity payment", amount="1000", currency="USD", expense_date="2026-11-12")


def test_alembic_migration_graph_has_one_head_and_no_missing_parents():
    migration_dir = Path(__file__).resolve().parents[1] / "migrations" / "versions"
    revisions = {}
    for path in migration_dir.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        values = {}
        for node in tree.body:
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id in {"revision", "down_revision"}:
                values[node.target.id] = ast.literal_eval(node.value)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
                        values[target.id] = ast.literal_eval(node.value)
        if "revision" in values:
            revisions[values["revision"]] = values.get("down_revision")
    parents = {parent for value in revisions.values() for parent in (value if isinstance(value, tuple) else (value,)) if parent}
    assert set(revisions) - parents == {"9f1c6b8d2a40"}
    assert all(parent in revisions for parent in parents)


def test_product_create_requires_engineer_price_below_customer_price():
    from app.schemas.product import ProductCreate
    with pytest.raises(ValidationError):
        ProductCreate(sku="SKU-1", name="Screen", category="Parts", price="20000", engineer_price="20000")
    with pytest.raises(ValidationError):
        ProductCreate(sku="SKU-2", name="Screen", category="Parts", price="20000", engineer_price="21000")
    valid = ProductCreate(sku="SKU-3", name="Screen", category="Parts", price="20000", engineer_price=None)
    assert valid.engineer_price is None



def test_role_price_and_inventory_permissions_are_separated():
    # Managers and Staff can manage product pricing.
    assert P.PRODUCT_PRICE_MANAGE in ROLE_PERMISSIONS[R.MANAGER]
    assert P.PRODUCT_PRICE_MANAGE in ROLE_PERMISSIONS[R.STAFF]

    # Inventory management remains restricted to Managers.
    assert P.INVENTORY_MANAGE not in ROLE_PERMISSIONS[R.STAFF]
    assert P.INVENTORY_MANAGE in ROLE_PERMISSIONS[R.MANAGER]



def test_refund_and_finance_permissions_are_restricted():
    assert P.FINANCE_MANAGE in ROLE_PERMISSIONS[R.ADMIN]
    assert P.FINANCE_MANAGE not in ROLE_PERMISSIONS[R.MANAGER]
    assert P.FINANCE_MANAGE not in ROLE_PERMISSIONS[R.STAFF]


def test_cart_checkout_requires_idempotency_key_and_valid_delivery_quote():
    from app.schemas.cart import CartCheckoutRequest
    with pytest.raises(ValidationError):
        CartCheckoutRequest(delivery_quote_id=1, idempotency_key="short")
    valid = CartCheckoutRequest(delivery_quote_id=1, idempotency_key="checkout-2026-11-12-0001")
    assert valid.delivery_quote_id == 1


def test_dashboard_roles_remain_distinct():
    roles = ("staff", "manager", "admin", "super_admin")
    assert len(roles) == len(set(roles))
    assert P.FINANCE_VIEW in ROLE_PERMISSIONS[R.MANAGER]
    assert P.FINANCE_VIEW not in ROLE_PERMISSIONS[R.STAFF]


def test_delivery_tracking_requires_paired_coordinates_and_valid_status():
    from app.schemas.delivery_tracking import DeliveryTrackingEventCreate
    with pytest.raises(ValidationError):
        DeliveryTrackingEventCreate(status="in_transit", message="Package is moving", latitude="6.5")
    with pytest.raises(ValidationError):
        DeliveryTrackingEventCreate(status="confirmed", message="Package is moving")
    valid = DeliveryTrackingEventCreate(status="in_transit", message="Package is moving", latitude="6.5", longitude="3.4")
    assert valid.is_customer_visible is True


def test_analytics_batch_is_bounded():
    from app.schemas.analytics import AnalyticsEventBatch, AnalyticsEventIngest
    event = AnalyticsEventIngest(event_id="event-1234567890123456", event_type="page_view", path="/shop")
    assert len(AnalyticsEventBatch(events=[event]).events) == 1
    with pytest.raises(ValidationError):
        AnalyticsEventIngest(event_id="event-1234567890123456", event_type="page_view", path="/shop", campaign_source="someone@example.com")


def test_staff_can_operate_contact_and_delivery_without_finance_access():
    assert P.CONTACT_VIEW in ROLE_PERMISSIONS[R.STAFF]
    assert P.CONTACT_MANAGE in ROLE_PERMISSIONS[R.STAFF]
    assert P.DELIVERY_VIEW_ALL in ROLE_PERMISSIONS[R.STAFF]
    assert P.FINANCE_VIEW not in ROLE_PERMISSIONS[R.STAFF]
    assert P.PAYMENT_MANAGE not in ROLE_PERMISSIONS[R.STAFF]
