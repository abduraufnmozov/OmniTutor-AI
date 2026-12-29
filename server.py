import copy
import json
import mimetypes
import os
import re
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
PUBLIC_DIR = ROOT / "public"
MAX_BODY_SIZE = 4000

def _load_env_file():
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_env_file()

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:4b")
OLLAMA_TIMEOUT = int(os.environ.get("OLLAMA_TIMEOUT", "180"))
OLLAMA_RETRIES = int(os.environ.get("OLLAMA_RETRIES", "2"))

SUPPORTED_LANGUAGES = ("O‘zbek", "English", "Русский")
SUPPORTED_SUBJECTS = ("Matematika", "Fizika", "Ingliz tili", "Tarix", "Dasturlash")
SUPPORTED_DEPTHS = ("qisqa", "qadam-baqadam", "misol")

QUIZ_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "question": {"type": "string"},
                    "options": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 4,
                        "maxItems": 4,
                    },
                    "correctIndex": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 3,
                    },
                    "explanation": {"type": "string"},
                },
                "required": ["question", "options", "correctIndex", "explanation"],
            },
        }
    },
    "required": ["questions"],
}


class ApiError(Exception):
    def __init__(self, status, message, code="AI_ERROR", retry=False):
        super().__init__(message)
        self.status = status
        self.code = code
        self.retry = retry
def build_quiz_schema(count):
    schema = copy.deepcopy(QUIZ_SCHEMA)
    schema["properties"]["questions"]["minItems"] = count
    schema["properties"]["questions"]["maxItems"] = count
    return schema


def validate_quiz(quiz, count):
    questions = quiz.get("questions") if isinstance(quiz, dict) else None
    if not isinstance(questions, list) or len(questions) != count:
        raise ApiError(502, "AI kutilgan sondagi savollarni tuzmadi. Qayta urinib ko‘ring.")

    for question in questions:
        if not isinstance(question, dict):
            raise ApiError(502, "AI testni kutilgan formatda tuzmadi. Qayta urinib ko‘ring.")
        options = question.get("options")
        correct_index = question.get("correctIndex")
        if (
            not isinstance(question.get("question"), str)
            or not isinstance(options, list)
            or len(options) != 4
            or any(not isinstance(option, str) for option in options)
            or type(correct_index) is not int
            or not 0 <= correct_index < 4
            or not isinstance(question.get("explanation"), str)
        ):
            raise ApiError(502, "AI testni kutilgan formatda tuzmadi. Qayta urinib ko‘ring.")

    return quiz


