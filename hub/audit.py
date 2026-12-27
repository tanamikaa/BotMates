"""The activity log. Each entry includes the hash of the one before it, so
changing or deleting an old entry breaks every entry after it."""
import hashlib
import json
import time

from shared.messages import to_bytes

FIRST_HASH = "0" * 64
FIELDS = ("seq", "time", "actor", "action", "outcome", "reason", "details", "previous_hash")


def _hash(entry: dict) -> str:
    return hashlib.sha256(to_bytes({f: entry[f] for f in FIELDS})).hexdigest()


def record(db, actor: str, action: str, outcome: str, reason: str, **details):
    last = db.one("SELECT seq, hash FROM log ORDER BY seq DESC LIMIT 1")
    entry = {
        "seq": last["seq"] + 1 if last else 1,
        "time": time.time(),
        "actor": actor,
        "action": action,
        "outcome": outcome,
        "reason": reason[:500],
        "details": json.dumps(details, sort_keys=True),
        "previous_hash": last["hash"] if last else FIRST_HASH,
    }
    db.run(
        "INSERT INTO log VALUES (?,?,?,?,?,?,?,?,?)",
        *[entry[f] for f in FIELDS], _hash(entry),
    )


def find_tampering(db) -> int | None:
    """Return the number of the first broken entry, or None if the log is intact."""
    expected = FIRST_HASH
    for position, entry in enumerate(db.all("SELECT * FROM log ORDER BY seq"), start=1):
        if (entry["seq"] != position or entry["previous_hash"] != expected
                or entry["hash"] != _hash(entry)):
            return position
        expected = entry["hash"]
    return None
