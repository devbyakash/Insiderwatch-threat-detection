"""The web server: computers send events here, and the admin opens the dashboard."""

import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles

from .admin import create_admin
from .config import DASHBOARD_DIR, DB_PATH, LLM, MAX_EVENTS_PER_UPLOAD, MAX_UPLOAD_BYTES, OLLAMA
from .database import Database
from .detector import Detector
from .events import check_event
from .explain import Explainer
from .ollama import connect


async def read_json(request: Request):
    """Read the upload, stopping as soon as it gets too big."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Upload is too large")
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        raise HTTPException(400, "Upload is not valid JSON") from None


def create_app(db_path: Path | str = DB_PATH) -> FastAPI:
    database = Database(db_path)
    detector = Detector(database)
    explainer = Explainer(database, connect(OLLAMA, LLM), LLM)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        detector.start()
        explainer.start()
        yield
        await run_in_threadpool(explainer.stop)
        await run_in_threadpool(detector.stop)

    app = FastAPI(title="InsiderWatch server", version="0.7.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    bearer = HTTPBearer(auto_error=False)

    def sender(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
        """Work out which computer is calling from its secret key."""
        name = database.computer_for_key(credentials.credentials) if credentials else None
        if name is None:
            raise HTTPException(401, "Missing or wrong key", {"WWW-Authenticate": "Bearer"})
        return name

    @app.middleware("http")
    async def protect(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/heartbeat")
    def heartbeat(computer: str = Depends(sender)):
        """'I'm still running.' Lets the admin notice a computer that goes silent."""
        database.mark_seen(computer)
        return {"computer": computer}

    @app.post("/events")
    async def receive_events(request: Request, computer: str = Depends(sender)):
        """Save the good events and list the bad ones, so one bad event can't block the rest.

        Events are on disk before the reply is sent. A computer may delete its own copy
        only after getting this reply; if none arrives, it can safely send them again.
        """
        upload = await read_json(request)
        raw_events = upload.get("events") if isinstance(upload, dict) else None
        if not isinstance(raw_events, list) or not raw_events:
            raise HTTPException(400, 'Upload must look like {"events": [...]}')
        if len(raw_events) > MAX_EVENTS_PER_UPLOAD:
            raise HTTPException(413, f"Send at most {MAX_EVENTS_PER_UPLOAD} events at once")

        good, rejected = [], []
        for index, raw in enumerate(raw_events):
            event, reason = check_event(raw, computer)
            if event:
                good.append(event)
            else:
                rejected.append({"index": index, "reason": reason})

        saved = await run_in_threadpool(database.save_events, computer, good)
        return {"saved": saved, "duplicates": len(good) - saved, "rejected": rejected}

    app.include_router(create_admin(database, explainer))
    if (DASHBOARD_DIR / "index.html").exists():
        app.mount("/", StaticFiles(directory=DASHBOARD_DIR, html=True))
    else:
        @app.get("/")
        def not_built():
            return PlainTextResponse("The dashboard isn't built yet. In the dashboard folder, run: "
                                     "npm install, then npm run build. Then restart the server.", 503)
    return app
