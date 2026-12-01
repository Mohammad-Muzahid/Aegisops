import hashlib

from shop import db


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def authenticate_user(username, password):
    user = db.get_user(username)
    return user if user and user["hash"] == hash_password(password) else None


def require_user(token):
    name, _, password = token.partition(":")
    return authenticate_user(name, password)
