"""The web API (design doc 6.5). Start it with:  uvicorn skydesk.api:app --reload
Then try it at http://localhost:8000/docs

GET  /demo-customers -> the 3 demo customers shown as buttons on the login page
POST /demo-login     -> {token, name}, only for those 3 (no password needed)
POST /signup  -> {token, name}
POST /login   -> {token, name}
POST /chat    (needs "Authorization: Bearer <token>") -> {answer, confirmation}
POST /confirm (needs the token) -> {answer, confirmation}: the customer pressed Confirm
GET  /reservations (needs the token) -> {reservations, payment_methods} for the bookings panel

Every chat message is traced in LangFuse: one "skydesk-chat" trace per message, with each
model call and each tool run inside it.

Protection (it's public and every message costs money): a time limit on each model call,
a message length limit, a message limit per chat, rate limits per visitor (IP address) and
customer, a daily limit for everyone, and a cap on chats kept in memory. The OpenAI spending
cap is set on the OpenAI website, not here.
"""
import skydesk.config  # noqa: F401  (loads .env and turns on logging first)

import logging
import os
import re
from dataclasses import dataclass
from datetime import date

import openai
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from langfuse import observe, propagate_attributes
from langfuse.openai import OpenAI  # same client, but every model call is recorded
from sqlalchemy.exc import IntegrityError

from skydesk.auth import (create_customer, create_token, current_user_id, find_customer,
                          password_is_right)
from skydesk.bookings import my_bookings, policy_checks_on
from skydesk.conversation import CardExpired, answer_message, confirm_card
from skydesk.db import get_engine
from skydesk.limits import DAY, HOUR, MINUTE, Limits

if not policy_checks_on():
    raise RuntimeError("SKYDESK_POLICY_CHECKS=off is for Experiment 1 only. Never run the app with it.")

# Test-only switches for the browser tests (frontend/e2e). Never allowed in production.
SCRIPTED_MODEL = os.environ.get("SKYDESK_SCRIPTED_MODEL") == "on"
RATE_LIMITS = os.environ.get("SKYDESK_RATE_LIMITS") != "off"
if os.environ.get("SKYDESK_ENV") == "production" and (SCRIPTED_MODEL or not RATE_LIMITS):
    raise RuntimeError("SKYDESK_SCRIPTED_MODEL and SKYDESK_RATE_LIMITS=off are for tests only.")

logger = logging.getLogger(__name__)

app = FastAPI(title="SkyDesk")
# The website runs on another address (Vite: http://localhost:5173), so the browser asks the API
# first whether that address may call it (CORS). Only the addresses listed here may.
app.add_middleware(
    CORSMiddleware,
    allow_origins=(os.environ.get("ALLOWED_ORIGINS") or "http://localhost:5173").split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)
# The app database: "airline" (the browser tests point APP_DATABASE at their own copy).
engine = get_engine(os.environ.get("APP_DATABASE") or "airline")
if SCRIPTED_MODEL:
    from skydesk.scripted import ScriptedClient
    client = ScriptedClient()  # fixed answers, no OpenAI: free and the same every time
    os.environ["AGENT_REASONING"] = "none"  # it speaks Chat Completions only
else:
    # Reads OPENAI_API_KEY. Without a timeout one stuck call could hang a chat for 10 minutes.
    client = OpenAI(timeout=60, max_retries=1)
conversations = {}      # (user_id, conversation_id) -> Conversation
limiter = Limits()      # request counts, in memory like the chats

MAX_MESSAGE_CHARS = 1000      # the chat box on the website has the same limit
MAX_TURNS_PER_CHAT = 40       # customer messages in one chat, then "start a new chat"
MAX_CHATS_PER_CUSTOMER = 10   # older chats of the same customer are forgotten
MAX_CHATS = 2000              # chats in memory for everyone; the oldest are forgotten
CHAT_LIMITS = [(10, MINUTE), (150, DAY)]   # per visitor and per customer
EVERYONE_CHAT_LIMITS = [(3000, DAY)]       # all visitors together
AUTH_LIMITS = [(10, MINUTE), (100, DAY)]   # logins and demo logins per visitor
SIGNUP_LIMITS = [(5, HOUR), (20, DAY)]     # sign-ups per visitor


# Three benchmark customers anyone can try without a password: one button each on the login
# page. Only these three: the other benchmark customers still need the (secret) demo password.
# All visitors share them, and the daily reset (load_data.py) undoes their changes.
DEMO_CUSTOMERS = [
    {"user_id": "mia_li_3668", "name": "Mia Li", "membership": "Gold",
     "try": "Add a checked bag to your Denver to Las Vegas flight, then try moving your basic "
            "economy flight to Boston (SkyDesk should say no)."},
    {"user_id": "raj_sanchez_7340", "name": "Raj Sanchez", "membership": "Silver",
     "try": "Cancel your Minneapolis to Newark flight. It has no insurance and was booked over a "
            "day ago, so SkyDesk should say no."},
    {"user_id": "amelia_rossi_1297", "name": "Amelia Rossi", "membership": "Regular",
     "try": "Upgrade your Miami to Phoenix trip from basic economy to economy and see what the "
            "difference costs."},
]


@dataclass
class DemoLoginRequest:
    user_id: str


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


def visitor(request: Request) -> str:
    """The visitor's IP address. Behind the host's proxy, uvicorn needs --proxy-headers so this
    is the visitor's address, not the proxy's."""
    return request.client.host if request.client else "unknown"


