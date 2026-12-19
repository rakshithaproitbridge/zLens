import uuid

from pydantic import BaseModel, EmailStr, Field, field_validator


def _normalise_email(value: str) -> str:
    return value.strip().lower()


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)

    @field_validator("email")
    @classmethod
    def lower(cls, v: str) -> str:
        return _normalise_email(v)

    @field_validator("password")
    @classmethod
    def bcrypt_byte_limit(cls, v: str) -> str:
        # bcrypt only uses the first 72 bytes; non-ASCII characters use >1 byte each.
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password is too long")
        return v


class LoginRequest(BaseModel):
    # Plain str (not EmailStr): login should simply fail, not explain validation rules.
    email: str = Field(max_length=255)
    password: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def lower(cls, v: str) -> str:
        return _normalise_email(v)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
