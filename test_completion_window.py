import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error

ROOT = Path(__file__).resolve().parent
CLI = ROOT / "completion_window.py"


def run(*args):
    return subprocess.run(
        [sys.executable, "-I", "-B", str(CLI), *args],
        capture_output=True, text=True, encoding="utf-8",
    )


class CompletionWindowTests(unittest.TestCase):
    def test_readme_table_fixtures(self):
        result = run("fixtures", str(ROOT / "fixtures.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([row["minutes"] for row in rows], [60, 134, 135, 494, 495, 540, 0])
        self.assertEqual([row["choice"] for row in rows], [
            "soonest", "soonest", "2h", "2h", "8h", "soonest", "rejected"])
        self.assertTrue(all(row["matches"] and row["reason"] for row in rows))
        self.assertEqual(rows[4]["buffer_minutes"], 15)
        self.assertEqual(rows[4]["window_minutes"], 480)
        self.assertIsNone(rows[5]["window_minutes"])
        self.assertIsNone(rows[6]["window_minutes"])

    def test_exact_two_hour_cutoff(self):
        self.check_choice(134, "soonest")
        self.check_choice(135, "2h")

    def test_exact_eight_hour_cutoff(self):
        self.check_choice(494, "2h")
        self.check_choice(495, "8h")

    def test_streaming_overrides_eight_hours(self):
        self.check_choice(540, "soonest", "--stream")

    def test_invalid_input_exits_two_without_option(self):
        for value in ("0", "-1", "1.5", "abc"):
            with self.subTest(value=value):
                result = run("choose", value)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("positive integer", result.stderr)

    def test_wrong_expected_choice_exits_one(self):
        result = self.fixture_run([{"minutes": 134, "stream": False, "expected": "2h"}])
        self.assertEqual(result.returncode, 1)
        row = json.loads(result.stdout)
        self.assertEqual((row["choice"], row["expected"], row["matches"]),
                         ("soonest", "2h", False))

    def test_empty_or_malformed_fixture_exits_two(self):
        for payload in ([], [{"minutes": 60, "stream": "false", "expected": "soonest"}]):
            with self.subTest(payload=payload):
                result = self.fixture_run(payload)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")

    def test_non_integer_fixture_deadlines_make_the_file_invalid(self):
        for value in (False, None, 2.5, "60"):
            with self.subTest(value=value):
                result = self.fixture_run([{"minutes": value, "stream": False, "expected": "rejected"}])
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("JSON integer", result.stderr)

    def test_by_clock_time(self):
        now = "2026-12-10T00:00:00+00:00"
        for by, expected in (("2026-12-10T08:15:00+00:00", "8h"),
                             ("2026-12-10T08:15:00Z", "8h"),
                             ("2026-12-10T03:14:59+00:00", "2h"),
                             ("2026-12-10T02:15:00z", "2h"),
                             ("2026-12-09T22:00:00-05:00", "2h")):
            with self.subTest(by=by):
                result = run("choose", "--by", by, "--now", now)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["choice"], expected)

    def test_by_normalizes_trailing_z_for_python_39(self):
        result = run("choose", "--by", "2026-12-10T08:15:00Z", "--now", "2026-12-10T00:00:00Z")
        self.assertEqual(result.returncode, 0, result.stderr)
        row = json.loads(result.stdout)
        self.assertEqual((row["minutes"], row["choice"]), (495, "8h"))

    def test_by_in_the_past_reports_clear_error(self):
        now = "2026-12-10T00:00:00Z"
        result = run("choose", "--by", "2026-12-09T23:00:00Z", "--now", now)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("--by", result.stderr)
        self.assertIn("future", result.stderr)
        self.assertNotIn("positive integer", result.stderr)

    def test_by_rejects_bad_input(self):
        now = "2026-12-10T00:00:00+00:00"
        for args in (("--by", "2026-12-10T08:00"), ("--by", "2026-12-09T23:00:00+00:00"),
                     ("--by", "tomorrow"), ("495", "--by", "2026-12-10T09:00:00+00:00"), ()):
            with self.subTest(args=args):
                result = run("choose", *args, "--now", now)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")

    def test_warning_field(self):
        self.assertIn("does not promise", json.loads(run("choose", "135").stdout)["warning"])
        self.assertIn("no documented completion target", json.loads(run("choose", "60").stdout)["warning"])

    def test_malformed_fixture_fails_before_any_trace(self):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "fixtures.json"
            fixture.write_text(
                '[{"minutes": 60, "stream": false, "expected": "soonest"},'
                ' {"minutes": 1e999, "stream": false, "expected": "rejected"}]',
                encoding="utf-8",
            )
            result = run("fixtures", str(fixture))
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)

    def test_discounted_choice_prints_request_fields(self):
        row = json.loads(run("choose", "495").stdout)
        self.assertEqual(row["discount_percent"], 40)
        self.assertEqual(row["request"], {
            "background": True, "stream": False, "service_tier": "default",
            "background_options": {"completion_window": "8h"}})
        self.assertEqual(json.loads(run("choose", "135").stdout)["discount_percent"], 30)

    def test_soonest_leaves_request_unchanged(self):
        for args in (("choose", "60"), ("choose", "540", "--stream")):
            with self.subTest(args=args):
                row = json.loads(run(*args).stdout)
                self.assertIsNone(row["request"])
                self.assertEqual(row["discount_percent"], 0)

    def test_duplicate_keys_exit_two(self):
        result = self.fixture_text('[{"minutes": 60, "minutes": 495, "stream": false, "expected": "8h"}]')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("duplicate key", result.stderr)

    def test_deeply_nested_file_exits_two(self):
        result = self.fixture_text("[" * 100000)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)

    def fixture_text(self, text):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "fixtures.json"
            fixture.write_text(text, encoding="utf-8")
            return run("fixtures", str(fixture))

    def fixture_run(self, payload):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "fixtures.json"
            fixture.write_text(json.dumps(payload), encoding="utf-8")
            return run("fixtures", str(fixture))

    def check_choice(self, minutes, expected, *flags):
        result = run("choose", str(minutes), *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["choice"], expected)


