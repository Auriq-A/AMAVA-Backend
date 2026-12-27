"""Desktop pages. They contain presentation state; MainWindow owns I/O."""
from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .settings import DesktopPreferences
from .widgets import Card, DataTable


class ScrollPage(QScrollArea):
    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.content = QWidget()
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(24, 24, 24, 24)
        self.body.setSpacing(18)
        self.setWidget(self.content)

    def finish(self) -> None:
        self.body.addStretch(1)


def _password_edit(placeholder: str = "") -> QLineEdit:
    edit = QLineEdit()
    edit.setEchoMode(QLineEdit.EchoMode.Password)
    edit.setPlaceholderText(placeholder)
    return edit


class ConnectionPage(ScrollPage):
    def __init__(
        self,
        preferences: DesktopPreferences,
        *,
        include_supplier: bool = True,
    ) -> None:
        super().__init__()
        title = QLabel("Connection & accounts")
        title.setObjectName("pageTitle")
        self.body.addWidget(title)

        server = Card(
            "AMAVA service",
            "The desktop can connect to a remote API or manage a local API process.",
        )
        form = QGridLayout()
        self.api_url = QLineEdit(preferences.api_url)
        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(3, 600)
        self.timeout.setValue(preferences.timeout_seconds)
        self.timeout.setSuffix(" seconds")
        self.retries = QSpinBox()
        self.retries.setRange(0, 5)
        self.retries.setValue(preferences.retries)
        self.auto_start = QCheckBox("Start local backend when unavailable")
        self.auto_start.setChecked(preferences.auto_start_backend)
        form.addWidget(QLabel("API URL"), 0, 0)
        form.addWidget(self.api_url, 0, 1, 1, 3)
        form.addWidget(QLabel("Timeout"), 1, 0)
        form.addWidget(self.timeout, 1, 1)
        form.addWidget(QLabel("Retries"), 1, 2)
        form.addWidget(self.retries, 1, 3)
        form.addWidget(self.auto_start, 2, 0, 1, 4)
        server.layout.addLayout(form)
        controls = QHBoxLayout()
        self.save_settings = QPushButton("Save settings")
        self.test_connection = QPushButton("Check connection")
        self.start_backend = QPushButton("Start local backend")
        self.stop_backend = QPushButton("Stop local backend")
        for button in (
            self.save_settings, self.test_connection,
            self.start_backend, self.stop_backend,
        ):
            controls.addWidget(button)
        controls.addStretch(1)
        server.layout.addLayout(controls)
        self.server_status = QLabel("Not checked")
        self.server_status.setObjectName("statusPill")
        server.layout.addWidget(self.server_status)
        self.body.addWidget(server)

        account = Card("AMAVA account", "Sign in to keep every user's data isolated.")
        account_form = QFormLayout()
        self.email = QLineEdit(preferences.email)
        self.email.setPlaceholderText("you@example.com")
        self.password = _password_edit("At least 6 characters")
        self.remember = QCheckBox("Remember this session on this computer")
        self.remember.setChecked(preferences.remember_session)
        account_form.addRow("Email", self.email)
        account_form.addRow("Password", self.password)
        account_form.addRow("", self.remember)
        account.layout.addLayout(account_form)
        account_buttons = QHBoxLayout()
        self.login = QPushButton("Sign in")
        self.register = QPushButton("Create account")
        self.logout = QPushButton("Sign out")
        account_buttons.addWidget(self.login)
        account_buttons.addWidget(self.register)
        account_buttons.addWidget(self.logout)
        account_buttons.addStretch(1)
        account.layout.addLayout(account_buttons)
        self.account_status = QLabel("Not signed in")
        account.layout.addWidget(self.account_status)
        self.body.addWidget(account)

        amazon = Card(
            "Amazon Selling Partner API",
            "Secrets are sent to the local backend and encrypted in its credential vault.",
        )
        amazon_form = QFormLayout()
        self.client_id = QLineEdit()
        self.client_secret = _password_edit()
        self.refresh_token = _password_edit()
        self.seller_id = QLineEdit()
        self.marketplace = QComboBox()
        self.marketplace.addItems([
            "US", "CA", "MX", "BR", "UK", "DE", "FR", "IT", "ES", "NL",
            "SE", "PL", "BE", "TR", "AE", "SA", "EG", "IN", "JP", "AU", "SG",
        ])
        amazon_form.addRow("LWA client ID", self.client_id)
        amazon_form.addRow("LWA client secret", self.client_secret)
        amazon_form.addRow("Refresh token", self.refresh_token)
        amazon_form.addRow("Seller ID", self.seller_id)
        amazon_form.addRow("Marketplace", self.marketplace)
        amazon.layout.addLayout(amazon_form)
        amazon_buttons = QHBoxLayout()
        self.save_amazon = QPushButton("Save Amazon credentials")
        self.refresh_amazon = QPushButton("Refresh status")
        self.disconnect_amazon = QPushButton("Disconnect Amazon")
        amazon_buttons.addWidget(self.save_amazon)
        amazon_buttons.addWidget(self.refresh_amazon)
        amazon_buttons.addWidget(self.disconnect_amazon)
        amazon_buttons.addStretch(1)
        amazon.layout.addLayout(amazon_buttons)
        self.amazon_status = QLabel("Not checked")
        amazon.layout.addWidget(self.amazon_status)
        self.body.addWidget(amazon)

        supplier = Card("Supplier login", "Save or replace a supplier account.")
        supplier_form = QFormLayout()
        self.credential_supplier = QComboBox()
        self.credential_supplier.addItems(["avasam", "888lots", "frontier"])
        self.supplier_username = QLineEdit()
        self.supplier_password = _password_edit()
        supplier_form.addRow("Supplier", self.credential_supplier)
        supplier_form.addRow("Username / email", self.supplier_username)
        supplier_form.addRow("Password", self.supplier_password)
        supplier.layout.addLayout(supplier_form)
        self.save_supplier_login = QPushButton("Save supplier login")
        self.supplier_connection_status = QLabel("Not checked")
        supplier.layout.addWidget(self.save_supplier_login)
        supplier.layout.addWidget(self.supplier_connection_status)
        if include_supplier:
            self.body.addWidget(supplier)
        self.finish()

    def preferences(self) -> DesktopPreferences:
        return DesktopPreferences(
            api_url=self.api_url.text().strip().rstrip("/"),
            timeout_seconds=self.timeout.value(),
            retries=self.retries.value(),
            auto_start_backend=self.auto_start.isChecked(),
            remember_session=self.remember.isChecked(),
            email=self.email.text().strip(),
        )

    def set_signed_in(self, email: str | None) -> None:
        signed_in = bool(email)
        self.account_status.setText(f"Signed in as {email}" if email else "Not signed in")
        self.logout.setEnabled(signed_in)
        self.login.setEnabled(not signed_in)
        self.register.setEnabled(not signed_in)


