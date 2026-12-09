class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def require(condition: bool, status: int, code: str, message: str) -> None:
    if not condition:
        raise ApiError(status, code, message)


def get_or_404(session, model, item_id: str, what: str):
    item = session.get(model, item_id)
    if item is None:
        raise ApiError(404, "not_found", f"{what} was not found.")
    return item
