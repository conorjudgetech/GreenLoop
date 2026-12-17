import asyncio
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app import (
    account,
    admin,
    agents,
    bags,
    businesses,
    connector,
    couriers,
    deals,
    demo,
    home,
    listings,
    passkeys,
    payments,
    places,
    push,
    say,
    signals,
    signin,
    wants,
    web,
)
from app.config import settings
from app.db import ApiError

problems = settings.problems()
if problems:
    raise RuntimeError("Refusing to start: " + " ".join(problems))


# Source: https://fastapi.tiangolo.com/advanced/lifespan/#use-a-lifespan-context-manager
@asynccontextmanager
async def lifespan(app_: FastAPI):
    watcher = asyncio.create_task(signals.watch_closing_time())
    try:
        async with connector.endpoint.lifespan(app_):
            yield
    finally:
        watcher.cancel()


app = FastAPI(title="GreenLoop API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


# Source: https://fastapi.tiangolo.com/tutorial/handling-errors/#install-custom-exception-handlers
@app.exception_handler(ApiError)
async def api_error(_: Request, exc: ApiError):
    return error(exc.status, exc.code, exc.message)


# Source: https://fastapi.tiangolo.com/tutorial/handling-errors/#override-request-validation-exceptions
@app.exception_handler(RequestValidationError)
async def invalid_input(_: Request, exc: RequestValidationError):
    first = exc.errors()[0]
    field = ".".join(str(part) for part in first["loc"] if part not in ("body", "query"))
    return error(422, "invalid_input", f"Check {field or 'the request'}: {first['msg']}.")


# Source: https://fastapi.tiangolo.com/tutorial/handling-errors/#override-the-httpexception-error-handler
@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    codes = {401: "not_signed_in", 404: "not_found", 405: "method_not_allowed"}
    return error(exc.status_code, codes.get(exc.status_code, "error"), str(exc.detail))


# Source: https://fastapi.tiangolo.com/tutorial/bigger-applications/#include-an-apirouter-with-a-custom-prefix-tags-responses-and-dependencies
api = APIRouter(prefix="/api")


@api.get("/health")
def health():
    return {"status": "ok", "mode": settings.modes()}


for module in (
    account,
    admin,
    listings,
    wants,
    agents,
    deals,
    payments,
    signals,
    home,
    say,
    bags,
    passkeys,
    demo,
    connector,
    places,
    push,
    signin,
    businesses,
    couriers,
):
    api.include_router(module.router)
app.include_router(api)
app.mount("/api/mcp", connector.endpoint, name="connector")
if settings.web_dir:
    web.serve(app, settings.web_dir)
