import struct
import unittest

from fastapi.testclient import TestClient

from app import app
from import_ski import AREAS, compare, decode, metrics
from resorts import RESORTS, SNAPSHOT


class ImportTests(unittest.TestCase):
    def test_geometry(self):
        header = b"GP\x00\x01" + struct.pack("<i", 4326)
        line = header + struct.pack("<BII6d", 1, 1002, 2, -121, 47, 800, -121, 47.01, 930)
        coords = decode(line)
        self.assertEqual(metrics(coords)["top"], [-121, 47.01, 930])
        self.assertAlmostEqual(metrics(coords)["length_m"], 1112, delta=1)
        self.assertIsNone(metrics(coords + coords[:1])["top"])
        with self.assertRaises(ValueError):
            decode(line[:-1])

    def test_snapshot(self):
        self.assertEqual(set(AREAS), set(RESORTS))
        for resort in RESORTS.values():
            for layer in ("runs", "stations", "lifts"):
                features = resort[layer]
                self.assertEqual(len(features), len({f["id"] for f in features}))
                for f in features:
                    self.assertTrue(f["sources"])
                    if layer != "stations":
                        self.assertEqual(metrics(f["coordinates"])["vertical_drop_m"], f["vertical_drop_m"])
                    if layer == "runs":
                        self.assertIn("downhill", f["uses"])

    def test_comparison(self):
        report = compare(RESORTS["snoqualmie"])
        self.assertEqual(report, SNAPSHOT["comparison"])
        self.assertEqual(sum(report["counts"].values()), 155)


class ResortApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_maps(self):
        summary = self.client.get("/v2/resorts").json()
        self.assertEqual(len(summary["resorts"]), len(AREAS))
        for item in summary["resorts"]:
            data = self.client.get("/v2/resorts/" + item["id"] + "/map").json()
            self.assertEqual(len(data["runs"]), item["segments"])
            self.assertEqual(len(data["stations"]), item["stations"])
            self.assertEqual(len(data["lifts"]), item["lifts"])
            self.assertEqual(data["attribution"], summary["attribution"])
        report = self.client.get("/v2/resorts/snoqualmie/comparison").json()
        self.assertEqual(len(report["matches"]), 155)

    def test_route(self):
        url = "/v2/resorts/snoqualmie/endpoints/nearby"
        for role, lat, lon in [("top", 47.4104251, -121.4223307), ("bottom", 47.4094557, -121.4143163)]:
            hits = self.client.get(url, params=dict(role=role, lat=lat, lon=lon)).json()["matches"]
            self.assertTrue(all(h["role"] == role for h in hits))
            self.assertTrue(any(h["id"] == "route-triple-60" and h["distance_m"] == 0 for h in hits))
        hits = self.client.get(url + "?lat=47.4098478&lon=-121.419434").json()["matches"]
        self.assertFalse(any(h["name"] in ("Triple 60", "Triple 60 Face") for h in hits))

    def test_validation(self):
        self.assertEqual(self.client.get("/v2/resorts/missing/map").status_code, 404)
        url = "/v2/resorts/snoqualmie/endpoints/nearby"
        for query in ("lat=91&lon=0", "lat=0&lon=0&role=mid", "lat=0&lon=0&radius_m=-1"):
            self.assertEqual(self.client.get(url + "?" + query).status_code, 422)
