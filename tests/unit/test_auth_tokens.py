import hashlib

from app.auth.tokens import generate_session_token, hash_session_token


def test_session_tokens_are_random_and_only_their_sha256_hash_is_stored() -> None:
    first_raw = generate_session_token()
    second_raw = generate_session_token()
    stored = hash_session_token(first_raw)

    assert isinstance(first_raw, str)
    assert len(first_raw) >= 32
    assert first_raw != second_raw
    assert first_raw != stored
    assert stored == hashlib.sha256(first_raw.encode()).hexdigest()
