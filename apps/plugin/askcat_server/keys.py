"""An account's keys, kept so this server can't read them while they lie here.

Two copies of a key are kept:
- **sealed**: locked in the browser with the account's vault (@corecat/client's vault), before it comes. The server can't open it.
  It's how another browser of the account gets the key: the person opens the vault there.
- **wrapped**, one for each holder that may use it: a browser (its own secret, made and kept there, sent with each request as
  X-Askcat-Secret) or a token made for an agent (the token itself). The server wraps the key with what only that holder has and keeps
  no copy of the secret: it can unwrap the key only while a request of that holder is being answered.

The wrapping is the standard library's: a keystream of HMAC-SHA256 blocks (counter mode) and an HMAC-SHA256 tag over it, keys drawn from
the secret, bound to the account, the provider and the holder (a wrapped key moved to another row doesn't open)."""
import base64
import hashlib
import hmac
import secrets

NONCE, TAG = 16, 32


class WrapError(ValueError):
    """Not opened: another secret, or a changed copy."""


def _keys(secret: str) -> tuple[bytes, bytes]:
    root = hashlib.sha256(b'askcat key wrap v1\0' + secret.encode()).digest()
    return hmac.digest(root, b'enc', 'sha256'), hmac.digest(root, b'mac', 'sha256')


def _stream(key: bytes, nonce: bytes, n: int) -> bytes:
    out = bytearray()
    i = 0
    while len(out) < n:
        out += hmac.digest(key, nonce + i.to_bytes(8, 'big'), 'sha256')
        i += 1
    return bytes(out[:n])


def holder_of(secret: str, kind: str = 'b') -> str:
    """The holder a secret stands for, as kept beside its wrapped keys ('b:...' a browser; 't:...' a token: as corecat lists sessions,
    the first 16 characters of its hash)."""
    if kind == 't':
        return 't:' + hashlib.sha256(secret.encode()).hexdigest()[:16]
    return 'b:' + hashlib.sha256(b'askcat holder\0' + secret.encode()).hexdigest()[:16]


def wrap(secret: str, plain: str, bound: str) -> str:
    enc, mac = _keys(secret)
    nonce = secrets.token_bytes(NONCE)
    data = plain.encode()
    ct = bytes(a ^ b for a, b in zip(data, _stream(enc, nonce, len(data))))
    tag = hmac.digest(mac, bound.encode() + b'\0' + nonce + ct, 'sha256')
    return base64.b64encode(nonce + ct + tag).decode()


def unwrap(secret: str, wrapped: str, bound: str) -> str:
    try:
        raw = base64.b64decode(wrapped, validate=True)
    except ValueError:
        raise WrapError('not a wrapped key') from None
    if len(raw) < NONCE + TAG:
        raise WrapError('not a wrapped key')
    nonce, ct, tag = raw[:NONCE], raw[NONCE:-TAG], raw[-TAG:]
    enc, mac = _keys(secret)
    if not hmac.compare_digest(tag, hmac.digest(mac, bound.encode() + b'\0' + nonce + ct, 'sha256')):
        raise WrapError('not opened with this secret')
    return bytes(a ^ b for a, b in zip(ct, _stream(enc, nonce, len(ct)))).decode()


def good_secret(secret: str | None) -> bool:
    """A browser's secret as askcat-web makes it: 32 random bytes or more, base64url."""
    return bool(secret) and 43 <= len(secret) <= 128 and all(c.isalnum() or c in '-_' for c in secret)
