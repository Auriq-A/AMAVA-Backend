from __future__ import annotations

import json
import os
import runpy
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from amava_desktop.api import (
    ApiClient,
    ApiConfig,
    AuthenticationError,
    OfflineError,
)
from amava_desktop.checker_io import empty_outcome, load_product_values, merge_outcome
from amava_desktop.main_window import MainWindow
from amava_desktop.settings import DesktopPreferences, SettingsStore


class ApiClientTests(unittest.TestCase):
    def test_temporary_server_error_is_retried(self):
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                return httpx.Response(503, json={"message": "busy"})
            return httpx.Response(200, json={"status": "ok"})

        client = ApiClient(
            ApiConfig("http://test", retries=2),
            transport=httpx.MockTransport(handler),
            sleep=lambda _seconds: None,
        )
        result = client.request("GET", "/health")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(calls, 2)

    def test_offline_error_is_human_readable(self):
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            raise httpx.ConnectError("network down", request=request)

        client = ApiClient(
            ApiConfig("http://test", retries=1),
            transport=httpx.MockTransport(handler),
            sleep=lambda _seconds: None,
        )
        with self.assertRaisesRegex(OfflineError, "offline|unavailable"):
            client.request("GET", "/health")
        self.assertEqual(calls, 2)

    def test_unauthorized_response_requests_login(self):
        transport = httpx.MockTransport(
            lambda _request: httpx.Response(401, json={"message": "expired"})
        )
        client = ApiClient(ApiConfig("http://test"), transport=transport)
        with self.assertRaisesRegex(AuthenticationError, "expired"):
            client.request("GET", "/api/auth/me")


class SettingsTests(unittest.TestCase):
    def test_preferences_and_json_form_values_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = QSettings(str(Path(folder) / "settings.ini"), QSettings.Format.IniFormat)
            store = SettingsStore(settings)
            expected = DesktopPreferences(
                api_url="https://api.example.test",
                timeout_seconds=45,
                retries=3,
                auto_start_backend=False,
                remember_session=False,
                email="person@example.test",
            )
            store.save_preferences(expected)
            store.save_json("forms/test", {"asin": "B000TEST01", "cost": 10.5})

            actual = store.load()
            self.assertEqual(actual, expected)
            self.assertEqual(store.load_json("forms/test", {}), {
                "asin": "B000TEST01", "cost": 10.5,
            })

    def test_remembered_session_is_encrypted_and_round_trips(self):
        raw_key = "amava_sk_test-session-key"
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            os.environ, {"AMAVA_SECRET_KEY": "desktop-test-encryption-secret"}
        ):
            settings = QSettings(str(Path(folder) / "settings.ini"), QSettings.Format.IniFormat)
            store = SettingsStore(settings)
            store.save_session(raw_key, "person@example.test", remember=True)

            encrypted = str(settings.value("session/api_key", ""))
            self.assertTrue(encrypted)
            self.assertNotEqual(encrypted, raw_key)
            self.assertNotIn(raw_key, Path(folder, "settings.ini").read_text())
            self.assertEqual(store.load_session_key(), raw_key)

            store.clear_session()
            self.assertEqual(store.load_session_key(), "")


