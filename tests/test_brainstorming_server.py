import http.client
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import time
import unittest
from urllib.parse import urlsplit


SCRIPTS = Path(__file__).resolve().parents[1] / "skills/brainstorming/scripts"
START = ["bash", str(SCRIPTS / "start-server.sh")]
STOP = ["bash", str(SCRIPTS / "stop-server.sh")]


class BrainstormingServerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="brainstorm-test-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.project = self.root / "project with spaces"
        self.env = {
            "HOME": str(self.root),
            "PATH": os.environ["PATH"],
            "BRAINSTORM_TOKEN": "synthetic-local-test-key",
        }

    def test_valued_options_without_arguments_fail_promptly(self):
        for option in ("--project-dir", "--host", "--url-host", "--idle-timeout-minutes"):
            with self.subTest(option=option):
                try:
                    result = subprocess.run(
                        START + ["--project-dir", str(self.project), option],
                        env=self.env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        text=True, timeout=1,
                    )
                except subprocess.TimeoutExpired:
                    self.fail(f"{option} did not reject a missing value within one second")
                self.assertNotEqual(0, result.returncode)
                self.assertIn(option, json.loads(result.stdout)["error"])
                self.assertFalse(self.project.exists())

    def test_valued_options_reject_a_following_option(self):
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        node = bin_dir / "node"
        node.write_text("#!/bin/sh\nexit 47\n")
        node.chmod(0o755)
        for option in ("--project-dir", "--host", "--url-host", "--idle-timeout-minutes"):
            with self.subTest(option=option):
                result = subprocess.run(
                    START + ["--foreground", "--project-dir", str(self.project), option, "--open"],
                    cwd=self.root, env=self.env | {"PATH": str(bin_dir) + ":" + self.env["PATH"]},
                    capture_output=True, text=True, timeout=2,
                )
                self.assertEqual(1, result.returncode)
                self.assertIn(option, json.loads(result.stdout)["error"])
                self.assertFalse(self.project.exists())
                self.assertFalse((self.root / "--open").exists())

    def start_server(self, *options, **overrides):
        log = (self.root / "server.log").open("w+")
        self.addCleanup(log.close)
        process = subprocess.Popen(
            START + [
                "--project-dir", str(self.project),
                "--host", "127.0.0.1", "--url-host", "localhost",
                "--idle-timeout-minutes", "1", *options,
            ],
            env=self.env | overrides, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True,
        )

        def stop_process():
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)

        self.addCleanup(stop_process)
        return process, log

    def wait_for_start(self, process):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and process.poll() is None:
            info = next(self.project.glob(".superpowers/brainstorm/*/state/server-info"), None)
            if info:
                raw = info.read_text()
                if raw.endswith("\n"):
                    return info, json.loads(raw)
            time.sleep(0.025)
        self.fail("launcher did not publish startup information within five seconds")

    def test_foreground_launcher_serves_authenticated_content_and_stops(self):
        process, _ = self.start_server("--foreground")
        info, startup = self.wait_for_start(process)
        self.assertEqual("server-started", startup["type"])
        self.assertEqual("127.0.0.1", startup["host"])
        self.assertEqual(60_000, startup["idle_timeout_ms"])
        url = urlsplit(startup["url"])
        self.assertEqual("localhost", url.hostname)
        screen_dir = Path(startup["screen_dir"])
        content = b"local fixture"
        (screen_dir / "example.txt").write_bytes(content)

        connection = http.client.HTTPConnection("127.0.0.1", startup["port"], timeout=3)
        self.addCleanup(connection.close)
        connection.request("GET", "/files/example.txt")
        response = connection.getresponse()
        self.assertEqual(403, response.status)
        response.read()

        connection.request("GET", "/?" + url.query)
        response = connection.getresponse()
        self.assertEqual(200, response.status)
        cookie = response.getheader("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        response.read()

        connection.request("GET", "/files/example.txt", headers={"Cookie": cookie.split(";", 1)[0]})
        response = connection.getresponse()
        self.assertEqual(200, response.status)
        self.assertEqual(content, response.read())
        connection.close()

        session_dir = info.parent.parent
        result = subprocess.run(STOP + [str(session_dir)], env=self.env,
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(0, result.returncode)
        self.assertEqual("stopped", json.loads(result.stdout)["status"])
        process.wait(timeout=5)
        self.assertFalse(info.exists())

    def test_background_server_outlives_the_launcher_and_stops(self):
        result = subprocess.run(
            START + ["--background", "--project-dir", str(self.project), "--idle-timeout-minutes", "1"],
            env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        startup = json.loads(result.stdout)
        session_dir = Path(startup["screen_dir"]).parent
        pid = int((session_dir / "state/server.pid").read_text())

        def alive():
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return False
            return True

        self.addCleanup(lambda: alive() and os.kill(pid, signal.SIGKILL))
        (Path(startup["screen_dir"]) / "screen.html").write_text("<h2>drawn here</h2>")
        connection = http.client.HTTPConnection("127.0.0.1", startup["port"], timeout=3)
        self.addCleanup(connection.close)
        connection.request("GET", "/?" + urlsplit(startup["url"]).query)
        response = connection.getresponse()
        response.read()
        cookie = response.getheader("Set-Cookie").split(";", 1)[0]
        connection.request("GET", "/", headers={"Cookie": cookie})
        self.assertIn(b"drawn here", connection.getresponse().read())
        connection.close()

        stopped = subprocess.run(STOP + [str(session_dir)], env=self.env,
                                 capture_output=True, text=True, timeout=10)
        self.assertEqual("stopped", json.loads(stopped.stdout)["status"], stopped.stderr)
        deadline = time.monotonic() + 3
        while alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(alive())

    def test_foreground_launcher_reports_failed_bind(self):
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            reserved.listen()
            process, log = self.start_server("--foreground", BRAINSTORM_PORT=str(reserved.getsockname()[1]))
            self.assertEqual(1, process.wait(timeout=5))
        log.seek(0)
        self.assertIn("failed to bind", log.read())
        self.assertEqual([], list(self.project.glob(".superpowers/brainstorm/*/state/server-info")))

    def test_cursor_agent_keeps_the_launcher_in_the_foreground(self):
        process, _ = self.start_server(CURSOR_EXTENSION_HOST_ROLE="agent-exec")
        info, _ = self.wait_for_start(process)
        self.assertIsNone(process.poll())
        self.assertFalse((info.parent / "server.log").exists())

    def test_stop_refuses_pid_from_another_process(self):
        state = self.project / "state"
        state.mkdir(parents=True)
        process = subprocess.Popen(["sleep", "15"], env=self.env)

        def stop_process():
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

        self.addCleanup(stop_process)
        (state / "server.pid").write_text(f"{process.pid}\n")
        (state / "server-instance-id").write_text("0" * 32 + "\n")
        result = subprocess.run(STOP + [str(self.project)], env=self.env,
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(0, result.returncode)
        self.assertEqual("stale_pid", json.loads(result.stdout)["status"])
        self.assertIsNone(process.poll())
