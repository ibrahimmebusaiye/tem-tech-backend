from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.delivery import (
    DispatchLocation,
    DeliveryZone,
    PickupPoint,
)
from app.schemas.delivery import (
    DispatchLocationCreate,
    DeliveryZoneCreate,
    DeliveryZoneUpdate,
    PickupPointCreate,
    PickupPointUpdate,
)

def _commit_changes(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "The requested delivery record conflicts with an existing record."
        ) from exc
    except Exception:
        db.rollback()
        raise


def _validate_required_updates(
    changes: dict,
    required_fields: set[str],
) -> None:
    for field in required_fields:
        if field in changes and changes[field] is None:
            raise ValueError(f"{field} cannot be empty.")


# ============================================================
# DISPATCH LOCATIONS
# ============================================================

def list_dispatch_locations(
    db: Session,
    include_inactive: bool = False,
) -> list[DispatchLocation]:

    statement = select(DispatchLocation).order_by(
        DispatchLocation.is_default.desc(),
        DispatchLocation.name.asc(),
    )

    if not include_inactive:
        statement = statement.where(
            DispatchLocation.is_active.is_(True)
        )

    return db.scalars(statement).all()


def get_dispatch_location(
    db: Session,
    location_id: int,
) -> DispatchLocation | None:

    return db.get(DispatchLocation, location_id)


def get_default_dispatch_location(
    db: Session,
) -> DispatchLocation | None:

    return db.scalar(
        select(DispatchLocation).where(
            DispatchLocation.is_default.is_(True),
            DispatchLocation.is_active.is_(True),
        )
    )


def create_dispatch_location(
    db: Session,
    data: DispatchLocationCreate,
) -> DispatchLocation:

    code = data.code.strip().upper()

    existing = db.scalar(
        select(DispatchLocation.id).where(
            DispatchLocation.code == code
        )
    )

    if existing is not None:
        raise ValueError(
            "A dispatch location with this code already exists."
        )

    try:
        if data.is_default:
            db.execute(
                update(DispatchLocation).values(is_default=False)
            )

        location = DispatchLocation(
            code=code,
            name=data.name.strip(),
            address_line=data.address_line.strip(),
            city=data.city.strip(),
            state=data.state.strip(),
            country=data.country.strip(),
            latitude=data.latitude,
            longitude=data.longitude,
            is_default=data.is_default,
            is_active=True,
        )

        db.add(location)
        db.flush()
        db.commit()
        db.refresh(location)

        return location

    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "The dispatch location conflicts with an existing record."
        ) from exc

    except Exception:
        db.rollback()
        raise


# ============================================================
# DELIVERY ZONES
# ============================================================

def list_delivery_zones(
    db: Session,
    include_inactive: bool = False,
) -> list[DeliveryZone]:

    statement = select(DeliveryZone).order_by(
        DeliveryZone.state.asc(),
        DeliveryZone.city.asc(),
        DeliveryZone.name.asc(),
    )

    if not include_inactive:
        statement = statement.where(
            DeliveryZone.is_active.is_(True)
        )

    return db.scalars(statement).all()


def get_delivery_zone(
    db: Session,
    zone_id: int,
) -> DeliveryZone | None:

    return db.get(DeliveryZone, zone_id)


def create_delivery_zone(
    db: Session,
    data: DeliveryZoneCreate,
) -> DeliveryZone:

    code = data.code.strip().upper()

    existing = db.scalar(
        select(DeliveryZone.id).where(
            DeliveryZone.code == code
        )
    )

    if existing is not None:
        raise ValueError(
            "A delivery zone with this code already exists."
        )

    zone = DeliveryZone(
        code=code,
        name=data.name.strip(),
        delivery_method=data.delivery_method,
        default_pricing_method=data.default_pricing_method,
        country=data.country.strip(),
        state=data.state.strip(),
        lga=data.lga.strip() if data.lga else None,
        city=data.city.strip(),
        area=data.area.strip() if data.area else None,
        notes=data.notes,
        fixed_fee=data.fixed_fee,
        base_fee=data.base_fee,
        per_km_fee=data.per_km_fee,
        minimum_fee=data.minimum_fee,
        currency=data.currency.strip().upper(),
        is_active=False,
    )

    try:
        db.add(zone)
        db.flush()
        db.commit()
        db.refresh(zone)

        return zone

    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "The delivery zone conflicts with an existing record."
        ) from exc

    except Exception:
        db.rollback()
        raise


