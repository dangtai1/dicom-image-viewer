"""M00 configuration, command-line, and real HTTP startup checks."""

import contextlib
import io
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import URLError
from urllib.request import urlopen

from medical_viewer.config import parse_config


class ConfigurationTests(unittest.TestCase):
    def test_defaults_allow_startup_without_a_dataset(self):
        config = parse_config([])

        self.assertEqual(config.host, "127.0.0.1")
        self.assertEqual(config.port, 8080)
        self.assertEqual(config.data_dir, Path("data").resolve())
        self.assertTrue(config.open_browser)

    def test_cli_overrides_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory) / "not-loaded-yet"
            config = parse_config([
                "--host", "0.0.0.0", "--port", "8081",
                "--data-dir", str(data_dir), "--server",
            ])

            self.assertEqual(config.host, "0.0.0.0")
            self.assertEqual(config.port, 8081)
            self.assertEqual(config.data_dir, data_dir)
            self.assertFalse(config.open_browser)
            self.assertFalse(data_dir.exists())

    def test_accepts_port_boundaries(self):
        for port in (1, 65535):
            with self.subTest(port=port):
                self.assertEqual(parse_config(["--port", str(port)]).port, port)

    def test_rejects_invalid_ports(self):
        for port in ("-1", "0", "65536", "abc"):
            with self.subTest(port=port), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    parse_config(["--port", port])
                self.assertEqual(error.exception.code, 2)

    def test_rejects_blank_host(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                parse_config(["--host", "   "])
        self.assertEqual(error.exception.code, 2)

    def test_rejects_unknown_options(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                parse_config(["--prt", "8081"])
        self.assertEqual(error.exception.code, 2)


class EntryPointTests(unittest.TestCase):
    def test_module_help_describes_startup_options(self):
        result = subprocess.run(
            [sys.executable, "-m", "medical_viewer", "--help"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for option in ("--host", "--port", "--data-dir", "--server"):
            self.assertIn(option, result.stdout)

    def test_invalid_cli_exits_before_starting_server(self):
        result = subprocess.run(
            [sys.executable, "-m", "medical_viewer", "--port", "65536"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("port", result.stderr)

    def test_importing_entry_point_does_not_start_server(self):
        result = subprocess.run(
            [sys.executable, "-c", "import medical_viewer.__main__"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_module_serves_trame_client_without_dicom_data(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]

        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode="w+") as log:
            process = subprocess.Popen([
                sys.executable, "-m", "medical_viewer", "--server",
                "--host", "127.0.0.1", "--port", str(port),
                "--data-dir", str(Path(directory) / "missing-dataset"),
            ], stdout=log, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        log.seek(0)
                        self.fail(f"Server exited during startup:\n{log.read()}")
                    try:
                        with urlopen(f"http://127.0.0.1:{port}/", timeout=1) as response:
                            self.assertEqual(response.status, 200)
                            self.assertIn("text/html", response.headers["Content-Type"])
                            self.assertIn("<html", response.read().decode().lower())
                        break
                    except (URLError, TimeoutError):
                        time.sleep(0.1)
                else:
                    log.seek(0)
                    self.fail(f"Server did not become reachable:\n{log.read()}")
            finally:
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
