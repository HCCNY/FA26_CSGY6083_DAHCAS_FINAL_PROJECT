"""Room types on a ship: what an admin prices when creating a trip."""

import mysql.connector
from fastapi import APIRouter, HTTPException, status

from app.database.mysql import get_connection

router = APIRouter(tags=["trips"])

# Each kind of room on the ship, with how many rooms of that kind it has.
SHIP_ROOM_TYPES_SQL = """
    SELECT ty.SR_TYPE_ID, ty.SR_TYPE_NAME, ty.NO_BEDS, ty.`SIZE`, ty.BALCONY,
           COUNT(*) AS ROOMS
    FROM ADH_STATEROOM r
    JOIN ADH_STATEROOM_TYPE ty ON ty.SR_TYPE_ID = r.SR_TYPE_ID
    WHERE r.SHIP_ID = %s
    GROUP BY ty.SR_TYPE_ID, ty.SR_TYPE_NAME, ty.NO_BEDS, ty.`SIZE`, ty.BALCONY
    ORDER BY ty.`SIZE`, ty.SR_TYPE_NAME
"""


@router.get("/ship_room_types/{ship_id}")
def get_ship_room_types(ship_id: int):
    """The stateroom types on a ship. A new trip needs a nightly price for each."""
    try:
        with get_connection() as connection, connection.cursor(dictionary=True) as cursor:
            cursor.execute(SHIP_ROOM_TYPES_SQL, (ship_id,))
            room_types = cursor.fetchall()
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not read the ship's room types from MySQL",
        ) from exc
    return {"ship_id": ship_id, "room_types": room_types}