class EligibilityPage(ScrollPage):
    def __init__(self) -> None:
        super().__init__()
        self.all_rows: list[dict[str, Any]] = []
        self.failed_values: list[str] = []
        title = QLabel("Amazon gated / ungated checker")
        title.setObjectName("pageTitle")
        self.body.addWidget(title)
        card = Card(
            "Products to check",
            "Enter or import one ASIN, UPC, EAN, GTIN, ISBN, or product title per line. "
            "Duplicates are removed and item-level failures do not stop the batch.",
        )
        self.values = QPlainTextEdit()
        self.values.setPlaceholderText("012345678905\nB000TEST01\nProduct title")
        self.values.setMinimumHeight(180)
        self.values.textChanged.connect(self._update_input_summary)
        card.layout.addWidget(self.values)
        self.input_summary = QLabel("0 products")
        self.input_summary.setObjectName("muted")
        card.layout.addWidget(self.input_summary)
        options = QHBoxLayout()
        self.unit = QComboBox()
        self.unit.addItems(["Auto detect", "ASIN", "UPC", "EAN", "GTIN", "ISBN", "Title"])
        self.condition = QComboBox()
        self.condition.addItems(["new_new", "used_like_new", "used_very_good", "used_good"])
        self.batch_size = QSpinBox()
        self.batch_size.setRange(1, 50)
        self.batch_size.setValue(10)
        self.batch_size.setToolTip(
            "Smaller batches make cancellation and partial saving more responsive."
        )
        options.addWidget(QLabel("Input type"))
        options.addWidget(self.unit)
        options.addWidget(QLabel("Condition"))
        options.addWidget(self.condition)
        options.addWidget(QLabel("Batch size"))
        options.addWidget(self.batch_size)
        options.addStretch(1)
        card.layout.addLayout(options)
        buttons = QHBoxLayout()
        self.run = QPushButton("Check products")
        self.import_file = QPushButton("Import TXT / CSV / JSON")
        self.retry_failed = QPushButton("Retry failed")
        self.retry_failed.setEnabled(False)
        self.clear_inputs = QPushButton("Clear input")
        self.load_saved = QPushButton("Load last server results")
        buttons.addWidget(self.run)
        buttons.addWidget(self.import_file)
        buttons.addWidget(self.retry_failed)
        buttons.addWidget(self.clear_inputs)
        buttons.addStretch(1)
        card.layout.addLayout(buttons)
        saved_buttons = QHBoxLayout()
        saved_buttons.addWidget(self.load_saved)
        saved_buttons.addStretch(1)
        card.layout.addLayout(saved_buttons)
        self.body.addWidget(card)

        results = Card("Results")
        self.summary = QLabel("No results yet")
        results.layout.addWidget(self.summary)
        self.check_progress = QProgressBar()
        self.check_progress.setTextVisible(True)
        self.check_progress.hide()
        results.layout.addWidget(self.check_progress)
        filters = QHBoxLayout()
        self.result_filter = QComboBox()
        self.result_filter.addItems(
            ["All results", "Ungated", "Gated", "Failed / skipped"]
        )
        self.result_search = QLineEdit()
        self.result_search.setPlaceholderText(
            "Filter by input, ASIN, status, or reason"
        )
        self.export = QPushButton("Export visible CSV")
        self.clear_results = QPushButton("Clear results")
        filters.addWidget(QLabel("Show"))
        filters.addWidget(self.result_filter)
        filters.addWidget(self.result_search, 1)
        results.layout.addLayout(filters)
        result_actions = QHBoxLayout()
        result_actions.addWidget(self.export)
        result_actions.addWidget(self.clear_results)
        result_actions.addStretch(1)
        results.layout.addLayout(result_actions)
        self.table = DataTable([
            ("input", "Input"), ("productASIN", "ASIN"),
            ("input_type", "Detected as"),
            ("eligibility", "Eligibility"), ("approval_required", "Approval needed"),
            ("reason_codes", "Reason codes"),
            ("status", "Status"),
        ])
        self.table.setMinimumHeight(360)
        results.layout.addWidget(self.table)
        self.body.addWidget(results)
        self.result_filter.currentTextChanged.connect(self._apply_result_filter)
        self.result_search.textChanged.connect(self._apply_result_filter)
        self.clear_results.clicked.connect(self.reset_results)
        self._update_input_summary()
        self.finish()

    def input_values(self) -> list[str]:
        return list(dict.fromkeys(
            line.strip() for line in self.values.toPlainText().splitlines() if line.strip()
        ))

    def request_payload(self) -> dict[str, Any]:
        unit = self.unit.currentText()
        return {
            "values": self.input_values(),
            "unit": "search_key" if unit == "Auto detect" else unit.lower(),
            "condition_type": self.condition.currentText(),
        }

    def add_values(self, values: list[str]) -> int:
        merged = list(dict.fromkeys([*self.input_values(), *values]))
        self.values.setPlainText("\n".join(merged))
        return len(merged)

    def use_failed_values(self) -> bool:
        if not self.failed_values:
            return False
        self.values.setPlainText("\n".join(self.failed_values))
        return True

    def set_running(self, total: int) -> None:
        self.run.setText("Checking...")
        self.check_progress.setRange(0, max(1, total))
        self.check_progress.setValue(0)
        self.check_progress.setFormat(f"0 / {total} checked")
        self.check_progress.show()

    def show_progress(self, update: dict[str, Any]) -> None:
        processed = int(update.get("processed", 0))
        total = int(update.get("total", 0))
        self.check_progress.setRange(0, max(1, total))
        self.check_progress.setValue(processed)
        self.check_progress.setFormat(f"{processed} / {total} checked and saved")
        payload = update.get("payload")
        if isinstance(payload, dict):
            self.show_results(payload, final=False)

    def set_failed(self) -> None:
        self.run.setText("Check products")
        if self.check_progress.isVisible():
            self.check_progress.setFormat("Stopped - completed batches remain saved")

    def show_results(self, payload: dict[str, Any], *, final: bool = True) -> None:
        rows: list[dict[str, Any]] = []
        for source, items in (payload.get("results") or {}).items():
            for item in items or []:
                if isinstance(item, dict):
                    row = {"input": source, **item}
                    row["reason_codes"] = ", ".join(item.get("reason_codes") or [])
                    rows.append(row)
        for item in payload.get("skipped") or []:
            rows.append({
                "input": item.get("productUPC", ""), "productASIN": "",
                "input_type": "", "eligibility": "skipped",
                "approval_required": False, "reason_codes": "",
                "status": item.get("reason", "Skipped"),
            })
        self.all_rows = rows
        self.failed_values = list(dict.fromkeys(
            str(row.get("input", "")) for row in rows
            if row.get("eligibility") == "skipped" and row.get("input")
        ))
        self.retry_failed.setEnabled(bool(self.failed_values))
        self._apply_result_filter()
        summary = payload.get("summary") or {}
        if not summary:
            summary = {
                "checked": sum(
                    row.get("eligibility") in {"ungated", "gated"} for row in rows
                ),
                "ungated": sum(row.get("eligibility") == "ungated" for row in rows),
                "gated": sum(row.get("eligibility") == "gated" for row in rows),
                "skipped": sum(row.get("eligibility") == "skipped" for row in rows),
                "errors": 0,
            }
        self.summary.setText(
            f"Checked {summary.get('checked', len(rows))} | "
            f"Ungated {summary.get('ungated', 0)} | Gated {summary.get('gated', 0)} | "
            f"Skipped {summary.get('skipped', 0)} | Errors {summary.get('errors', 0)}"
        )
        if final:
            total = int(summary.get("total", len(rows)))
            self.check_progress.setRange(0, max(1, total))
            self.check_progress.setValue(total)
            self.check_progress.setFormat(f"Completed - {total} products processed")
            self.check_progress.show()
            self.run.setText("Check products")

    def reset_results(self) -> None:
        self.all_rows = []
        self.failed_values = []
        self.table.set_rows([])
        self.summary.setText("No results yet")
        self.check_progress.hide()
        self.retry_failed.setEnabled(False)

    def _apply_result_filter(self) -> None:
        selected = self.result_filter.currentText()
        needle = self.result_search.text().strip().lower()
        rows = self.all_rows
        if selected == "Ungated":
            rows = [row for row in rows if row.get("eligibility") == "ungated"]
        elif selected == "Gated":
            rows = [row for row in rows if row.get("eligibility") == "gated"]
        elif selected == "Failed / skipped":
            rows = [row for row in rows if row.get("eligibility") == "skipped"]
        if needle:
            rows = [
                row for row in rows
                if needle in " ".join(map(str, row.values())).lower()
            ]
        self.table.set_rows(rows)

    def _update_input_summary(self) -> None:
        values = self.input_values()
        asins = sum(
            len(value) == 10
            and value.isalnum()
            and any(character.isalpha() for character in value)
            for value in values
        )
        barcodes = sum(
            value.isdigit() and 8 <= len(value) <= 14 for value in values
        )
        titles = len(values) - asins - barcodes
        self.input_summary.setText(
            f"{len(values)} unique products | {asins} ASIN-like | "
            f"{barcodes} barcode-like | {titles} title-like"
        )


