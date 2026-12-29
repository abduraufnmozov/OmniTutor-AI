import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server


QUIZ = {
    "questions": [
        {
            "question": "2 + 2 = ?",
            "options": ["3", "4", "5", "6"],
            "correctIndex": 1,
            "explanation": "Ikkiga ikkini qo‘shsak, to‘rt bo‘ladi.",
        }
        for _ in range(3)
    ]
}


class FakeOllamaResponse:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(
            {"message": {"content": json.dumps(QUIZ, ensure_ascii=False)}}
        ).encode("utf-8")


class QuizServerTests(unittest.TestCase):
    def setUp(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.QuizHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()

    def test_homepage_is_served(self):
        with urlopen(f"http://127.0.0.1:{self.httpd.server_port}/") as response:
            self.assertEqual(response.status, 200)
            self.assertIn(b"OmniTutor AI", response.read())

    def test_quiz_endpoint_returns_local_model_quiz(self):
        with patch("server.generate_quiz", return_value=QUIZ):
            request = Request(
                f"http://127.0.0.1:{self.httpd.server_port}/api/quiz",
                data=json.dumps(
                    {
                        "topic": "arifmetika",
                        "grade": "5",
                        "language": "O‘zbek",
                        "count": 3,
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())["questions"], QUIZ["questions"])

    def test_quiz_endpoint_rejects_invalid_topic(self):
        request = Request(
            f"http://127.0.0.1:{self.httpd.server_port}/api/quiz",
            data=json.dumps({"topic": "x", "count": 3}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 400)
        with error.exception:
            response = json.loads(error.exception.read())
        self.assertIn("Mavzu", response["error"])

    def test_quiz_schema_requires_the_requested_question_count(self):
        schema = server.build_quiz_schema(5)
        question_schema = schema["properties"]["questions"]
        self.assertEqual(question_schema["minItems"], 5)
        self.assertEqual(question_schema["maxItems"], 5)

    def test_quiz_validation_rejects_out_of_range_answer_index(self):
        invalid_quiz = json.loads(json.dumps(QUIZ))
        invalid_quiz["questions"][0]["correctIndex"] = 4
        with self.assertRaises(server.ApiError):
            server.validate_quiz(invalid_quiz, 3)

    def test_quiz_endpoint_rejects_empty_prompt_topic(self):
        request = Request(
            f"http://127.0.0.1:{self.httpd.server_port}/api/quiz",
            data=b"",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 400)
        with error.exception:
            body = json.loads(error.exception.read())
        self.assertEqual(body["code"], "EMPTY_BODY")

    def test_quiz_endpoint_rejects_malformed_json(self):
        request = Request(
            f"http://127.0.0.1:{self.httpd.server_port}/api/quiz",
            data=b"{bad",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 400)
        with error.exception:
            body = json.loads(error.exception.read())
        self.assertEqual(body["code"], "INVALID_JSON")

    def test_health_endpoint_has_expected_shape(self):
        with urlopen(f"http://127.0.0.1:{self.httpd.server_port}/health") as response:
            body = json.loads(response.read())
        self.assertIn("status", body)
        self.assertIn("model", body)

    def test_mocked_chat_response(self):
        mocked = {"message": {"content": "Oddiy tushuntirish"}}
        with patch("server.ollama_request", return_value=mocked):
            request = Request(
                f"http://127.0.0.1:{self.httpd.server_port}/api/chat",
                data=json.dumps({
                    "prompt": "Kvadrat nima?",
                    "subject": "Matematika",
                    "depth": "qisqa",
                    "language": "O‘zbek",
                }).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request) as response:
                body = json.loads(response.read())
        self.assertEqual(body["answer"], "Oddiy tushuntirish")

    def test_put_method_returns_405(self):
        request = Request(
            f"http://127.0.0.1:{self.httpd.server_port}/api/quiz",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 405)


if __name__ == "__main__":
    unittest.main()
