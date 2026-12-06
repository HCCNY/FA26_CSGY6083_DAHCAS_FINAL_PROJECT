"""Admin-only customer management: list customer accounts and delete one."""

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.dependencies.auth import require_admin
from app.repositories.admin_customer_repository import (
    CustomerInvalidError,
    CustomerNotFoundError,
    delete_customer,
    search_customers,
    update_customer,
)
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter(tags=["admin"])


@router.get("/api/admin/customers")
def admin_list_customers(
    name: str = Query(default="", max_length=80, description="Name, email or username; blank lists all"),
    page: int = Query(default=1, ge=1, description="Page number, 20 customers per page"),
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """One page of customer accounts."""
    try:
        return search_customers(name, page)
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not load customers from MySQL",
        ) from exc


@router.delete("/api/admin/customers/{customer_id}")
def admin_delete_customer(
    customer_id: int,
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Delete a customer. If they are their group's last member, their bookings go too."""
    try:
        return delete_customer(customer_id)
    except CustomerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not delete the customer in MySQL",
        ) from exc


class CustomerUpdate(BaseModel):
    """Every editable detail. Text is checked by the same rules as registration."""

    first_name: str = Field(max_length=100)
    last_name: str = Field(max_length=100)
    dob: str = Field(max_length=10, description="YYYY-MM-DD")
    street: str = Field(max_length=200)
    city: str = Field(max_length=100)
    state: str = Field(default="", max_length=10)
    zipcode: str = Field(default="", max_length=10)
    country: str = Field(max_length=100)
    gender: str = Field(default="", max_length=5)
    nationality: str = Field(max_length=100)
    email: str = Field(max_length=100)
    phone: str = Field(max_length=50)


@router.put("/api/admin/customers/{customer_id}")
def admin_update_customer(
    customer_id: int,
    details: CustomerUpdate,
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Edit a customer's name, date of birth, address, contact details and so on."""
    try:
        return update_customer(customer_id, details.model_dump())
    except CustomerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CustomerInvalidError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=" ".join(exc.errors)
        ) from exc
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not update the customer in MySQL",
        ) from exc
