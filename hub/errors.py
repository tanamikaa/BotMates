class Refused(Exception):
    """The hub says no. The reason goes to the caller and into the log."""

    def __init__(self, status: int, reason: str, forged_by: str | None = None):
        super().__init__(reason)
        self.status = status
        self.reason = reason
        self.forged_by = forged_by


def need(body: dict, field: str, kind: type):
    """Read a required field from an agent's message, or refuse the message."""
    value = body.get(field)
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise Refused(400, f"'{field}' is missing or has the wrong type")
    return value
