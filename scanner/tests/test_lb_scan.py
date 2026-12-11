"""Tests for lb-scan. Run from the scanner folder:

    python -m unittest discover -s tests

Schema validation needs the jsonschema package with Draft 2020-12 support
(jsonschema 4.x). Without it, those tests are skipped.
"""

import datetime
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
SCANNER = os.path.dirname(HERE)
sys.path.insert(0, SCANNER)

import lb_scan  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")
# The schema sits in ../spec/ in the published repository and in ../site-src/spec/ in the Atlas source.
SCHEMA = next((p for p in (os.path.normpath(os.path.join(SCANNER, "..", d, "schemas", "scan-result.schema.json"))
                           for d in ("spec", os.path.join("site-src", "spec"))) if os.path.exists(p)),
              os.path.normpath(os.path.join(SCANNER, "..", "spec", "schemas", "scan-result.schema.json")))
# Fixed date so results don't drift as the calendar moves on.
TODAY = datetime.date(2026, 12, 8)

EXPECTED = {
    "legacy": {"lifecycle": 0, "security": 1, "crypto": 1, "tests": 1, "observability": 1, "interfaces": 1, "people": 1},
    "node16": {"lifecycle": 1, "security": 1, "crypto": 2, "tests": 2, "observability": 2, "interfaces": 2, "people": 2},
    "modern": {"lifecycle": 3, "security": 3, "crypto": 3, "tests": 3, "observability": 3, "interfaces": 3, "people": 2},
}
# Literal secret values planted in the fixtures. None may appear in any output.
# The AWS key is AWS's documented example key, not a real credential; it is
# built from two halves here so this file doesn't itself look like a leaked key.
AWS_EXAMPLE_KEY = "AKIA" + "IOSFODNN7EXAMPLE"
SECRET_VALUES = {
    "legacy": [AWS_EXAMPLE_KEY, "Winter-2012-portal"],
    "node16": ["demo-partner-key-7f3a9c21"],
    "modern": [],
}


def _validator():
    try:
        import jsonschema
    except ImportError:
        return None
    cls = getattr(jsonschema, "Draft202012Validator", None)
    if cls is None or not os.path.exists(SCHEMA):
        return None
    with open(SCHEMA, encoding="utf-8") as fh:
        schema = json.load(fh)
    cls.check_schema(schema)
    return cls(schema, format_checker=getattr(cls, "FORMAT_CHECKER", None))


