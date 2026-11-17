from fastapi import Depends, HTTPException

from app.auth import get_current_user
from app.enums.role_enum import RoleEnum
from app.models.user import User


def require_roles(*allowed: RoleEnum):
    """Build a dependency that lets only the given roles through."""

    def checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed:
            raise HTTPException(status_code=403, detail="Not allowed")
        return current_user

    return checker


# Admins can do everything workers can do.
require_worker = require_roles(RoleEnum.WORKER, RoleEnum.ADMIN)
require_admin = require_roles(RoleEnum.ADMIN)