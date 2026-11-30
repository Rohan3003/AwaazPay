# AwaazPay 🎙️💸

**Pay with your voice.** Tap the mic, say something like *"Send 500 rupees to Ramesh"* or *"Ramesh ko 500 bhejo"*, check what the app understood, and confirm with a 4-digit PIN.

- **Speech → Text:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper) running **locally** (no audio leaves your machine)
- **Text → Intent:** OpenAI with **structured outputs** (always returns a fixed JSON shape)
- **Backend:** Python + FastAPI
- **Frontend:** a single HTML page (no build step)

> Status: prototype. The PIN screen accepts any 4 digits and no real money moves yet.


## Screenshots

| Speak | PIN | Done |
|---|---|---|
| ![Speak](image.png)![Response](image-1.png) | ![PIN](image-2.png) | ![Done]!(image-3.png) |

---


## Folder structure

```
Scalar_x_wisprflow_awaaz_pay/
├── UI/
│   └── index.html        # The whole frontend: 3 screens (Speak → PIN → Done), mic recording, intent card
├── backend/
│   ├── __init__.py
│   ├── main.py           # FastAPI app: API routes, serves the UI, ties STT + intent together
│   ├── config.py         # Reads settings from .env (API key, model names, paths)
│   ├── stt.py            # Speech-to-text with local Whisper (faster-whisper)
│   ├── intent.py         # Text → structured payment intent using OpenAI
│   └── history.py        # Appends every request to logs/requests.jsonl, reads it back
├── logs/                 # Created at runtime (git-ignored)
│   ├── requests.jsonl    # One line per request: what was said + what was understood
│   └── last_audio.webm   # Latest recording received (for debugging the mic)
├── .env.example          # Template for your settings, copy to .env
├── .env                  # Your real settings + OpenAI key (git-ignored, never commit)
├── .gitignore
├── requirements.txt
└── README.md
```

---

## How it works

### The big picture

```mermaid
flowchart LR
    A[🎙️ User speaks] --> B[Browser records audio<br/>UI/index.html]
    B -- POST /api/voice<br/>audio.webm --> C[FastAPI<br/>backend/main.py]
    C --> D[Whisper STT<br/>backend/stt.py]
    D -- transcript --> E[OpenAI<br/>backend/intent.py]
    E -- intent JSON --> F[Save to log<br/>backend/history.py]
    F --> G[Response to browser]
    G --> H[Show transcript +<br/>intent card]
    H -- Confirm --> I[🔢 4-digit PIN]
    I --> J[✅ Payment sent]
```

### Step by step

```mermaid
sequenceDiagram
    actor U as User
    participant UI as UI/index.html
    participant API as backend/main.py
    participant STT as backend/stt.py (Whisper)
    participant AI as backend/intent.py (OpenAI)
    participant LOG as backend/history.py

    U->>UI: Tap mic, speak, tap again to stop
    UI->>UI: Check mic level (warn if silent)
    UI->>API: POST /api/voice (audio file)
    API->>API: Validate size, save logs/last_audio.webm
    API->>STT: transcribe(audio)
    STT-->>API: "Send 500 rupees to Ramesh"
    API->>AI: extract_intent(text)
    AI-->>API: {action: send_money, amount: 500, recipient: Ramesh, ...}
    API->>LOG: record(transcript + intent + timings)
    API-->>UI: JSON response
    UI->>U: Show "You said" + intent card
    U->>UI: Confirm → enter PIN → Done
```

### What each part does

**1. Frontend: [`UI/index.html`](UI/index.html)**

| Screen | What happens |
|---|---|
| **Speak** | Tapping the mic asks for microphone permission and starts recording with `MediaRecorder`. While you talk, an `AnalyserNode` measures loudness and the mic button grows with your voice. Tapping again stops the recording. If the mic picked up no sound, the page says so and sends nothing. Otherwise the audio goes to `POST /api/voice`. |
| | The response fills the **"You said"** box (transcript) and the **intent card** (Action / Amount / To / Note). If something is missing (e.g. no amount), the card turns orange and shows a follow-up question, and **Confirm** stays disabled. |
| **PIN** | Shows the intent summary (e.g. *"Send ₹500 to Ramesh"*) and a keypad. The 4th digit submits automatically. |
| **Done** | Shows the success message, with a **New payment** button to start over. |

**2. API: [`backend/main.py`](backend/main.py)**

- On startup (`lifespan`), it loads the Whisper model once so the first request isn't slow, and warns if `OPENAI_API_KEY` is missing.
- `/api/voice` runs the full pipeline: read audio → `stt.transcribe()` → `extract_intent()` → `history.record()` → return.
- Whisper and OpenAI are blocking calls, so they run in a thread pool (`run_in_threadpool`) to keep the server responsive.
- Each step is timed (`stt_ms`, `intent_ms`) and printed to the terminal.
- `GET /` serves `UI/index.html`, so the UI and API share one origin and there are no CORS issues.

