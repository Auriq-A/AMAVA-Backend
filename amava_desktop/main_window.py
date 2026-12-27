"""AMAVA desktop main window and workflow orchestration."""
from __future__ import annotations

import copy
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QThreadPool, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .api import (
    ApiClient,
    ApiConfig,
    AuthenticationError,
    OfflineError,
    RequestCancelled,
)
from .backend import LocalBackend
from .checker_io import empty_outcome, load_product_values, merge_outcome
from .pages import (
    CalculatorPage,
    ConnectionPage,
    EligibilityPage,
    LogsPage,
    SalesPage,
    SupplierPage,
)
from .settings import SettingsStore
from .widgets import NoticeBar
from .workers import FunctionWorker, WorkerFailure


class MainWindow(QMainWindow):
    def __init__(
        self,
        *,
        settings: SettingsStore | None = None,
        api_client: ApiClient | None = None,
        auto_connect: bool = True,
        checker_only: bool = False,
    ) -> None:
        super().__init__()
        self.checker_only = checker_only
        self.settings = settings or SettingsStore()
        self.preferences = self.settings.load()
        self.api = api_client or ApiClient(
            ApiConfig(
                self.preferences.api_url,
                self.preferences.timeout_seconds,
                self.preferences.retries,
            ),
            api_key=self.settings.load_session_key(),
        )
        self.pool = QThreadPool.globalInstance()
        self.active_workers: set[FunctionWorker] = set()
        self.last_retry: Callable[[], None] | None = None
        self._backend_poll_remaining = 0

        self.setWindowTitle(
            "AMAVA Amazon Eligibility Checker"
            if checker_only else "AMAVA - Amazon Virtual Assistant"
        )
        self.setFont(QFont("Segoe UI", 10))
        self.resize(1280, 840)
        self.setMinimumSize(980, 680)
        self._build_ui()
        self._connect_actions()
        self._restore_forms()
        if checker_only and self.api.api_key:
            self.tabs.setCurrentWidget(self.eligibility)

        self.backend = LocalBackend(self.preferences.api_url, self)
        self.backend.output.connect(self._log)
        self.backend.state_changed.connect(self._backend_state)
        self.connection.set_signed_in(
            self.preferences.email if self.api.api_key else None
        )
        if auto_connect:
            QTimer.singleShot(0, lambda: self.check_health(startup=True))

    def _build_ui(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.notice = NoticeBar()
        layout.addWidget(self.notice)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

        self.connection = ConnectionPage(
            self.preferences, include_supplier=not self.checker_only
        )
        self.eligibility = EligibilityPage()
        self.calculator = CalculatorPage()
        self.supplier = SupplierPage()
        self.sales = SalesPage()
        self.logs = LogsPage()
        self.tabs.addTab(self.connection, "Connection")
        self.tabs.addTab(self.eligibility, "Gated checker")
        if not self.checker_only:
            self.tabs.addTab(self.calculator, "Profit")
            self.tabs.addTab(self.supplier, "Suppliers")
            self.tabs.addTab(self.sales, "Sales")
            self.tabs.addTab(self.logs, "Logs")

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(160)
        self.progress.hide()
        self.cancel_button = QPushButton("Cancel tasks")
        self.cancel_button.setEnabled(False)
        self.statusBar().addPermanentWidget(self.progress)
        self.statusBar().addPermanentWidget(self.cancel_button)
        self.statusBar().showMessage("Ready")
        self.setStyleSheet(STYLE)

    def _connect_actions(self) -> None:
        self.notice.retry_requested.connect(self._retry_last)
        self.cancel_button.clicked.connect(self.cancel_tasks)
        c = self.connection
        c.save_settings.clicked.connect(self.save_preferences)
        c.test_connection.clicked.connect(lambda: self.check_health(startup=False))
        c.start_backend.clicked.connect(self.start_backend)
        c.stop_backend.clicked.connect(self.backend_stop_requested)
        c.login.clicked.connect(lambda: self.authenticate("login"))
        c.register.clicked.connect(lambda: self.authenticate("register"))
        c.logout.clicked.connect(self.logout)
        c.save_amazon.clicked.connect(self.save_amazon_credentials)
        c.refresh_amazon.clicked.connect(self.refresh_connection_statuses)
        c.disconnect_amazon.clicked.connect(self.disconnect_amazon)
        if not self.checker_only:
            c.save_supplier_login.clicked.connect(self.save_supplier_login)

        e = self.eligibility
        e.run.clicked.connect(self.run_eligibility)
        e.import_file.clicked.connect(self.import_eligibility_values)
        e.retry_failed.clicked.connect(self.retry_failed_eligibility)
        e.clear_inputs.clicked.connect(e.values.clear)
        e.load_saved.clicked.connect(self.load_eligibility)
        e.export.clicked.connect(
            lambda: self._export(e.table, "amava-eligibility.csv")
        )

        p = self.calculator
        p.calculate.clicked.connect(self.calculate_profit)
        p.bulk_fba.clicked.connect(self.bulk_fba)
        p.export_bulk.clicked.connect(
            lambda: self._export(p.bulk_table, "amava-fba-bulk.csv")
        )

        s = self.supplier
        s.run.clicked.connect(self.run_supplier_scrape)
        s.load_products.clicked.connect(self.load_products)
        s.load_history.clicked.connect(self.load_scrape_history)
        s.export_products.clicked.connect(
            lambda: self._export(s.products, "amava-products.csv")
        )

        sales = self.sales
        sales.today.clicked.connect(self.load_today_sales)
        sales.metrics.clicked.connect(self.load_sales_metrics)
        sales.export_orders.clicked.connect(
            lambda: self._export(sales.orders, "amava-orders.csv")
        )

    # -- background execution -----------------------------------------
    def run_task(
        self,
        label: str,
        operation: Callable[..., Any],
        on_result: Callable[[Any], None],
        *,
        button: QPushButton | None = None,
        on_error: Callable[[WorkerFailure], None] | None = None,
        on_progress: Callable[[Any], None] | None = None,
        silent_error: bool = False,
        retry_action: Callable[[], None] | None = None,
    ) -> None:
        if button:
            button.setEnabled(False)
        worker = FunctionWorker(operation, with_progress=on_progress is not None)
        self.active_workers.add(worker)
        self._update_busy(label)

        def result(value: Any) -> None:
            self.notice.hide()
            on_result(value)
            self._log(f"✓ {label} completed")

        def error(failure: WorkerFailure) -> None:
            self._log(f"✗ {label}: {failure.message}\n{failure.traceback}")
            if on_error:
                on_error(failure)
            elif not silent_error:
                self._show_failure(failure, retry_action)

        def finished() -> None:
            self.active_workers.discard(worker)
            if button:
                button.setEnabled(True)
            self._update_busy()

        worker.signals.result.connect(result)
        if on_progress:
            worker.signals.progress.connect(on_progress)
        worker.signals.error.connect(error)
        worker.signals.finished.connect(finished)
        self.pool.start(worker)
        self._log(f"→ {label}")

    def cancel_tasks(self) -> None:
        for worker in tuple(self.active_workers):
            worker.cancel()
        self.statusBar().showMessage("Cancelling active tasks …")

    def _update_busy(self, label: str = "") -> None:
        busy = bool(self.active_workers)
        self.progress.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        if label:
            self.statusBar().showMessage(label)
        elif not busy:
            self.statusBar().showMessage("Ready")

    def _show_failure(
        self,
        failure: WorkerFailure,
        retry_action: Callable[[], None] | None,
    ) -> None:
        exception = failure.exception
        if isinstance(exception, RequestCancelled):
            self.notice.show_message("Operation cancelled.", level="info", retry=False)
            return
        if isinstance(exception, AuthenticationError):
            self.api.api_key = ""
            self.settings.clear_session()
            self.connection.set_signed_in(None)
        title = getattr(exception, "title", "Request failed")
        self.last_retry = retry_action
        self.notice.show_message(
            f"{title}: {failure.message}",
            level="error",
            retry=retry_action is not None,
        )

    def _retry_last(self) -> None:
        if self.last_retry:
            action = self.last_retry
            self.notice.hide()
            action()

    # -- startup / server ---------------------------------------------
    def check_health(self, *, startup: bool) -> None:
        def failed(failure: WorkerFailure) -> None:
            if startup and isinstance(failure.exception, OfflineError):
                if self.preferences.auto_start_backend and self.start_backend():
                    self._backend_poll_remaining = 20
                    QTimer.singleShot(750, self._poll_backend)
                    return
            self.connection.server_status.setText("Offline")
            if not startup:
                self._show_failure(failure, lambda: self.check_health(startup=False))

        self.run_task(
            "Checking AMAVA service",
            lambda cancel: self.api.health(cancel_event=cancel),
            self._health_ok,
            button=self.connection.test_connection if not startup else None,
            on_error=failed,
            silent_error=startup,
            retry_action=lambda: self.check_health(startup=False),
        )

    def _poll_backend(self) -> None:
        if self._backend_poll_remaining <= 0:
            self.connection.server_status.setText("Failed to start")
            self.notice.show_message(
                "The local AMAVA backend did not become ready. See Logs for details.",
                retry=True,
            )
            self.last_retry = lambda: self.check_health(startup=True)
            return
        self._backend_poll_remaining -= 1

        def failed(_failure: WorkerFailure) -> None:
            QTimer.singleShot(750, self._poll_backend)

        self.run_task(
            "Waiting for local backend",
            lambda cancel: self.api.health(cancel_event=cancel, timeout=2),
            self._health_ok,
            on_error=failed,
            silent_error=True,
        )

    def _health_ok(self, _data: Any) -> None:
        self._backend_poll_remaining = 0
        self.connection.server_status.setText("Connected")
        if self.api.api_key:
            self.verify_session()

    def start_backend(self) -> bool:
        started = self.backend.start()
        if started:
            self.connection.server_status.setText("Starting …")
        return started

    def backend_stop_requested(self) -> None:
        self.backend.stop()

    def _backend_state(self, state: str) -> None:
        if state == "stopped":
            self.connection.server_status.setText("Stopped")

    # -- settings and auth --------------------------------------------
    def save_preferences(self) -> None:
        preferences = self.connection.preferences()
        if not preferences.api_url.startswith(("http://", "https://")):
            self.notice.show_message("API URL must start with http:// or https://", retry=False)
            return
        self.preferences = preferences
        self.settings.save_preferences(preferences)
        self.api.configure(ApiConfig(
            preferences.api_url, preferences.timeout_seconds, preferences.retries
        ))
        self.backend.set_api_url(preferences.api_url)
        self.notice.show_message("Settings saved.", level="success", retry=False)
        self.check_health(startup=False)

    def authenticate(self, action: str) -> None:
        email = self.connection.email.text().strip()
        password = self.connection.password.text()
        if not email or not password:
            self.notice.show_message("Email and password are required.", retry=False)
            return
        button = self.connection.login if action == "login" else self.connection.register
        retry = lambda: self.authenticate(action)
        self.run_task(
            "Signing in" if action == "login" else "Creating account",
            lambda cancel: self.api.request(
                "POST", f"/api/auth/{action}", json={"email": email, "password": password},
                retry=False, cancel_event=cancel,
            ),
            lambda data: self._authenticated(data, email),
            button=button,
            retry_action=retry,
        )

    def _authenticated(self, data: dict[str, Any], email: str) -> None:
        api_key = str(data.get("api_key") or "")
        if not api_key:
            self.notice.show_message(
                "Sign-in succeeded, but the server did not return an API key.",
                level="error",
                retry=False,
            )
            return
        self.api.api_key = api_key
        self.settings.save_session(
            api_key, email, remember=self.connection.remember.isChecked()
        )
        self.preferences.email = email
        self.connection.password.clear()
        self.connection.set_signed_in(email)
        self.refresh_connection_statuses()

    def verify_session(self) -> None:
        def invalid(_failure: WorkerFailure) -> None:
            self.logout(show_message=False)

        def restored(data: dict[str, Any]) -> None:
            self.connection.set_signed_in(data.get("email"))
            self.refresh_connection_statuses()
        self.run_task(
            "Restoring session",
            lambda cancel: self.api.request("GET", "/api/auth/me", cancel_event=cancel),
            restored,
            on_error=invalid,
            silent_error=True,
        )

    def logout(self, *, show_message: bool = True) -> None:
        self.api.api_key = ""
        self.settings.clear_session()
        self.connection.set_signed_in(None)
        if show_message:
            self.notice.show_message("Signed out on this computer.", level="info", retry=False)

    def require_auth(self) -> bool:
        if self.api.api_key:
            return True
        self.tabs.setCurrentWidget(self.connection)
        self.notice.show_message(
            "Sign in before using account, Amazon, supplier, or sales features.",
            level="info",
            retry=False,
        )
        return False

    # -- credential operations ---------------------------------------
    def save_amazon_credentials(self) -> None:
        if not self.require_auth():
            return
        c = self.connection
        payload = {
            "client_id": c.client_id.text().strip(),
            "client_secret": c.client_secret.text(),
            "refresh_token": c.refresh_token.text(),
            "seller_id": c.seller_id.text().strip() or None,
            "marketplace": c.marketplace.currentText(),
        }
        if not all(payload[key] for key in ("client_id", "client_secret", "refresh_token")):
            self.notice.show_message(
                "Client ID, client secret, and refresh token are required.", retry=False
            )
            return
        self.run_task(
            "Saving Amazon credentials",
            lambda cancel: self.api.request(
                "POST", "/api/credentials/spapi", json=payload,
                retry=True, cancel_event=cancel,
            ),
            self._amazon_saved,
            button=c.save_amazon,
            retry_action=self.save_amazon_credentials,
        )

    def _amazon_saved(self, data: dict[str, Any]) -> None:
        self.connection.client_secret.clear()
        self.connection.refresh_token.clear()
        self.connection.amazon_status.setText(data.get("message", "Connected"))
        self.refresh_amazon_status()

    def refresh_connection_statuses(self) -> None:
        if not self.require_auth():
            return
        self.refresh_amazon_status()
        if self.checker_only:
            return
        self.run_task(
            "Loading supplier connections",
            lambda cancel: self.api.request(
                "GET", "/api/credentials/suppliers", cancel_event=cancel
            ),
            lambda data: self.connection.supplier_connection_status.setText(
                ", ".join(
                    f"{name}: {'connected' if connected else 'not connected'}"
                    for name, connected in (data.get("connected") or {}).items()
                ) or "No suppliers connected"
            ),
            silent_error=True,
        )

    def refresh_amazon_status(self) -> None:
        if not self.require_auth():
            return
        self.run_task(
            "Loading Amazon connection status",
            lambda cancel: self.api.request(
                "GET", "/api/credentials/spapi", cancel_event=cancel
            ),
            self._show_amazon_status,
            button=self.connection.refresh_amazon,
            retry_action=self.refresh_amazon_status,
        )

    def _show_amazon_status(self, data: dict[str, Any]) -> None:
        connected = bool(data.get("connected"))
        self.connection.amazon_status.setText(
            f"Connected · Seller {data.get('seller_id') or 'missing'} · "
            f"Marketplace {data.get('marketplace', 'US')}"
            if connected else "Not connected"
        )
        seller_id = data.get("seller_id")
        if seller_id:
            self.connection.seller_id.setText(str(seller_id))
        marketplace = str(data.get("marketplace") or "US")
        index = self.connection.marketplace.findText(marketplace)
        if index >= 0:
            self.connection.marketplace.setCurrentIndex(index)

    def disconnect_amazon(self) -> None:
        if not self.require_auth():
            return
        answer = QMessageBox.question(
            self, "Disconnect Amazon", "Remove the saved Amazon SP-API credentials?"
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.run_task(
            "Disconnecting Amazon",
            lambda cancel: self.api.request(
                "DELETE", "/api/credentials/spapi", retry=True, cancel_event=cancel
            ),
            lambda _data: self.connection.amazon_status.setText("Not connected"),
            button=self.connection.disconnect_amazon,
            retry_action=self.disconnect_amazon,
        )

    def save_supplier_login(self) -> None:
        if not self.require_auth():
            return
        c = self.connection
        payload = {
            "supplier": c.credential_supplier.currentText(),
            "username": c.supplier_username.text().strip(),
            "password": c.supplier_password.text(),
        }
        self.run_task(
            "Saving supplier login",
            lambda cancel: self.api.request(
                "POST", "/api/credentials/supplier", json=payload,
                retry=True, cancel_event=cancel,
            ),
            self._supplier_login_saved,
            button=c.save_supplier_login,
            retry_action=self.save_supplier_login,
        )

    def _supplier_login_saved(self, data: dict[str, Any]) -> None:
        self.connection.supplier_password.clear()
        self.connection.supplier_connection_status.setText(data.get("message", "Saved"))

    # -- eligibility --------------------------------------------------
    def run_eligibility(self) -> None:
        if not self.require_auth():
            return
        payload = self.eligibility.request_payload()
        if not payload["values"]:
            self.notice.show_message("Enter at least one product value.", retry=False)
            return
        self._save_forms()
        values = list(payload["values"])
        batch_size = self.eligibility.batch_size.value()
        self.eligibility.set_running(len(values))

        def check_batches(
            cancel: threading.Event,
            report: Callable[[Any], None],
        ) -> dict[str, Any]:
            combined = empty_outcome(unit=payload["unit"])
            for offset in range(0, len(values), batch_size):
                if cancel.is_set():
                    raise RequestCancelled("The eligibility check was cancelled.")
                batch = values[offset:offset + batch_size]
                batch_payload = {**payload, "values": batch}
                outcome = self.api.request(
                    "POST",
                    "/check-products",
                    json=batch_payload,
                    retry=False,
                    cancel_event=cancel,
                    timeout=max(120, len(batch) * 15),
                )
                merge_outcome(combined, outcome)
                # Save the aggregate after every completed batch. Do not let a
                # just-clicked cancel discard the batch that Amazon completed.
                self.api.request(
                    "POST", "/checkeddata", json=combined, retry=True, timeout=30
                )
                processed = min(offset + len(batch), len(values))
                report({
                    "processed": processed,
                    "total": len(values),
                    "payload": copy.deepcopy(combined),
                })
            return combined

        def failed(failure: WorkerFailure) -> None:
            self.eligibility.set_failed()
            self._show_failure(failure, self.run_eligibility)

        self.run_task(
            "Checking Amazon listing eligibility",
            check_batches,
            self.eligibility.show_results,
            button=self.eligibility.run,
            on_error=failed,
            on_progress=self.eligibility.show_progress,
            retry_action=self.run_eligibility,
        )

    def import_eligibility_values(self) -> None:
        selected, _filter = QFileDialog.getOpenFileName(
            self,
            "Import product identifiers",
            "",
            "Product lists (*.txt *.csv *.json);;All files (*)",
        )
        if not selected:
            return
        try:
            values = load_product_values(Path(selected))
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
            self.notice.show_message(f"Could not import product list: {exc}", retry=False)
            return
        if not values:
            self.notice.show_message(
                "The selected file did not contain recognizable product values.",
                retry=False,
            )
            return
        total = self.eligibility.add_values(values)
        self.notice.show_message(
            f"Imported {len(values)} values; {total} unique products are ready.",
            level="success",
            retry=False,
        )

    def retry_failed_eligibility(self) -> None:
        if self.eligibility.use_failed_values():
            self.run_eligibility()

    def load_eligibility(self) -> None:
        if not self.require_auth():
            return
        self.run_task(
            "Loading saved eligibility results",
            lambda cancel: self.api.request("GET", "/checkeddata", cancel_event=cancel),
            lambda data: self.eligibility.show_results(data.get("checked_data") or data),
            button=self.eligibility.load_saved,
            retry_action=self.load_eligibility,
        )

    # -- profit -------------------------------------------------------
    def calculate_profit(self) -> None:
        if not self.require_auth():
            return
        try:
            payload = self.calculator.payload()
        except ValueError:
            self.notice.show_message("Selling price must be a valid number.", retry=False)
            return
        if len(payload["asin"]) != 10:
            self.notice.show_message("Enter a valid 10-character ASIN.", retry=False)
            return
        endpoint = (
            "/fba-profit-calculator"
            if self.calculator.fulfillment.currentText() == "FBA"
            else "/fbm-profit-calculator"
        )
        self._save_forms()
        self.run_task(
            f"Calculating {self.calculator.fulfillment.currentText()} profit",
            lambda cancel: self.api.request(
                "POST", endpoint, json=payload, retry=True, cancel_event=cancel, timeout=90
            ),
            self.calculator.show_result,
            button=self.calculator.calculate,
            retry_action=self.calculate_profit,
        )

    def bulk_fba(self) -> None:
        if not self.require_auth():
            return
        self.run_task(
            "Calculating all stored FBA products",
            lambda cancel: self.api.request(
                "POST", "/revcalall", json={}, retry=False,
                cancel_event=cancel, timeout=3600,
            ),
            self.calculator.show_bulk,
            button=self.calculator.bulk_fba,
            retry_action=self.bulk_fba,
        )

    # -- supplier workflows -----------------------------------------
    def run_supplier_scrape(self) -> None:
        if not self.require_auth():
            return
        payload = self.supplier.payload()
        self._save_forms()
        self.run_task(
            f"Scraping {payload['supplier']}",
            lambda cancel: self.api.request(
                "POST", "/api/supplier-scrape", json=payload, retry=False,
                cancel_event=cancel, timeout=3600,
            ),
            self._scrape_finished,
            button=self.supplier.run,
            retry_action=self.run_supplier_scrape,
        )

    def _scrape_finished(self, data: dict[str, Any]) -> None:
        products = data.get("products") or []
        self.supplier.products.set_rows(products)
        self.supplier.summary.setText(
            f"Run {data.get('run_id')} · {data.get('product_count', len(products))} products · "
            f"{data.get('pages_scraped', 0)} pages · {data.get('transport', '')}"
        )
        self.load_scrape_history()

    def load_products(self) -> None:
        if not self.require_auth():
            return
        supplier = self.supplier.supplier.currentText()
        self.run_task(
            "Loading saved supplier products",
            lambda cancel: self.api.request(
                "GET", "/api/products", params={"supplier": supplier, "limit": 1000},
                cancel_event=cancel,
            ),
            lambda data: self._show_products(data.get("products") or []),
            button=self.supplier.load_products,
            retry_action=self.load_products,
        )

    def _show_products(self, products: list[dict[str, Any]]) -> None:
        self.supplier.products.set_rows(products)
        self.supplier.summary.setText(f"{len(products)} saved products")

    def load_scrape_history(self) -> None:
        if not self.require_auth():
            return
        self.run_task(
            "Loading scrape history",
            lambda cancel: self.api.request(
                "GET", "/api/scrape-runs", params={"limit": 100}, cancel_event=cancel
            ),
            lambda data: self.supplier.history.set_rows(data.get("runs") or []),
            button=self.supplier.load_history,
            retry_action=self.load_scrape_history,
        )

    # -- sales --------------------------------------------------------
    def load_today_sales(self) -> None:
        if not self.require_auth():
            return
        self.run_task(
            "Loading today's Amazon orders",
            lambda cancel: self.api.request("GET", "/todays-sales", cancel_event=cancel),
            lambda data: self.sales.orders.set_rows(data.get("sales_data") or []),
            button=self.sales.today,
            retry_action=self.load_today_sales,
        )

    def load_sales_metrics(self) -> None:
        if not self.require_auth():
            return
        params = self.sales.date_params()
        self.run_task(
            "Loading Amazon sales metrics",
            lambda cancel: self.api.request(
                "GET", "/sales-metrics", params=params, cancel_event=cancel
            ),
            lambda data: self.sales.metrics_output.setPlainText(
                json.dumps(data.get("data", data), indent=2, ensure_ascii=False)
            ),
            button=self.sales.metrics,
            retry_action=self.load_sales_metrics,
        )

    # -- persistence / utility ---------------------------------------
    def _save_forms(self) -> None:
        self.settings.save_json("forms/eligibility", {
            "values": self.eligibility.values.toPlainText(),
            "unit": self.eligibility.unit.currentText(),
            "condition": self.eligibility.condition.currentText(),
            "batch_size": self.eligibility.batch_size.value(),
        })
        self.settings.save_json("forms/calculator", {
            "fulfillment": self.calculator.fulfillment.currentText(),
            "asin": self.calculator.asin.text(),
            "cost": self.calculator.cost.value(),
            "price": self.calculator.price.text(),
            "customer_shipping": self.calculator.customer_shipping.value(),
            "shipping_cost": self.calculator.shipping_cost.value(),
            "other_costs": self.calculator.other_costs.value(),
            "currency": self.calculator.currency.currentText(),
        })
        self.settings.save_json("forms/supplier", self.supplier.payload())

    def _restore_forms(self) -> None:
        e = self.settings.load_json("forms/eligibility", {})
        self.eligibility.values.setPlainText(str(e.get("values", "")))
        saved_unit = e.get("unit")
        if saved_unit == "search_key":
            saved_unit = "Auto detect"
        elif isinstance(saved_unit, str):
            saved_unit = saved_unit.title()
        self._select(self.eligibility.unit, saved_unit)
        self._select(self.eligibility.condition, e.get("condition"))
        try:
            batch_size = int(e.get("batch_size", 10))
        except (TypeError, ValueError):
            batch_size = 10
        self.eligibility.batch_size.setValue(batch_size)

        p = self.settings.load_json("forms/calculator", {})
        self._select(self.calculator.fulfillment, p.get("fulfillment"))
        self.calculator.asin.setText(str(p.get("asin", "")))
        self.calculator.cost.setValue(float(p.get("cost", 0) or 0))
        self.calculator.price.setText(str(p.get("price", "")))
        self.calculator.customer_shipping.setValue(float(p.get("customer_shipping", 0) or 0))
        self.calculator.shipping_cost.setValue(float(p.get("shipping_cost", 0) or 0))
        self.calculator.other_costs.setValue(float(p.get("other_costs", 0) or 0))
        self._select(self.calculator.currency, p.get("currency"))

        s = self.settings.load_json("forms/supplier", {})
        self._select(self.supplier.supplier, s.get("supplier"))
        self.supplier.start_url.setText(str(s.get("start_url") or ""))
        self.supplier.max_pages.setValue(int(s.get("max_pages", 1) or 1))
        self.supplier.enrich.setChecked(bool(s.get("enrich", False)))
        self.supplier.max_enrich.setValue(int(s.get("max_enrich", 10) or 10))

    @staticmethod
    def _select(combo: Any, value: Any) -> None:
        if value is None:
            return
        index = combo.findText(str(value))
        if index >= 0:
            combo.setCurrentIndex(index)
        elif combo.isEditable():
            combo.setEditText(str(value))

    def _export(self, table: Any, suggested: str) -> None:
        if not table.rows_data:
            self.notice.show_message("There is no data to export.", retry=False)
            return
        try:
            path = table.export_csv(self, suggested)
        except OSError as exc:
            self.notice.show_message(f"Could not save CSV: {exc}", retry=False)
            return
        if path:
            self.notice.show_message(f"Saved {path}", level="success", retry=False)

    def _log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.logs.append(f"[{stamp}] {message}")

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        self._save_forms()
        self.cancel_tasks()
        self.backend.stop()
        event.accept()


STYLE = """
QMainWindow, QWidget { background: #10151d; color: #e7edf5; font-family: "Segoe UI"; font-size: 13px; }
QTabWidget::pane { border: 0; }
QTabBar::tab { background: #151c26; color: #9facc0; padding: 13px 20px; }
QTabBar::tab:selected { background: #1d2735; color: #ffffff; border-bottom: 2px solid #5ea1ff; }
QFrame#card { background: #17202b; border: 1px solid #273445; border-radius: 10px; }
QLabel#pageTitle { font-size: 25px; font-weight: 700; margin-bottom: 4px; }
QLabel#cardTitle { font-size: 17px; font-weight: 650; }
QLabel#muted { color: #9facc0; }
QLabel#metricText { font-size: 16px; font-weight: 600; color: #d9e8ff; }
QLabel#statusPill { background: #222e3d; padding: 8px 10px; border-radius: 5px; }
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {
    background: #0d131b; border: 1px solid #344258; border-radius: 5px; padding: 7px;
    selection-background-color: #376ca8;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QDateEdit:focus { border-color: #5ea1ff; }
QPushButton { background: #2b6cb0; border: 0; border-radius: 5px; padding: 8px 13px; font-weight: 600; }
QPushButton:hover { background: #347bc5; }
QPushButton:disabled { background: #28313e; color: #78869a; }
QTableWidget { background: #0f161f; alternate-background-color: #141d28; border: 1px solid #2a384b; gridline-color: #273445; }
QHeaderView::section { background: #202b39; color: #dce6f3; border: 0; padding: 8px; font-weight: 600; }
QFrame#notice { border: 0; padding: 3px; background: #553038; }
QFrame#notice[level="success"] { background: #174333; }
QFrame#notice[level="info"] { background: #233d5d; }
QScrollBar:vertical { background: #10151d; width: 12px; }
QScrollBar::handle:vertical { background: #39495e; min-height: 24px; border-radius: 5px; }
QStatusBar { background: #111821; color: #aab7c8; }
"""
