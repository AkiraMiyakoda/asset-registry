class Denied(Exception):
    def __init__(self, status: int, code: str, *, retry: int | None = None):
        self.status = status
        self.code = code
        self.retry = retry
