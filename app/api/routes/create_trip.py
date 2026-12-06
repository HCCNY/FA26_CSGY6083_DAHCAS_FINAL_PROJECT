"""Cruise-trip API endpoints."""

from datetime import date
from decimal import Decimal
import logging

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.database.mysql import get_connection
from app.dependencies.auth import require_admin
from app.api.routes.create_port_stop import PortStopDetails

router = APIRouter(tags=["trips"])
logger = logging.getLogger("uvicorn.error")


class RoomPrice(BaseModel):
    sr_type_id: int = Field(gt=0, description="Stateroom type on the trip's ship")
    price_per_night: Decimal = Field(
        gt=0, le=Decimal("999999.99"), decimal_places=2,
        description="Nightly price of that kind of room on this trip",
    )


class TripCreate(BaseModel):
    start_date: date = Field(description="Trip departure date")
    end_date: date = Field(description="Trip return date, after start_date")
    ship_id: int = Field(gt=0, description="ID of an existing cruise ship")
    port_stops: list[PortStopDetails] = Field(default_factory=list)
    room_prices: list[RoomPrice] = Field(
        default_factory=list,
        description="A nightly price for every stateroom type on the ship "
        "(see GET /ship_room_types/{ship_id}); bookings copy these prices",
    )


@router.post("/create_trip", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
def create_trip(trip: TripCreate):
    """Create a trip record for an existing cruise ship."""
    logger.info(
        "Creating trip ship_id=%s start_date=%s end_date=%s port_stop_count=%s",
        trip.ship_id, trip.start_date, trip.end_date, len(trip.port_stops),
    )
    if trip.end_date <= trip.start_date:
        logger.warning("Trip creation rejected: end date must be after start date")
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="end_date must be after start_date",
        )

    previous_departure = None
    for index, stop in enumerate(trip.port_stops, start=1):
        if (
            stop.stop_no != index
            or stop.pend_date <= stop.pstart_date
            or stop.pstart_date.date() < trip.start_date
            or stop.pend_date.date() > trip.end_date
            or (previous_departure is not None and stop.pstart_date < previous_departure)
        ):
            logger.warning(
                "Trip creation rejected: invalid port stop stop_no=%s port_id=%s arrival=%s departure=%s",
                stop.stop_no, stop.port_id, stop.pstart_date, stop.pend_date,
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Port stops must be numbered in order, within the trip dates, and follow the previous stop",
            )
        previous_departure = stop.pend_date

    priced_types = [price.sr_type_id for price in trip.room_prices]
    if len(priced_types) != len(set(priced_types)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Each stateroom type can have only one price",
        )

    connection = None
    cursor = None
    inserting_stops = False
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            INSERT INTO ADH_TRIP (START_DATE, END_DATE, SHIP_ID)
            VALUES (%s, %s, %s)
            """,
            (trip.start_date, trip.end_date, trip.ship_id),
        )
        trip_id = cursor.lastrowid

        # Every kind of room on the ship needs a price, so every room can be booked.
        cursor.execute(
            "SELECT DISTINCT SR_TYPE_ID FROM ADH_STATEROOM WHERE SHIP_ID = %s",
            (trip.ship_id,),
        )
        ship_types = {int(row[0]) for row in cursor.fetchall()}
        if set(priced_types) != ship_types:
            connection.rollback()
            logger.warning(
                "Trip creation rejected: room prices %s do not match ship room types %s",
                sorted(priced_types), sorted(ship_types),
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Give a nightly price for every stateroom type on this ship, and no others",
            )
        for price in trip.room_prices:
            cursor.execute(
                """
                INSERT INTO ADH_TRIP_ROOM_PRICE (TRIP_ID, SR_TYPE_ID, PRICE_PER_NIGHT)
                VALUES (%s, %s, %s)
                """,
                (trip_id, price.sr_type_id, str(price.price_per_night)),
            )

        inserting_stops = True
        for stop in trip.port_stops:
            logger.info(
                "Inserting port stop trip_id=%s stop_no=%s port_id=%s arrival=%s departure=%s",
                trip_id, stop.stop_no, stop.port_id, stop.pstart_date, stop.pend_date,
            )
            cursor.execute(
                """
                INSERT INTO ADH_PORT_STOP
                    (STOP_NO, PSTART_DATE, PEND_DATE, TRIP_ID, PORT_ID)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (stop.stop_no, stop.pstart_date, stop.pend_date, trip_id, stop.port_id),
            )
        connection.commit()
        logger.info(
            "Committed trip trip_id=%s port_stop_count=%s room_price_count=%s",
            trip_id, len(trip.port_stops), len(trip.room_prices),
        )
    except HTTPException:
        raise
    except mysql.connector.IntegrityError as exc:
        logger.exception("Trip creation failed due to a database constraint")
        if connection is not None:
            connection.rollback()
            logger.info("Rolled back trip creation")
        if exc.errno == 1452:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "port_id does not refer to an existing port"
                    if inserting_stops
                    else "ship_id does not refer to an existing cruise ship"
                ),
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Trip conflicts with a database constraint",
        ) from exc
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        logger.exception("Trip creation failed due to a database or configuration error")
        if connection is not None:
            connection.rollback()
            logger.info("Rolled back trip creation")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not create trip in MySQL",
        ) from exc
    finally:
        try:
            if cursor is not None:
                cursor.close()
        finally:
            if connection is not None:
                connection.close()

    return {
        "trip_id": trip_id,
        "start_date": trip.start_date,
        "end_date": trip.end_date,
        "ship_id": trip.ship_id,
    }