def update_delivery_zone(
    db: Session,
    zone_id: int,
    data: DeliveryZoneUpdate,
) -> DeliveryZone | None:

    zone = db.get(DeliveryZone, zone_id)

    if zone is None:
        return None

    changes = data.model_dump(exclude_unset=True)

    required_fields = {
        "name",
        "delivery_method",
        "default_pricing_method",
        "country",
        "state",
        "city",
    }

    _validate_required_updates(changes, required_fields)

    for field in (
        "name",
        "country",
        "state",
        "city",
        "lga",
        "area",
        "currency",
    ):
        if field in changes and changes[field] is not None:
            changes[field] = changes[field].strip()

    if "currency" in changes and changes["currency"] is not None:
        changes["currency"] = changes["currency"].upper()

    for field, value in changes.items():
        setattr(zone, field, value)

    try:
        db.commit()
        db.refresh(zone)

        return zone

    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "The delivery zone could not be updated."
        ) from exc

    except Exception:
        db.rollback()
        raise


# ============================================================
# PICKUP POINTS
# ============================================================

def list_pickup_points(
    db: Session,
    include_unapproved: bool = False,
    zone_id: int | None = None,
) -> list[PickupPoint]:

    statement = select(PickupPoint).order_by(
        PickupPoint.state.asc(),
        PickupPoint.city.asc(),
        PickupPoint.name.asc(),
    )

    if not include_unapproved:
        statement = statement.where(
            PickupPoint.is_approved.is_(True),
            PickupPoint.is_active.is_(True),
        )

        statement = statement.join(
            DeliveryZone,
            DeliveryZone.id == PickupPoint.delivery_zone_id,
        ).where(
            DeliveryZone.is_active.is_(True)
        )

    if zone_id is not None:
        statement = statement.where(
            PickupPoint.delivery_zone_id == zone_id
        )

    return db.scalars(statement).all()


def get_pickup_point(
    db: Session,
    pickup_point_id: int,
) -> PickupPoint | None:

    return db.get(PickupPoint, pickup_point_id)


def get_available_pickup_points(
    db: Session,
    zone_id: int,
) -> list[PickupPoint]:

    zone = db.get(DeliveryZone, zone_id)

    if zone is None or not zone.is_active:
        return []

    if zone.delivery_method != "park_to_park":
        return []

    return db.scalars(
        select(PickupPoint)
        .where(
            PickupPoint.delivery_zone_id == zone_id,
            PickupPoint.is_approved.is_(True),
            PickupPoint.is_active.is_(True),
        )
        .order_by(PickupPoint.name.asc())
    ).all()


def create_pickup_point(
    db: Session,
    data: PickupPointCreate,
) -> PickupPoint:

    code = data.code.strip().upper()

    existing = db.scalar(
        select(PickupPoint.id).where(
            PickupPoint.code == code
        )
    )

    if existing is not None:
        raise ValueError(
            "A pickup point with this code already exists."
        )

    zone = db.get(DeliveryZone, data.delivery_zone_id)

    if zone is None:
        raise ValueError("The selected delivery zone does not exist.")

    if zone.delivery_method != "park_to_park":
        raise ValueError(
            "Pickup points can only be registered in park-to-park zones."
        )

    pickup_point = PickupPoint(
        code=code,
        delivery_zone_id=data.delivery_zone_id,
        name=data.name.strip(),
        operator_name=data.operator_name,
        address_line=data.address_line.strip(),
        area=data.area.strip() if data.area else None,
        city=data.city.strip(),
        lga=data.lga.strip() if data.lga else None,
        state=data.state.strip(),
        country=data.country.strip(),
        latitude=data.latitude,
        longitude=data.longitude,
        google_place_id=data.google_place_id,
        contact_phone=data.contact_phone,
        is_approved=False,
        is_active=False,
    )

    try:
        db.add(pickup_point)
        db.flush()
        db.commit()
        db.refresh(pickup_point)

        return pickup_point

    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "The pickup point conflicts with an existing record."
        ) from exc

    except Exception:
        db.rollback()
        raise