class CalculatorPage(ScrollPage):
    def __init__(self) -> None:
        super().__init__()
        title = QLabel("Profit calculators")
        title.setObjectName("pageTitle")
        self.body.addWidget(title)
        card = Card(
            "Single-product calculation",
            "Leave price empty to use the lowest offer for the selected fulfillment channel.",
        )
        form = QGridLayout()
        self.fulfillment = QComboBox()
        self.fulfillment.addItems(["FBA", "FBM"])
        self.asin = QLineEdit()
        self.asin.setPlaceholderText("10-character ASIN")
        self.cost = self._money()
        self.price = QLineEdit()
        self.price.setPlaceholderText("Optional — Amazon offer when blank")
        self.customer_shipping = self._money()
        self.shipping_cost = self._money()
        self.other_costs = self._money()
        self.currency = QComboBox()
        self.currency.setEditable(True)
        self.currency.addItems(["USD", "GBP", "EUR", "CAD", "AUD", "JPY"])
        fields = [
            ("Fulfillment", self.fulfillment), ("ASIN", self.asin),
            ("Product cost", self.cost), ("Selling price", self.price),
            ("Buyer-paid shipping", self.customer_shipping),
            ("Your shipping cost", self.shipping_cost),
            ("Other costs", self.other_costs), ("Currency", self.currency),
        ]
        for index, (label, widget) in enumerate(fields):
            row, column = divmod(index, 2)
            form.addWidget(QLabel(label), row, column * 2)
            form.addWidget(widget, row, column * 2 + 1)
        card.layout.addLayout(form)
        actions = QHBoxLayout()
        self.calculate = QPushButton("Calculate profit")
        self.bulk_fba = QPushButton("Run FBA Check All")
        actions.addWidget(self.calculate)
        actions.addWidget(self.bulk_fba)
        actions.addStretch(1)
        card.layout.addLayout(actions)
        self.body.addWidget(card)

        result = Card("Calculation result")
        self.metrics = QLabel("No calculation yet")
        self.metrics.setObjectName("metricText")
        self.metrics.setWordWrap(True)
        result.layout.addWidget(self.metrics)
        self.fee_table = DataTable([("type", "Fee"), ("amount", "Amount")])
        self.fee_table.setMaximumHeight(220)
        result.layout.addWidget(self.fee_table)
        self.body.addWidget(result)

        bulk = Card("FBA Check All results")
        self.bulk_summary = QLabel("No bulk run yet")
        bulk.layout.addWidget(self.bulk_summary)
        self.bulk_table = DataTable([
            ("search_key", "Search key"), ("asin", "ASIN"), ("price", "Price"),
            ("fees", "Fees"), ("cost", "Cost"), ("profit", "Profit"),
            ("margin_percent", "Margin %"), ("roi_percent", "ROI %"),
        ])
        self.bulk_table.setMinimumHeight(300)
        bulk.layout.addWidget(self.bulk_table)
        self.export_bulk = QPushButton("Export bulk CSV")
        bulk.layout.addWidget(self.export_bulk)
        self.body.addWidget(bulk)
        self.finish()

    @staticmethod
    def _money() -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(0, 10_000_000)
        spin.setDecimals(2)
        return spin

    def payload(self) -> dict[str, Any]:
        raw_price = self.price.text().strip()
        return {
            "asin": self.asin.text().strip().upper(),
            "cost": self.cost.value(),
            "price": float(raw_price) if raw_price else None,
            "customer_shipping": self.customer_shipping.value(),
            "shipping_cost": self.shipping_cost.value(),
            "other_costs": self.other_costs.value(),
            "currency_code": self.currency.currentText().strip().upper() or None,
        }

    def show_result(self, data: dict[str, Any]) -> None:
        currency = data.get("currency", "")
        self.metrics.setText(
            f"{data.get('fulfillment', '')} · Price {data.get('price', 0):.2f} {currency} · "
            f"Fees {data.get('fees', 0):.2f} · Profit {data.get('profit', 0):.2f} · "
            f"Margin {data.get('margin_percent', 0):.2f}% · ROI {data.get('roi_percent', 0):.2f}%"
        )
        self.fee_table.set_rows(data.get("fee_breakdown") or [])

    def show_bulk(self, data: dict[str, Any]) -> None:
        summary = data.get("summary") or {}
        self.bulk_summary.setText(
            f"Calculated {summary.get('calculated', 0)} of {summary.get('total', 0)} · "
            f"Skipped {summary.get('skipped', 0)}"
        )
        self.bulk_table.set_rows(data.get("results") or data.get("data") or [])


