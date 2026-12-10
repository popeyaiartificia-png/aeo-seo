class AppError(Exception):
    """Expected, user-facing failure. `status` is the HTTP status the web/API layer returns."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message
