"""Pruebas del sistema anti-cuelgues: procesos trabajadores, vigilante, cancelación y reintentos.

Usan trabajadores falsos (pequeños scripts de Python) para simular descargas que se cuelgan,
fallan por red o terminan bien, sin depender de internet.
"""

import json
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from crimson_drop import jobs, procs
from crimson_drop.jobs import EventBus, JobManager


def fake_worker(body: str) -> procs.Worker:
    code = textwrap.dedent("""
        import json, sys, time
        def send(ev, **data):
            sys.stdout.write(json.dumps({"ev": ev, **data}) + "\\n"); sys.stdout.flush()
        send("ready")
        spec = json.loads(sys.stdin.readline())
    """) + textwrap.dedent(body)
    return procs.Worker([sys.executable, "-c", code])


def pid_alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                         creationflags=procs.NO_WINDOW, check=False).stdout
    return str(pid) in out


class Harness(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = Path(self.tmp.name)
        self.manager = JobManager(EventBus())
        self.addCleanup(self.manager.close)
        self.addCleanup(self.tmp.cleanup)

    def use(self, body: str) -> None:
        patcher = mock.patch.object(JobManager, "_spawn", staticmethod(lambda: fake_worker(body)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def submit(self) -> jobs.Job:
        created = self.manager.submit(
            [{"key": "k1", "url": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "title": "Prueba"}],
            {"dest": str(self.dest), "folder": ""},
        )
        return self.manager.get(created[0]["id"])

    def wait_for(self, job: jobs.Job, statuses: set[str], timeout: float = 20) -> None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if job.status in statuses and not job.worker:
                return
            time.sleep(0.05)
        self.fail(f"El trabajo quedó en {job.status!r} ({job.stage})")


class WorkerTests(Harness):
    def test_done(self) -> None:
        self.use("""
            send("update", status="downloading", stage="Descargando", progress=0.5, bytes=10)
            send("done", filepath=spec["dest_dir"] + "/x.mp3", size=123, existed=False)
        """)
        job = self.submit()
        self.wait_for(job, {"done"})
        self.assertEqual(job.size, 123)
        self.assertEqual(job.progress, 1.0)

    def test_fatal_error_is_not_retried(self) -> None:
        self.use("""send("error", message="Este video es privado.", kind="fatal")""")
        job = self.submit()
        self.wait_for(job, {"error"})
        self.assertEqual(job.error, "Este video es privado.")
        self.assertEqual(job.attempt, 1)

    def test_transient_error_retries_then_fails(self) -> None:
        self.use("""send("error", message="Problema de conexión a internet.", kind="transient")""")
        with mock.patch.object(jobs, "MAX_ATTEMPTS", 2):
            job = self.submit()
            self.wait_for(job, {"error"}, timeout=30)
        self.assertEqual(job.attempt, 2)
        self.assertIn("conexión", job.error)

    def test_crash_is_retried(self) -> None:
        self.use("""sys.exit(3)""")
        with mock.patch.object(jobs, "MAX_ATTEMPTS", 2):
            job = self.submit()
            self.wait_for(job, {"error"}, timeout=30)
        self.assertIn("inesperadamente", job.error)

    def test_cancel_kills_whole_tree_at_once(self) -> None:
        marker = self.dest / "grandchild.pid"
        self.use(f"""
            import subprocess
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
            open({str(marker)!r}, "w").write(str(child.pid))
            send("update", status="downloading", stage="Descargando", progress=0.1, bytes=1)
            time.sleep(600)
        """)
        job = self.submit()
        end = time.monotonic() + 15
        while not marker.exists() or job.status != "downloading":
            self.assertLess(time.monotonic(), end, "el trabajador falso no arrancó")
            time.sleep(0.05)
        grandchild = int(marker.read_text())
        started = time.monotonic()
        self.manager.cancel([job.id])
        self.wait_for(job, {"cancelled"}, timeout=5)
        self.assertLess(time.monotonic() - started, 3, "cancelar debe ser inmediato")
        time.sleep(0.3)
        if sys.platform == "win32":
            self.assertFalse(pid_alive(grandchild), "ffmpeg/node (nietos) también deben morir")

    def test_watchdog_restarts_a_stuck_download(self) -> None:
        self.use("""
            send("update", status="downloading", stage="Descargando", progress=0.2, bytes=5)
            time.sleep(600)
        """)
        with mock.patch.dict(jobs._STALL, {"downloading": 1.5}), mock.patch.object(jobs, "MAX_ATTEMPTS", 2):
            job = self.submit()
            self.wait_for(job, {"error"}, timeout=40)
        self.assertEqual(job.attempt, 2)
        self.assertIn("sin avanzar", job.error)


class EventTests(unittest.TestCase):
    def test_progress_is_throttled_but_states_are_not(self) -> None:
        sent: list[dict] = []
        job = jobs.Job(id="a", key="k", url="u", title="t", channel="", thumb=None, duration=None,
                       fmt="mp3", quality="192", dest_dir=".", opts={})
        job._emit = sent.append
        for i in range(50):
            job.update(progress=i / 100)
        job.update(status="processing", stage="Convirtiendo a MP3")
        self.assertLess(len(sent), 10)
        self.assertEqual(sent[-1]["status"], "processing")

    def test_bus_delivers_to_every_client(self) -> None:
        bus = EventBus()
        a, b = bus.subscribe(), bus.subscribe()
        bus.publish("job", {"id": 1})
        self.assertEqual(a.get_nowait(), ("job", {"id": 1}))
        self.assertEqual(b.get_nowait(), ("job", {"id": 1}))
        bus.unsubscribe(a)
        self.assertEqual(bus.count, 1)


if __name__ == "__main__":
    unittest.main()
