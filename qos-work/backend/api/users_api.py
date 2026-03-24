"""User and authentication API endpoints."""
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from backend.auth.auth_middleware import get_current_user
from backend.auth.jwt_handler import create_access_token, get_password_hash, verify_token, verify_password
from backend.models import RoleModel, UserModel, get_db


router = APIRouter()

ACCESS_TOKEN_EXPIRES_SECONDS = 30 * 60

DEFAULT_ROLES: Dict[str, Dict[str, str]] = {
    "admin": {
        "name": "Admin",
        "description": "System administrator with full access",
    },
    "technician": {
        "name": "Technician",
        "description": "Network operations technician",
    },
    "operator": {
        "name": "Operator",
        "description": "Read-only network operator",
    },
}

DEFAULT_USERS: Dict[str, Dict[str, str]] = {
    "admin": {
        "email": "admin@algtelecom.dz",
        "password": "admin123",
        "full_name": "Administrateur Systeme",
        "role_key": "admin",
    },
    "technician": {
        "email": "tech@algtelecom.dz",
        "password": "tech123",
        "full_name": "Technicien Reseau",
        "role_key": "technician",
    },
    "operator": {
        "email": "operator@algtelecom.dz",
        "password": "op123",
        "full_name": "Operateur Supervision",
        "role_key": "operator",
    },
}


class UserLogin(BaseModel):
    """User login payload."""

    username: str
    password: str


class UserCreate(BaseModel):
    """User creation payload."""

    username: str
    email: Optional[str] = None
    password: str = Field(..., min_length=6)
    role_name: Optional[str] = None


class UserResponse(BaseModel):
    """User response payload."""

    id: str
    username: str
    email: Optional[str] = None
    full_name: str
    role_name: Optional[str] = None
    is_active: bool
    created_at: str
    last_login: Optional[str] = None


class RoleResponse(BaseModel):
    """Role response payload."""

    id: str
    name: str
    description: Optional[str] = None
    created_at: str


class LoginResponse(BaseModel):
    """JWT login response."""

    access_token: str
    token_type: str
    expires_in: int
    user: UserResponse


def _default_full_name(user: UserModel) -> str:
    defaults = DEFAULT_USERS.get(user.username)
    if defaults:
        return defaults["full_name"]
    return user.username.replace("_", " ").title()


def _serialize_user(user: UserModel) -> UserResponse:
    return UserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=_default_full_name(user),
        role_name=user.role.name if user.role else None,
        is_active=bool(user.is_active),
        created_at=user.created_at.isoformat() if user.created_at else datetime.utcnow().isoformat(),
        last_login=user.last_login.isoformat() if user.last_login else None,
    )


def _require_admin(current_user: UserModel) -> None:
    role_name = (current_user.role.name if current_user.role else "").lower()
    if role_name != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required",
        )


def initialize_default_auth_data(db: Session) -> None:
    """Seed default roles and demo users required by the dashboard."""
    changed = False
    roles_by_key: Dict[str, RoleModel] = {}

    for role_key, role_data in DEFAULT_ROLES.items():
        role = db.query(RoleModel).filter(RoleModel.name == role_data["name"]).first()
        if not role:
            role = RoleModel(
                name=role_data["name"],
                description=role_data["description"],
            )
            db.add(role)
            db.flush()
            changed = True
        roles_by_key[role_key] = role

    for username, user_data in DEFAULT_USERS.items():
        existing_user = db.query(UserModel).filter(UserModel.username == username).first()
        if existing_user:
            continue

        role = roles_by_key[user_data["role_key"]]
        db.add(
            UserModel(
                username=username,
                email=user_data["email"],
                password_hash=get_password_hash(user_data["password"]),
                role_id=role.id,
                is_active=True,
            )
        )
        changed = True

    if changed:
        db.commit()


