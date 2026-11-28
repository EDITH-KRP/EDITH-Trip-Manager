from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
from jose import JWTError, jwt
from pwdlib import PasswordHash
from app.config import settings

ALGORITHM = "HS256"
TOKEN_ISSUER = "edith-trip-manager"
_PLACEHOLDER_PREFIXES = ("DEFAULT_REPLACE", "REPLACE_WITH", "CHANGE_ME", "YOUR_")
_RUNTIME_SECRET: str | None = None
password_hash = PasswordHash.recommended()


def _get_signing_key() -> str:
    """
    Returns a high-entropy JWT signing key (>=32 chars).
    Refuses known public placeholders or empty keys (mitigates CVE-2026-120459),
    persisting a local CSPRNG secret in data/.jwt_secret for dev restarts if env is unset.
    """
    global _RUNTIME_SECRET
    raw = (settings.secret_key or "").strip()
    if raw and len(raw) >= 32 and not raw.startswith(_PLACEHOLDER_PREFIXES):
        return raw

    if _RUNTIME_SECRET:
        return _RUNTIME_SECRET

    secret_file = Path("data/.jwt_secret")
    try:
        if secret_file.exists():
            cached = secret_file.read_text(encoding="utf-8").strip()
            if len(cached) >= 32:
                _RUNTIME_SECRET = cached
                return _RUNTIME_SECRET
        secret_file.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_hex(32)
        secret_file.write_text(generated, encoding="utf-8")
        try:
            secret_file.chmod(0o600)
        except OSError:
            pass
        _RUNTIME_SECRET = generated
        return _RUNTIME_SECRET
    except OSError:
        _RUNTIME_SECRET = secrets.token_hex(32)
        return _RUNTIME_SECRET


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def create_access_token(subject: str, role: str, token_version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": subject,
        "role": role,
        "tv": int(token_version),
        "iss": TOKEN_ISSUER,
        "jti": secrets.token_hex(8),
        "exp": expires,
        "iat": now,
    }
    return jwt.encode(payload, _get_signing_key(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    # Defense-in-depth header inspection prior to verification (mitigates CVE-2026-85394 alg confusion)
    header = jwt.get_unverified_header(token)
    if not isinstance(header, dict) or header.get("alg") != ALGORITHM:
        raise JWTError("Disallowed JWT algorithm")
    for forbidden in ("jwk", "jku", "x5u", "x5c", "crit"):
        if forbidden in header:
            raise JWTError("Disallowed JWT header parameter")

    return jwt.decode(
        token,
        _get_signing_key(),
        algorithms=[ALGORITHM],
        issuer=TOKEN_ISSUER,
        options={"require_sub": True, "require_exp": True, "require_iat": True},
    )