def _load_live_run():
    spec = importlib.util.spec_from_file_location("live_run", ROOT / "examples" / "live_run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LiveRunTests(unittest.TestCase):
    def test_poll_seconds_must_be_at_least_one(self):
        for bad in ("0", "-5"):
            with self.subTest(poll_seconds=bad):
                result = subprocess.run(
                    [sys.executable, "-I", "-B", str(ROOT / "examples" / "live_run.py"),
                     "--minutes", "495", "--poll-seconds", bad],
                    capture_output=True, text=True, encoding="utf-8",
                )
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("--poll-seconds", result.stderr)

    def test_response_id_persisted_before_poll_loop(self):
        live_run = _load_live_run()
        with tempfile.TemporaryDirectory() as folder:
            log_path = Path(folder) / "runs.jsonl"
            submitted_path = Path(folder) / "runs.submitted.jsonl"
            stdout = io.StringIO()
            with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), \
                 mock.patch.object(
                     live_run,
                     "call",
                     return_value={"id": "resp_test_123", "status": "queued", "created_at": 1700000000},
                 ) as mock_call, \
                 mock.patch.object(live_run.time, "sleep", side_effect=KeyboardInterrupt), \
                 contextlib.redirect_stdout(stdout):
                with self.assertRaises(KeyboardInterrupt):
                    live_run.main(["--minutes", "495", "--log", str(log_path), "--poll-seconds", "1"])

            self.assertEqual(mock_call.call_count, 1)
            self.assertTrue(submitted_path.exists())
            saved = json.loads(submitted_path.read_text(encoding="utf-8").strip())
            printed = json.loads(stdout.getvalue().strip())
            self.assertEqual(saved["response_id"], "resp_test_123")
            self.assertEqual(saved["event"], "submitted")
            self.assertEqual(printed["response_id"], "resp_test_123")

    def test_call_retries_transient_http_error_then_succeeds(self):
        live_run = _load_live_run()

        class FakeReply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        transient = urllib.error.HTTPError(
            live_run.API, 503, "Service Unavailable", {}, io.BytesIO(b"")
        )
        ok = FakeReply(b'{"id": "resp_ok", "status": "completed"}')
        with mock.patch.object(live_run.urllib.request, "urlopen", side_effect=[transient, ok]) as mock_open, \
             mock.patch.object(live_run.time, "sleep") as mock_sleep:
            result = live_run.call("GET", f"{live_run.API}/resp_ok", "test-key", retry_delay=0)
        self.assertEqual(result["id"], "resp_ok")
        self.assertEqual(mock_open.call_count, 2)
        self.assertEqual(mock_sleep.call_count, 1)

    def test_call_does_not_retry_client_error(self):
        live_run = _load_live_run()
        unauthorized = urllib.error.HTTPError(
            live_run.API, 401, "Unauthorized", {}, io.BytesIO(b"")
        )
        with mock.patch.object(live_run.urllib.request, "urlopen", side_effect=unauthorized) as mock_open, \
             mock.patch.object(live_run.time, "sleep") as mock_sleep:
            with self.assertRaises(urllib.error.HTTPError):
                live_run.call("GET", f"{live_run.API}/resp_bad", "test-key", retry_delay=0)
        self.assertEqual(mock_open.call_count, 1)
        self.assertEqual(mock_sleep.call_count, 0)

    def test_call_exhausts_bounded_retries_on_network_error(self):
        live_run = _load_live_run()
        with mock.patch.object(
                live_run.urllib.request,
                "urlopen",
                side_effect=urllib.error.URLError("temporary dns failure"),
             ) as mock_open, \
             mock.patch.object(live_run.time, "sleep") as mock_sleep:
            with self.assertRaises(urllib.error.URLError):
                live_run.call("GET", f"{live_run.API}/resp_net", "test-key", max_attempts=3, retry_delay=0)
        self.assertEqual(mock_open.call_count, 3)
        self.assertEqual(mock_sleep.call_count, 2)


if __name__ == "__main__":
    unittest.main()
