"""FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import BASE_DIR, configure_logging, get_settings
from app.database import init_db
from app.routers import analyze, attempts

settings = get_settings()
configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize database and ensure storage directories exist on startup."""
    settings.audio_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    yield


app = FastAPI(
    title="AI English Speaking Coach",
    version="1.0.0",
    description="Record IELTS-style speaking answers and get deterministic delivery metrics + Claude coaching.",
    lifespan=lifespan,
)

app.include_router(analyze.router)
app.include_router(attempts.router)


@app.get("/api/health")
def health_check() -> dict[str, object]:
    """Basic health endpoint (never exposes secrets)."""
    return {"status": "ok", "mock_mode": settings.mock_mode}


static_dir = Path(BASE_DIR) / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    """Serve the single-page frontend application."""
    return FileResponse(static_dir / "index.html")
