import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.dependencies.auth import get_current_user
from app.api.routes.delivery import router as delivery_router
from app.core.roles import CUSTOMER, STAFF, MANAGER
from app.database.session import engine, get_db
from app.models.delivery import DeliveryZone, PickupPoint
from app.models.role import Role, UserRole
from app.models.user import User
from app.services.permission_service import seed_roles_and_permissions


@pytest.fixture
def db():
    connection = engine.connect()
    transaction = connection.begin()

    from sqlalchemy.orm import Session

    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
    )

    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def create_test_user(db, email, role_name):
    # Ensure all current permissions and role assignments exist.
    seed_roles_and_permissions(db)

    role = db.scalar(
        select(Role).where(Role.name == role_name)
    )

    assert role is not None, f"Role '{role_name}' is missing."

    user = User(
        first_name="Delivery",
        last_name="Test",
        email=email,
        password_hash="test-password-hash",
        is_active=True,
        is_email_verified=True,
    )

    db.add(user)
    db.flush()

    db.add(
        UserRole(
            user_id=user.id,
            role_id=role.id,
        )
    )

    db.flush()

    return user


@pytest.fixture
def make_client(db):
    def create_client(user):
        app = FastAPI()
        app.include_router(delivery_router)

        def override_current_user():
            return user

        def override_db():
            yield db

        app.dependency_overrides[get_current_user] = (
            override_current_user
        )

        app.dependency_overrides[get_db] = override_db

        return TestClient(app)

    return create_client


def create_zone(
    db,
    code,
    name,
    delivery_method="home_delivery",
    is_active=True,
):
    zone = DeliveryZone(
        code=code,
        name=name,
        delivery_method=delivery_method,
        default_pricing_method="distance_based",
        country="Nigeria",
        state="Kwara",
        city="Ilorin",
        is_active=is_active,
    )

    db.add(zone)
    db.flush()

    return zone


def create_pickup_point(
    db,
    zone_id,
    code,
    name,
    is_approved,
    is_active,
):
    pickup_point = PickupPoint(
        code=code,
        delivery_zone_id=zone_id,
        name=name,
        address_line="Main transport park",
        city="Ilorin",
        state="Kwara",
        country="Nigeria",
        is_approved=is_approved,
        is_active=is_active,
    )

    db.add(pickup_point)
    db.flush()

    return pickup_point


# ============================================================
# CUSTOMER ACCESS
# ============================================================

def test_customer_can_only_view_active_delivery_zones(
    db,
    make_client,
):
    customer = create_test_user(
        db,
        "delivery-customer-zones@example.com",
        CUSTOMER,
    )

    create_zone(
        db,
        "TEST-ACTIVE-ZONE",
        "Active Ilorin Zone",
        is_active=True,
    )

    create_zone(
        db,
        "TEST-INACTIVE-ZONE",
        "Inactive Malete Zone",
        is_active=False,
    )

    with make_client(customer) as client:
        response = client.get("/delivery/zones")

    assert response.status_code == 200

    zones = response.json()

    assert len(zones) == 1
    assert zones[0]["code"] == "TEST-ACTIVE-ZONE"


def test_customer_cannot_create_delivery_zone(
    db,
    make_client,
):
    customer = create_test_user(
        db,
        "delivery-customer-create@example.com",
        CUSTOMER,
    )

    payload = {
        "code": "CUSTOMER-CREATED-ZONE",
        "name": "Unauthorized Zone",
        "delivery_method": "home_delivery",
        "default_pricing_method": "distance_based",
        "country": "Nigeria",
        "state": "Kwara",
        "city": "Ilorin",
    }

    with make_client(customer) as client:
        response = client.post(
            "/delivery/zones",
            json=payload,
        )

    assert response.status_code == 403


def test_customer_cannot_access_admin_delivery_zones(
    db,
    make_client,
):
    customer = create_test_user(
        db,
        "delivery-customer-admin@example.com",
        CUSTOMER,
    )

    with make_client(customer) as client:
        response = client.get("/delivery/admin/zones")

    assert response.status_code == 403


