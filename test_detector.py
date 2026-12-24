import unittest
from fastapi.testclient import TestClient

from app import app
from replay_runs import resample
from resorts import RESORTS

SNO = RESORTS["snoqualmie"]
TRIPLE = SNO["routes"][0]["coordinates"]
LIFT = next(l for l in SNO["lifts"] if l["name"] == "Triple 60")["coordinates"]
URL = "/v2/detect-run"


def fixes(coords, start=0, interval=2000, accuracy=5):
    return [dict(timestamp_ms=start+i*interval, lon=x, lat=y, elevation_m=z, accuracy_m=accuracy)
            for i, (x, y, z) in enumerate(coords)]


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.http = TestClient(app)
        self.addCleanup(self.http.close)
        self.ctx = None
        self.resort = "snoqualmie"

    def send(self, samples):
        response = self.http.post(URL, json=dict(resort_id=self.resort, samples=samples, context=self.ctx))
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.ctx = result["context"]
        return result

    def test_wait_start_pause_resume_stop(self):
        self.assertEqual(self.send(fixes([TRIPLE[0]]*6))["state"], "AT_TRAILHEAD")
        start = self.send(fixes(TRIPLE[:14], 12000))
        self.assertEqual(start["recommended_action"], "START_RECORDING")
        self.assertEqual(start["trail"], "Triple 60")
        paused = self.send(fixes([TRIPLE[13]]*10, 40000))
        self.assertEqual((paused["state"], paused["recommended_action"]), ("PAUSED", "NO_ACTION"))
        moving = self.send(fixes(TRIPLE[14:], 60000))
        self.assertEqual((moving["state"], moving["recommended_action"]), ("DESCENDING", "NO_ACTION"))
        stop = self.send(fixes([TRIPLE[-1]]*7, 82000))
        self.assertEqual((stop["state"], stop["recommended_action"]), ("AT_BOTTOM", "STOP_RECORDING"))
        self.assertEqual(stop["vertical_descent_m"], 204.4)
        self.assertEqual(self.send(fixes([TRIPLE[-1]]*3, 96000))["recommended_action"], "NO_ACTION")

    def test_overlap_and_retry(self):
        data = fixes(TRIPLE[:5])
        start = self.send(data)
        self.assertIsNotNone(start["action_id"])
        self.assertEqual(self.send(data)["recommended_action"], "NO_ACTION")
        self.ctx = None
        self.assertEqual(self.send(data)["action_id"], start["action_id"])

    def test_ascent_and_missed_base(self):
        ride = self.send(fixes(LIFT[:5], interval=6000))
        self.assertEqual((ride["state"], ride["lift"], ride["recommended_action"]),
                         ("ASCENDING", "Triple 60", "NO_ACTION"))
        self.ctx = None
        self.send(fixes(TRIPLE))
        ride = self.send(fixes(LIFT[:5], 65000, 6000))
        self.assertEqual(ride["recommended_action"], "STOP_RECORDING")

    def test_bad_fixes_gap_and_stationary_elevation_drift(self):
        self.assertEqual(self.send(fixes(TRIPLE[:6], accuracy=55))["ignored_samples"], 6)
        self.assertEqual(self.send(fixes(TRIPLE[:5], 12000))["recommended_action"], "START_RECORDING")
        self.assertEqual(self.send(fixes([(0, 0, 500)], 22000))["ignored_samples"], 1)
        gap = self.send(fixes([TRIPLE[-1]], 60000))
        self.assertEqual((gap["state"], gap["recommended_action"]), ("DESCENDING", "NO_ACTION"))
        self.ctx = None
        drift = [(TRIPLE[0][0], TRIPLE[0][1], 1124-i*2) for i in range(10)]
        self.assertEqual(self.send(fixes(drift))["recommended_action"], "NO_ACTION")

    def test_off_map_and_flat(self):
        for path in ([(x+1, y, z) for x, y, z in TRIPLE], [(x, y, 1000) for x, y, _ in TRIPLE]):
            self.ctx = None
            self.assertEqual(self.send(fixes(path))["recommended_action"], "NO_ACTION")

    def test_trail_switch_and_long_pause(self):
        self.resort = "mount-baker"
        runs = {r["name"]: r for r in RESORTS[self.resort]["runs"]}
        upper = list(resample(runs["White Salmon"]))
        lower = list(resample(runs["Lower White Salmon"]))
        data = fixes(upper + [upper[-1]]*22 + lower + [lower[-1]]*18, interval=1000)
        events = []
        for i in range(0, len(data), 8):
            result = self.send(data[i:i+8])
            if result["action_id"]:
                events.append((result["recommended_action"], result["trail"]))
        self.assertEqual(events, [("START_RECORDING", "White Salmon"),
                                  ("STOP_RECORDING", "Lower White Salmon")])

    def test_bad_accuracy_context_can_be_reused(self):
        self.send(fixes([TRIPLE[0]]*21, interval=1000))
        self.send(fixes([TRIPLE[0]], 21000, accuracy=60))
        self.assertEqual(self.send(fixes([TRIPLE[0]], 22000))["state"], "AT_TRAILHEAD")

    def test_openapi_example(self):
        schema = self.http.get("/openapi.json").json()
        example = schema["components"]["schemas"]["DetectionRequest"]["examples"][0]
        result = self.http.post(URL, json=example).json()
        self.assertEqual(result["recommended_action"], "START_RECORDING")
        self.assertEqual(result["trail"], "Triple 60")

    def test_validation(self):
        data = fixes(TRIPLE[:3])
        for invalid in ([], data[::-1], data*21, [dict(data[0], lat=95)], [data[0]]*2):
            self.assertEqual(self.http.post(URL, json=dict(resort_id=self.resort, samples=invalid)).status_code, 422)
        self.assertEqual(self.http.post(URL, json=dict(resort_id="none", samples=data)).status_code, 404)
        self.send(data)
        self.assertEqual(self.http.post(URL, json=dict(resort_id="white-pass", samples=data,
                                                       context=self.ctx)).status_code, 422)