class FixtureScans(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {}
        for name in EXPECTED:
            cls.results[name] = lb_scan.scan(os.path.join(FIXTURES, name), use_git=False, today=TODAY)

    def test_scores(self):
        for name, expected in EXPECTED.items():
            got = {c: s["suggested_score"] for c, s in self.results[name]["checks"].items()}
            self.assertEqual(got, expected, name)

    def test_never_four_never_high(self):
        for name, r in self.results.items():
            for check, sig in r["checks"].items():
                self.assertLessEqual(sig["suggested_score"], 3, (name, check))
                self.assertIn(sig.get("confidence"), ("low", "medium"), (name, check))

    def test_not_seen(self):
        for name, r in self.results.items():
            for c in ("load", "data", "compliance"):
                self.assertIn(c, r["not_seen"], name)
            self.assertFalse(set(r["not_seen"]) & set(r["checks"]), name)

    def test_no_secret_values_anywhere(self):
        for name, r in self.results.items():
            outputs = [json.dumps(r), lb_scan.render_markdown(r), lb_scan.render_terminal(r)]
            for value in SECRET_VALUES[name]:
                for out in outputs:
                    self.assertNotIn(value, out, name)

    def test_secrets_are_flagged(self):
        legacy = [f for f in self.results["legacy"]["findings"] if f["check"] == "security"]
        self.assertTrue(any("AWS access key ID" in f["title"] and f["severity"] == "critical" for f in legacy))
        self.assertTrue(any(f["title"].startswith("Hard-coded credential") for f in legacy))
        node = [f for f in self.results["node16"]["findings"] if f["check"] == "security"]
        self.assertTrue(any(".env" in f["title"] for f in node))

    def test_paths_are_relative(self):
        for name, r in self.results.items():
            root = os.path.join(FIXTURES, name)
            dump = json.dumps(r)
            self.assertNotIn(os.path.abspath(root).replace("\\", "/"), dump.replace("\\\\", "/"))
            self.assertNotIn(FIXTURES.replace("\\", "/"), dump.replace("\\\\", "/"))
            for f in r["findings"]:
                if "file" not in f:
                    continue
                p = f["file"]
                self.assertFalse(os.path.isabs(p), p)
                self.assertNotIn("\\", p)
                self.assertFalse(re.match(r"^[A-Za-z]:", p), p)
                self.assertFalse(p.startswith("/"), p)
                self.assertTrue(os.path.exists(os.path.join(root, *p.split("/"))), p)
            self.assertEqual(r["target"]["name"], name)
            self.assertNotIn("commit", r["target"])  # use_git=False

    def test_ids_and_order(self):
        for name, r in self.results.items():
            ids = [f["id"] for f in r["findings"]]
            self.assertEqual(len(ids), len(set(ids)), name)
            for i in ids:
                self.assertRegex(i, r"^(EOL|CRY|SEC|TST|OBS|INT|PPL)-\d{3}$")
            ranks = [lb_scan.SEVERITY_ORDER[f["severity"]] for f in r["findings"]]
            self.assertEqual(ranks, sorted(ranks), name)
            for check, sig in r["checks"].items():
                for fid in sig.get("finding_ids", []):
                    self.assertIn(fid, ids)
                    self.assertEqual(next(f for f in r["findings"] if f["id"] == fid)["check"], check)

    def test_specific_findings(self):
        legacy = self.results["legacy"]["findings"]
        eol = [f for f in legacy if f["check"] == "lifecycle"]
        self.assertEqual(eol[0]["id"], "EOL-001")
        self.assertIn("Apache Struts 1.2", eol[0]["title"])
        self.assertIn("2013-04-05", eol[0]["title"])
        self.assertTrue(any(f["check"] == "crypto" and "MD5" in f["title"] and f["severity"] == "high" for f in legacy))
        node = self.results["node16"]["findings"]
        self.assertTrue(any("Node.js 16" in f["title"] and "2023-09-11" in f["title"] for f in node))
        modern = self.results["modern"]["findings"]
        self.assertTrue(any(f["check"] == "crypto" and "Post-quantum" in f["title"] for f in modern))
        self.assertFalse([f for f in modern if f["severity"] in ("critical", "high")])

    def test_schema(self):
        v = _validator()
        if v is None:
            self.skipTest("jsonschema with Draft 2020-12 support not available")
        for name, r in self.results.items():
            errors = sorted(v.iter_errors(r), key=lambda e: list(e.path))
            self.assertEqual([], ["%s: %s" % (list(e.path), e.message) for e in errors], name)

    def test_scanned_at_format(self):
        for r in self.results.values():
            self.assertRegex(r["scanned_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")
            self.assertRegex(r["eol_data"]["as_of"], r"^\d{4}-\d{2}-\d{2}$")

    def test_terminal_is_ascii(self):
        for r in self.results.values():
            lb_scan.render_terminal(r).encode("ascii")

    def test_markdown_sections(self):
        md = lb_scan.render_markdown(self.results["legacy"])
        self.assertIn("| Check | Suggested score | Why |", md)
        self.assertIn("## Top findings", md)
        self.assertIn("## What a person still has to survey", md)
        self.assertIn("Fix:", md)


class ContextFile(unittest.TestCase):
    """The draft AGENTS.md written by --context."""

    @classmethod
    def setUpClass(cls):
        cls.docs = {}
        for name in EXPECTED:
            r, extras = lb_scan.scan_full(os.path.join(FIXTURES, name), use_git=False, today=TODAY)
            cls.docs[name] = lb_scan.render_context(r, extras)

    def test_sections(self):
        for name, doc in self.docs.items():
            for h in ("# AGENTS.md: " + name, "## What this app is", "## Stack and support", "## Build, run and test",
                      "## Where things are", "## Ground rules for AI tools in this repository", "## Known weak spots",
                      "## Who to ask", "## Pointing other AI tools here"):
                self.assertIn(h, doc, (name, h))
            self.assertIn("TODO", doc, name)

    def test_no_secret_values(self):
        for name, doc in self.docs.items():
            for value in SECRET_VALUES[name]:
                self.assertNotIn(value, doc, name)

    def test_secret_files_are_fenced_off(self):
        self.assertIn("`.env`", self.docs["node16"].split("## Ground rules")[1].split("##")[0])
        self.assertIn("`src/main/resources/application.properties`", self.docs["legacy"].split("## Ground rules")[1])

    def test_commands_come_from_the_repository(self):
        self.assertIn("`npm test`", self.docs["node16"])
        self.assertIn("`mvn test`", self.docs["legacy"])
        self.assertIn("`pytest`", self.docs["modern"])

    def test_rules_follow_the_findings(self):
        self.assertIn("characterization test", self.docs["legacy"])           # no tests at all
        self.assertIn("Node.js 16", self.docs["node16"].split("## Ground rules")[1])  # upgrade is its own work
        self.assertIn("`app/crypto_box.py` for cryptography", self.docs["modern"])  # one crypto module

    def test_no_absolute_paths(self):
        for name, doc in self.docs.items():
            self.assertNotIn(FIXTURES.replace("\\", "/"), doc.replace("\\", "/"), name)


class Cli(unittest.TestCase):
    def test_cli_context_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = os.path.join(tmp, "AGENTS.md")
            args = [os.path.join(FIXTURES, "node16"), "--out", os.path.join(tmp, "s.json"), "--context", ctx, "--quiet"]
            self.assertEqual(lb_scan.main(args), 0)
            with open(ctx, encoding="utf-8") as fh:
                self.assertIn("## Ground rules", fh.read())
            err = io.StringIO()
            old, sys.stderr = sys.stderr, err
            try:
                self.assertEqual(lb_scan.main(args), 3)
            finally:
                sys.stderr = old
            self.assertIn("not overwritten", err.getvalue())
            self.assertEqual(lb_scan.main(args + ["--force"]), 0)

    def test_cli_writes_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "node16.scan.json")
            md = os.path.join(tmp, "summary.md")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = lb_scan.main([os.path.join(FIXTURES, "node16"), "--out", out, "--md", md])
            self.assertEqual(rc, 0)
            buf.getvalue().encode("ascii")
            with open(out, encoding="utf-8") as fh:
                doc = json.load(fh)
            self.assertEqual(doc["spec"], "load-bearing/scan-result")
            self.assertTrue(os.path.getsize(md) > 200)
            v = _validator()
            if v is not None:
                self.assertEqual([], [e.message for e in v.iter_errors(doc)])

    def test_bad_path(self):
        missing = os.path.join(FIXTURES, "does-not-exist")
        err = io.StringIO()
        old, sys.stderr = sys.stderr, err
        try:
            self.assertEqual(lb_scan.main([missing, "--quiet"]), 2)
        finally:
            sys.stderr = old
        with self.assertRaises(ValueError):
            lb_scan.scan(os.path.join(FIXTURES, "does-not-exist"), use_git=False)


class Units(unittest.TestCase):
    def test_parse_spec(self):
        self.assertEqual(lb_scan.parse_spec("^4.18.2"), ("4.18.2", False))
        self.assertEqual(lb_scan.parse_spec("16.x"), ("16", False))
        self.assertEqual(lb_scan.parse_spec(">=3.9"), ("3.9", True))
        self.assertEqual(lb_scan.parse_spec(">=3.9,<3.13"), ("3.9", False))
        self.assertEqual(lb_scan.parse_spec("^14 || ^16"), ("16", False))
        self.assertEqual(lb_scan.parse_spec("lts/gallium"), ("16", False))
        self.assertEqual(lb_scan.parse_spec("latest"), (None, False))

    def test_match_cycle(self):
        products = lb_scan.load_snapshot()["products"]
        self.assertEqual(lb_scan.match_cycle(products["nodejs"], "16.20.0")["cycle"], "16")
        self.assertEqual(lb_scan.match_cycle(products["python"], "3.10.4")["cycle"], "3.10")
        self.assertEqual(lb_scan.match_cycle(products["vue"], "2.6.14")["cycle"], "2.6")
        self.assertIsNone(lb_scan.match_cycle(products["python"], "3"))

    def test_docker_and_dotnet(self):
        self.assertEqual(lb_scan.docker_image("node:16-alpine"), ("nodejs", "16"))
        self.assertEqual(lb_scan.docker_image("python:3.7-slim"), ("python", "3.7"))
        self.assertEqual(lb_scan.docker_image("openjdk:8-jre"), ("eclipse-temurin", "8"))
        self.assertEqual(lb_scan.docker_image("mcr.microsoft.com/dotnet/aspnet:6.0"), ("dotnet", "6"))
        self.assertEqual(lb_scan.docker_image("node"), (None, None))
        self.assertEqual(lb_scan.dotnet_tfm("net48"), ("dotnetfx", "4.8"))
        self.assertEqual(lb_scan.dotnet_tfm("net472"), ("dotnetfx", "4.7.2"))
        self.assertEqual(lb_scan.dotnet_tfm("netcoreapp3.1"), ("dotnet", "3.1"))
        self.assertEqual(lb_scan.dotnet_tfm("net8.0"), ("dotnet", "8"))

    def test_weak_tls_pattern(self):
        rx = lb_scan.RE_WEAK_TLS
        for bad in ('"TLSv1"', "TLSv1.1", "ssl.PROTOCOL_TLSv1", "SSLv3", "tls.VersionTLS10", "TLSv1_method"):
            self.assertTrue(rx.search(bad), bad)
        for ok in ("TLSv1.2", "TLSv1.3", "PROTOCOL_TLSv1_2", "TLSv1_2_method", "tls.VersionTLS12", "SslProtocols.Tls12"):
            self.assertFalse(rx.search(ok), ok)

    def test_placeholders(self):
        for p in ("${DB_PASSWORD}", "changeme", "", "xxx", "<your-key>", "os.environ['X']", "string"):
            self.assertTrue(lb_scan.looks_placeholder(p), p)
        self.assertFalse(lb_scan.looks_placeholder("Winter-2012-portal"))

    def test_snapshot(self):
        snap = lb_scan.load_snapshot()
        self.assertRegex(snap["as_of"], r"^\d{4}-\d{2}-\d{2}$")
        for slug in lb_scan.PRODUCTS:
            self.assertIn(slug, snap["products"])
            self.assertTrue(snap["products"][slug]["cycles"])


if __name__ == "__main__":
    unittest.main()
