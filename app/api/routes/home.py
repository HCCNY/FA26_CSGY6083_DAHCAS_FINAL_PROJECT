from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from app.core.security import get_or_create_csrf_token
from app.core.templates import templates
from app.dependencies.auth import get_current_user
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter()
STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"


# These are page routes rather than API endpoints, so keep them out of Swagger.
@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def home_page(
    request: Request,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    csrf_token = get_or_create_csrf_token(request)
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "current_user": current_user,
            "csrf_token": csrf_token,
        },
    )


@router.get("/book-cruise", include_in_schema=False)
def book_cruise_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "book-cruise.html")


def _protected_page(
    current_user: AuthenticatedUser | None, filename: str, *, admin_only: bool
):
    """Serve a static page only to signed-in users (and only admins for admin pages)."""
    if current_user is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    if admin_only and not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this page.",
        )
    return FileResponse(STATIC_DIR / filename)


@router.get("/dashboard", include_in_schema=False)
def user_dashboard(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    return _protected_page(current_user, "dashboard.html", admin_only=False)


@router.get("/admin/dashboard", include_in_schema=False)
def admin_dashboard(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    return _protected_page(current_user, "admin-dashboard.html", admin_only=True)


@router.get("/admin/cruise-trips", include_in_schema=False)
def admin_cruise_trips(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    return _protected_page(current_user, "admin-cruise-trips.html", admin_only=True)


@router.get("/admin/bookings", include_in_schema=False)
def admin_bookings(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    return _protected_page(current_user, "admin-bookings.html", admin_only=True)


@router.get("/admin/customers", include_in_schema=False)
def admin_customers(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    return _protected_page(current_user, "admin-customers.html", admin_only=True)


@router.get("/admin/ships", include_in_schema=False)
def admin_ships(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    return _protected_page(current_user, "admin-ships.html", admin_only=True)


@router.get("/admin/ports", include_in_schema=False)
def admin_ports(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    return _protected_page(current_user, "admin-ports.html", admin_only=True)


@router.get("/admin/insights", include_in_schema=False)
def admin_insights_page(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    return _protected_page(current_user, "admin-insights.html", admin_only=True)
