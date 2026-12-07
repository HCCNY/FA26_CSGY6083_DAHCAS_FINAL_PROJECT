"""Collects every API route module into one router for main.py.

To add a new group of endpoints, create a module in app/api/routes/, import
its router here, and include it below.
"""

from fastapi import APIRouter
from app.api.routes.admin import router as admin_router
from app.api.routes.admin_bookings import router as admin_bookings_router
from app.api.routes.admin_trips import router as admin_trips_router
from app.api.routes.admin_customers import router as admin_customers_router
from app.api.routes.admin_insights import router as admin_insights_router
from app.api.routes.admin_ports import router as admin_ports_router
from app.api.routes.admin_ships import router as admin_ships_router
from app.api.routes.payments import router as payments_router
from app.api.routes.my_booking_edit import router as my_booking_edit_router
from app.api.routes.auth import router as auth_router
from app.api.routes.account import router as account_router
from app.api.routes.password_reset import router as password_reset_router
from app.api.routes.current_port_stops import router as current_port_stops_router
from app.api.routes.health import router as health_router
from app.api.routes.home import router as home_router
from app.api.routes.create_trip import router as trips_router
from app.api.routes.current_trips import router as current_trips_router
from app.api.routes.available_trips import router as available_trips_router
from app.api.routes.book_trip import router as book_trip_router
from app.api.routes.ship_room_types import router as ship_room_types_router
from app.api.routes.port_locations import router as port_locations_router
from app.api.routes.delete_trip import router as delete_trip_router
from app.api.routes.current_ships import router as current_ships_router
from app.api.routes.current_ports import router as current_ports_router
from app.api.routes.create_port import router as create_port_router
from app.api.routes.delete_port import router as delete_port_router
from app.api.routes.create_port_stop import router as create_port_stop_router
from app.api.routes.delete_port_stop import router as delete_port_stop_router

# The router main.py registers with the app.
api_router = APIRouter()

# Register page routes, health checks, and trip API routes.
api_router.include_router(home_router)
api_router.include_router(auth_router)
api_router.include_router(account_router)
api_router.include_router(password_reset_router)
api_router.include_router(admin_router)
api_router.include_router(admin_bookings_router)
api_router.include_router(admin_trips_router)
api_router.include_router(admin_customers_router)
api_router.include_router(admin_ships_router)
api_router.include_router(admin_ports_router)
api_router.include_router(admin_insights_router)
api_router.include_router(payments_router)
api_router.include_router(my_booking_edit_router)
api_router.include_router(health_router)

api_router.include_router(trips_router)
api_router.include_router(current_trips_router)
api_router.include_router(available_trips_router)
api_router.include_router(book_trip_router)
api_router.include_router(ship_room_types_router)
api_router.include_router(port_locations_router)
api_router.include_router(delete_trip_router)

api_router.include_router(current_ships_router)

api_router.include_router(current_ports_router)
api_router.include_router(create_port_router)
api_router.include_router(delete_port_router)
api_router.include_router(current_port_stops_router)
api_router.include_router(create_port_stop_router)
api_router.include_router(delete_port_stop_router)
