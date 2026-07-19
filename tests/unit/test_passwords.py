from app.auth.passwords import hash_password, verify_password


def test_password_hash_is_argon2_and_verifies() -> None:
    password = "correct horse battery staple"

    encoded = hash_password(password)

    assert encoded.startswith("$argon2")
    assert verify_password(password, encoded) is True
    assert verify_password("wrong", encoded) is False
