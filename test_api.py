import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
from catalog import build_catalog


class ApiTests(unittest.TestCase):
    def setUp(self):
        # Fixed map-only configuration regardless of downloaded terrain.
        override = patch.object(app, "catalog", build_catalog(app.trails))
        override.start()
        self.addCleanup(override.stop)
        self.client = TestClient(app.app)
        self.addCleanup(self.client.close)

    def test_catalog_and_detail(self):
        self.assertEqual(self.client.get("/openapi.json").status_code, 200)
        trails = self.client.get("/v1/trails").json()
        self.assertEqual(len(trails), 155)
        self.assertEqual(self.client.get("/v1/trails/" + trails[0]["id"]).json(), trails[0])
        self.assertEqual(self.client.get("/v1/trails/missing").status_code, 404)

    def test_nearby(self):
        url = "/v1/endpoints/nearby?lat=47.4104251&lon=-121.4223307"
        hit, = self.client.get(url + "&role=top").json()
        self.assertEqual((hit["name"], hit["distance_m"]), ("Triple 60", 0))
        self.assertEqual(self.client.get(url + "&role=bottom").json(), [])
        for extra in ("&role=mid", "&radius_m=0", "&radius_m=2001"):
            self.assertEqual(self.client.get(url + extra).status_code, 422)
        for args in ("lat=91&lon=0", "lat=0&lon=-181", "lat=0"):
            self.assertEqual(self.client.get("/v1/endpoints/nearby?" + args).status_code, 422)

    def test_legacy(self):
        data = self.client.get("/closest_trail?lat=47.4401388&lon=-121.4332485").json()
        self.assertEqual(data["Trail Name"], "Eisfallen")
        self.assertEqual(data["Distance_km"], 0)
        self.assertEqual(data["Start"], ["47.43885", "-121.4347054"])
