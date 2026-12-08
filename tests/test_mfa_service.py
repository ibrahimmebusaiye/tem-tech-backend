from app.services.mfa_service import (
    _totp,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    generate_recovery_codes,
    generate_totp_secret,
    verify_recovery_code,
    verify_totp,
)


def test_totp_verifies_current_time_step_and_rejects_wrong_code():
    secret = generate_totp_secret()
    timestamp = 1_800_000_000
    code = _totp(secret, timestamp)
    assert verify_totp(secret, code, timestamp=timestamp)
    assert not verify_totp(secret, "000000", timestamp=timestamp)


def test_mfa_secret_is_encrypted_and_round_trips():
    secret = generate_totp_secret()
    encrypted = encrypt_mfa_secret(secret)
    assert encrypted != secret
    assert decrypt_mfa_secret(encrypted) == secret


def test_recovery_codes_are_hashed_and_single_use():
    plain, hashed = generate_recovery_codes()
    user = type("UserStub", (), {"mfa_recovery_codes": hashed})()
    assert verify_recovery_code(user, plain[0])
    assert len(user.mfa_recovery_codes) == len(hashed) - 1
    assert not verify_recovery_code(user, plain[0])


def test_totp_code_cannot_be_replayed_for_same_time_step(monkeypatch):
    import app.services.mfa_service as mfa
    secret = generate_totp_secret()
    encrypted = encrypt_mfa_secret(secret)
    timestamp = 1_800_000_000
    code = _totp(secret, timestamp)
    user = type("UserStub", (), {"mfa_secret_encrypted": encrypted, "mfa_last_used_step": None, "mfa_recovery_codes": []})()
    monkeypatch.setattr(mfa.time, "time", lambda: timestamp)
    assert mfa.verify_mfa_code(user, code)
    assert not mfa.verify_mfa_code(user, code)
