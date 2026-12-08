import math

from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.delivery import (
    DeliveryCity,
    DeliveryZone,
    DispatchLocation,
    PickupPoint,
)
from app.schemas.delivery import (
    DeliveryCityCreate,
    DeliveryCityUpdate,
    DeliveryZoneCreate,
    DeliveryZoneUpdate,
    DispatchLocationCreate,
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


def resolve_delivery_zone(
    db: Session,
    *,
    country: str,
    state: str,
    lga: str,
    city: str,
    area: str | None = None,
) -> DeliveryZone:
    """Resolve exactly one active zone for the typed destination.

    Matching is case-insensitive and ignores surrounding whitespace.
    State, LGA and city are all required; DeliveryCity is not consulted.
    """
    country_value = country.strip().casefold()
    state_value = state.strip().casefold()
    lga_value = lga.strip().casefold()
    city_value = city.strip().casefold()
    area_value = area.strip().casefold() if area and area.strip() else None

    candidates = db.scalars(
        select(DeliveryZone).where(
            DeliveryZone.is_active.is_(True),
            func.lower(func.trim(DeliveryZone.country)) == country_value,
            func.lower(func.trim(DeliveryZone.state)) == state_value,
            func.lower(func.trim(DeliveryZone.city)) == city_value,
        )
    ).all()

    matches = []
    for zone in candidates:
        if not zone.lga or zone.lga.strip().casefold() != lga_value:
            continue
        if zone.area:
            if area_value is None or zone.area.strip().casefold() != area_value:
                continue
        matches.append((int(bool(zone.area)), zone))

    if not matches:
        raise ValueError(
            "Delivery is not currently available for this state, LGA and city."
        )

    best_specificity = max(specificity for specificity, _ in matches)
    best = [zone for specificity, zone in matches if specificity == best_specificity]
    if len(best) != 1:
        raise ValueError(
            "This destination matches multiple active delivery zones. "
            "Please contact TEM-TECH for assistance."
        )
    return best[0]


def get_delivery_availability(
    db: Session,
    *,
    country: str,
    state: str,
    lga: str,
    city: str,
    area: str | None = None,
) -> dict:
    """Return the matched active zone and eligible parks, if required."""
    zone = resolve_delivery_zone(
        db,
        country=country,
        state=state,
        lga=lga,
        city=city,
        area=area,
    )

    pickup_points = []
    if zone.delivery_method == "park_to_park":
        pickup_points = db.scalars(
            select(PickupPoint)
            .where(
                PickupPoint.delivery_zone_id == zone.id,
                PickupPoint.is_approved.is_(True),
                PickupPoint.is_active.is_(True),
                func.lower(func.trim(PickupPoint.country)) == zone.country.strip().casefold(),
                func.lower(func.trim(PickupPoint.state)) == zone.state.strip().casefold(),
                func.lower(func.trim(PickupPoint.lga)) == zone.lga.strip().casefold(),
            )
            .order_by(PickupPoint.name.asc())
        ).all()

    return {
        "available": True,
        "zone": zone,
        "pickup_points": pickup_points,
    }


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


def _haversine_distance_km(
    latitude_one: float,
    longitude_one: float,
    latitude_two: float,
    longitude_two: float,
) -> float:
    """Calculate straight-line distance between two coordinates."""

    earth_radius_km = 6371.0

    lat_one = math.radians(latitude_one)
    lat_two = math.radians(latitude_two)

    lat_difference = math.radians(
        latitude_two - latitude_one
    )
    lon_difference = math.radians(
        longitude_two - longitude_one
    )

    value = (
        math.sin(lat_difference / 2) ** 2
        + math.cos(lat_one)
        * math.cos(lat_two)
        * math.sin(lon_difference / 2) ** 2
    )

    return (
        2
        * earth_radius_km
        * math.atan2(
            math.sqrt(value),
            math.sqrt(1 - value),
        )
    )


def get_nearest_pickup_points(
    db: Session,
    zone_id: int,
    state: str,
    city: str,
    lga: str | None = None,
    limit: int = 3,
) -> list[PickupPoint]:
    """Legacy endpoint: return eligible parks without city-coordinate lookup."""
    zone = db.get(DeliveryZone, zone_id)
    if zone is None or not zone.is_active:
        raise ValueError("The selected delivery zone is unavailable.")
    if zone.delivery_method != "park_to_park":
        raise ValueError("The selected zone does not use park-to-park delivery.")
    if zone.state.strip().casefold() != state.strip().casefold():
        raise ValueError("The selected zone does not match this state.")
    if not lga or not zone.lga or zone.lga.strip().casefold() != lga.strip().casefold():
        raise ValueError("The selected zone does not match this LGA.")

    parks = db.scalars(
        select(PickupPoint)
        .where(
            PickupPoint.delivery_zone_id == zone_id,
            PickupPoint.is_approved.is_(True),
            PickupPoint.is_active.is_(True),
            PickupPoint.state.ilike(zone.state.strip()),
            PickupPoint.lga.ilike(zone.lga.strip()),
            PickupPoint.country.ilike(zone.country.strip()),
        )
        .order_by(PickupPoint.name.asc())
        .limit(max(1, min(limit, 3)))
    ).all()
    return parks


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

    if zone is None or not zone.is_active:
        raise ValueError("The selected delivery zone is unavailable.")

    if zone.delivery_method != "park_to_park":
        raise ValueError(
            "Pickup points can only be registered in park-to-park zones."
        )

    _validate_pickup_point_zone_location(
        db,
        zone,
        country=data.country,
        state=data.state,
        city=data.city,
        lga=data.lga,
        area=data.area,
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


def _validate_pickup_point_zone_location(
    db: Session,
    zone: DeliveryZone,
    *,
    country: str,
    state: str,
    city: str,
    lga: str | None = None,
    area: str | None = None,
) -> None:

    if zone.delivery_method != "park_to_park":
        raise ValueError(
            "Pickup points can only belong to park-to-park zones."
        )

    if country.strip().lower() != zone.country.strip().lower():
        raise ValueError(
            "The park country does not match its delivery zone."
        )

    if state.strip().lower() != zone.state.strip().lower():
        raise ValueError(
            "The park state does not match its delivery zone."
        )

    if zone.lga:
        if not lga or lga.strip().lower() != zone.lga.strip().lower():
            raise ValueError(
                "The park LGA does not match its delivery zone."
            )
    if not zone.lga and city.strip().lower() != zone.city.strip().lower():
    	raise ValueError(
           "The park city does not match its delivery zone."
        )

    if zone.area:
        if not area or area.strip().lower() != zone.area.strip().lower():
            raise ValueError(
                "The park area does not match its delivery zone."
            )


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

    _validate_required_updates(
        changes,
        required_fields,
    )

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

    zone = db.get(
        DeliveryZone,
        pickup_point.delivery_zone_id,
    )

    if zone is None:
        raise ValueError(
            "The pickup point's delivery zone does not exist."
        )

    _validate_pickup_point_zone_location(
        db,
        zone,
        country=changes.get(
            "country",
            pickup_point.country,
        ),
        state=changes.get(
            "state",
            pickup_point.state,
        ),
        city=changes.get(
            "city",
            pickup_point.city,
        ),
        lga=changes.get(
            "lga",
            pickup_point.lga,
        ),
        area=changes.get(
            "area",
            pickup_point.area,
        ),
    )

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

    if changes.get("is_active") is True and (
        not pickup_point.is_approved or location_changed
    ):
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

        _validate_pickup_point_zone_location(
            db,
            zone,
            country=pickup_point.country,
            state=pickup_point.state,
            city=pickup_point.city,
            lga=pickup_point.lga,
            area=pickup_point.area,
        )

        pickup_point.is_approved = True
        pickup_point.is_active = True
        pickup_point.approved_by_id = acting_user_id
        pickup_point.approved_at = datetime.now(UTC)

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

def list_delivery_lgas(
    db: Session,
    state: str,
) -> list[str]:
    """Return active delivery LGAs belonging to the selected state."""

    statement = (
        select(DeliveryCity.lga)
        .where(
            DeliveryCity.state.ilike(state.strip()),
            DeliveryCity.is_active.is_(True),
            DeliveryCity.lga.is_not(None),
        )
        .distinct()
        .order_by(DeliveryCity.lga.asc())
    )

    return [
        lga
        for lga in db.scalars(statement).all()
        if lga and lga.strip()
    ]


def list_delivery_cities(
    db: Session,
    state: str | None = None,
    lga: str | None = None,
    include_inactive: bool = False,
) -> list[DeliveryCity]:

    statement = select(DeliveryCity).order_by(
        DeliveryCity.state.asc(),
        DeliveryCity.lga.asc(),
        DeliveryCity.city.asc(),
    )

    if state:
        statement = statement.where(
            DeliveryCity.state.ilike(state.strip())
        )

    if lga:
        statement = statement.where(
            DeliveryCity.lga.ilike(lga.strip())
        )

    if not include_inactive:
        statement = statement.where(
            DeliveryCity.is_active.is_(True)
        )

    return db.scalars(statement).all()


def create_delivery_city(
    db: Session,
    data: DeliveryCityCreate,
) -> DeliveryCity:

    country = data.country.strip()
    state = data.state.strip()
    lga = data.lga.strip()
    city_name = data.city.strip()

    existing = db.scalar(
        select(DeliveryCity.id).where(
            DeliveryCity.country.ilike(country),
            DeliveryCity.state.ilike(state),
            DeliveryCity.lga.ilike(lga),
            DeliveryCity.city.ilike(city_name),
        )
    )

    if existing is not None:
        raise ValueError(
            "This city already exists in the selected LGA."
        )

    city = DeliveryCity(
        country=country,
        state=state,
        lga=lga,
        city=city_name,
        latitude=data.latitude,
        longitude=data.longitude,
        is_active=data.is_active,
    )

    try:
        db.add(city)
        db.commit()
        db.refresh(city)
        return city

    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "The city conflicts with an existing record."
        ) from exc

    except Exception:
        db.rollback()
        raise


def update_delivery_city(
    db: Session,
    city_id: int,
    data: DeliveryCityUpdate,
) -> DeliveryCity | None:

    city = db.get(DeliveryCity, city_id)

    if city is None:
        return None

    changes = data.model_dump(exclude_unset=True)

    for field in ("country", "state", "lga", "city"):
        if field in changes and changes[field] is not None:
            changes[field] = changes[field].strip()

    new_latitude = changes.get("latitude", city.latitude)
    new_longitude = changes.get("longitude", city.longitude)

    if (new_latitude is None) != (new_longitude is None):
        raise ValueError(
            "Latitude and longitude must be provided together."
        )

    country = changes.get("country", city.country)
    state = changes.get("state", city.state)
    lga = changes.get("lga", city.lga)
    city_name = changes.get("city", city.city)

    duplicate_query = select(DeliveryCity.id).where(
        DeliveryCity.country.ilike(country),
        DeliveryCity.state.ilike(state),
        DeliveryCity.city.ilike(city_name),
        DeliveryCity.id != city_id,
    )

    if lga is None:
        duplicate_query = duplicate_query.where(
            DeliveryCity.lga.is_(None)
        )
    else:
        duplicate_query = duplicate_query.where(
            DeliveryCity.lga.ilike(lga)
        )

    duplicate = db.scalar(duplicate_query)

    if duplicate is not None:
        raise ValueError(
            "Another city with this name already exists in this LGA."
        )

    for field, value in changes.items():
        setattr(city, field, value)

    try:
        db.commit()
        db.refresh(city)
        return city

    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "The city could not be updated because it conflicts "
            "with an existing record."
        ) from exc

    except Exception:
        db.rollback()
        raise
