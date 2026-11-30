"""Speech-to-text using a local Whisper model (faster-whisper)."""
import io
import logging
import threading

from faster_whisper import WhisperModel

from . import config

log = logging.getLogger("awaazpay.stt")

_model: WhisperModel | None = None
_lock = threading.Lock()

# Biases Whisper towards payment vocabulary and Indian names/currency.
_PROMPT = "UPI payment instruction. Send 500 rupees to Ramesh. Ramesh ko 500 rupaye bhejo."


def get_model() -> WhisperModel:
    """Load the model once (first call downloads it if needed)."""
    global _model
    with _lock:
        if _model is None:
            log.info("Loading Whisper model '%s' on %s...", config.WHISPER_MODEL, config.WHISPER_DEVICE)
            _model = WhisperModel(
                config.WHISPER_MODEL,
                device=config.WHISPER_DEVICE,
                compute_type=config.WHISPER_COMPUTE_TYPE,
            )
            log.info("Whisper model ready.")
        return _model


def transcribe(audio: bytes) -> dict:
    """Transcribe audio bytes (webm/ogg/wav/mp3...) and return text + detected language."""
    model = get_model()

    def run(vad: bool):
        segments, info = model.transcribe(
            io.BytesIO(audio),
            language=config.WHISPER_LANGUAGE,
            initial_prompt=_PROMPT,
            beam_size=5,
            vad_filter=vad,
        )
        return " ".join(seg.text.strip() for seg in segments).strip(), info

    text, info = run(vad=True)
    if not text:
        # The voice-activity filter can drop speech from quiet microphones; try once without it.
        log.info("No speech found with VAD; retrying without it.")
        text, info = run(vad=False)
    return {
        "text": text,
        "language": info.language,
        "language_probability": round(info.language_probability, 3),
        "duration_sec": round(info.duration, 2),
    }
