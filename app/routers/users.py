import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models.user import User
from app.roles import require_admin
from app.schemas.user import RoleUpdate, UserRead, UserUpdate
from app.services.users import change_role, find_people, update_profile

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserRead)
def read_my_profile(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/me", response_model=UserRead)
def update_my_profile(
        payload: UserUpdate,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
):
    # Only the fields the client actually sent
    return update_profile(db, current_user, payload.model_dump(exclude_unset=True))


# ---------- Admin only ----------

@router.get("", response_model=List[UserRead])
def list_users(
        q: Optional[str] = None,
        db: Session = Depends(get_db),
        admin: User = Depends(require_admin),
):
    """Everyone who has signed in, staff first. Search by name or email with ?q="""
    return [person for person, _orders in find_people(db, q)]


@router.patch("/{user_id}/role", response_model=UserRead)
def set_user_role(
        user_id: uuid.UUID,
        payload: RoleUpdate,
        db: Session = Depends(get_db),
        admin: User = Depends(require_admin),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Person not found")
    return change_role(db, target, payload.role, admin)