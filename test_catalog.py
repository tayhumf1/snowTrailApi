import struct
import unittest

from catalog import WIDTH, Point, build_catalog, direction, elevation, nearby, read_rows


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.trails = build_catalog(read_rows())

    def test_catalog(self):
        self.assertEqual(len(self.trails), 155)
        self.assertEqual(self.trails, build_catalog(reversed(read_rows())))
        self.assertEqual(sum(t.direction_source == "closed_geometry" for t in self.trails.values()), 5)
        self.assertEqual(sum(t.top is not None for t in self.trails.values()), 3)

    def test_joined_run(self):
        run, = [t for t in self.trails.values() if t.name == "Triple 60"]
        self.assertEqual(run.difficulties, ["advanced", "intermediate"])
        self.assertEqual(len(run.samples), 5)
        self.assertEqual(nearby([run], 47.4098478, -121.419434, 40), [])
        hit, = nearby([run], 47.4104251, -121.4223307, 40)
        self.assertEqual((hit.role, hit.distance_m), ("top", 0))
        self.assertEqual(nearby([run], hit.point.lat, hit.point.lon, 40, "bottom"), [])
        self.assertEqual(nearby([run], 47.4094557, -121.4143163, 40)[0].role, "bottom")
        self.assertEqual(nearby(self.trails.values(), 0, 0, 2000), [])

    def test_terrain(self):
        a, b = Point(47.4, -121.4, 800), Point(47.41, -121.41, 990)
        self.assertEqual(direction([a, b]), ("terrain_estimate", b, a))
        self.assertEqual(direction([a, b], True)[0], "unknown")
        self.assertEqual(direction([a, Point(47.41, -121.41, 811)])[0], "unknown")
        self.assertEqual(direction([a, b, a])[0], "closed_geometry")
        self.assertEqual(direction([a, Point(47.42, -121.4, 1100), b])[0], "unknown")

    def test_hgt_grid(self):
        tile = bytearray(WIDTH * WIDTH * 2)
        struct.pack_into(">h", tile, (1800 * WIDTH + 900) * 2, 1234)
        self.assertEqual(elevation(tile, 47.5, -121.75), 1234)
        struct.pack_into(">h", tile, 0, -32768)
        self.assertIsNone(elevation(tile, 48, -122))
        self.assertIsNone(elevation(tile, 0, 0))

    def test_sorted_and_bounded(self):
        hits = nearby(self.trails.values(), 47.41, -121.42, 2000)
        self.assertEqual(len(hits), 6)
        self.assertEqual([h.distance_m for h in hits], sorted(h.distance_m for h in hits))
        self.assertEqual(len(nearby(self.trails.values(), 47.41, -121.42, 2000, "top")), 3)

    def test_download_and_classify(self):
        import gzip
        import io
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import fetch_terrain

        tile = bytearray(WIDTH * WIDTH * 2)
        for row in range(WIDTH):
            # Synthetic terrain descending eastward.
            if row == 0:
                line = b"".join(struct.pack(">h", WIDTH - col) for col in range(WIDTH))
            tile[row * WIDTH * 2:(row + 1) * WIDTH * 2] = line
        with tempfile.TemporaryDirectory(dir=".") as folder:
            dest = Path(folder) / "tile.hgt"
            with patch.object(fetch_terrain, "TILE", dest), patch.object(
                fetch_terrain, "urlopen", return_value=io.BytesIO(gzip.compress(tile))
            ):
                fetch_terrain.main()
                self.assertEqual(dest.read_bytes(), tile)
                trails = build_catalog(read_rows(), tile)
                run, = [t for t in trails.values() if t.name == "Triple 60"]
                self.assertEqual(run.direction_source, "terrain_estimate")
                self.assertGreater(run.top.elevation_m, run.bottom.elevation_m)
