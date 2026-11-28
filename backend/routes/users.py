from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import distinct, or_, desc, func
from database.connection import get_db
from models.user import User, UserRole
from schemas.user_schema import UserUpdate, UserRoleChange
from auth.jwt_handler import get_current_user
from auth.permissions import require_permission, ASSIGNABLE_USER_ROLES, is_admin_account
from utils.audit import log_action
from services.accounts import serialize_account

router = APIRouter(prefix="/users", tags=["User Profile"])


@router.get("/profile")
async def get_profile(current_user=Depends(get_current_user)):
    return serialize_account(current_user)


@router.put("/profile")
async def update_profile(
    data: UserUpdate,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    update_data = data.model_dump(exclude_unset=True)
    if hasattr(current_user, "full_name"):
        editable = {"full_name", "phone", "address", "city", "state", "pin_code",
                    "language", "theme", "notification_prefs"}
        if getattr(current_user, "auth_provider", "local") == "google":
            if "phone" in update_data and update_data["phone"] is None:
                update_data["phone"] = ""
        if "name" in update_data and "full_name" not in update_data:
            update_data["full_name"] = update_data["name"]
    else:
        editable = {"name", "department", "language", "theme", "notification_prefs"}
        if "full_name" in update_data and "name" not in update_data:
            update_data["name"] = update_data["full_name"]

    for key, val in update_data.items():
        if key in editable:
            setattr(current_user, key, val)

    db.commit()
    db.refresh(current_user)
    return serialize_account(current_user)


@router.get("/admin/all-users")
async def get_all_users(
    role: Optional[str] = None,
    search: Optional[str] = None,
    location: Optional[str] = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user=Depends(require_permission("users.view_all")),
    db: Session = Depends(get_db)
):
    base_query = db.query(User).filter(User.is_active.is_(True))
    total_registered = base_query.count()

    # Calculate metrics
    total_with_phone = base_query.filter(User.phone.isnot(None), User.phone != "").count()
    total_with_location = base_query.filter(
        ((User.city.isnot(None)) & (User.city != "")) |
        ((User.address.isnot(None)) & (User.address != ""))
    ).count()

    # Distinct registered user cities
    city_rows = db.query(distinct(User.city)).filter(
        User.is_active.is_(True),
        User.city.isnot(None),
        User.city != ""
    ).all()
    cities = sorted([r[0].strip() for r in city_rows if r[0] and r[0].strip()])

    # Apply filters
    query = db.query(User)
    if role and role != "all":
        query = query.filter(User.role == role)
    if location and location != "all":
        loc_term = f"%{location.strip()}%"
        query = query.filter(
            or_(User.city.ilike(loc_term), User.state.ilike(loc_term), User.address.ilike(loc_term))
        )
    if search and search.strip():
        s = f"%{search.strip()}%"
        query = query.filter(
            or_(
                User.full_name.ilike(s),
                User.email.ilike(s),
                User.phone.ilike(s),
                User.city.ilike(s),
                User.address.ilike(s),
            )
        )

    total_filtered = query.count()
    users = query.order_by(desc(User.created_at)).offset(offset).limit(limit).all()

    return {
        "total": total_filtered,
        "total_registered": total_registered,
        "total_with_phone": total_with_phone,
        "total_with_location": total_with_location,
        "cities": cities,
        "users": [serialize_account(u) for u in users],
    }



@router.patch("/admin/{user_id}/role")
async def change_user_role(
    user_id: int,
    data: UserRoleChange,
    request: Request,
    current_user=Depends(require_permission("users.change_role")),
    db: Session = Depends(get_db),
):
    """super_admin only: set a user's role (e.g. grant government_authority). Audit-logged."""
    if data.role.value not in ASSIGNABLE_USER_ROLES:
        raise HTTPException(status_code=400, detail=f"Role must be one of: {', '.join(sorted(ASSIGNABLE_USER_ROLES))}")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    before = {"role": user.role.value}
    user.role = UserRole(data.role.value)
    log_action(db, current_user, "USER_ROLE_CHANGE", resource="users", resource_id=user_id,
               before=before, after={"role": user.role.value},
               ip_address=request.client.host if request.client else None)
    db.commit()
    db.refresh(user)
    return serialize_account(user)


@router.delete("/admin/{user_id}", status_code=200)
async def delete_user(
    user_id: int,
    request: Request,
    current_user=Depends(require_permission("users.delete")),
    db: Session = Depends(get_db),
):
    """super_admin only: permanently delete a regular (non-admin) user account."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    # Safety guard: this endpoint must never delete admin accounts
    if is_admin_account(user):
        raise HTTPException(status_code=403, detail="Admin accounts cannot be deleted via this endpoint")
    snapshot = {"email": user.email, "full_name": user.full_name, "role": user.role.value}
    log_action(db, current_user, "USER_DELETE", resource="users", resource_id=user_id,
               before=snapshot, after=None,
               ip_address=request.client.host if request.client else None)
    db.delete(user)
    db.commit()
    return {"detail": "User deleted", "user_id": user_id}
