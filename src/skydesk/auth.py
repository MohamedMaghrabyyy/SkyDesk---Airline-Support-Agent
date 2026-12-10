"""Login, sign-up and tokens (design doc 6.5).

1. The customer sends email + password to POST /login.
2. The server checks them and returns a signed token (JWT) that says "this is mia_li_3668".
   It's signed with JWT_SECRET, which only the server knows, so editing it breaks the signature.
3. The browser sends that token with every chat message.
4. current_user_id() reads the customer ID from the token. That ID is locked into the tools;
   SkyDesk never sees the token and can't choose the ID.

Never log passwords, hashes or tokens.
"""
import skydesk.config  # noqa: F401  (loads .env first)

import os
import secrets
from datetime import date, datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer
from sqlalchemy import text

JWT_SECRET = os.environ["JWT_SECRET"]
hasher = PasswordHasher()
# Checked when the email doesn't exist, so a wrong email takes as long as a wrong password.
FAKE_HASH = hasher.hash("nobody has this password")


def find_customer(engine, email: str) -> dict | None:
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT user_id, first_name, password_hash FROM users WHERE email = :email"),
            {"email": email},
        ).mappings().first()
    return dict(row) if row else None


def password_is_right(customer: dict | None, password: str) -> bool:
    stored_hash = customer["password_hash"] if customer else FAKE_HASH
    try:
        hasher.verify(stored_hash, password)
    except VerifyMismatchError:
        return False
    return customer is not None


def create_token(user_id: str) -> str:
    expires = datetime.now(timezone.utc) + timedelta(hours=8)
    return jwt.encode({"sub": user_id, "exp": expires}, JWT_SECRET, algorithm="HS256")


def current_user_id(credentials=Depends(HTTPBearer())) -> str:
    """FastAPI runs this before /chat. No token, a bad signature or an expired token -> 401."""
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=["HS256"])
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Please log in again")
    return payload["sub"]


SIGNUP_USER_SQL = """
INSERT INTO users (user_id, first_name, last_name, email, dob, membership, saved_passengers,
                   password_hash)
VALUES (:user_id, :first_name, :last_name, :email, :dob, 'regular', '[]', :password_hash)
"""

# New customers get a fake credit card and a $500 gift card, or they couldn't book anything.
SIGNUP_PAYMENT_SQL = """
INSERT INTO payment_methods (payment_id, user_id, source, balance, last_four)
VALUES (:card_id, :user_id, 'credit_card', NULL, '4242'),
       (:gift_id, :user_id, 'gift_card', 500, NULL)
"""


def create_customer(engine, first_name: str, last_name: str, email: str, dob: date,
                    password: str) -> str:
    """Adds a regular member with no bookings, in one transaction. Returns the new user_id.

    If the email is taken, the database's UNIQUE rule raises IntegrityError. Checking first
    in Python could miss two people signing up at the same moment.
    """
    code = secrets.token_hex(6)
    values = {
        "user_id": f"new_{code}", "first_name": first_name, "last_name": last_name,
        "email": email, "dob": dob, "password_hash": hasher.hash(password),
        "card_id": f"credit_card_{code}", "gift_id": f"gift_card_{code}",
    }
    with engine.begin() as connection:
        connection.execute(text(SIGNUP_USER_SQL), values)
        connection.execute(text(SIGNUP_PAYMENT_SQL), values)
    return values["user_id"]
