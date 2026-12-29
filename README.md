# OmniTutor AI

OmniTutor is a Python web app that generates multiple-choice study quizzes with a local Qwen3 model through Ollama. No Gemini key, cloud API, or Python package installation is required.

## Run locally on Windows

1. Install Python 3.10 or newer.
2. Install [Ollama](https://ollama.com/download) and open a new terminal.
3. Download the model once: `ollama pull qwen3:4b` (about 2.5 GB). CPU-only computers may take a little longer to generate quizzes.
4. In the project folder, run `python server.py`.
5. Open <http://localhost:3000>.

If `ollama` is not recognized after installation, restart VS Code and open a new terminal. The demo quiz works even if Ollama is not running. To stop the web server, press `Ctrl+C` in its terminal.

Run the Python tests with `python -m unittest -v`.

The local model can take time on a CPU and may make mistakes. Check important study answers against a trusted source.

## Environment variables

Create an optional `.env` file beside `server.py`:

```env
HOST=127.0.0.1
PORT=3000
OLLAMA_HOST=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3:4b
OLLAMA_TIMEOUT=180
OLLAMA_RETRIES=2
```

## API examples

```bash
curl http://localhost:3000/health

curl -X POST http://localhost:3000/api/chat \
  -H "Content-Type: application/json" \
  -d "{\"prompt\":\"Kvadrat tenglama nima?\",\"subject\":\"Matematika\",\"depth\":\"qadam-baqadam\",\"language\":\"O‘zbek\"}"

curl -N -X POST http://localhost:3000/api/chat/stream \
  -H "Content-Type: application/json" \
  -d "{\"prompt\":\"Fotosintezni tushuntir\",\"subject\":\"Fizika\",\"depth\":\"misol\",\"language\":\"O‘zbek\"}"
```

Chat responses use JSON or Server-Sent Events (`text/event-stream`) for `/api/chat/stream`.
Errors include `error`, `code`, and `retry` fields. `/api/context/summarize` summarizes recent
history and `/api/context/clear` clears client state.

## Architecture

```text
Browser (index.html / app.js)
        |
        | HTTP/JSON or SSE
        v
Python HTTP server (server.py)
        |
        | Ollama API
        v
Local Qwen3 model
```

## MVP scope

- Topic-based quizzes, with grade and language selection.
- Four answer options, immediate feedback, and explanations.
- Uzbek, English, and Russian quiz content.
- A sample quiz that works without the local model.

Image-based lesson import, accounts, saved learning history, and voice conversations are not included yet.
