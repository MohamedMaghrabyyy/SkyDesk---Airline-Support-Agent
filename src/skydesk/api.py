"""The web API (design doc 6.5). Start it with:  uvicorn skydesk.api:app --reload
Then try it at http://localhost:8000/docs

POST /signup  -> {token, name}
POST /login   -> {token, name}
POST /chat    (needs "Authorization: Bearer <token>") -> {answer}

Every chat message is traced in LangFuse: one "skydesk-chat" trace per message, with each
model call and each tool run inside it.
"""
import skydesk.config  # noqa: F401  (loads .env and turns on logging first)

import re
from dataclasses import dataclass
from datetime import date

from fastapi import Depends, FastAPI, HTTPException
from langfuse import observe, propagate_attributes
from langfuse.openai import OpenAI  # same client, but every model call is recorded
from sqlalchemy.exc import IntegrityError

from skydesk.auth import (create_customer, create_token, current_user_id, find_customer,
                          password_is_right)
from skydesk.bookings import policy_checks_on
from skydesk.conversation import answer_message
from skydesk.db import get_engine

if not policy_checks_on():
    raise RuntimeError("SKYDESK_POLICY_CHECKS=off is for Experiment 1 only. Never run the app with it.")

app = FastAPI(title="SkyDesk")
engine = get_engine()   # the app database, "airline"
client = OpenAI()       # reads OPENAI_API_KEY from the environment
conversations = {}      # (user_id, conversation_id) -> Conversation


@dataclass
class LoginRequest:
    email: str
    password: str


@dataclass
class SignupRequest:
    first_name: str
    last_name: str
    email: str
    dob: date
    password: str


@dataclass
class ChatRequest:
    conversation_id: str
    message: str


@app.post("/login")
def login(request: LoginRequest) -> dict:
    customer = find_customer(engine, request.email.strip().lower())
    if not password_is_right(customer, request.password):
        # Same message for a wrong email and a wrong password, so nobody can find out
        # which emails have accounts.
        raise HTTPException(status_code=401, detail="Wrong email or password")
    return {"token": create_token(customer["user_id"]), "name": customer["first_name"]}


@app.post("/signup")
def signup(request: SignupRequest) -> dict:
    email = request.email.strip().lower()
    first_name, last_name = request.first_name.strip(), request.last_name.strip()
    if not first_name or not last_name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=422, detail="Please enter your name and a valid email")
    if not 8 <= len(request.password) <= 100:
        raise HTTPException(status_code=422, detail="Use 8 to 100 characters for the password")
    try:
        user_id = create_customer(engine, first_name, last_name, email, request.dob,
                                  request.password)
    except IntegrityError:
        raise HTTPException(status_code=409, detail="This email already has an account")
    return {"token": create_token(user_id), "name": first_name}


@observe(as_type="agent", name="skydesk-chat")
def reply(user_id: str, conversation_id: str, message: str) -> dict:
    # The session is customer + chat ID, like the chat store: two customers using the same
    # conversation_id must not show up as one session.
    with propagate_attributes(session_id=f"{user_id}:{conversation_id}", user_id=user_id):
        return answer_message(conversations, engine, client, user_id, conversation_id, message)


@app.post("/chat")
def chat(request: ChatRequest, user_id: str = Depends(current_user_id)) -> dict:
    # user_id comes only from the token, never from the request body.
    return reply(user_id, request.conversation_id, request.message)
