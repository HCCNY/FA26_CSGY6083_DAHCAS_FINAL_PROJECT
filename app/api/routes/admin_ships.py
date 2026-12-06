"""Admin-only ship management: list ships, add a ship with its rooms, remove an unused one."""

from typing import Literal

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.dependencies.auth import require_admin
from app.repositories.admin_ship_repository import (
    ShipInUseError,
    ShipInvalidError,
    ShipNotFoundError,
    create_ship,
    delete_ship,
    list_ships,
)
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter(tags=["admin"])

_DB_ERRORS = (mysql.connector.Error, KeyError, ValueError)


@router.get("/api/admin/ships")
def admin_list_ships(
    sort: Literal[
        "name_asc", "name_desc", "floors_asc", "floors_desc",
        "rooms_asc", "rooms_desc", "trips_asc", "trips_desc",
    ] = Query(default="name_asc", description="Result order"),
    page: int = Query(default=1, ge=1, description="Page number, 20 ships per page"),
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """One page of ships with rooms and trip count, plus the room types a new ship can use."""
    try:
        return list_ships(page, sort)
    except _DB_ERRORS as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not load ships from MySQL",
        ) from exc


class RoomCount(BaseModel):
    sr_type_id: int = Field(ge=1)
    count: int = Field(ge=0, le=500)


class ShipCreate(BaseModel):
    ship_name: str = Field(max_length=80)
    no_of_floors: int = Field(ge=-1000, le=1000)
    rooms: list[RoomCount] = Field(max_length=50)


@router.post("/api/admin/ships", status_code=status.HTTP_201_CREATED)
def admin_create_ship(
    ship: ShipCreate,
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Add a ship and its staterooms (one transaction)."""
    try:
        return create_ship(
            ship.ship_name, ship.no_of_floors, [(r.sr_type_id, r.count) for r in ship.rooms]
        )
    except ShipInvalidError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=" ".join(exc.errors)
        ) from exc
    except _DB_ERRORS as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not create the ship in MySQL",
        ) from exc


@router.delete("/api/admin/ships/{ship_id}")
def admin_delete_ship(
    ship_id: int,
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Remove a ship that has no trips."""
    try:
        return delete_ship(ship_id)
    except ShipNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ShipInUseError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except _DB_ERRORS as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not delete the ship in MySQL",
        ) from exc