def ollama_request(payload, timeout=OLLAMA_TIMEOUT):
    request = Request(
        f"{OLLAMA_HOST}/api/chat",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    last_error = None
    for attempt in range(OLLAMA_RETRIES + 1):
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")
            model_missing = error.code == 404 or re.search(
                r"model .* not found", details, flags=re.IGNORECASE
            )
            if model_missing:
                raise ApiError(
                    503,
                    f"“{OLLAMA_MODEL}” modeli topilmadi. Terminalda "
                    f"“ollama pull {OLLAMA_MODEL}” buyrug‘ini bajaring.",
                    "MODEL_NOT_FOUND",
                    True,
                ) from error
            if error.code == 429:
                last_error = ApiError(
                    429, "AI so‘rovlar limitiga yetdi. Biroz kutib qayta urinib ko‘ring.",
                    "RATE_LIMITED", True
                )
            elif 500 <= error.code < 600:
                last_error = ApiError(
                    502, "Lokal AI vaqtinchalik xato qaytardi.", "AI_UNAVAILABLE", True
                )
            else:
                raise ApiError(
                    502, "Ollama so‘rovni bajara olmadi.", "AI_REQUEST_FAILED", True
                ) from error
        except (TimeoutError, socket.timeout):
            last_error = ApiError(
                504, "Lokal AI javob berishda vaqt tugadi. Qayta urinib ko‘ring.",
                "AI_TIMEOUT", True
            )
        except URLError as error:
            last_error = ApiError(
                503,
                "Ollama ishlamayapti. Uni ishga tushiring yoki OLLAMA_HOST ni tekshiring.",
                "AI_UNAVAILABLE",
                True,
            )
        if attempt < OLLAMA_RETRIES:
            time.sleep(min(2 ** attempt, 2))
    raise last_error or ApiError(502, "AI javob bermadi.", "AI_ERROR", True)


def generate_quiz(topic, grade, language, count):
    language_guidance = {
        "O‘zbek": "Faqat sodda, grammatik jihatdan to‘g‘ri o‘zbek tilida yozing.",
        "English": "Write in clear, grammatically correct English.",
        "Русский": "Пишите простым и грамматически правильным русским языком.",
    }
    system_instructions = {
        "O‘zbek": (
            "Siz aniq va sabrli o‘qituvchisiz. Faqat sodda, to‘g‘ri o‘zbek tilida "
            "yozing. Har bir javobni tekshiring; matematikada javobni tenglamaga "
            "qo‘yib tasdiqlang. Faktlarni to‘qib chiqarmang."
        ),
        "English": (
            "You are a careful, encouraging teacher. Write clear English. Verify "
            "each answer; for math, substitute the result back into the equation. "
            "Do not invent facts."
        ),
        "Русский": (
            "Вы внимательный и терпеливый учитель. Пишите простым правильным "
            "русским языком. Проверяйте ответы; в математике подставляйте "
            "результат обратно в уравнение. Не выдумывайте факты."
        ),
    }
    prompt = "\n".join(
        (
            f"Topic: {topic}",
            f"Student level: {f'grade {grade}' if grade else 'beginner-friendly'}",
            f"Language: {language}",
            language_guidance[language],
            f"Create exactly {count} questions.",
            "Every question must have exactly four distinct options and one unambiguous correct answer.",
            "Check each correct answer carefully before choosing its index. For math, solve the problem and verify the result.",
            "Keep each explanation to one short sentence.",
        )
    )
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": system_instructions[language]},
            {"role": "user", "content": prompt},
        ],
        "format": build_quiz_schema(count),
        "think": False,
        "stream": False,
        "keep_alive": "10m",
        "options": {"temperature": 0.1, "num_predict": max(650, count * 180)},
    }
    try:
        ollama_result = ollama_request(payload)
        quiz_text = ollama_result.get("message", {}).get("content")
        if not isinstance(quiz_text, str) or not quiz_text:
            raise ApiError(502, "AI test yaratmadi. Boshqa mavzu bilan qayta urinib ko‘ring.")
        quiz = json.loads(quiz_text)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ApiError(
            502, "AI javobini testga aylantirib bo‘lmadi. Qayta urinib ko‘ring."
        ) from error

    return validate_quiz(quiz, count)


