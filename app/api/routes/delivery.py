from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.config import settings
from app.core.permissions import (
    DELIVERY_APPROVE,
    DELIVERY_MANAGE,
    DELIVERY_VIEW,
    DELIVERY_VIEW_ALL,
)
from app.database.session import get_db
from app.models.user import User
from app.schemas.delivery import (
    CustomerDeliveryQuoteResponse,
    DeliveryQuoteCreate,
    DeliveryQuoteResponse,
    DeliveryZoneCreate,
    DeliveryZoneResponse,
    DeliveryZoneUpdate,
    DispatchLocationCreate,
    DispatchLocationResponse,
    ManualDeliveryQuoteSet,
    PickupPointApproval,
    PickupPointCreate,
    PickupPointResponse,
    DeliveryCityCreate,
    DeliveryCityResponse,
    DeliveryCityUpdate,
    PickupPointUpdate,
    DeliveryAvailabilityRequest,
    DeliveryAvailabilityResponse,
)
from app.schemas.delivery_tracking import (
    DeliveryTrackingEventCreate,
    DeliveryTrackingResponse,
)
from app.services.delivery_quote_service import (
    create_delivery_quote,
    get_customer_delivery_quote,
    list_pending_manual_delivery_quotes,
    set_manual_delivery_quote,
)
from app.services.delivery_service import (
    approve_pickup_point,
    create_delivery_zone,
    create_dispatch_location,
    create_pickup_point,
    get_available_pickup_points,
    get_delivery_availability,
    get_nearest_pickup_points,
    get_delivery_zone,
    list_delivery_zones,
    list_dispatch_locations,
    list_pickup_points,
    update_delivery_zone,
    update_pickup_point,
    create_delivery_city,
    list_delivery_cities,
    list_delivery_lgas,
    update_delivery_city,
)
from app.services.delivery_tracking_service import (
    add_delivery_tracking_event,
    get_order_tracking,
    get_public_tracking,
)
from app.services.permission_service import user_has_permission

router = APIRouter(
    prefix="/delivery",
    tags=["Delivery"],
)


# ============================================================
# DELIVERY CITIES
# ============================================================

@router.get("/locations/cities")
def get_delivery_cities(
    state: str | None = None,
    lga: str | None = None,
    db: Session = Depends(get_db),
):
    return list_delivery_cities(
        db,
        state=state,
        lga=lga,
    )

@router.get("/locations/lgas", response_model=list[str])
def get_delivery_lgas(
    state: str,
    db: Session = Depends(get_db),
):
    return list_delivery_lgas(
        db=db,
        state=state,
    )


