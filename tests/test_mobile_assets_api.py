import json
import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from tests.roe.test_run_contract_preview import load_app


class MobileAssetsApi(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        registry = Path(self.temp.name) / "mobile-enrollments.json"
        self.device_ref = "android-0123456789abcdef"
        self.package_name = "owasp.mstg.uncrackable1"
        registry.write_text(json.dumps({"enrollments": [{
            "device_ref": self.device_ref,
            "adb_serial": "private-test-serial",
            "approved_packages": [self.package_name],
        }]}), encoding="utf-8")
        self.previous = os.environ.get("TEMPERA_MOBILE_ENROLLMENTS_FILE")
        os.environ["TEMPERA_MOBILE_ENROLLMENTS_FILE"] = str(registry)
        self.loaded, self.restore = load_app(gate=False)
        self.client = TestClient(self.loaded.app, base_url="http://localhost")
        self.client.post("/api/environments", json={
            "name": "mobile-lab", "base_url": "http://mobile.invalid", "asset_type": "mobile-device",
        }).raise_for_status()

    def tearDown(self):
        self.client.close()
        self.restore()
        if self.previous is None:
            os.environ.pop("TEMPERA_MOBILE_ENROLLMENTS_FILE", None)
        else:
            os.environ["TEMPERA_MOBILE_ENROLLMENTS_FILE"] = self.previous
        self.temp.cleanup()

    def test_safe_enrollment_uses_existing_environment_asset_apis(self):
        listed = self.client.get("/api/mobile/enrollments")
        self.assertEqual(listed.status_code, 200)
        self.assertIn(self.device_ref, listed.text)
        self.assertNotIn("private-test-serial", listed.text)

        device = {"id": "mobile-device-0123456789abcdef", "name": "Android lab", "asset_type": "mobile-device", "address": self.device_ref}
        application = {"id": "mobile-app-0123456789abcdef", "name": self.package_name, "asset_type": "mobile-application", "address": self.package_name}
        for body in (device, application):
            response = self.client.post("/api/environments/mobile-lab/assets", json=body)
            self.assertEqual(response.status_code, 201, response.text)
        link = self.client.post("/api/environments/mobile-lab/asset-links", json={
            "id": "mobile-link-0123456789abcdef", "from_asset_id": device["id"],
            "to_asset_id": application["id"], "label": "installed-on",
        })
        self.assertEqual(link.status_code, 201, link.text)
        assets = self.client.get("/api/environments/mobile-lab/assets")
        links = self.client.get("/api/environments/mobile-lab/asset-links")
        self.assertIn(self.device_ref, assets.text)
        self.assertIn(self.package_name, assets.text)
        self.assertNotIn("private-test-serial", assets.text)
        self.assertEqual(links.json()[0]["label"], "installed-on")

    def test_mobile_assets_reject_raw_adb_identity(self):
        response = self.client.post("/api/environments/mobile-lab/assets", json={
            "id": "mobile-device-raw", "name": "unsafe", "asset_type": "mobile-device", "address": "private-test-serial",
        })
        self.assertEqual(response.status_code, 422)

    def test_mobile_connection_test_checks_local_enrollment_without_tcp_probe(self):
        device = self.client.post("/api/environments/test-connection", json={
            "base_url": self.device_ref, "asset_type": "mobile-device",
        })
        self.assertEqual(device.status_code, 200, device.text)
        self.assertTrue(device.json()["reachable"])
        self.assertIn("로컬 Android 기기 등록", device.json()["reason"])
        self.assertNotIn("private-test-serial", device.text)

        application = self.client.post("/api/environments/test-connection", json={
            "base_url": self.package_name, "asset_type": "mobile-application",
        })
        self.assertEqual(application.status_code, 200, application.text)
        self.assertTrue(application.json()["reachable"])

        absent = self.client.post("/api/environments/test-connection", json={
            "base_url": "android-ffffffffffffffff", "asset_type": "mobile-device",
        })
        self.assertEqual(absent.status_code, 200, absent.text)
        self.assertFalse(absent.json()["reachable"])

    def test_start_refuses_a_device_or_app_that_is_not_locally_enrolled(self):
        mobile = {"device_ref": self.device_ref, "package_name": "evil.not.approved"}
        refused = self.client.post("/api/runs/batch", json={"mobile": mobile, "initial_instruction": "백업 설정만 확인해줘"})
        self.assertEqual(refused.status_code, 422, refused.text)
        other_device = {"device_ref": "android-ffffffffffffffff", "package_name": self.package_name}
        refused = self.client.post("/api/runs/batch", json={"mobile": other_device, "initial_instruction": "백업 설정만 확인해줘"})
        self.assertEqual(refused.status_code, 422, refused.text)