def update_pickup_point(
    db: Session,
    pickup_point_id: int,
    data: PickupPointUpdate,
) -> PickupPoint | None:

    pickup_point = db.scalar(
        select(PickupPoint)
        .where(PickupPoint.id == pickup_point_id)
        .with_for_update()
    )

    if pickup_point is None:
        return None

    changes = data.model_dump(exclude_unset=True)

    # Validate the final coordinate pair using submitted values
    # and existing database values.
    final_latitude = changes.get(
        "latitude",
        pickup_point.latitude,
    )
    final_longitude = changes.get(
        "longitude",
        pickup_point.longitude,
    )

    if (final_latitude is None) != (final_longitude is None):
        raise ValueError(
            "Latitude and longitude must either both be provided "
            "or both be empty."
        )

    required_fields = {
        "name",
        "address_line",
        "city",
        "state",
        "country",
    }

    _validate_required_updates(changes, required_fields)

    text_fields = (
        "name",
        "operator_name",
        "address_line",
        "area",
        "city",
        "lga",
        "state",
        "country",
    )

    for field in text_fields:
        if field in changes and changes[field] is not None:
            changes[field] = changes[field].strip()

    # Physical location changes invalidate previous approval.
    location_fields = {
        "address_line",
        "area",
        "city",
        "lga",
        "state",
        "country",
        "latitude",
        "longitude",
        "google_place_id",
    }

    location_changed = bool(
        location_fields.intersection(changes)
    )

    # A pickup point cannot be activated without approval.
    # A location change requires a fresh approval first.
    if changes.get("is_active") is True:
        if not pickup_point.is_approved or location_changed:
            raise ValueError(
                "This pickup point must be approved before activation."
            )

    try:
        if location_changed:
            pickup_point.is_approved = False
            pickup_point.is_active = False
            pickup_point.approved_by_id = None
            pickup_point.approved_at = None

        for field, value in changes.items():
            setattr(pickup_point, field, value)

        db.commit()
        db.refresh(pickup_point)

        return pickup_point

    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "The pickup point could not be updated."
        ) from exc

    except Exception:
        db.rollback()
        raise


def approve_pickup_point(
    db: Session,
    pickup_point_id: int,
    approved: bool,
    acting_user_id: int,
) -> PickupPoint | None:

    pickup_point = db.scalar(
        select(PickupPoint)
        .where(PickupPoint.id == pickup_point_id)
        .with_for_update()
    )

    if pickup_point is None:
        return None

    if approved:
        zone = db.get(
            DeliveryZone,
            pickup_point.delivery_zone_id,
        )

        if zone is None:
            raise ValueError(
                "The pickup point's delivery zone does not exist."
            )

        if zone.delivery_method != "park_to_park":
            raise ValueError(
                "The pickup point must belong to a park-to-park zone."
            )

        pickup_point.is_approved = True
        pickup_point.is_active = True
        pickup_point.approved_by_id = acting_user_id
        pickup_point.approved_at = datetime.now(timezone.utc)

    else:
        pickup_point.is_approved = False
        pickup_point.is_active = False
        pickup_point.approved_by_id = None
        pickup_point.approved_at = None

    try:
        db.commit()
        db.refresh(pickup_point)

        return pickup_point

    except Exception:
        db.rollback()
        raise
