import os

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException


class WebApp(StaticFiles):
    async def get_response(self, path, scope):
        if path.split("/")[0] == "api":
            raise HTTPException(status_code=404)
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or "." in os.path.basename(path):
                raise
            return await super().get_response("index.html", scope)


def serve(app: FastAPI, directory: str) -> None:
    app.mount("/", WebApp(directory=directory, html=True), name="web")
