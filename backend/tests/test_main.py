import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from postgrest.exceptions import APIError
from storage3.utils import StorageException

from main import SupabaseConfigurationError, app, get_supabase_client, score_resume


def make_pdf(text: str) -> bytes:
    escaped_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped_text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length "
        + str(len(stream)).encode()
        + b" >>\nstream\n"
        + stream
        + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    parts = [b"%PDF-1.4\n"]
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(sum(map(len, parts)))
        parts.append(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")

    xref_offset = sum(map(len, parts))
    parts.append(f"xref\n0 {len(offsets)}\n".encode())
    parts.append(b"0000000000 65535 f \n")
    parts.extend(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    parts.append(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return b"".join(parts)


class FakeStorage:
    def from_(self, bucket):
        self.bucket = bucket
        return self

    def upload(self, filename, content, options):
        self.uploaded = (filename, content, options)
        raise StorageException("storage unavailable")


class FakeTable:
    def insert(self, record):
        self.record = record
        return self

    def execute(self):
        raise APIError({"message": "database unavailable", "code": "test"})


class FakeSupabase:
    storage = FakeStorage()

    def table(self, name):
        self.table_name = name
        return FakeTable()


class ScoreResumeTests(unittest.TestCase):
    def test_matches_punctuation_keywords_without_matching_substrings(self):
        keywords = [
            {"keyword": "C++", "weight": 2},
            {"keyword": ".NET", "weight": 2},
            {"keyword": "Node.js", "weight": 2},
            {"keyword": "Java", "weight": 2},
        ]

        _, matched, missed, _ = score_resume(
            "C++ engineer with .NET and NODE.JS experience using JavaScript",
            keywords,
        )

        self.assertEqual([item["keyword"] for item in matched], ["C++", ".NET", "Node.js"])
        self.assertEqual([item["keyword"] for item in missed], ["Java"])


class SupabaseConfigurationTests(unittest.TestCase):
    def test_prefers_server_side_service_role_key(self):
        get_supabase_client.cache_clear()
        self.addCleanup(get_supabase_client.cache_clear)
        url = "https://example.supabase.co"

        with patch.dict(
            os.environ,
            {
                "SUPABASE_URL": url,
                "SUPABASE_KEY": "legacy-key",
                "SUPABASE_SERVICE_ROLE_KEY": "server-key",
            },
        ):
            with patch("main.create_client", return_value=object()) as create_client:
                get_supabase_client()

        create_client.assert_called_once_with(url, "server-key")


class UploadTests(unittest.TestCase):
    def test_returns_analysis_when_supabase_cannot_save_results(self):
        with patch("main.get_supabase_client", return_value=FakeSupabase()):
            with TestClient(app) as client:
                response = client.post(
                    "/upload",
                    files=[("files", ("resume.pdf", make_pdf("C++ and .NET developer"), "application/pdf"))],
                    data={"keywords": json.dumps([{"keyword": "C++", "weight": 3}])},
                    headers={"Origin": "https://bhargavichoulkar988.github.io"},
                )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["results"][0]["matched"][0]["keyword"], "C++")
        self.assertIsNone(payload["results"][0]["id"])
        self.assertTrue(any("could not be saved" in warning for warning in payload["warnings"]))
        self.assertTrue(any("could not be archived" in warning for warning in payload["warnings"]))
        self.assertEqual(
            response.headers["access-control-allow-origin"],
            "https://bhargavichoulkar988.github.io",
        )

    def test_rejects_scanned_pdf_instead_of_returning_zero_score(self):
        with TestClient(app) as client:
            response = client.post(
                "/upload",
                files=[("files", ("scan.pdf", make_pdf(""), "application/pdf"))],
                data={"keywords": json.dumps([{"keyword": "Python", "weight": 2}])},
            )

        self.assertEqual(response.status_code, 422)
        self.assertIn("no selectable text", response.json()["detail"])

    def test_rejects_invalid_pdf_before_writing_any_file(self):
        with patch("main.persist_resume") as persist:
            with TestClient(app) as client:
                response = client.post(
                    "/upload",
                    files=[
                        ("files", ("valid.pdf", make_pdf("Python"), "application/pdf")),
                        ("files", ("broken.pdf", b"not a PDF", "application/pdf")),
                    ],
                    data={"keywords": json.dumps([{"keyword": "Python", "weight": 2}])},
                )

        self.assertEqual(response.status_code, 422)
        persist.assert_not_called()

    def test_history_failure_is_reported_with_cors_headers(self):
        with patch(
            "main.get_supabase_client",
            side_effect=SupabaseConfigurationError("missing configuration"),
        ):
            with TestClient(app) as client:
                response = client.get(
                    "/history",
                    headers={"Origin": "https://bhargavichoulkar988.github.io"},
                )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.headers["access-control-allow-origin"],
            "https://bhargavichoulkar988.github.io",
        )


if __name__ == "__main__":
    unittest.main()