class SupplierPage(ScrollPage):
    def __init__(self) -> None:
        super().__init__()
        title = QLabel("Supplier scraper")
        title.setObjectName("pageTitle")
        self.body.addWidget(title)
        card = Card(
            "New scrape",
            "Scraping runs in the background. Failed runs are recorded and can be retried.",
        )
        form = QFormLayout()
        self.supplier = QComboBox()
        self.supplier.addItems(["avasam", "888lots", "frontier"])
        self.start_url = QLineEdit()
        self.start_url.setPlaceholderText("Optional supplier catalog URL")
        self.max_pages = QSpinBox()
        self.max_pages.setRange(1, 100)
        self.enrich = QCheckBox("Visit product pages for full details")
        self.max_enrich = QSpinBox()
        self.max_enrich.setRange(1, 1000)
        self.max_enrich.setValue(10)
        form.addRow("Supplier", self.supplier)
        form.addRow("Start URL", self.start_url)
        form.addRow("Maximum pages", self.max_pages)
        form.addRow("", self.enrich)
        form.addRow("Maximum enriched products", self.max_enrich)
        card.layout.addLayout(form)
        actions = QHBoxLayout()
        self.run = QPushButton("Start scrape")
        self.load_products = QPushButton("Load saved products")
        self.load_history = QPushButton("Load run history")
        actions.addWidget(self.run)
        actions.addWidget(self.load_products)
        actions.addWidget(self.load_history)
        actions.addStretch(1)
        card.layout.addLayout(actions)
        self.body.addWidget(card)

        result = Card("Products")
        self.summary = QLabel("No products loaded")
        result.layout.addWidget(self.summary)
        self.products = DataTable([
            ("sku", "SKU"), ("title", "Title"), ("price", "Price"),
            ("currency", "Currency"), ("brand", "Brand"), ("upc", "UPC"),
            ("in_stock", "In stock"), ("product_url", "URL"),
        ])
        self.products.setMinimumHeight(330)
        result.layout.addWidget(self.products)
        self.export_products = QPushButton("Export products CSV")
        result.layout.addWidget(self.export_products)
        self.body.addWidget(result)

        history = Card("Run history")
        self.history = DataTable([
            ("id", "Run"), ("supplier", "Supplier"), ("status", "Status"),
            ("pages_scraped", "Pages"), ("product_count", "Products"),
            ("created_at", "Started"), ("error", "Error"),
        ])
        self.history.setMinimumHeight(260)
        history.layout.addWidget(self.history)
        self.body.addWidget(history)
        self.finish()

    def payload(self) -> dict[str, Any]:
        return {
            "supplier": self.supplier.currentText(),
            "start_url": self.start_url.text().strip() or None,
            "max_pages": self.max_pages.value(),
            "enrich": self.enrich.isChecked(),
            "max_enrich": self.max_enrich.value() if self.enrich.isChecked() else None,
        }


