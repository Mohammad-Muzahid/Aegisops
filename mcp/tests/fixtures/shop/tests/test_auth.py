from shop.auth import authenticate_user


def test_unknown_password_is_refused():
    assert authenticate_user("a", "wrong") is None
