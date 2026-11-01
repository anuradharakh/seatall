class LumaToolError(Exception):
    """Luma's tool returned an error, or a result we can't read."""


class LumaNotAuthorized(Exception):
    """No saved Luma sign-in, or it expired and couldn't be renewed."""

    def __init__(self, message: str = "Luma isn't signed in, or the saved sign-in expired. "
                                      "Run: python -m scripts.luma_authorize"):
        super().__init__(message)


class LumaUnavailable(Exception):
    """Luma couldn't be reached (connection error or timeout)."""