class SalesPage(ScrollPage):
    def __init__(self) -> None:
        super().__init__()
        title = QLabel("Sales")
        title.setObjectName("pageTitle")
        self.body.addWidget(title)
        controls = Card("Amazon sales data")
        row = QHBoxLayout()
        self.today = QPushButton("Load today's orders")
        self.start_date = QDateEdit(QDate.currentDate().addDays(-7))
        self.start_date.setCalendarPopup(True)
        self.end_date = QDateEdit(QDate.currentDate())
        self.end_date.setCalendarPopup(True)
        self.metrics = QPushButton("Load sales metrics")
        row.addWidget(self.today)
        row.addSpacing(20)
        row.addWidget(QLabel("From"))
        row.addWidget(self.start_date)
        row.addWidget(QLabel("To"))
        row.addWidget(self.end_date)
        row.addWidget(self.metrics)
        row.addStretch(1)
        controls.layout.addLayout(row)
        self.body.addWidget(controls)

        orders = Card("Orders")
        self.orders = DataTable([
            ("amazon_order_id", "Order ID"), ("purchase_date", "Purchased"),
            ("order_status", "Status"), ("quantity", "Quantity"),
            ("currency", "Currency"), ("item_price", "Amount"),
            ("fulfillment_channel", "Fulfillment"),
        ])
        self.orders.setMinimumHeight(330)
        orders.layout.addWidget(self.orders)
        self.export_orders = QPushButton("Export orders CSV")
        orders.layout.addWidget(self.export_orders)
        self.body.addWidget(orders)

        metrics = Card("Metrics response")
        self.metrics_output = QPlainTextEdit()
        self.metrics_output.setReadOnly(True)
        self.metrics_output.setMinimumHeight(200)
        metrics.layout.addWidget(self.metrics_output)
        self.body.addWidget(metrics)
        self.finish()

    def date_params(self) -> dict[str, str]:
        return {
            "start_date": self.start_date.date().toString("yyyy-MM-dd"),
            "end_date": self.end_date.date().toString("yyyy-MM-dd"),
        }


class LogsPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        title = QLabel("Activity log")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.document().setMaximumBlockCount(3000)
        layout.addWidget(self.output, 1)
        self.clear = QPushButton("Clear log")
        self.clear.clicked.connect(self.output.clear)
        layout.addWidget(self.clear, alignment=Qt.AlignmentFlag.AlignLeft)

    def append(self, message: str) -> None:
        self.output.appendPlainText(message.rstrip())
