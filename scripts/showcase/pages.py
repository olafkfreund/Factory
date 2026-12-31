"""pages.py <port> <pages dir> <backend url>: the released cockpit pages, with the API passed on."""

import contextlib
import sys
from pathlib import Path

import httpx
import uvicorn
import websockets
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket

PORT, PAGES, BACKEND = int(sys.argv[1]), Path(sys.argv[2]).resolve(), sys.argv[3]
CLIENT = httpx.AsyncClient(timeout=30)
DROP = {"host", "content-length", "content-encoding", "transfer-encoding"}


async def api(request: Request) -> Response:
    """Pass one request on to the backend."""
    query = f"?{request.url.query}" if request.url.query else ""
    headers = {k: v for k, v in request.headers.items() if k not in DROP}
    body = await request.body()
    r = await CLIENT.request(
        request.method, BACKEND + request.url.path + query, content=body, headers=headers
    )
    return Response(r.content, r.status_code, {k: v for k, v in r.headers.items() if k not in DROP})


async def page(request: Request) -> Response:
    """A file of the build, or the single page for every other address."""
    path = (PAGES / request.url.path.lstrip("/")).resolve()
    return FileResponse(
        path if path.is_file() and path.is_relative_to(PAGES) else PAGES / "index.html"
    )


async def feed(socket: WebSocket) -> None:
    """Pass the event feed on to the browser."""
    await socket.accept()
    with contextlib.suppress(Exception):
        async with websockets.connect(
            BACKEND.replace("http", "ws", 1) + socket.url.path
        ) as upstream:
            async for message in upstream:
                await socket.send_text(message)


METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]
ROUTES = [
    WebSocketRoute("/api/{path:path}", feed),
    Route("/api/{path:path}", api, methods=METHODS),
    Route("/health", api),
    Route("/{path:path}", page),
]
uvicorn.run(Starlette(routes=ROUTES), host="127.0.0.1", port=PORT, log_level="warning")
