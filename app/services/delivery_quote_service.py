from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.delivery import (
    DeliveryQuote,
    DeliveryZone,
    DispatchLocation,
    PickupPoint,
)
from app.schemas.delivery import (
    DeliveryQuoteCreate,
    ManualDeliveryQuoteSet,
)
from app.services.delivery_service import resolve_delivery_zone

CENT = Decimal("0.01")


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip()



def _find_delivery_zone(
    db: Session,
    data: DeliveryQuoteCreate,
) -> DeliveryZone:
    """Use the same authoritative location resolver as availability."""
    return resolve_delivery_zone(
        db,
        country=data.country,
        state=data.state,
        lga=data.lga,
        city=data.city,
        area=data.area,
    )



def _get_dispatch_location(
    db: Session,
) -> DispatchLocation:

    location = db.scalar(
        select(DispatchLocation)
        .where(
            DispatchLocation.is_default.is_(True),
            DispatchLocation.is_active.is_(True),
        )
        .with_for_update()
    )

    if location is None:
        raise ValueError(
            "No active default dispatch location is configured."
        )

    return location


def _get_pickup_point(
    db: Session,
    pickup_point_id: int,
    zone_id: int,
    lga: str,
    state: str,
    country: str,
) -> PickupPoint:

    pickup_point = db.scalar(
        select(PickupPoint).where(
            PickupPoint.id == pickup_point_id,
            PickupPoint.delivery_zone_id == zone_id,
            PickupPoint.is_approved.is_(True),
            PickupPoint.is_active.is_(True),
            func.lower(func.trim(PickupPoint.lga))
            == lga.strip().lower(),
            func.lower(func.trim(PickupPoint.state))
            == state.strip().lower(),
            func.lower(func.trim(PickupPoint.country))
            == country.strip().lower(),
        )
    )

    if pickup_point is None:
        raise ValueError(
            "The selected pickup point is unavailable "
            "or does not belong to the selected LGA."
        )

    return pickup_point


def _calculate_delivery_fee(
    zone: DeliveryZone,
    route_distance_km: Decimal | None,
) -> tuple[Decimal | None, str]:

    method = zone.default_pricing_method

    if method == "manual_quote":
        return None, "manual_review"

    if method == "fixed_rate":
        if zone.fixed_fee is None:
            raise ValueError(
                "The fixed delivery price has not been configured."
            )

        return _money(zone.fixed_fee), "quoted"

    if method == "distance_based":
        if route_distance_km is None:
            return None, "manual_review"

        if route_distance_km <= 0:
            raise ValueError(
                "The verified road distance must be greater than zero."
            )

        if zone.base_fee is None or zone.per_km_fee is None:
            raise ValueError(
                "Distance-based delivery pricing is not fully configured."
            )

        fee = (
            zone.base_fee
            + route_distance_km * zone.per_km_fee
        )

        if zone.minimum_fee is not None:
            fee = max(fee, zone.minimum_fee)

        return _money(fee), "quoted"

    raise ValueError("Unsupported delivery pricing method.")



