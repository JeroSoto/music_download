"""Copia al destino, búsqueda de otra versión y tamaño de ventana (sin internet)."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from crimson_drop import __main__ as launcher
from crimson_drop import downloader, engine


class FakeTrack:
    usb = True

    def __init__(self) -> None:
        self.events: list[dict] = []

    def update(self, force=False, **changes):
        self.events.append(changes)


class TransferTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.src = root / "work" / "cancion.mp3"
        self.src.parent.mkdir()
        self.src.write_bytes(b"x" * (3 * 1024 * 1024 + 17))
        self.dest = root / "usb" / "Crimson Drop" / "cancion.mp3"

    def test_copy_to_other_drive_reports_progress_and_is_atomic(self) -> None:
        track = FakeTrack()
        with mock.patch.object(downloader, "_same_device", return_value=False):
            size = downloader.transfer(self.src, self.dest, track)
        self.assertEqual(size, self.src.stat().st_size)
        self.assertEqual(self.dest.read_bytes(), self.src.read_bytes())
        self.assertFalse(self.dest.with_name("cancion.mp3.part").exists())
        stages = [e.get("stage") for e in track.events if e.get("stage")]
        self.assertEqual(stages[0], "Copiando a la USB")
        self.assertIn("Terminando de escribir", stages)
        self.assertTrue(any(0 < (e.get("progress") or 0) < 1 for e in track.events))

    def test_failed_copy_leaves_no_partial_file(self) -> None:
        def boom(*_args):
            raise OSError(28, "No space left on device")

        with mock.patch.object(downloader, "_same_device", return_value=False), \
                mock.patch.object(downloader.os, "fsync", side_effect=boom):
            with self.assertRaises(OSError):
                downloader.transfer(self.src, self.dest, FakeTrack())
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.dest.with_name("cancion.mp3.part").exists())

    def test_not_enough_space_fails_before_writing(self) -> None:
        with mock.patch.object(downloader.shutil, "disk_usage", return_value=SimpleNamespace(free=1024)):
            with self.assertRaises(downloader.Failure) as ctx:
                downloader.transfer(self.src, self.dest, FakeTrack())
        self.assertIn("espacio", ctx.exception.message)
        self.assertFalse(self.dest.exists())

    def test_same_drive_is_a_rename(self) -> None:
        downloader.transfer(self.src, self.dest, FakeTrack())
        self.assertTrue(self.dest.exists())
        self.assertFalse(self.src.exists())


class ClassifyTests(unittest.TestCase):
    def test_kinds(self) -> None:
        self.assertEqual(engine.classify("ERROR: [youtube] x: Video unavailable. This video is not available"), "unavailable")
        self.assertEqual(engine.classify("Private video. Sign in if you've been granted access"), "unavailable")
        self.assertEqual(engine.classify("<urlopen error [Errno 11001] getaddrinfo failed>"), "transient")
        self.assertEqual(engine.classify("Read timed out"), "transient")
        self.assertEqual(engine.classify("Requested format is not available"), "fatal")
        self.assertEqual(engine.classify("[Errno 28] No space left on device"), "fatal")


class AlternativeTests(unittest.TestCase):
    def fake_search(self, url: str, limit: int = 0) -> dict:
        if "music.youtube.com" in url:
            return {"entries": [
                {"id": "AAAAAAAAAAA", "title": "Travesuras (Remix) (feat. Zion)", "ie_key": "Youtube"},
                {"id": "BBBBBBBBBBB", "title": "Travesuras", "ie_key": "Youtube"},
            ]}
        return {"entries": [
            {"id": "CCCCCCCCCCC", "title": "Nicky Jam - Travesuras (En Vivo)", "channel": "Fan", "ie_key": "Youtube"},
            {"id": "DDDDDDDDDDD", "title": "Travesuras - Nicky Jam (Video Oficial)", "channel": "NickyJamTV", "ie_key": "Youtube"},
            {"id": "EEEEEEEEEEE", "title": "Otra canción", "channel": "Nicky Jam", "ie_key": "Youtube"},
        ]}

    def test_prefers_official_song_and_skips_remix_and_live(self) -> None:
        with mock.patch.object(engine, "_flat_extract", side_effect=self.fake_search):
            found = engine.find_alternatives("Travesuras", "Nicky Jam - Topic", exclude="5MiBM-mEboI")
        ids = [e["key"] for e in found]
        self.assertEqual(ids[0], "yt:BBBBBBBBBBB")
        self.assertIn("yt:DDDDDDDDDDD", ids)
        self.assertNotIn("yt:AAAAAAAAAAA", ids)  # remix: la original no lo era
        self.assertNotIn("yt:CCCCCCCCCCC", ids)  # en vivo
        self.assertNotIn("yt:EEEEEEEEEEE", ids)  # otra canción

    def test_keeps_remix_when_the_original_is_a_remix(self) -> None:
        with mock.patch.object(engine, "_flat_extract", side_effect=self.fake_search):
            found = engine.find_alternatives("Travesuras (Remix) (feat. Zion)", "Nicky Jam - Topic")
        self.assertIn("yt:AAAAAAAAAAA", [e["key"] for e in found])


class WindowTests(unittest.TestCase):
    SCREEN = ((0, 0, 1536, 816), (0, 0, 1536, 864))  # portátil 1920×1080 al 125 %

    def test_default_fits_the_screen(self) -> None:
        args = launcher.window_geometry(None, self.SCREEN)
        w, h = map(int, args[0].split("=")[1].split(","))
        self.assertLessEqual(w, 1536)
        self.assertLessEqual(h, 816)

    def test_saved_size_is_restored_and_clamped(self) -> None:
        args = launcher.window_geometry({"w": 900, "h": 700, "x": 100, "y": 50, "max": True}, self.SCREEN)
        self.assertEqual(args[:2], ["--window-size=900,700", "--window-position=100,50"])
        self.assertIn("--start-maximized", args)
        args = launcher.window_geometry({"w": 5000, "h": 3000, "x": 9000, "y": -900}, self.SCREEN)
        w, h = map(int, args[0].split("=")[1].split(","))
        x, y = map(int, args[1].split("=")[1].split(","))
        self.assertLessEqual(w, 1536)
        self.assertLessEqual(h, 864)
        self.assertLess(x, 1536)
        self.assertGreaterEqual(y, 0)


if __name__ == "__main__":
    unittest.main()
