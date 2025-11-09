from __future__ import annotations
import uuid
from typing import Callable
from starlette.types import ASGIApp, Receive, Scope, Send

HEADER = b"x-request-id"

class RequestIDMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        # incoming header?
        req_id = None
        for name, value in scope.get("headers", []):
            if name == HEADER:
                req_id = value.decode("utf-8").strip()
                break
        if not req_id:
            req_id = str(uuid.uuid4())

        # NOTE: scope["state"] is a dict, not an object with attributes
        state = scope.setdefault("state", {})
        state["request_id"] = req_id

        async def send_with_header(message):
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                headers.append((HEADER, req_id.encode("utf-8")))
            await send(message)

        return await self.app(scope, receive, send_with_header)
