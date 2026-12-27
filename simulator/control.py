"""The control page: attack buttons, and a form to build your own simulation."""

import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .custom import Custom
from .live import Live
from .people import FOLDERS
from .stories import STORIES

PAGE = Path(__file__).with_name("control.html")
LOOK = Path(__file__).parent.parent / "dashboard" / "src" / "assets"   # The dashboard's font and logo


class StoryRequest(BaseModel):
    story: str
    user: str


def create_control(live: Live) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = threading.Event()
        worker = threading.Thread(target=live.run, args=(stop,), daemon=True)
        worker.start()
        yield
        stop.set()
        worker.join(timeout=10)

    app = FastAPI(title="InsiderWatch simulator", lifespan=lifespan)

    @app.get("/")
    def page():
        return FileResponse(PAGE)

    @app.get("/Geist.ttf")
    def font():
        return FileResponse(LOOK / "Geist.ttf")

    @app.get("/logo.svg")
    def logo():
        return FileResponse(LOOK / "logo.svg")

    @app.get("/api/options")
    def options():
        stories = [s for s in STORIES.values() if s.live]
        return {
            "people": [{"name": p.name, "department": p.department, "computer": p.computer, "own_usb": p.usb is not None,
                        "files": round(p.files), "upload_mb": round(p.upload_mb),
                        "stories": [s.key for s in stories if s.can_be(p)]} for p in live.company.people],
            "departments": list(FOLDERS),
            "today": str(live.clock().date()),
            "stories": [{"key": s.key, "title": s.title, "attack": s.attack, "difficulty": s.difficulty,
                         "about": s.build.__doc__} for s in stories],
        }

    @app.get("/api/status")
    def status():
        return live.status()

    @app.post("/api/stories")
    def start(request: StoryRequest):
        try:
            return live.start_story(request.story, request.user)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None

    @app.post("/api/custom")
    def start_custom(spec: Custom):
        try:
            return live.start_custom(spec)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None

    return app
