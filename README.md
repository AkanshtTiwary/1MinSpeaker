# 1MinSpeaker

Practice a short English response in the browser, then review pace, pauses, repeated phrases and filler words. Compare saved attempts over time.

## How it works

FastAPI accepts audio and stores attempt history in SQLite through SQLAlchemy. In live mode Deepgram transcribes the recording, Python computes delivery metrics and Claude provides written feedback. Mock mode uses sample transcription and feedback.

## Try it without API keys

Use Python 3.11+ from the repository root.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp -n .env.example .env
python -m uvicorn app.main:app --reload
```

Open [localhost:8000](http://localhost:8000), allow microphone access or upload a short recording. Check [API health](http://localhost:8000/api/health) for `mock_mode`. Run `python -m pytest -q` to check the metric calculations.

For live feedback, set `MOCK=false` and configure both provider keys in [.env.example](.env.example)'s local copy. Use recordings you can share with those providers. Audio and attempt history stay on disk locally until removed.

| Route | Purpose |
| --- | --- |
| GET `/api/questions` | List prompts |
| POST `/api/analyze` | Send multipart `question` and `audio` |
| GET `/api/attempts` | Browse history |
| GET `/api/attempts/{attempt_id}` | Review one response |
