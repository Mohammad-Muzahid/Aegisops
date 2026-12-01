from fastapi import APIRouter

from .auth import authenticate_user, require_user

router = APIRouter()


@router.post("/login")
def login(username: str, password: str):
    return {"ok": authenticate_user(username, password) is not None}


@router.get("/orders")
def orders(token: str):
    require_user(token)
    return []


@router.get("/health")
def health():
    return {"status": "ok"}