class CheckerIoTests(unittest.TestCase):
    def test_running_legacy_checker_file_bootstraps_focused_gui(self):
        script = (
            Path(__file__).resolve().parents[1]
            / "extra-tools" / "AGENT" / "AMAVAGENT" / "amztools"
            / "Check_Un_Gated.py"
        )
        with patch("amava_desktop.app.main", return_value=0) as desktop_main:
            with patch.object(sys, "argv", [str(script)]):
                with self.assertRaises(SystemExit) as stopped:
                    runpy.run_path(str(script), run_name="__main__")

        self.assertEqual(stopped.exception.code, 0)
        desktop_main.assert_called_once_with([str(script), "--checker"])

    def test_txt_csv_and_legacy_json_imports_are_supported(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            txt = root / "products.txt"
            csv_file = root / "products.csv"
            legacy_json = root / "resultData.json"
            txt.write_text("B000TEST01\n012345678905\nB000TEST01\n", encoding="utf-8")
            csv_file.write_text("UPC,Name\n012345678905,One\n041689200657,Two\n", encoding="utf-8")
            legacy_json.write_text(
                '{"B000TEST01": [{"status": "ok"}], "012345678905": []}',
                encoding="utf-8",
            )

            self.assertEqual(load_product_values(txt), ["B000TEST01", "012345678905"])
            self.assertEqual(
                load_product_values(csv_file), ["012345678905", "041689200657"]
            )
            self.assertEqual(
                load_product_values(legacy_json), ["B000TEST01", "012345678905"]
            )

    def test_batch_outcomes_merge_without_losing_summary(self):
        combined = empty_outcome(unit="search_key")
        merge_outcome(combined, {
            "results": {"B000TEST01": [{"eligibility": "ungated"}]},
            "skipped": [],
            "summary": {"total": 1, "checked": 1, "ungated": 1,
                        "gated": 0, "skipped": 0, "errors": 0},
        })
        merge_outcome(combined, {
            "results": {},
            "skipped": [{"productUPC": "bad", "reason": "No ASIN found"}],
            "summary": {"total": 1, "checked": 0, "ungated": 0,
                        "gated": 0, "skipped": 1, "errors": 0},
        })

        self.assertEqual(combined["summary"]["total"], 2)
        self.assertEqual(combined["summary"]["ungated"], 1)
        self.assertEqual(combined["summary"]["skipped"], 1)


class GuiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_main_window_builds_all_workflow_tabs_and_saves_input(self):
        with tempfile.TemporaryDirectory() as folder:
            qsettings = QSettings(
                str(Path(folder) / "desktop.ini"), QSettings.Format.IniFormat
            )
            store = SettingsStore(qsettings)
            client = ApiClient(
                ApiConfig("http://test"),
                transport=httpx.MockTransport(
                    lambda _request: httpx.Response(200, json={"status": "ok"})
                ),
            )
            window = MainWindow(settings=store, api_client=client, auto_connect=False)
            self.assertEqual(window.tabs.count(), 6)
            self.assertEqual(
                [window.tabs.tabText(i) for i in range(window.tabs.count())],
                ["Connection", "Gated checker", "Profit", "Suppliers", "Sales", "Logs"],
            )
            window.eligibility.values.setPlainText("B000TEST01")
            window._save_forms()
            self.assertEqual(
                store.load_json("forms/eligibility", {})["values"], "B000TEST01"
            )
            window.close()

    def test_focused_checker_mode_has_only_relevant_tabs_and_filters_results(self):
        with tempfile.TemporaryDirectory() as folder:
            store = SettingsStore(QSettings(
                str(Path(folder) / "checker.ini"), QSettings.Format.IniFormat
            ))
            client = ApiClient(
                ApiConfig("http://test"),
                transport=httpx.MockTransport(
                    lambda _request: httpx.Response(200, json={"status": "ok"})
                ),
            )
            window = MainWindow(
                settings=store,
                api_client=client,
                auto_connect=False,
                checker_only=True,
            )
            self.assertEqual(
                [window.tabs.tabText(i) for i in range(window.tabs.count())],
                ["Connection", "Gated checker"],
            )
            page = window.eligibility
            page.show_results({
                "results": {
                    "B000TEST01": [{
                        "productASIN": "B000TEST01", "input_type": "ASIN",
                        "eligibility": "ungated", "approval_required": False,
                        "reason_codes": [], "status": "You can sell this item.",
                    }],
                    "B000TEST02": [{
                        "productASIN": "B000TEST02", "input_type": "ASIN",
                        "eligibility": "gated", "approval_required": True,
                        "reason_codes": ["APPROVAL_REQUIRED"],
                        "status": "Approval is required.",
                    }],
                },
                "skipped": [{"productUPC": "bad", "reason": "No ASIN found"}],
                "summary": {"total": 3, "checked": 2, "ungated": 1,
                            "gated": 1, "skipped": 1, "errors": 0},
            })
            page.result_filter.setCurrentText("Gated")
            self.assertEqual(page.table.rowCount(), 1)
            self.assertEqual(page.failed_values, ["bad"])
            window.close()

    def test_checker_batches_report_progress_and_save_combined_results(self):
        check_batches: list[list[str]] = []
        saved_payloads: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content or b"{}")
            if request.url.path == "/check-products":
                values = payload["values"]
                check_batches.append(values)
                return httpx.Response(200, json={
                    "results": {
                        value: [{
                            "productASIN": value,
                            "input_type": "ASIN",
                            "eligibility": "ungated",
                            "approval_required": False,
                            "reason_codes": [],
                            "status": "You can sell this item.",
                        }]
                        for value in values
                    },
                    "skipped": [],
                    "summary": {
                        "total": len(values), "checked": len(values),
                        "ungated": len(values), "gated": 0,
                        "skipped": 0, "errors": 0,
                    },
                })
            if request.url.path == "/checkeddata":
                saved_payloads.append(payload)
                return httpx.Response(200, json={"status": "success"})
            return httpx.Response(404, json={"message": "not found"})

        with tempfile.TemporaryDirectory() as folder:
            store = SettingsStore(QSettings(
                str(Path(folder) / "batch.ini"), QSettings.Format.IniFormat
            ))
            client = ApiClient(
                ApiConfig("http://test"),
                api_key="amava_sk_test",
                transport=httpx.MockTransport(handler),
            )
            window = MainWindow(
                settings=store, api_client=client,
                auto_connect=False, checker_only=True,
            )
            values = [f"B000TEST{i:02d}" for i in range(12)]
            window.eligibility.values.setPlainText("\n".join(values))
            window.eligibility.batch_size.setValue(10)
            window.run_eligibility()

            deadline = time.monotonic() + 5
            while window.active_workers and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            self.app.processEvents()

            self.assertFalse(window.active_workers)
            self.assertEqual([len(batch) for batch in check_batches], [10, 2])
            self.assertEqual(len(saved_payloads), 2)
            self.assertEqual(saved_payloads[-1]["summary"]["total"], 12)
            self.assertEqual(window.eligibility.table.rowCount(), 12)
            self.assertEqual(window.eligibility.check_progress.value(), 12)
            window.close()


if __name__ == "__main__":
    unittest.main()
