"""Signed messages. Agents use this to sign, the hub uses it to verify.

An agent's ID is made from its public key, so nobody can claim an ID
without holding the matching private key.
"""
import hashlib
import json
import secrets
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


def to_bytes(data) -> bytes:
    """The same data always gives the same bytes, whatever the key order."""
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def agent_id_for(public_key: str) -> str:
    return "ag_" + hashlib.sha256(bytes.fromhex(public_key)).hexdigest()[:16]


def signature_is_valid(public_key: str, message: dict) -> bool:
    unsigned = {k: v for k, v in message.items() if k != "signature"}
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key))
        key.verify(bytes.fromhex(message["signature"]), to_bytes(unsigned))
        return True
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False


class Identity:
    """An agent's key pair. The private key never leaves the agent."""

    def __init__(self, private_key: Ed25519PrivateKey | None = None):
        self._private_key = private_key or Ed25519PrivateKey.generate()
        self.public_key = self._private_key.public_key().public_bytes_raw().hex()
        self.agent_id = agent_id_for(self.public_key)

    @classmethod
    def load_or_create(cls, path: Path) -> "Identity":
        if path.exists():
            raw = bytes.fromhex(path.read_text().strip())
            return cls(Ed25519PrivateKey.from_private_bytes(raw))
        identity = cls()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(identity._private_key.private_bytes_raw().hex())
        return identity

    def sign(self, action: str, body: dict, claim_id: str | None = None,
             timestamp: float | None = None) -> dict:
        """Build a signed message.

        claim_id and timestamp exist so the attack scripts can lie about them.
        Honest agents leave them out.
        """
        message = {
            "agent_id": claim_id or self.agent_id,
            "action": action,
            "body": body,
            "timestamp": time.time() if timestamp is None else timestamp,
            "nonce": secrets.token_hex(16),
        }
        message["signature"] = self._private_key.sign(to_bytes(message)).hex()
        return message
