import csv
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from docx import Document

from audit import run
from transport import Reader


class ExportTest(unittest.TestCase):
    def test_populated_site(self):
        def synthetic_response(reader, url, limit, timeout):
            path = urlsplit(url).path
            if path == "/robots.txt":
                return 200, {"content-type": "text/plain"}, b"User-agent: *\nAllow: /"
            if path == "/sitemap.xml":
                return 404, {}, b""
            if path not in ("/", "/guide"):
                raise AssertionError(f"Unexpected request to {url}")
            html = f"""<html lang="en"><head><title>Example field guide</title>
                <link rel="canonical" href="{url}"></head><body><main>
                <h1>Example field guide</h1><p>Public instructions for interpreting the measurements on this page.</p>
                <a href="/guide">Read the guide</a></main></body></html>"""
            return 200, {"content-type": "text/html"}, html.encode()

        with tempfile.TemporaryDirectory() as output, patch.object(Reader, "single", synthetic_response):
            directory = run("https://example.org", output, render=False, market="en")
            docs = sorted(directory.glob("*.docx"))
            self.assertEqual(len(docs), 2)
            for file in docs:
                document = Document(file)
                self.assertTrue(document.tables)
                self.assertIn("https://example.org/", [p.text for p in document.paragraphs])
            with next(directory.glob("*.csv")).open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual({r["最终地址"] for r in rows}, {"https://example.org/", "https://example.org/guide"})
            with gzip.open(directory / "核查资料" / "facts.json.gz", "rt", encoding="utf-8") as stream:
                self.assertEqual(len(json.load(stream)["pages"]), 2)

    def test_unavailable_site(self):
        with tempfile.TemporaryDirectory() as output, patch.object(Reader, "single", return_value=(503, {}, b"")):
            directory = run("https://example.org/", Path(output), render=False)
            docs = sorted(directory.glob("*.docx"))
            self.assertEqual(len(docs), 2)
            for file in docs:
                self.assertTrue(Document(file).tables)
            self.assertTrue((directory / "Website Access Record.docx").is_file())
            self.assertTrue(any(directory.glob("*.csv")))


if __name__ == "__main__":
    unittest.main()