**3. Speech-to-text: [`backend/stt.py`](backend/stt.py)**

- Loads `WhisperModel` once (thread-safe) and reuses it.
- `initial_prompt` contains example payment phrases in English and Hinglish. This nudges Whisper towards words like *rupees*, *bhejo* and Indian names.
- `vad_filter=True` cuts out silence. If that leaves nothing (common with quiet mics), it **retries without VAD**.
- Returns the text, the detected language, and the audio duration.

**4. Intent extraction: [`backend/intent.py`](backend/intent.py)**

- The `Intent` Pydantic model defines the exact output shape. `client.responses.parse(text_format=Intent)` makes OpenAI return JSON that always matches it.
- The system prompt teaches it:
  - Hindi/Hinglish verbs: *bhejo* → send, *maango* → request
  - Number words: *paanch sau* → 500, *do hazaar* → 2000
  - Never to invent an amount or recipient
  - To ask a clarification question when something required is missing

**5. History: [`backend/history.py`](backend/history.py)**

- Every request is appended as one JSON line to `logs/requests.jsonl`, with a timestamp, transcript, intent and timings (or the error).
- `GET /api/history` returns the most recent requests first. This shows you exactly what users asked and how the app understood it.

### Intent format

```jsonc
{
  "action": "send_money",            // send_money | request_money | check_balance | unknown
  "amount": 500,                     // number or null
  "currency": "INR",
  "recipient": "Ramesh",             // name / phone / UPI ID, or null
  "note": "dinner",                  // purpose, or null
  "needs_clarification": false,
  "clarification_question": null,    // e.g. "Kitne rupaye bhejne hain?"
  "confidence": 0.95,                // 0 to 1
  "summary": "Send ₹500 to Ramesh for dinner"
}
```

---

## Setup

Requires **Python 3.10+** (tested on 3.11) and an **OpenAI API key**.

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy .env.example .env        # then open .env and paste your OPENAI_API_KEY
```

## Run

```powershell
.\.venv\Scripts\python -m uvicorn backend.main:app --port 8000
```

Open **http://localhost:8000** in Chrome or Edge and allow microphone access.

- The **first** start downloads the Whisper model (~460 MB for `small`). After that it loads from cache in a few seconds.
- After changing Python code or `.env`, restart the server. To restart automatically during development, add `--reload`.

## Configuration (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY` | *(required)* | Your OpenAI key |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model used for intent extraction |
| `WHISPER_MODEL` | `small` | `tiny` / `base` / `small` / `medium` / `large-v3`: bigger is more accurate but slower |
| `WHISPER_DEVICE` | `cpu` | `cuda` if you have an NVIDIA GPU |
| `WHISPER_COMPUTE_TYPE` | `int8` | `float16` on GPU |
| `WHISPER_LANGUAGE` | *(auto)* | Force `hi` or `en` if auto-detect guesses wrong |

## API

| Method | Path | Input | Output |
|---|---|---|---|
| POST | `/api/voice` | `audio` file (form-data) | transcript + intent (used by the UI) |
| POST | `/api/transcribe` | `audio` file | transcript only |
| POST | `/api/intent` | `{"text": "..."}` | intent only, handy for testing without a mic |
| GET | `/api/history?limit=50` | - | recent requests, newest first |
| GET | `/api/health` | - | models in use, whether the API key is set |
| GET | `/docs` | - | interactive Swagger UI to try every endpoint |

Quick test without a mic:

```powershell
curl -X POST http://localhost:8000/api/intent -H "Content-Type: application/json" -d '{\"text\": \"Ramesh ko 500 bhejo\"}'
```

---

## Troubleshooting

| Problem | Cause / fix |
|---|---|
| `[Errno 10048] ... only one usage of each socket address` | Port 8000 is already in use (often an old server). Stop it, or run with `--port 8001`. |
| UI says **"No sound from …"** / mic button doesn't move | The browser is using the wrong or muted mic. Click the 🔒 icon in the address bar to pick the right one. Check **Windows Settings → Privacy & security → Microphone** and **System → Sound → Input** volume. |
| **"No speech detected"** | The audio reached the server but was silent or too short. Play `logs/last_audio.webm` to hear what the server got. Speak for 2–3 seconds before stopping. |
| `OPENAI_API_KEY is not set` | Add it to `.env`, then restart the server. |
| Hindi comes out wrong | Set `WHISPER_LANGUAGE=hi`, or use a bigger `WHISPER_MODEL` (e.g. `medium`). |

## Next steps

- Real PIN check and user accounts
- Contacts lookup (match "Ramesh" to a saved UPI ID)
- Actual UPI payment integration
- Hindi voice replies (text-to-speech) for confirmations