@router.post("/auth/login", response_model=LoginResponse)
async def login_user(credentials: UserLogin, db: Session = Depends(get_db)):
    """Authenticate user and return a JWT."""
    initialize_default_auth_data(db)

    user = db.query(UserModel).filter(UserModel.username == credentials.username).first()
    if not user or not verify_password(credentials.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account is disabled",
        )

    user.last_login = datetime.utcnow()
    db.commit()
    db.refresh(user)

    access_token = create_access_token(
        data={
            "sub": user.id,
            "username": user.username,
            "role": (user.role.name if user.role else "user").lower(),
        },
        expires_delta=timedelta(seconds=ACCESS_TOKEN_EXPIRES_SECONDS),
    )

    return LoginResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=ACCESS_TOKEN_EXPIRES_SECONDS,
        user=_serialize_user(user),
    )


@router.get("/auth/me", response_model=UserResponse)
async def get_current_user_info(current_user: UserModel = Depends(get_current_user)):
    """Return the authenticated user."""
    return _serialize_user(current_user)


@router.get("/auth/verify-token")
async def verify_user_token_get(token: Optional[str] = None, db: Session = Depends(get_db)):
    """Validate a JWT and return the resolved user (GET method with query param)."""
    try:
        if not token:
            return {"valid": False, "error": "Token not provided"}
        
        payload = verify_token(token)
        if not payload:
            return {"valid": False, "error": "Invalid token"}

        user_id = payload.get("sub")
        if not user_id:
            return {"valid": False, "error": "Invalid token payload"}

        user = db.query(UserModel).filter(UserModel.id == user_id).first()
        if not user or not user.is_active:
            return {"valid": False, "error": "User not found or inactive"}

        return {"valid": True, "user": _serialize_user(user).model_dump()}
    except Exception as e:
        return {"valid": False, "error": f"Verification failed: {str(e)}"}


@router.post("/auth/verify-token")
async def verify_user_token_post(request: Dict[str, str], db: Session = Depends(get_db)):
    """Validate a JWT and return the resolved user (POST method with JSON body)."""
    try:
        token = request.get("token")
        if not token:
            return {"valid": False, "error": "Token not provided"}
        
        payload = verify_token(token)
        if not payload:
            return {"valid": False, "error": "Invalid token"}

        user_id = payload.get("sub")
        if not user_id:
            return {"valid": False, "error": "Invalid token payload"}

        user = db.query(UserModel).filter(UserModel.id == user_id).first()
        if not user or not user.is_active:
            return {"valid": False, "error": "User not found or inactive"}

        return {"valid": True, "user": _serialize_user(user).model_dump()}
    except Exception as e:
        return {"valid": False, "error": f"Verification failed: {str(e)}"}


@router.post("/auth/logout")
async def logout_user():
    """Client-side logout placeholder."""
    return {"message": "Successfully logged out"}


@router.get("/roles", response_model=List[RoleResponse])
async def list_roles(db: Session = Depends(get_db)):
    """List available roles."""
    initialize_default_auth_data(db)
    roles = db.query(RoleModel).order_by(RoleModel.name.asc()).all()
    return [
        RoleResponse(
            id=role.id,
            name=role.name,
            description=role.description,
            created_at=role.created_at.isoformat() if role.created_at else datetime.utcnow().isoformat(),
        )
        for role in roles
    ]


@router.get("/users", response_model=List[UserResponse])
async def list_users(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List users for the admin UI."""
    _require_admin(current_user)
    users = db.query(UserModel).order_by(UserModel.username.asc()).all()
    return [_serialize_user(user) for user in users]


@router.post("/users", response_model=UserResponse)
async def create_user(
    user_data: UserCreate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new user."""
    _require_admin(current_user)

    if db.query(UserModel).filter(UserModel.username == user_data.username).first():
        raise HTTPException(status_code=400, detail="Username already exists")

    if user_data.email and db.query(UserModel).filter(UserModel.email == user_data.email).first():
        raise HTTPException(status_code=400, detail="Email already exists")

    role = None
    if user_data.role_name:
        role = db.query(RoleModel).filter(RoleModel.name == user_data.role_name).first()
        if not role:
            raise HTTPException(status_code=400, detail="Role not found")

    db_user = UserModel(
        username=user_data.username,
        email=str(user_data.email) if user_data.email else None,
        password_hash=get_password_hash(user_data.password),
        role_id=role.id if role else None,
        is_active=True,
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)

    return _serialize_user(db_user)
