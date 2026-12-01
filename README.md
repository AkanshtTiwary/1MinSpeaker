# AI English Speaking Coach

An MVP web application for practicing IELTS-style speaking responses (60–120 seconds). It records speech in the browser, transcribes it with Deepgram Nova-2 (preserving filler words and word timestamps), computes deterministic delivery metrics in Python, generates strict JSON coaching feedback via Anthropic Claude, and tracks your progress over time in SQLite.

## Project Structure

```
CourseInstructor/
├── app/
│   ├── main.py              # FastAPI app, lifespan, static serving
│   ├── config.py            # Environment config & logging
│   ├── database.py          # SQLAlchemy + SQLite setup
│   ├── models/attempt.py    # Attempt ORM model
│   ├── schemas/attempt.py   # Pydantic v2 schemas
│   ├── services/
│   │   ├── transcription.py # Deepgram Nova-2 async client + MOCK mode
│   │   ├── metrics.py       # Deterministic Python metrics (WPM, fillers, pauses, etc.)
│   │   └── feedback.py      # Anthropic Claude async client + JSON retry + MOCK mode
│   └── routers/
│       ├── analyze.py       # POST /api/analyze, GET /api/questions
│       └── attempts.py      # GET /api/attempts, GET /api/attempts/{id}
├── data/
│   ├── questions.json       # 30 IELTS-style speaking prompts
│   └── audio/               # Sanitized audio uploads
├── static/
│   ├── index.html
│   ├── styles.css
│   └── app.js               # MediaRecorder, transcript highlighting, Chart.js
├── tests/
│   └── test_metrics.py
├── .env.example
├── requirements.txt
└── README.md
```

## Setup & Run

1. **Create and activate a virtual environment (Python 3.11+):**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   - To test immediately **without API keys**, keep `MOCK=true` in `.env`.
   - For **live mode**, set `MOCK=false` and provide your `DEEPGRAM_API_KEY` and `ANTHROPIC_API_KEY`.

4. **Start the server:**
   ```bash
   uvicorn app.main:app --reload
   ```
   Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.

5. **Run unit tests:**
   ```bash
   pytest -v
   ```

## Environment Variables

| Variable | Description | Default |
|---|---|---|
| `MOCK` | Set `true` to return sample transcript & feedback without external API calls | `false` |
| `DEEPGRAM_API_KEY` | Deepgram API key for `nova-2` transcription | `""` |
| `ANTHROPIC_API_KEY` | Anthropic API key for Claude coaching feedback | `""` |
| `DEEPGRAM_MODEL` | Deepgram model name | `nova-2` |
| `ANTHROPIC_MODEL` | Anthropic Claude model name | `claude-3-5-sonnet-latest` |
| `DATABASE_URL` | SQLAlchemy database URL | `sqlite:///./data/coach.db` |
| `AUDIO_DIR` | Directory for sanitized uploaded audio files | `./data/audio` |
| `LOG_LEVEL` | Logging verbosity (`INFO`, `DEBUG`, `WARNING`) | `INFO` |

## Troubleshooting

- **Microphone permission denied / unavailable:** Ensure you are accessing the app on `http://127.0.0.1:8000` or `http://localhost:8000` (browsers treat `localhost` as a secure context for `getUserMedia`), or use the **Upload an audio file** fallback on the Practice page.
- **413 Payload Too Large:** Uploaded audio exceeds the 10 MB limit. Keep recordings under 120 seconds.
- **422 Silent or unclear recording:** Deepgram returned an empty transcript. Check your input device and speak closer to the microphone.
- **502 Deepgram / Anthropic error:** Verify your API keys in `.env`, ensure `MOCK=false` is intended, and check your network connection.

## Future Improvements

1. **Azure Pronunciation Assessment:** Replace the ASR word-confidence proxy with phoneme-level pronunciation, prosody, and stress scoring.
2. **User Accounts & Auth:** Add multi-user authentication so learners can sync attempts across devices.
3. **Spaced Practice Reminders:** Schedule email/push reminders and resurface weaker topics or past mistakes for targeted re-practice.
