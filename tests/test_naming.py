"""Pruebas de limpieza de títulos y nombres de archivo (sin red)."""

import tempfile
import unittest
from pathlib import Path

from crimson_drop import naming
from crimson_drop.engine import friendly_error, parse_youtube


class CleanTitleTests(unittest.TestCase):
    def test_removes_noise_blocks(self):
        self.assertEqual(naming.clean_title("Bad Bunny - Tití Me Preguntó (Official Video)"), "Bad Bunny - Tití Me Preguntó")
        self.assertEqual(naming.clean_title("Shakira - Hips Don't Lie [HD] (Letra)"), "Shakira - Hips Don't Lie")
        self.assertEqual(naming.clean_title("Soda Stereo - De Música Ligera (Video Oficial)"), "Soda Stereo - De Música Ligera")

    def test_keeps_meaningful_parentheses(self):
        self.assertEqual(naming.clean_title("Daft Punk - One More Time (Live)"), "Daft Punk - One More Time (Live)")
        self.assertEqual(naming.clean_title("Karol G - Provenza (feat. X)"), "Karol G - Provenza (feat. X)")

    def test_strips_emojis_hashtags_and_pipes(self):
        self.assertEqual(naming.clean_title("🔥 Lofi Beats ♪ #lofi #study"), "Lofi Beats")
        self.assertEqual(naming.clean_title("Artista - Tema | Official Music Video"), "Artista - Tema")


class DescribeTests(unittest.TestCase):
    def test_split_artist_and_track(self):
        meta = naming.describe("Queen - Bohemian Rhapsody (Official Video Remastered)", "Queen Official")
        self.assertEqual((meta.artist, meta.track, meta.named), ("Queen", "Bohemian Rhapsody", True))

    def test_music_metadata_wins(self):
        meta = naming.describe("Algo raro", "Canal", artist="Rosalía", track="DESPECHÁ")
        self.assertEqual((meta.artist, meta.track), ("Rosalía", "DESPECHÁ"))

    def test_fallback_to_channel(self):
        meta = naming.describe("Me at the zoo", "jawed")
        self.assertEqual((meta.artist, meta.track, meta.named), ("jawed", "Me at the zoo", False))
        self.assertEqual(naming.build_stem(meta), "Me at the zoo")

    def test_channel_cleanup(self):
        self.assertEqual(naming.clean_channel("Daddy Yankee - Topic"), "Daddy Yankee")
        self.assertEqual(naming.clean_channel("TaylorSwiftVEVO"), "TaylorSwift")


class FilenameTests(unittest.TestCase):
    def test_invalid_characters(self):
        name = naming.safe_filename('AC/DC: "Back" <In> Black?*')
        self.assertEqual(name, "AC DC - Back In Black")
        for bad in r'<>:"/\|?*':
            self.assertNotIn(bad, name)

    def test_reserved_and_empty(self):
        self.assertEqual(naming.safe_filename("CON"), "CON_")
        self.assertEqual(naming.safe_filename("   ...  "), "pista")

    def test_ascii_mode(self):
        self.assertEqual(naming.safe_filename("Canción Ñandú", ascii_only=True), "Cancion Nandu")

    def test_numbered_stem(self):
        meta = naming.TrackMeta("Artista", "Canción", True)
        self.assertEqual(naming.build_stem(meta, index=7), "07 - Artista - Canción")

    def test_next_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("01 - a.mp3", "02 - b.mp3", "10 - c.mp3", "sin numero.mp3"):
                (folder / name).touch()
            self.assertEqual(naming.next_index(folder), 11)
            self.assertEqual(naming.next_index(folder / "no-existe"), 1)


class UrlTests(unittest.TestCase):
    def test_parse_youtube_variants(self):
        vid = "dQw4w9WgXcQ"
        for url in (
            f"https://www.youtube.com/watch?v={vid}",
            f"https://youtu.be/{vid}?si=abc",
            f"https://youtube.com/shorts/{vid}",
            f"https://music.youtube.com/watch?v={vid}&feature=share",
            f"https://m.youtube.com/watch?v={vid}",
        ):
            self.assertEqual(parse_youtube(url)[:2], (True, vid), url)
        self.assertEqual(parse_youtube("https://www.youtube.com/playlist?list=PL123abc"), (True, None, "PL123abc"))
        self.assertEqual(parse_youtube("https://soundcloud.com/a/b")[0], False)

    def test_friendly_errors(self):
        self.assertIn("privado", friendly_error("ERROR: [youtube] abc: Private video. Sign in"))
        self.assertIn("conexión", friendly_error("<urlopen error [Errno 11001] getaddrinfo failed>"))


if __name__ == "__main__":
    unittest.main()
