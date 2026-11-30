"""AwaazPay backend: voice -> text (local Whisper) -> intent (OpenAI)."""
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import config, history, stt
from .intent import extract_intent

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("awaazpay")

@asynccontextmanager
async def lifespan(_: FastAPI):
    # Load Whisper at startup so the first request isn't slow.
    await run_in_threadpool(stt.get_model)
    if not config.OPENAI_API_KEY:
        log.warning("OPENAI_API_KEY is not set: /api/intent and /api/voice will fail until you add it to .env")
    yield


app = FastAPI(title="AwaazPay API", lifespan=lifespan)

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB


class TextIn(BaseModel):
    text: str


async def _read_audio(audio: UploadFile) -> bytes:
    data = await audio.read()
    if not data:
        raise HTTPException(400, "Empty audio file.")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio file too large (max 10 MB).")
    # Keep the latest recording for debugging (overwritten each time).
    config.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    (config.LOG_FILE.parent / "last_audio.webm").write_bytes(data)
    return data


async def _intent(text: str) -> dict:
    try:
        result = await run_in_threadpool(extract_intent, text)
    except RuntimeError as e:  # missing API key
        raise HTTPException(500, str(e))
    except Exception as e:
        log.exception("Intent extraction failed")
        raise HTTPException(502, f"OpenAI request failed: {e}")
    return result.model_dump(mode="json")


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "whisper_model": config.WHISPER_MODEL,
        "openai_model": config.OPENAI_MODEL,
        "openai_key_set": bool(config.OPENAI_API_KEY),
    }


@app.post("/api/transcribe")
async def transcribe(audio: UploadFile = File(...)) -> dict:
    """Audio -> text only."""
    data = await _read_audio(audio)
    t0 = time.perf_counter()
    result = await run_in_threadpool(stt.transcribe, data)
    result["stt_ms"] = int((time.perf_counter() - t0) * 1000)
    log.info("TRANSCRIBED (%s, %dms): %s", result["language"], result["stt_ms"], result["text"])
    return result


@app.post("/api/intent")
async def intent(body: TextIn) -> dict:
    """Text -> intent only (handy for testing without a mic)."""
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Text is empty.")
    t0 = time.perf_counter()
    parsed = await _intent(text)
    entry = history.record({
        "source": "text",
        "transcript": text,
        "intent": parsed,
        "intent_ms": int((time.perf_counter() - t0) * 1000),
    })
    log.info("INTENT: %s -> %s", text, parsed["summary"])
    return entry


@app.post("/api/voice")
async def voice(audio: UploadFile = File(...)) -> dict:
    """Full pipeline: audio -> text -> intent. This is what the app calls."""
    data = await _read_audio(audio)

    t0 = time.perf_counter()
    stt_result = await run_in_threadpool(stt.transcribe, data)
    stt_ms = int((time.perf_counter() - t0) * 1000)
    text = stt_result["text"]
    log.info("TRANSCRIBED (%s, %dms): %s", stt_result["language"], stt_ms, text)

    if not text:
        history.record({"source": "voice", "transcript": "", "intent": None, "stt_ms": stt_ms,
                                "error": "No speech detected"})
        raise HTTPException(422, "No speech detected. Please try again.")

    t1 = time.perf_counter()
    parsed = await _intent(text)
    intent_ms = int((time.perf_counter() - t1) * 1000)
    log.info("INTENT (%dms): %s", intent_ms, parsed["summary"])

    return history.record({
        "source": "voice",
        "transcript": text,
        "language": stt_result["language"],
        "intent": parsed,
        "stt_ms": stt_ms,
        "intent_ms": intent_ms,
    })


@app.get("/api/history")
def get_history(limit: int = 50) -> list[dict]:
    """Most recent requests first: what was said and what we understood."""
    return history.recent(limit)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(config.FRONTEND_DIR / "index.html")