@router.get(
    "/admin/locations/cities",
    response_model=list[DeliveryCityResponse],
)
def get_admin_delivery_cities(
    state: str | None = None,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    """
    Admin list of all cities, including inactive cities.
    """
    return list_delivery_cities(
        db=db,
        state=state,
        include_inactive=True,
    )


@router.post(
    "/admin/locations/cities",
    response_model=DeliveryCityResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_delivery_city_endpoint(
    payload: DeliveryCityCreate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return create_delivery_city(db, payload)

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.patch(
    "/admin/locations/cities/{city_id}",
    response_model=DeliveryCityResponse,
)
def update_delivery_city_endpoint(
    city_id: int,
    payload: DeliveryCityUpdate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        city = update_delivery_city(
            db=db,
            city_id=city_id,
            data=payload,
        )

        if city is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Delivery city not found.",
            )

        return city

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


# ============================================================
# DISPATCH LOCATIONS
# ============================================================

@router.get(
    "/dispatch-locations",
    response_model=list[DispatchLocationResponse],
)
def get_dispatch_locations(
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    return list_dispatch_locations(
        db=db,
        include_inactive=True,
    )


@router.post(
    "/dispatch-locations",
    response_model=DispatchLocationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_dispatch_location_endpoint(
    payload: DispatchLocationCreate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return create_dispatch_location(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


# ============================================================
# DELIVERY ZONES
# ============================================================

@router.get(
    "/zones",
    response_model=list[DeliveryZoneResponse],
)
def get_delivery_zones(
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    return list_delivery_zones(
        db=db,
        include_inactive=False,
    )


@router.get(
    "/zones/{zone_id}",
    response_model=DeliveryZoneResponse,
)
def get_delivery_zone_detail(
    zone_id: int,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    zone = get_delivery_zone(db, zone_id)

    if zone is None or not zone.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delivery zone not found.",
        )

    return zone


@router.get(
    "/admin/zones",
    response_model=list[DeliveryZoneResponse],
)
def get_all_delivery_zones(
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    return list_delivery_zones(
        db=db,
        include_inactive=True,
    )


@router.post(
    "/zones",
    response_model=DeliveryZoneResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_delivery_zone_endpoint(
    payload: DeliveryZoneCreate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return create_delivery_zone(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.patch(
    "/zones/{zone_id}",
    response_model=DeliveryZoneResponse,
)
def update_delivery_zone_endpoint(
    zone_id: int,
    payload: DeliveryZoneUpdate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        zone = update_delivery_zone(
            db=db,
            zone_id=zone_id,
            data=payload,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if zone is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delivery zone not found.",
        )

    return zone


# ============================================================
# CUSTOMER DELIVERY AVAILABILITY
# ============================================================

@router.post(
    "/availability",
    response_model=DeliveryAvailabilityResponse,
)
def check_delivery_availability(
    payload: DeliveryAvailabilityRequest,
    current_user: User = Depends(require_permission(DELIVERY_VIEW)),
    db: Session = Depends(get_db),
):
    try:
        return get_delivery_availability(
            db=db,
            country=payload.country,
            state=payload.state,
            lga=payload.lga,
            city=payload.city,
            area=payload.area,
        )
    except ValueError as exc:
        message = str(exc)
        error_status = (
            status.HTTP_409_CONFLICT
            if "multiple active delivery zones" in message
            else status.HTTP_404_NOT_FOUND
        )
        raise HTTPException(
            status_code=error_status,
            detail=message,
        ) from exc


# ============================================================
# CUSTOMER-FACING PICKUP POINTS
# ============================================================

@router.get(
    "/pickup-points",
    response_model=list[PickupPointResponse],
)
def get_public_pickup_points(
    zone_id: int | None = None,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    return list_pickup_points(
        db=db,
        include_unapproved=False,
        zone_id=zone_id,
    )


@router.get(
    "/zones/{zone_id}/pickup-points",
    response_model=list[PickupPointResponse],
)
def get_zone_pickup_points(
    zone_id: int,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    zone = get_delivery_zone(db, zone_id)

    if zone is None or not zone.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delivery zone not found.",
        )

    if zone.delivery_method != "park_to_park":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This delivery zone does not use park-to-park delivery.",
        )

    return get_available_pickup_points(
        db=db,
        zone_id=zone_id,
    )


# ============================================================
# PICKUP POINT ADMINISTRATION
# ============================================================

@router.get(
    "/admin/pickup-points",
    response_model=list[PickupPointResponse],
)
def get_all_pickup_points(
    zone_id: int | None = None,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    return list_pickup_points(
        db=db,
        include_unapproved=True,
        zone_id=zone_id,
    )


@router.post(
    "/pickup-points",
    response_model=PickupPointResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_pickup_point_endpoint(
    payload: PickupPointCreate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return create_pickup_point(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.patch(
    "/pickup-points/{pickup_point_id}",
    response_model=PickupPointResponse,
)
def update_pickup_point_endpoint(
    pickup_point_id: int,
    payload: PickupPointUpdate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        pickup_point = update_pickup_point(
            db=db,
            pickup_point_id=pickup_point_id,
            data=payload,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if pickup_point is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pickup point not found.",
        )

    return pickup_point


@router.patch(
    "/pickup-points/{pickup_point_id}/approval",
    response_model=PickupPointResponse,
)
def approve_or_reject_pickup_point_endpoint(
    pickup_point_id: int,
    payload: PickupPointApproval,
    current_user: User = Depends(
        require_permission(DELIVERY_APPROVE)
    ),
    db: Session = Depends(get_db),
):
    try:
        pickup_point = approve_pickup_point(
            db=db,
            pickup_point_id=pickup_point_id,
            approved=payload.approved,
            acting_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if pickup_point is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pickup point not found.",
        )

    return pickup_point

@router.get(
    "/pickup-points/nearest",
    response_model=list[PickupPointResponse],
)
def get_nearest_pickup_points_endpoint(
    zone_id: int,
    state: str,
    city: str,
    lga: str | None = None,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    try:
        return get_nearest_pickup_points(
            db=db,
            zone_id=zone_id,
            state=state,
            city=city,
            lga=lga,
            limit=3,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# ============================================================
# CUSTOMER DELIVERY QUOTATIONS
# ============================================================

@router.post(
    "/quotes",
    response_model=CustomerDeliveryQuoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_delivery_quote_endpoint(
    payload: DeliveryQuoteCreate,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    try:
        # Road distance is deliberately not accepted from
        # the customer or frontend.
        return create_delivery_quote(
            db=db,
            customer_id=current_user.id,
            data=payload,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "/quotes/{quote_id}",
    response_model=CustomerDeliveryQuoteResponse,
)
def get_delivery_quote_endpoint(
    quote_id: int,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    try:
        return get_customer_delivery_quote(
            db=db,
            quote_id=quote_id,
            customer_id=current_user.id,
        )
    except ValueError as exc:
        message = str(exc)

        error_status = (
            status.HTTP_404_NOT_FOUND
            if message == "Delivery quote not found."
            else status.HTTP_409_CONFLICT
        )

        raise HTTPException(
            status_code=error_status,
            detail=message,
        ) from exc


# ============================================================
# MANUAL DELIVERY QUOTATIONS
# Manager access only.
# ============================================================

@router.get(
    "/admin/quotes/pending",
    response_model=list[DeliveryQuoteResponse],
)
def get_pending_manual_delivery_quotes_endpoint(
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    return list_pending_manual_delivery_quotes(db)


@router.patch(
    "/admin/quotes/{quote_id}/manual-price",
    response_model=DeliveryQuoteResponse,
)
def set_manual_delivery_price_endpoint(
    quote_id: int,
    payload: ManualDeliveryQuoteSet,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return set_manual_delivery_quote(
            db=db,
            quote_id=quote_id,
            acting_user_id=current_user.id,
            data=payload,
        )
    except ValueError as exc:
        message = str(exc)

        error_status = (
            status.HTTP_404_NOT_FOUND
            if message == "Delivery quote not found."
            else status.HTTP_409_CONFLICT
        )

        raise HTTPException(
            status_code=error_status,
            detail=message,
        ) from exc


@router.get("/tracking/{tracking_reference}", response_model=DeliveryTrackingResponse)
async def public_delivery_tracking(tracking_reference: str, request: Request, db: Session = Depends(get_db)):
    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is not None:
        ip = request.client.host if request.client else "unknown"
        try:
            key = f"temtech:tracking-rate:{ip}"
            count = await redis_client.incr(key)
            if count == 1:
                await redis_client.expire(key, 60)
            if count > 60:
                raise HTTPException(status_code=429, detail="Too many tracking lookups. Please try again later.")
        except HTTPException:
            raise
        except Exception as exc:
            if settings.AUTH_RATE_LIMIT_FAIL_CLOSED:
                raise HTTPException(status_code=503, detail="Tracking is temporarily unavailable.") from exc
    if len(tracking_reference) < 19 or len(tracking_reference) > 60:
        raise HTTPException(status_code=404, detail="Tracking reference not found.")
    result = get_public_tracking(db, tracking_reference)
    if result is None:
        raise HTTPException(status_code=404, detail="Tracking reference not found.")
    return result


@router.get("/orders/{order_id}/tracking", response_model=DeliveryTrackingResponse)
def order_delivery_tracking(order_id: int, current_user: User = Depends(require_permission(DELIVERY_VIEW)), db: Session = Depends(get_db)):
    can_view_all = user_has_permission(db, current_user.id, DELIVERY_VIEW_ALL)
    result = get_order_tracking(db, order_id, current_user.id, can_view_all)
    if result is None:
        raise HTTPException(status_code=404, detail="Delivery tracking not found.")
    return result


@router.post("/orders/{order_id}/tracking-events", response_model=DeliveryTrackingResponse)
def create_delivery_tracking_event(order_id: int, payload: DeliveryTrackingEventCreate, current_user: User = Depends(require_permission(DELIVERY_MANAGE)), db: Session = Depends(get_db)):
    try:
        return add_delivery_tracking_event(db, order_id, current_user.id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