def check_limit(key: tuple, rules: list, message: str) -> None:
    if RATE_LIMITS and not limiter.allow(key, rules):
        raise HTTPException(status_code=429, detail=message)


def check_auth_limit(request: Request) -> None:
    check_limit(("auth", visitor(request)), AUTH_LIMITS,
                "Too many login attempts. Please wait a minute and try again.")


@dataclass
class ConfirmRequest:
    conversation_id: str
    confirmation_id: str


@app.get("/demo-customers")
def demo_customers() -> list[dict]:
    return DEMO_CUSTOMERS


@app.post("/demo-login", dependencies=[Depends(check_auth_limit)])
def demo_login(request: DemoLoginRequest) -> dict:
    demo = next((c for c in DEMO_CUSTOMERS if c["user_id"] == request.user_id), None)
    if demo is None:
        raise HTTPException(status_code=404, detail="Not a demo customer")
    return {"token": create_token(demo["user_id"]), "name": demo["name"].split()[0]}


@app.post("/login", dependencies=[Depends(check_auth_limit)])
def login(request: LoginRequest) -> dict:
    customer = find_customer(engine, request.email.strip().lower())
    if not password_is_right(customer, request.password):
        # Same message for a wrong email and a wrong password, so nobody can find out
        # which emails have accounts.
        raise HTTPException(status_code=401, detail="Wrong email or password")
    return {"token": create_token(customer["user_id"]), "name": customer["first_name"]}


@app.post("/signup")
def signup(request: SignupRequest, http: Request) -> dict:
    check_limit(("signup", visitor(http)), SIGNUP_LIMITS,
                "Too many new accounts from here. Please try again later.")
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
        return answer_message(conversations, engine, client, user_id, conversation_id, message,
                              button=True)  # on the website, changes need the Confirm button


@observe(as_type="agent", name="skydesk-confirm")
def press_confirm(user_id: str, conversation_id: str, confirmation_id: str) -> dict:
    with propagate_attributes(session_id=f"{user_id}:{conversation_id}", user_id=user_id):
        conversation = conversations.get((user_id, conversation_id))
        if conversation is None:
            raise CardExpired("This chat has ended. Please start a new chat.")
        return confirm_card(conversation, client, confirmation_id)


def check_chat_limits(http: Request, user_id: str) -> None:
    slow_down = "Too many messages. Please wait a minute and try again."
    check_limit(("chat-ip", visitor(http)), CHAT_LIMITS, slow_down)
    check_limit(("chat-user", user_id), CHAT_LIMITS, slow_down)
    check_limit(("chat-everyone",), EVERYONE_CHAT_LIMITS,
                "SkyDesk has had too many messages today. Please come back tomorrow.")


def make_room(user_id: str, conversation_id: str) -> None:
    """Before a new chat is stored: forget this customer's oldest chats past
    MAX_CHATS_PER_CUSTOMER, and everyone's oldest past MAX_CHATS (dicts keep their order)."""
    if (user_id, conversation_id) in conversations:
        return
    mine = [key for key in conversations if key[0] == user_id]
    for key in mine[:len(mine) - MAX_CHATS_PER_CUSTOMER + 1]:
        del conversations[key]
    while len(conversations) >= MAX_CHATS:
        del conversations[next(iter(conversations))]


@app.post("/chat")
def chat(request: ChatRequest, http: Request, user_id: str = Depends(current_user_id)) -> dict:
    # user_id comes only from the token, never from the request body.
    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Please type a message.")
    if len(message) > MAX_MESSAGE_CHARS:
        raise HTTPException(status_code=422,
                            detail=f"Messages can be at most {MAX_MESSAGE_CHARS} characters.")
    if not 1 <= len(request.conversation_id) <= 100:
        raise HTTPException(status_code=422, detail="Bad chat ID.")
    chat = conversations.get((user_id, request.conversation_id))
    if chat and chat.confirmations.turn >= MAX_TURNS_PER_CHAT:
        raise HTTPException(status_code=429,
                            detail="This chat is full. Please start a new chat.")
    if message.startswith("(Website:"):
        raise HTTPException(status_code=422, detail="Please type your message in your own words.")
    check_chat_limits(http, user_id)
    make_room(user_id, request.conversation_id)
    try:
        return reply(user_id, request.conversation_id, message)
    except openai.APIError:
        # Timeouts, no connection, OpenAI busy or out of budget: the customer can try again.
        # Our own bugs aren't caught here, so they still show up as errors.
        logger.exception("model call failed")
        raise HTTPException(status_code=503,
                            detail="SkyDesk couldn't answer just now. Please send that again.")


@app.get("/reservations")
def reservations(user_id: str = Depends(current_user_id)) -> dict:
    # Like /chat: the customer comes only from the token, so nobody can list someone else's.
    return my_bookings(engine, user_id)


@app.post("/confirm")
def confirm(request: ConfirmRequest, http: Request,
            user_id: str = Depends(current_user_id)) -> dict:
    """The Confirm button: makes exactly the changes SkyDesk previewed in its latest reply.
    Only this customer's chats (user_id from the token), and only that reply's card."""
    check_chat_limits(http, user_id)  # it also costs a model call
    try:
        return press_confirm(user_id, request.conversation_id, request.confirmation_id)
    except CardExpired as expired:
        raise HTTPException(status_code=409, detail=str(expired))
    except openai.APIError:
        logger.exception("model call failed")
        raise HTTPException(status_code=503,
                            detail="SkyDesk couldn't answer just now. Please send that again.")

