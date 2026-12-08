import pytest
from pydantic import ValidationError

from app.core import permissions as P
from app.core import roles as R
from app.core.role_permissions import ROLE_PERMISSIONS
from app.schemas.auth import CustomerRegisterRequest
from app.schemas.order import OrderItemResponse, OrderResponse
from app.schemas.password_reset import PasswordResetConfirm
from app.schemas.product import ProductCreate, PublicProductResponse
from app.schemas.staff import StaffCreate
from app.schemas.system_setting import InventoryReservationSettingUpdate


def test_only_super_admin_can_manage_role_and_permission_configuration():
    for permission in (
        P.ROLE_MANAGE,
        P.PERMISSION_MANAGE,
        P.PRIVILEGED_ACCOUNT_MANAGE,
        P.STAFF_MANAGE,
    ):
        assert permission in ROLE_PERMISSIONS[R.SUPER_ADMIN]
        for role in (R.CUSTOMER, R.ENGINEER, R.STAFF, R.MANAGER, R.ADMIN):
            assert permission not in ROLE_PERMISSIONS[role]


def test_only_admin_and_super_admin_can_view_audit_logs():
    assert P.AUDIT_VIEW not in ROLE_PERMISSIONS[R.MANAGER]
    assert P.AUDIT_VIEW not in ROLE_PERMISSIONS[R.STAFF]
    assert P.AUDIT_VIEW in ROLE_PERMISSIONS[R.ADMIN]
    assert P.AUDIT_VIEW in ROLE_PERMISSIONS[R.SUPER_ADMIN]


def test_staff_and_manager_cannot_make_final_engineer_decisions():
    assert P.ENGINEER_APPROVE not in ROLE_PERMISSIONS[R.STAFF]
    assert P.ENGINEER_APPROVE not in ROLE_PERMISSIONS[R.MANAGER]
    assert P.ENGINEER_APPROVE in ROLE_PERMISSIONS[R.ADMIN]
    assert P.ENGINEER_APPROVE in ROLE_PERMISSIONS[R.SUPER_ADMIN]


def test_staff_cannot_access_financial_reports_or_inventory_costs():
    assert P.FINANCE_VIEW not in ROLE_PERMISSIONS[R.STAFF]
    assert P.INVENTORY_COST_VIEW not in ROLE_PERMISSIONS[R.STAFF]


def test_customer_registration_rejects_client_supplied_role():
    with pytest.raises(ValidationError):
        CustomerRegisterRequest(
            first_name="Test",
            last_name="Customer",
            email="test@example.com",
            password="StrongPassword123!",
            role=R.SUPER_ADMIN,
        )


def test_staff_invitation_does_not_accept_client_supplied_password():
    with pytest.raises(ValidationError):
        StaffCreate(
            first_name="Test",
            last_name="Staff",
            email="staff@example.com",
            role=R.STAFF,
            password="StrongPassword123!",
        )


def test_product_engineer_price_is_optional():
    product = ProductCreate(
        sku="SKU-001",
        name="Test Product",
        category="Accessories",
        price="100.00",
    )
    assert product.engineer_price is None


def test_initial_stock_requires_batch_unit_cost():
    with pytest.raises(ValidationError):
        ProductCreate(
            sku="SKU-002",
            name="Test Product",
            category="Accessories",
            price="100.00",
            initial_stock_quantity=5,
        )


def test_public_product_schema_excludes_internal_pricing_and_thresholds():
    assert "engineer_price" not in PublicProductResponse.model_fields
    assert "low_stock_threshold" not in PublicProductResponse.model_fields


def test_order_api_schemas_do_not_expose_internal_profit_fields():
    for field in ("cost_of_goods_sold", "gross_profit", "revenue"):
        assert field not in OrderResponse.model_fields
        assert field not in OrderItemResponse.model_fields


def test_product_create_rejects_unsafe_image_urls():
    with pytest.raises(ValidationError):
        ProductCreate(
            sku="SKU-UNSAFE",
            name="Unsafe Image",
            category="Accessories",
            price="100.00",
            image_url="javascript:alert(1)",
        )


def test_product_create_accepts_costed_initial_stock_batch():
    product = ProductCreate(
        sku="SKU-STOCK",
        name="Stocked Product",
        category="Accessories",
        price="100.00",
        initial_stock_quantity=4,
        initial_stock_unit_cost="45.00",
    )
    assert product.initial_stock_quantity == 4
    assert str(product.initial_stock_unit_cost) == "45.00"


def test_password_reset_requires_a_long_password_and_rejects_extra_fields():
    with pytest.raises(ValidationError):
        PasswordResetConfirm(token="x" * 48, new_password="short")
    with pytest.raises(ValidationError):
        PasswordResetConfirm(
            token="x" * 48,
            new_password="A sufficiently long password 123!",
            role=R.SUPER_ADMIN,
        )


def test_system_settings_permissions_are_role_scoped():
    assert P.SYSTEM_SETTINGS_VIEW in ROLE_PERMISSIONS[R.MANAGER]
    assert P.SYSTEM_SETTINGS_MANAGE not in ROLE_PERMISSIONS[R.MANAGER]
    assert P.SYSTEM_SETTINGS_MANAGE in ROLE_PERMISSIONS[R.ADMIN]
    assert P.SYSTEM_SETTINGS_MANAGE in ROLE_PERMISSIONS[R.SUPER_ADMIN]
    assert P.SYSTEM_SETTINGS_MANAGE not in ROLE_PERMISSIONS[R.STAFF]


def test_inventory_reservation_duration_is_bounded():
    assert InventoryReservationSettingUpdate(minutes=30).minutes == 30
    with pytest.raises(ValidationError):
        InventoryReservationSettingUpdate(minutes=0)
    with pytest.raises(ValidationError):
        InventoryReservationSettingUpdate(minutes=1441)