def create_delivery_quote(
    db: Session,
    customer_id: int,
    data: DeliveryQuoteCreate,
    *,
    verified_route_distance_km: Decimal | None = None,
) -> DeliveryQuote:

    if customer_id <= 0:
        raise ValueError("Invalid customer.")

    # Resolve the destination first.
    # The backend delivery zone determines the delivery method.
    # Never trust the method supplied by the frontend.
    zone = _find_delivery_zone(db, data)

    # Validate the delivery method and pickup point using
    # the method configured in the matched delivery zone.
    
    if zone.delivery_method == "home_delivery":

        if data.pickup_point_id is not None:
            raise ValueError(
                "A pickup point cannot be selected for home delivery."
            )

        address_line = (data.address_line or "").strip()

        if not address_line:
            raise ValueError(
                "A street address is required for home delivery."
            )

        pickup_point = None

    elif zone.delivery_method == "park_to_park":

        if data.pickup_point_id is None:
            raise ValueError(
                "Please select an approved pickup point."
            )

        pickup_point = _get_pickup_point(
            db,
            data.pickup_point_id,
            zone.id,
            data.lga,
            data.state,
            data.country,
        )

        address_line = "Park-to-park delivery"

    else:
        raise ValueError(
            "The selected delivery zone has an unsupported delivery method."
        )


    # Get the active default dispatch location.
    dispatch_location = _get_dispatch_location(db)

    # Calculate the delivery fee using backend zone configuration.
    delivery_fee, status = _calculate_delivery_fee(
        zone,
        verified_route_distance_km,
    )

    now = datetime.now(UTC)

    quote = DeliveryQuote(
        quote_number=f"TQ-{uuid4().hex[:12].upper()}",
        customer_id=customer_id,

        dispatch_location_id=dispatch_location.id,
        delivery_zone_id=zone.id,

        pickup_point_id=pickup_point.id if pickup_point else None,

        dispatch_location_name=dispatch_location.name,
        dispatch_address_line=dispatch_location.address_line,
        dispatch_city=dispatch_location.city,
        dispatch_state=dispatch_location.state,

        pickup_point_name=pickup_point.name if pickup_point else None,
        pickup_point_address=(
            pickup_point.address_line if pickup_point else None
        ),
        pickup_point_city=pickup_point.city if pickup_point else None,
        pickup_point_state=pickup_point.state if pickup_point else None,

        # Save the delivery method from the backend zone.
        delivery_method=zone.delivery_method,
        pricing_method=zone.default_pricing_method,
        status=status,

        recipient_name=data.recipient_name.strip(),
        recipient_phone=data.recipient_phone.strip(),

        address_line=address_line,
        area=_clean(data.area),
        city=data.city.strip(),
        lga=_clean(data.lga),
        state=data.state.strip(),
        country=data.country.strip(),

        delivery_instructions=_clean(data.delivery_instructions),

        destination_latitude=data.destination_latitude,
        destination_longitude=data.destination_longitude,

        route_distance_km=verified_route_distance_km,
        delivery_fee=delivery_fee,
        currency=zone.currency,

        expires_at=(
            now + timedelta(minutes=30)
            if status == "quoted"
            else None
        ),
        quoted_at=now if status == "quoted" else None,
    )

    try:
        db.add(quote)
        db.commit()
        db.refresh(quote)

        return quote

    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "The delivery quote could not be created."
        ) from exc

    except Exception:
        db.rollback()
        raise



def set_manual_delivery_quote(
    db: Session,
    quote_id: int,
    acting_user_id: int,
    data: ManualDeliveryQuoteSet,
) -> DeliveryQuote:

    quote = db.scalar(
        select(DeliveryQuote)
        .where(DeliveryQuote.id == quote_id)
        .with_for_update()
    )

    if quote is None:
        raise ValueError("Delivery quote not found.")

    if quote.status != "manual_review":
        raise ValueError(
            "Only quotations awaiting manual review can be priced."
        )

    now = datetime.now(UTC)

    quote.delivery_fee = _money(data.delivery_fee)
    quote.pricing_method = "manual_quote"
    quote.status = "quoted"
    quote.quoted_at = now
    quote.expires_at = now + timedelta(
        minutes=data.expires_in_minutes
    )
    quote.reviewed_by_id = acting_user_id
    quote.reviewed_at = now
    quote.internal_note = data.internal_note

    try:
        db.commit()
        db.refresh(quote)
        return quote

    except Exception:
        db.rollback()
        raise


def get_customer_delivery_quote(
    db: Session,
    quote_id: int,
    customer_id: int,
) -> DeliveryQuote:

    quote = db.scalar(
        select(DeliveryQuote)
        .where(
            DeliveryQuote.id == quote_id,
            DeliveryQuote.customer_id == customer_id,
        )
        .with_for_update()
    )

    if quote is None:
        raise ValueError("Delivery quote not found.")

    now = datetime.now(UTC)

    if (
        quote.status == "quoted"
        and quote.expires_at is not None
        and quote.expires_at <= now
    ):
        quote.status = "expired"
        db.commit()
        raise ValueError("This delivery quote has expired.")

    if quote.status != "quoted":
        raise ValueError(
            "This delivery quote is not ready for checkout."
        )

    return quote


def expire_delivery_quotes(db: Session) -> int:
    now = datetime.now(UTC)

    result = db.execute(
        update(DeliveryQuote)
        .where(
            DeliveryQuote.status == "quoted",
            DeliveryQuote.expires_at.is_not(None),
            DeliveryQuote.expires_at <= now,
        )
        .values(status="expired")
    )

    db.commit()

    return result.rowcount or 0


def list_pending_manual_delivery_quotes(
    db: Session,
) -> list[DeliveryQuote]:

    return db.scalars(
        select(DeliveryQuote)
        .where(DeliveryQuote.status == "manual_review")
        .order_by(
            DeliveryQuote.created_at.asc(),
            DeliveryQuote.id.asc(),
        )
    ).all()
