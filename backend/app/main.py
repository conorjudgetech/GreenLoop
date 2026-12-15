import os
from http import HTTPStatus
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException

from app import account, agents, deals, listings, wants
from app.config import settings
from app.db import ApiError, get_db

problems = settings.problems()
if problems:
    raise RuntimeError("Refusing to start: " + " ".join(problems))


app = FastAPI(title="GreenLoop API")


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


@app.exception_handler(HTTPException)
def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    code = HTTPStatus(exc.status_code).phrase.lower().replace(" ", "_")
    return error(exc.status_code, code, str(exc.detail))


# Source: https://fastapi.tiangolo.com/tutorial/handling-errors/#install-custom-exception-handlers
@app.exception_handler(ApiError)
def api_error(request: Request, exc: ApiError) -> JSONResponse:
    return error(exc.status, exc.code, exc.message)


# Source: https://fastapi.tiangolo.com/tutorial/handling-errors/#override-request-validation-exceptions
@app.exception_handler(RequestValidationError)
def invalid_input(request: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0]
    field = ".".join(str(part) for part in first["loc"][1:])
    return error(422, "invalid_input", f"Check {field or 'the request'}: {first['msg']}.")


@app.get("/api/health")
def health(db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


app.include_router(account.router, prefix="/api")
app.include_router(listings.router, prefix="/api")
app.include_router(wants.router, prefix="/api")
app.include_router(agents.router, prefix="/api")
app.include_router(deals.router, prefix="/api")
os.makedirs(settings.upload_dir, exist_ok=True)
app.mount("/api/uploads", StaticFiles(directory=settings.upload_dir), name="uploads")