def test_customer_cannot_see_unapproved_pickup_points(
    db,
    make_client,
):
    customer = create_test_user(
        db,
        "delivery-customer-pickup@example.com",
        CUSTOMER,
    )

    active_zone = create_zone(
        db,
        "TEST-PARK-ACTIVE",
        "Active Park Zone",
        delivery_method="park_to_park",
        is_active=True,
    )

    inactive_zone = create_zone(
        db,
        "TEST-PARK-INACTIVE",
        "Inactive Park Zone",
        delivery_method="park_to_park",
        is_active=False,
    )

    create_pickup_point(
        db,
        active_zone.id,
        "TEST-PICKUP-APPROVED",
        "Approved Transport Park",
        is_approved=True,
        is_active=True,
    )

    create_pickup_point(
        db,
        active_zone.id,
        "TEST-PICKUP-UNAPPROVED",
        "Unapproved Transport Park",
        is_approved=False,
        is_active=False,
    )

    create_pickup_point(
        db,
        inactive_zone.id,
        "TEST-PICKUP-INACTIVE-ZONE",
        "Pickup in Inactive Zone",
        is_approved=True,
        is_active=True,
    )

    with make_client(customer) as client:
        response = client.get("/delivery/pickup-points")

    assert response.status_code == 200

    pickup_points = response.json()

    assert len(pickup_points) == 1
    assert (
        pickup_points[0]["code"]
        == "TEST-PICKUP-APPROVED"
    )


# ============================================================
# STAFF ACCESS
# ============================================================

def test_staff_cannot_create_pickup_points(
    db,
    make_client,
):
    staff_user = create_test_user(
        db,
        "delivery-staff-create@example.com",
        STAFF,
    )

    payload = {
        "code": "STAFF-CREATED-PICKUP",
        "delivery_zone_id": 1,
        "name": "Unauthorized Park",
        "address_line": "Main transport park",
        "city": "Ilorin",
        "state": "Kwara",
        "country": "Nigeria",
    }

    with make_client(staff_user) as client:
        response = client.post(
            "/delivery/pickup-points",
            json=payload,
        )

    assert response.status_code == 403


def test_staff_cannot_approve_pickup_points(
    db,
    make_client,
):
    staff_user = create_test_user(
        db,
        "delivery-staff-approve@example.com",
        STAFF,
    )

    with make_client(staff_user) as client:
        response = client.patch(
            "/delivery/pickup-points/1/approval",
            json={"approved": True},
        )

    assert response.status_code == 403


# ============================================================
# MANAGER ACCESS
# ============================================================

def test_manager_can_create_delivery_zone(
    db,
    make_client,
):
    manager = create_test_user(
        db,
        "delivery-manager-create@example.com",
        MANAGER,
    )

    payload = {
        "code": "MANAGER-CREATED-ZONE",
        "name": "Manager Test Zone",
        "delivery_method": "home_delivery",
        "default_pricing_method": "distance_based",
        "country": "Nigeria",
        "state": "Kwara",
        "city": "Ilorin",
    }

    with make_client(manager) as client:
        response = client.post(
            "/delivery/zones",
            json=payload,
        )

    assert response.status_code == 201

    result = response.json()

    assert result["code"] == "MANAGER-CREATED-ZONE"

    # Newly created zones must remain inactive
    # until their delivery coverage is configured.
    assert result["is_active"] is False


def test_manager_can_approve_pickup_point(
    db,
    make_client,
):
    manager = create_test_user(
        db,
        "delivery-manager-approve@example.com",
        MANAGER,
    )

    zone = create_zone(
        db,
        "MANAGER-APPROVAL-ZONE",
        "Manager Approval Zone",
        delivery_method="park_to_park",
        is_active=True,
    )

    pickup_point = create_pickup_point(
        db,
        zone.id,
        "MANAGER-APPROVAL-PICKUP",
        "Manager Approval Park",
        is_approved=False,
        is_active=False,
    )

    with make_client(manager) as client:
        response = client.patch(
            f"/delivery/pickup-points/{pickup_point.id}/approval",
            json={"approved": True},
        )

    assert response.status_code == 200

    result = response.json()

    assert result["is_approved"] is True
    assert result["is_active"] is True

    db.refresh(pickup_point)

    assert pickup_point.approved_by_id == manager.id
    assert pickup_point.approved_at is not None