class QuizHandler(BaseHTTPRequestHandler):
    def send_json(self, status, body, code=None, retry=None):
        if code is not None:
            body = {"error": body.get("error", body), "code": code}
            if retry is not None:
                body["retry"] = retry
        response_body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(response_body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(response_body)

    def log_request(self, started_at):
        latency_ms = round(time.monotonic_ns() // 1_000_000 - started_at)
        print(
            f"{self.command} {urlsplit(self.path).path} "
            f"latency_ms={latency_ms}",
            flush=True,
        )

    def read_json_body(self):
        if self.headers.get_content_type() != "application/json":
            raise ApiError(415, "So‘rov JSON formatida bo‘lishi kerak.", "UNSUPPORTED_MEDIA_TYPE", False)
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ApiError(400, "So‘rov hajmi noto‘g‘ri.", "INVALID_CONTENT_LENGTH", False)
        if content_length <= 0:
            raise ApiError(400, "So‘rov bo‘sh.", "EMPTY_BODY", False)
        if content_length > MAX_BODY_SIZE:
            raise ApiError(413, "So‘rov hajmi juda katta.", "PAYLOAD_TOO_LARGE", False)
        try:
            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "So‘rov JSON formatida bo‘lishi kerak.", "INVALID_JSON", False)
        if not isinstance(body, dict):
            raise ApiError(400, "So‘rov JSON obyekt bo‘lishi kerak.", "INVALID_PAYLOAD", False)
        return body

    def do_HEAD(self):
        path = urlsplit(self.path).path
        if path in ("/", "/health", "/api/health"):
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def do_GET(self):
        started_at = time.monotonic_ns() // 1_000_000
        requested_path = unquote(urlsplit(self.path).path)
        if requested_path in ("/health", "/api/health"):
            try:
                with urlopen(f"{OLLAMA_HOST}/api/tags", timeout=3) as response:
                    ollama_ok = response.status == 200
            except (URLError, HTTPError, TimeoutError, socket.timeout):
                ollama_ok = False
            status = 200 if ollama_ok else 503
            self.send_json(status, {
                "status": "ok" if ollama_ok else "degraded",
                "ollama": "ready" if ollama_ok else "unavailable",
                "model": OLLAMA_MODEL,
            })
            self.log_request(started_at)
            return
        relative_path = "index.html" if requested_path == "/" else requested_path.lstrip("/")
        file_path = (PUBLIC_DIR / relative_path).resolve()
        try:
            file_path.relative_to(PUBLIC_DIR.resolve())
        except ValueError:
            self.send_json(404, {"error": "Sahifa topilmadi."})
            return

        if not file_path.is_file():
            self.send_json(404, {"error": "Sahifa topilmadi."})
            return

        content_type, _ = mimetypes.guess_type(file_path.name)
        if content_type is None:
            content_type = "application/octet-stream"
        if content_type.startswith("text/") or content_type in (
            "application/javascript",
            "application/json",
        ):
            content_type += "; charset=utf-8"

        content = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        started_at = time.monotonic_ns() // 1_000_000
        path = urlsplit(self.path).path
        try:
            body = self.read_json_body()
            if path == "/api/quiz":
                topic = body.get("topic")
                topic = topic.strip() if isinstance(topic, str) else ""
                grade_value = body.get("grade")
                grade = "" if grade_value is None else str(grade_value).strip()
                language = body.get("language")
                language = language if language in SUPPORTED_LANGUAGES else "O‘zbek"
                count = body.get("count", 3)

                if not 2 <= len(topic) <= 120:
                    raise ApiError(400, "Mavzu 2–120 ta belgidan iborat bo‘lishi kerak.", "INVALID_TOPIC", False)
                if grade and not re.fullmatch(r"(?:[1-9]|1[0-2])", grade):
                    raise ApiError(400, "Sinf 1 dan 12 gacha bo‘lishi kerak.", "INVALID_GRADE", False)
                if type(count) is not int or not 3 <= count <= 10:
                    raise ApiError(400, "Testda 3–10 ta savol bo‘lishi mumkin.", "INVALID_COUNT", False)
                self.send_json(200, generate_quiz(topic, grade, language, count))
                return

            if path in ("/api/chat", "/api/chat/stream"):
                prompt = body.get("prompt")
                prompt = prompt.strip() if isinstance(prompt, str) else ""
                if not 2 <= len(prompt) <= 2000:
                    raise ApiError(400, "Savol 2–2000 ta belgidan iborat bo‘lishi kerak.", "INVALID_PROMPT", False)
                subject = body.get("subject", "Umumiy")
                depth = body.get("depth", "qadam-baqadam")
                language = body.get("language", "O‘zbek")
                language = language if language in SUPPORTED_LANGUAGES else "O‘zbek"
                depth = depth if depth in SUPPORTED_DEPTHS else "qadam-baqadam"
                history = body.get("history", [])
                if not isinstance(history, list):
                    raise ApiError(400, "Suhbat tarixi noto‘g‘ri formatda.", "INVALID_HISTORY", False)
                history = [
                    {"role": item["role"], "content": item["content"]}
                    for item in history[-12:]
                    if isinstance(item, dict)
                    and item.get("role") in ("user", "assistant")
                    and isinstance(item.get("content"), str)
                ]
                system = (
                    f"Siz {subject} fani bo‘yicha aniq va sabrli o‘qituvchisiz. "
                    f"Javobni {language} tilida bering. Daraja: {depth}. "
                    "Qisqa: faqat kerakli xulosani; qadam-baqadam: aniq bosqichlarni; "
                    "misol: yechiladigan misolni qo‘shing."
                )
                messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": prompt}]
                payload = {
                    "model": OLLAMA_MODEL,
                    "messages": messages,
                    "think": False,
                    "stream": path.endswith("/stream"),
                    "keep_alive": "10m",
                    "options": {"temperature": 0.3, "num_predict": 1200},
                }
                if path.endswith("/stream"):
                    self.stream_chat(payload)
                else:
                    result = ollama_request(payload)
                    answer = result.get("message", {}).get("content", "")
                    if not isinstance(answer, str) or not answer:
                        raise ApiError(502, "AI javob bermadi.", "EMPTY_AI_RESPONSE", True)
                    self.send_json(200, {"answer": answer, "subject": subject, "depth": depth})
                return

            if path == "/api/context/summarize":
                messages = body.get("history", [])
                if not isinstance(messages, list):
                    raise ApiError(400, "Suhbat tarixi noto‘g‘ri formatda.", "INVALID_HISTORY", False)
                if not messages:
                    self.send_json(200, {"summary": ""})
                    return
                payload = {
                    "model": OLLAMA_MODEL,
                    "messages": [
                        {"role": "system", "content": "Suhbatni o‘quv kontekstini saqlagan holda qisqacha xulosalang."},
                        {"role": "user", "content": json.dumps(messages[-12:], ensure_ascii=False)},
                    ],
                    "think": False,
                    "stream": False,
                    "keep_alive": "10m",
                }
                result = ollama_request(payload)
                summary = result.get("message", {}).get("content", "")
                self.send_json(200, {"summary": summary if isinstance(summary, str) else ""})
                return

            if path == "/api/context/clear":
                self.send_json(200, {"cleared": True})
                return

            raise ApiError(404, "So‘ralgan manzil topilmadi.", "NOT_FOUND", False)
        except ApiError as error:
            self.send_json(error.status, {"error": str(error)}, error.code, error.retry)
        except Exception:
            self.send_json(500, {"error": "Ichki server xatosi yuz berdi."}, "INTERNAL_ERROR", False)
        finally:
            self.log_request(started_at)

    def stream_chat(self, payload):
        request = Request(
            f"{OLLAMA_HOST}/api/chat",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            response = urlopen(request, timeout=OLLAMA_TIMEOUT)
        except HTTPError as error:
            code = "RATE_LIMITED" if error.code == 429 else "AI_UNAVAILABLE"
            status = 429 if error.code == 429 else 502
            self.send_json(status, {"error": "AI hozir javob bera olmadi."}, code, True)
            return
        except (TimeoutError, socket.timeout):
            self.send_json(504, {"error": "AI javob berishda vaqt tugadi."}, "AI_TIMEOUT", True)
            return
        except URLError:
            self.send_json(503, {"error": "Ollama ishlamayapti."}, "AI_UNAVAILABLE", True)
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            with response:
                for raw_line in response:
                    if not raw_line:
                        continue
                    try:
                        chunk = json.loads(raw_line.decode("utf-8"))
                    except json.JSONDecodeError:
                        continue
                    content = chunk.get("message", {}).get("content")
                    if content:
                        event = json.dumps({"delta": content}, ensure_ascii=False)
                        self.wfile.write(f"data: {event}\n\n".encode("utf-8"))
                    if chunk.get("done"):
                        self.wfile.write(b"event: done\ndata: {}\n\n")
                        break
        except (BrokenPipeError, ConnectionResetError):
            return

    def do_PUT(self):
        self.send_json(405, {"error": "Metod qo‘llab-quvvatlanmaydi."}, "METHOD_NOT_ALLOWED", False)

    def do_PATCH(self):
        self.send_json(405, {"error": "Metod qo‘llab-quvvatlanmaydi."}, "METHOD_NOT_ALLOWED", False)

    def do_DELETE(self):
        self.send_json(405, {"error": "Metod qo‘llab-quvvatlanmaydi."}, "METHOD_NOT_ALLOWED", False)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Allow", "GET, HEAD, POST")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()


def main():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "3000"))
    server = ThreadingHTTPServer((host, port), QuizHandler)
    print(f"OmniTutor AI ishga tushdi: http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer to‘xtatildi.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
