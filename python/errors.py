"""Failures the HTTP layer turns into responses."""


class TemporaryFailure(Exception):
    """The lookup did not finish. Do not cache the result."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
