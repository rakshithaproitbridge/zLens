from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.deps import CurrentUser, DbSession
from app.models import User
from app.routers.collect import client_ip
from app.schemas.auth import LoginRequest, SignupRequest, UserOut
from app.services.ingest import RateLimiter
from app.services.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Slows down password guessing and mass sign-ups: 10 attempts per minute per IP.
auth_rate_limiter = RateLimiter(limit=10, window_seconds=60)


def limit_auth_attempts(request: Request) -> None:
    if not auth_rate_limiter.allow(client_ip(request) or "unknown"):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Please wait a minute and try again."
        )


def _set_login_cookie(response: Response, user: User) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.cookie_name,
        value=create_access_token(user.id),
        max_age=settings.jwt_expire_days * 24 * 3600,
        httponly=True,  # page JavaScript cannot read it (protects against XSS token theft)
        secure=settings.cookie_secure,  # only sent over HTTPS in production
        samesite="lax",  # not sent on cross-site POSTs (CSRF protection)
        path="/",
    )


@router.post(
    "/signup",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_auth_attempts)],
)
def signup(body: SignupRequest, response: Response, db: DbSession) -> User:
    user = User(email=body.email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    _set_login_cookie(response, user)
    return user


@router.post("/login", response_model=UserOut, dependencies=[Depends(limit_auth_attempts)])
def login(body: LoginRequest, response: Response, db: DbSession) -> User:
    user = db.scalar(select(User).where(User.email == body.email))
    if not verify_password(body.password, user.password_hash if user else None):
        # Same message for unknown email and wrong password.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    _set_login_cookie(response, user)  # type: ignore[arg-type]
    return user  # type: ignore[return-value]


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        settings.cookie_name, path="/", secure=settings.cookie_secure, httponly=True, samesite="lax"
    )


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user
