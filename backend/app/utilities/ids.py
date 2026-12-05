# Owner: Ali.

import hashlib
import hmac
import secrets
import uuid


def new_uuid() -> str:
    """Generate a random version-4 UUID.

    :returns: Canonical lowercase hyphenated UUID string.
    """
    return str(uuid.uuid4())


def validate_uuid(value: str) -> str:
    """Parse a version-4 UUID and enforce its hyphenated canonical layout.

    :param value: UUID text whose case is normalized for comparison.
    :returns: Canonical lowercase UUID string.
    :raises ValueError: The input is malformed, has the wrong version, or uses a noncanonical
        layout.
    """
    parsed = uuid.UUID(value)
    if parsed.version != 4:
        raise ValueError("UUID must be version 4")
    if str(parsed) != value.lower():
        raise ValueError("UUID must use canonical lowercase form")
    return str(parsed)


def new_session_token() -> str:
    """Generate a bearer capability from 32 random bytes.

    :returns: URL-safe session token for the client.
    """
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    """Hash a raw bearer capability for storage or comparison.

    :param token: Session token string to encode as UTF-8.
    :returns: Lowercase SHA-256 digest of the token.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_tokens_match(provided_token: str, stored_hash: str) -> bool:
    """Compare a presented capability with a stored digest in constant time for equal-length digests.

    :param provided_token: Raw token presented by a client.
    :param stored_hash: Stored SHA-256 token digest.
    :returns: True if the digests match.
    """
    provided_hash = hash_session_token(provided_token)
    return hmac.compare_digest(provided_hash, stored_hash)
