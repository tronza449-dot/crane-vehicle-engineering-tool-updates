"""Crane Vehicle BOM Manager — Industrial Dark / PySide6 desktop UI.

Retains existing bom.json data, GitHub credential storage, exports and signed-size
SHA256 verified updater. Qt widgets are real/editable, not a screenshot.
"""
import base64
import copy
import json
import math
import os
import shutil
import subprocess
import sys
import time
import tempfile
import threading
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import keyring
from PySide6.QtCore import QThread, Signal, Qt, QRectF, QSettings, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QPen, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QFrame, QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox, QTabWidget,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QAbstractItemView, QInputDialog
)

import bom_core
import bom_categories
import bom_steel
import bom_reports
import bom_official_reports
import bom_advanced
import bom_import_excel
import bom_purchase_pdf
import bom_debug
import bom_lock
import bom_qt_theme as theme
import updater


OWNER = "tronza449-dot"
REPO = "crane-vehicle-engineering-tool-updates"
SERVICE = "CraneVehicleBOMManager"
API = f"https://api.github.com/repos/{OWNER}/{REPO}"
BOM_PATH = "bom-manager/bom.json"
BOM_URL = f"{API}/contents/{BOM_PATH}"
VERSION = updater.current_version()

ITEM_FIELDS = [
    ("category", "หมวดอุปกรณ์"), ("name", "อุปกรณ์ / รุ่น"),
    ("partNumber", "Part Number"), ("spec", "รายละเอียด / สเปก"),
    ("qty", "จำนวน"), ("unit", "หน่วย"),
    ("unitWeightKg", "น้ำหนักต่อหน่วย (kg)"),
    ("unitPrice", "ราคา/หน่วย (บาท)"),
    ("status", "สถานะการเลือก"), ("supplier", "ร้านค้า / ผู้ขาย"),
    ("link", "ลิงก์สินค้า"), ("connection", "การต่อ / GPIO / สื่อสาร"),
    ("notes", "หมายเหตุ"),
]
WIRE_FIELDS = [
    ("from", "ต้นทาง / Terminal"), ("to", "ปลายทาง / Terminal"),
    ("fromItemId", "BOM ID ต้นทาง"), ("toItemId", "BOM ID ปลายทาง"),
    ("signal", "สัญญาณ"), ("voltage", "แรงดัน"),
    ("cable", "ชนิด / ขนาดสาย"), ("protection", "ฟิวส์ / การป้องกัน"),
    ("status", "สถานะ"), ("notes", "หมายเหตุ"),
]
PURCHASE_FIELDS = [
    ("itemId", "BOM ID อ้างอิง"), ("description", "รายการสั่งซื้อ"),
    ("supplier", "ผู้ขาย"), ("qty", "จำนวน"),
    ("unitPrice", "ราคา/หน่วย (บาท)"), ("status", "สถานะ"),
    ("receivedQty", "จำนวนรับจริง"),
    ("po", "เลขอ้างอิง PO"), ("dueDate", "กำหนดรับ YYYY-MM-DD"),
    ("link", "ลิงก์ร้านค้า"), ("notes", "หมายเหตุ"),
]
STEEL_FIELDS = [
    ("weight_mode", "โหมดน้ำหนัก"),
    ("member", "ตำแหน่ง / ชิ้นส่วน"),
    ("material", "วัสดุ / เกรด"),
    ("profile", "ชนิดหน้าตัด"),
    ("size", "ขนาดหน้าตัด เช่น 25×25×2 mm"),
    ("qty", "จำนวนชิ้น"),
    ("length_mm", "ความยาวต่อชิ้น (mm)"),
    ("stock_length_m", "ความยาวเหล็กมาตรฐาน (m)"),
    ("weight_reference_length_m", "ความยาวอ้างอิงน้ำหนัก (m)"),
    ("weight_reference_kg", "น้ำหนักของความยาวอ้างอิง (kg)"),
    ("manual_unit_weight_kg", "น้ำหนักต่อชิ้นที่กรอกเอง (kg)"),
    ("link", "ลิงก์สินค้า / ร้านค้าเหล็ก"),
    ("notes", "หมายเหตุ"),
]
FIELD_SET = {"items": ITEM_FIELDS, "wiring": WIRE_FIELDS,
             "purchases": PURCHASE_FIELDS, "steel_members": STEEL_FIELDS}
WIRE_STATUS = ["รอตรวจสอบ", "ตรวจสอบแล้ว", "แก้ไขแบบ", "ยกเลิก"]
PURCHASE_STATUS = ["วางแผน", "ขอราคา", "สั่งแล้ว", "ได้รับบางส่วน", "ได้รับแล้ว", "ยกเลิก"]
MULTILINE = {"spec", "connection", "notes"}


def money(value):
    return "—" if value is None or str(value).strip() == "" else f"{float(value):,.2f}"


def github_api(method="GET", payload=None, token=None, url=BOM_URL):
    # Repository is public: everyone can READ without a personal credential.
    # Never ship a shared PAT or attempt anonymous GitHub writes.
    if method.upper() != "GET" and not token:
        raise PermissionError("ต้องมีสิทธิ์ GitHub ของตนเองเพื่อบันทึกข้อมูลส่วนกลาง")
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "CraneVehicleBOMManager/Qt",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        # A revoked/stale keyring PAT must not prevent public read access.
        # Retry *only* GET, never write requests or private resources.
        if method.upper() != "GET" or not token or exc.code != 401:
            raise
        headers.pop("Authorization", None)
        public_request = Request(url, headers=headers, method="GET")
        with urlopen(public_request, timeout=30) as response:
            return json.load(response)


def friendly_error(exc):
    if isinstance(exc, HTTPError):
        if exc.code in (409, 412, 422):
            return "GitHub มีข้อมูลใหม่กว่าที่โหลดไว้ (conflict)\nกรุณาสำรอง JSON ก่อน แล้วโหลดล่าสุดเพื่อตรวจความแตกต่าง"
        if exc.code == 401:
            return "GitHub Token ไม่ถูกต้องหรือหมดอายุ (401)"
        if exc.code == 403:
            return "GitHub ไม่อนุญาต หรือเกิน Rate Limit (403)\nตรวจสิทธิ์ Contents: Read and write"
        return f"GitHub HTTP {exc.code}: {exc.reason}"
    if isinstance(exc, URLError):
        return "ไม่สามารถเชื่อมต่ออินเทอร์เน็ตหรือ GitHub ได้"
    return str(exc)


class Job(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, work, parent=None, reporter=None, context="background"):
        super().__init__(parent)
        self.work = work
        self.reporter = reporter
        self.context = context

    def run(self):
        try:
            self.succeeded.emit(self.work())
        except Exception as exc:
            if self.reporter:
                self.reporter.exception(self.context, "JOB_EXCEPTION", exc)
            self.failed.emit(friendly_error(exc))


class ReorderTable(QTableWidget):
    """Drop rows without letting Qt mutate the table independently of BOM data."""
    drop_requested = Signal(int, int)

    def dropEvent(self, event):
        if event.source() is not self:
            event.ignore()
            return
        src = self.currentRow()
        target = self.rowAt(event.position().toPoint().y())
        if src < 0 or target < 0 or src == target:
            event.ignore()
            return
        self.drop_requested.emit(src, target)
        event.acceptProposedAction()


class Card(QFrame):
    clicked = Signal()

    def __init__(self, label, value="—", tint="#36A8FF", symbol="▣", parent=None):
        super().__init__(parent)
        self.setObjectName("metric")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(142)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 15, 20, 17)
        box.setSpacing(6)
        top = QHBoxLayout()
        icon = QLabel(symbol)
        icon.setFont(QFont("Segoe UI Symbol", 19))
        icon.setStyleSheet(f"color:{tint};")
        top.addWidget(icon)
        top.addStretch()
        arrow = QLabel("↗")
        arrow.setStyleSheet("color: #8EAAC9; font-size: 18px;")
        top.addWidget(arrow)
        box.addLayout(top)
        caption = QLabel(label)
        caption.setObjectName("kpiName")
        caption.setWordWrap(True)
        box.addWidget(caption)
        self.figure = QLabel(value)
        self.figure.setObjectName("kpiValue")
        self.figure.setStyleSheet(f"color: {tint};")
        box.addWidget(self.figure)
        # Let mouse clicks on text/icons bubble to the card, so its click action
        # works regardless of whether the user clicks the number or the label.
        for child in self.findChildren(QLabel):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class RecordDialog(QDialog):
    def __init__(self, title, fields, values=None, parent=None, allow_repeat=False):
        super().__init__(parent)
        self.allow_repeat_purchase = allow_repeat
        self.setWindowTitle(title)
        self.setMinimumSize(640, 580)
        self.resize(770, 650)
        self.values = values or {}
        self.widgets = {}
        outer = QVBoxLayout(self)
        outer.setSpacing(14)
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        outer.addWidget(heading)
        self.tabs = None
        is_bom = title in ("เพิ่มอุปกรณ์", "แก้ไขอุปกรณ์")
        groups = {}
        if is_bom:
            self.tabs = QTabWidget()
            for name, keys in (
                ("ข้อมูลหลัก", ("category", "name", "partNumber", "qty", "unit",
                                "unitWeightKg", "status")),
                ("สเปกและการเชื่อมต่อ", ("spec", "connection")),
                ("ราคาและร้านค้า", ("unitPrice", "supplier", "link")),
                ("หมายเหตุ", ("notes",)),
            ):
                page = QWidget()
                layout = QFormLayout(page)
                layout.setContentsMargins(17, 18, 17, 18)
                layout.setFieldGrowthPolicy(
                    QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
                layout.setVerticalSpacing(16)
                layout.setHorizontalSpacing(17)
                for field in keys:
                    groups[field] = layout
                self.tabs.addTab(page, name)
            outer.addWidget(self.tabs, 1)
        else:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            content = QWidget()
            form = QFormLayout(content)
            form.setFieldGrowthPolicy(
                QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
            form.setVerticalSpacing(13)
            form.setHorizontalSpacing(18)
        self.form_layout = None if is_bom else form
        for key, label in fields:
            val = self.values.get(key)
            if key == "category":
                control = QComboBox()
                control.setEditable(False)
                control.addItems(list(bom_categories.CATEGORY_OPTIONS))
                # Show a small fixed list of major groups; legacy labels are normalized.
                current = bom_categories.normalize_category(val)
                if control.findText(current) < 0:
                    current = bom_categories.UNCATEGORIZED
                control.setCurrentText(current)
                control.setToolTip("เลือกหมวดหลักเท่านั้น: เครื่องกล=โครงสร้าง/ล้อ/เครน; ไฟฟ้ากำลัง=แบตเตอรี่/มอเตอร์/ฟิวส์/สายไฟ; อิเล็กทรอนิกส์/ควบคุม=ESP32/รีเลย์/เซนเซอร์/สัญญาณ")
            elif key == "weight_mode" and "เหล็ก" in title:
                control = QComboBox()
                control.setEditable(False)
                for mode, label_text in bom_steel.WEIGHT_MODE_OPTIONS:
                    control.addItem(label_text, mode)
                wanted_mode = str(val or bom_steel.WEIGHT_MODE_LENGTH)
                index = control.findData(wanted_mode)
                control.setCurrentIndex(index if index >= 0 else 0)
                control.setToolTip(
                    "เลือกวิธีคำนวณน้ำหนัก: เหล็กที่วัดจากความยาวใช้ข้อมูล kg/m; "
                    "ชิ้นส่วนอื่นใช้การกรอกน้ำหนักต่อชิ้นเอง")
            elif key == "material" and "เหล็ก" in title:
                control = QComboBox()
                control.setEditable(True)
                control.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                control.addItems(list(bom_steel.MATERIAL_OPTIONS))
                current = str(val or bom_steel.DEFAULT_MATERIAL)
                if control.findText(current) < 0:
                    control.addItem(current)
                control.setCurrentText(current)
                control.setToolTip(
                    "เลือกวัสดุจากรายการ หรือพิมพ์วัสดุ/เกรดเองได้ เช่น เหล็ก SCM440, "
                    "SS400, SUS304 หรืออลูมิเนียม 6061 โดยข้อมูลที่พิมพ์จะถูกบันทึกกับชิ้นงานนี้")
                control.setPlaceholderText("เลือกหรือพิมพ์วัสดุ/เกรดเอง…")
            elif key == "profile" and "เหล็ก" in title:
                control = QComboBox()
                control.setEditable(True)
                control.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                control.addItems(list(bom_steel.PROFILE_OPTIONS))
                current = str(val or bom_steel.PROFILE_OPTIONS[0])
                if control.findText(current) < 0:
                    control.addItem(current)
                control.setCurrentText(current)
                control.setToolTip(
                    "เลือกหน้าตัดมาตรฐาน หรือพิมพ์รูปหน้าตัดเฉพาะเอง เช่น เหล็กตัว Z, "
                    "ราง U, C-Channel, I-Beam หรือหน้าตัดพิเศษจากแบบ SolidWorks")
                control.setPlaceholderText("เลือกหรือพิมพ์ชนิดหน้าตัดเอง…")
            elif key == "size" and "เหล็ก" in title:
                control = QComboBox()
                control.setEditable(True)
                control.addItems([
                    "20×20×1.6 mm", "25×25×2 mm", "30×30×2 mm",
                    "40×40×2 mm", "50×50×2 mm", "50×25×2 mm",
                    "75×45×2 mm", "100×50×3 mm", "Ø25×2 mm",
                    "เหล็กแบน 25×3 mm",
                ])
                current = str(val or "")
                if current and control.findText(current) < 0:
                    control.addItem(current)
                control.setCurrentText(current)
                control.setToolTip("เลือกขนาดตัวอย่างหรือพิมพ์ขนาดจริงจากแบบ SolidWorks ได้")
            elif key == "itemId" and "จัดซื้อ" in title:
                control = QComboBox()
                control.setEditable(False)
                control.addItem("— เลือกอุปกรณ์จาก BOM —", "")
                taken_ids = (bom_core.purchased_item_ids(
                    parent.payload, excluding_purchase_id=self.values.get("id"))
                    if parent and not allow_repeat else set())
                for bom_item in (parent.payload.get("items", []) if parent else []):
                    item_id = str(bom_item.get("id") or "").strip()
                    if item_id and item_id not in taken_ids:
                        control.addItem(
                            f'{item_id}  |  {bom_item.get("name") or "ไม่ระบุชื่อ"}', item_id)
                old_id = str(val or "").strip()
                matched = control.findData(old_id)
                if matched == -1 and old_id:
                    control.addItem(f"{old_id}  |  รายการอ้างอิงเก่า", old_id)
                    matched = control.findData(old_id)
                control.setCurrentIndex(max(0, matched))
                control.setToolTip("เลือกรายการอุปกรณ์ แล้วโปรแกรมจะดึงรายละเอียดจาก BOM อัตโนมัติ")
            elif key in MULTILINE:
                control = QPlainTextEdit()
                control.setPlainText("" if val is None else str(val))
                control.setMinimumHeight(85)
            elif key == "status" and title.startswith(("เพิ่มจุดต่อ", "แก้ไขจุดต่อ")):
                control = QComboBox()
                control.addItems(WIRE_STATUS)
                control.setCurrentText(str(val or WIRE_STATUS[0]))
            elif key == "status" and "จัดซื้อ" in title:
                control = QComboBox()
                control.addItems(PURCHASE_STATUS)
                control.setCurrentText(str(val or PURCHASE_STATUS[0]))
            else:
                control = QLineEdit("" if val is None else str(val))
                if key == "unitPrice":
                    control.setPlaceholderText("เว้นว่างหากยังไม่ทราบราคา")
                if key == "link" and "เหล็ก" in title:
                    control.setPlaceholderText("วางลิงก์ร้านค้า/หน้าสินค้า เช่น https://...")
                    control.setToolTip(
                        "ลิงก์ซื้อเหล็กหรือหน้าสเปกสินค้าสำหรับชิ้นส่วนโครงสร้างนี้ "
                        "บันทึกแล้วใช้ปุ่ม 'เปิดลิงก์สินค้า' เพื่อเปิดหน้าเว็บได้")
                if key == "unitWeightKg":
                    control.setPlaceholderText("กรอกน้ำหนัก 1 หน่วย เช่น 2.5 kg")
                    control.setToolTip(
                        "กรอกน้ำหนักจริงต่อ 1 หน่วยจาก datasheet หรือการชั่ง "
                        "โปรแกรมจะคูณจำนวนใน BOM ให้อัตโนมัติ; เว้นว่างหากยังไม่ทราบ")
                if key == "qty":
                    control.setPlaceholderText("จำนวนต้องมากกว่า 0")
                if key == "size":
                    control.setPlaceholderText("เช่น 25×25×2 mm, 50×25×2 mm")
                if key == "length_mm":
                    control.setPlaceholderText("ความยาวต่อชิ้น เช่น 750")
                if key == "stock_length_m":
                    control.setPlaceholderText("เช่น 6 หรือ 12 เมตร")
                if key == "weight_reference_length_m":
                    control.setPlaceholderText("เช่น เหล็ก 6 เมตร")
                    control.setToolTip("กรอกความยาวที่ทราบน้ำหนักของเหล็กขนาดนี้")
                if key == "weight_reference_kg":
                    control.setPlaceholderText("เช่น น้ำหนักของเหล็ก 6 เมตร")
                    control.setToolTip("กรอกน้ำหนักอ้างอิงจริงจากสเปกผู้ผลิตหรือการชั่ง ห้ามเดาค่าน้ำหนัก")
                if key == "manual_unit_weight_kg":
                    control.setPlaceholderText("เช่น 0.850 kg ต่อชิ้น")
                    control.setToolTip(
                        "กรอกน้ำหนักจริงต่อหนึ่งชิ้นจาก SolidWorks, datasheet หรือการชั่ง "
                        "ระบบคูณจำนวนชิ้นให้เอง โดยไม่ต้องใช้สูตร kg/m")
                if key == "link" and "เหล็ก" in title:
                    control.setPlaceholderText("https://...")
                    control.setToolTip(
                        "ลิงก์สินค้า: ใส่ลิงก์หน้าสินค้าหรือร้านค้าที่ซื้อเหล็กขนาดนี้ "
                        "เพื่ออ้างอิงตอนจัดซื้อ")
            self.widgets[key] = control
            (groups.get(key) if is_bom else form).addRow(QLabel(label), control)
        if "เหล็ก" in title and "weight_mode" in self.widgets:
            self.steel_mode_hint = QLabel()
            self.steel_mode_hint.setWordWrap(True)
            self.steel_mode_hint.setObjectName("hint")
            form.addRow(self.steel_mode_hint)
            self._steel_last_mode = self.widgets["weight_mode"].currentData()
            self._update_steel_mode_fields()
            self.widgets["weight_mode"].currentIndexChanged.connect(
                self._update_steel_mode_fields)
        if "จัดซื้อ" in title and "itemId" in self.widgets:
            self.widgets["itemId"].currentIndexChanged.connect(
                lambda _: self._fill_purchase_from_bom(parent))
            summary = QLabel(
                "เลือกรายการจาก BOM ด้านบนเพื่อดึงข้อมูลตั้งต้น จากนั้นแก้จำนวน "
                "ราคา และผู้ขายตามใบเสนอราคาจริงได้")
            summary.setWordWrap(True)
            summary.setObjectName("hint")
            form.addRow(summary)
        if not is_bom:
            scroll.setWidget(content)
            outer.addWidget(scroll, 1)
        actions = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        actions.button(QDialogButtonBox.StandardButton.Save).setText("บันทึกข้อมูล")
        actions.button(QDialogButtonBox.StandardButton.Cancel).setText("ยกเลิก")
        actions.accepted.connect(self.accept)
        actions.rejected.connect(self.reject)
        outer.addWidget(actions)

    def _update_steel_mode_fields(self, *_):
        """Show only the inputs required by the selected mass-calculation mode."""
        selector = self.widgets.get("weight_mode")
        if not selector or not self.form_layout:
            return
        current_mode = selector.currentData()
        previous_mode = getattr(self, "_steel_last_mode", current_mode)
        profile_widget = self.widgets.get("profile")
        if profile_widget is not None and current_mode != previous_mode:
            current_profile = profile_widget.currentText()
            if (current_mode == bom_steel.WEIGHT_MODE_MANUAL and
                    current_profile == bom_steel.PROFILE_OPTIONS[0]):
                profile_widget.setCurrentText("ชิ้นส่วนอื่น")
            elif (current_mode == bom_steel.WEIGHT_MODE_LENGTH and
                  current_profile == "ชิ้นส่วนอื่น"):
                profile_widget.setCurrentText(bom_steel.PROFILE_OPTIONS[0])
        self._steel_last_mode = current_mode
        manual = current_mode == bom_steel.WEIGHT_MODE_MANUAL
        length_fields = (
            "length_mm", "stock_length_m",
            "weight_reference_length_m", "weight_reference_kg",
        )
        for key in length_fields:
            widget = self.widgets.get(key)
            if widget is not None:
                widget.setVisible(not manual)
                label = self.form_layout.labelForField(widget)
                if label is not None:
                    label.setVisible(not manual)
        manual_widget = self.widgets.get("manual_unit_weight_kg")
        if manual_widget is not None:
            manual_widget.setVisible(manual)
            label = self.form_layout.labelForField(manual_widget)
            if label is not None:
                label.setVisible(manual)
        if manual:
            self.steel_mode_hint.setText(
                "โหมดชิ้นส่วนอื่น: กรอกน้ำหนักจริงต่อ 1 ชิ้น (kg) เช่น แผ่นยึด, "
                "ขายึด, ฐานมอเตอร์ หรือชิ้นส่วนที่ไม่คิดเป็นความยาวเหล็ก\n"
                "น้ำหนักรวม = จำนวนชิ้น × น้ำหนักต่อชิ้น · ไม่ต้องกรอกความยาวหรือ kg/m")
        else:
            self.steel_mode_hint.setText(
                "โหมดเหล็กกล่อง/หน้าตัด: กรอกความยาวต่อชิ้นและน้ำหนักอ้างอิงจากสเปกจริง\n"
                "น้ำหนักต่อเมตร = น้ำหนักอ้างอิง (kg) ÷ ความยาวอ้างอิง (m); "
                "น้ำหนักรวม = จำนวน × ความยาว (m) × kg/m")

    def _fill_purchase_from_bom(self, owner):
        """Copy BOM values into the purchase draft, never editing the BOM row."""
        if owner is None or not hasattr(owner, "payload"):
            return
        item_id = str(self.widgets["itemId"].currentData() or "")
        if not item_id:
            return
        item = next((entry for entry in owner.payload.get("items", [])
                     if str(entry.get("id")) == item_id), None)
        if item is None:
            return
        for field, source in (("description", "name"), ("qty", "qty"),
                              ("unitPrice", "unitPrice"), ("supplier", "supplier"),
                              ("link", "link")):
            widget = self.widgets.get(field)
            if isinstance(widget, QLineEdit):
                value = item.get(source)
                widget.setText("" if value is None else str(value))

    def get_values(self):
        data = {}
        for key, widget in self.widgets.items():
            if isinstance(widget, QPlainTextEdit):
                val = widget.toPlainText()
            elif isinstance(widget, QComboBox):
                val = (str(widget.currentData() or "") if key in ("itemId", "weight_mode")
                       else widget.currentText())
            else:
                val = widget.text()
            data[key] = val.strip()
        return data


class FrameWeightDialog(QDialog):
    """Add/edit a structural part using length-based steel or manual component mass."""
    def __init__(self, owner, values=None):
        super().__init__(owner)
        values = dict(values or {})
        self.setWindowTitle("เพิ่ม / แก้ไขชิ้นส่วนโครงสร้าง")
        self.setMinimumWidth(620)
        self.resize(700, 720)
        root = QVBoxLayout(self)
        root.setSpacing(12)
        title = QLabel("น้ำหนักโครงสร้าง / FRAME WEIGHT")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        hint = QLabel(
            "เลือกวิธีคำนวณให้ตรงกับชิ้นงาน: เหล็กกล่อง/หน้าตัดใช้ความยาวและ kg/m; "
            "ชิ้นส่วนอื่นกรอกน้ำหนักต่อชิ้นเอง ระบบจะรวมเป็น kg เท่านั้น "
            "ไม่คำนวณการพลิกคว่ำ")
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        root.addWidget(hint)

        self.form_layout = QFormLayout()
        self.form_layout.setHorizontalSpacing(14)
        self.form_layout.setVerticalSpacing(10)

        self.mode_input = QComboBox()
        for mode, label in bom_steel.WEIGHT_MODE_OPTIONS:
            self.mode_input.addItem(label, mode)
        # Preserve the old mass-register default for new manual entries.
        # Existing cut-list rows with a length remain length-based.
        default_mode = (bom_steel.WEIGHT_MODE_LENGTH
                        if values.get("length_mm") not in (None, "") or
                        values.get("weight_reference_length_m") not in (None, "")
                        else bom_steel.WEIGHT_MODE_MANUAL)
        mode = str(values.get("weight_mode") or default_mode)
        mode_index = self.mode_input.findData(mode)
        self.mode_input.setCurrentIndex(mode_index if mode_index >= 0 else 0)
        self.mode_input.setToolTip(
            "เหล็กกล่อง/หน้าตัด: น้ำหนักรวม = จำนวน × ความยาวต่อชิ้น (m) × kg/m\n"
            "ชิ้นส่วนอื่น: น้ำหนักรวม = จำนวน × น้ำหนักต่อชิ้น (kg)")
        self.form_layout.addRow("ประเภทชิ้นส่วน *", self.mode_input)

        self.member_input = QLineEdit(str(values.get("member") or ""))
        self.member_input.setPlaceholderText("เช่น คานฐานรถ, ฐานเครน, ขายึดมอเตอร์")
        self.form_layout.addRow("ชื่อชิ้นส่วน *", self.member_input)

        self.material_input = QLineEdit(
            str(values.get("material") or bom_steel.DEFAULT_MATERIAL))
        self.material_input.setPlaceholderText("เช่น SS400, SUS304, อะลูมิเนียม 6061")
        self.form_layout.addRow("วัสดุ / เกรด", self.material_input)

        self.profile_input = QComboBox()
        self.profile_input.setEditable(True)
        self.profile_input.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.profile_input.addItems(list(bom_steel.PROFILE_OPTIONS))
        profile = str(values.get("profile") or bom_steel.PROFILE_OPTIONS[0])
        if self.profile_input.findText(profile) < 0:
            self.profile_input.addItem(profile)
        self.profile_input.setCurrentText(profile)
        self.form_layout.addRow("ชนิดหน้าตัด", self.profile_input)

        self.size_input = QLineEdit(str(values.get("size") or ""))
        self.size_input.setPlaceholderText("เช่น 25×25×2 mm หรือรายละเอียดชิ้นงาน")
        self.form_layout.addRow("ขนาด / รายละเอียด", self.size_input)

        self.qty_input = QLineEdit(str(values.get("qty") or 1))
        self.qty_input.setPlaceholderText("จำนวนชิ้น เช่น 4")
        self.form_layout.addRow("จำนวนชิ้น *", self.qty_input)

        self.length_input = QLineEdit(
            "" if values.get("length_mm") is None else str(values.get("length_mm")))
        self.length_input.setPlaceholderText("ความยาวชิ้นงาน เช่น 1250")
        self.form_layout.addRow("ความยาวต่อชิ้น (mm) *", self.length_input)

        self.stock_length_input = QLineEdit(
            str(values.get("stock_length_m") if values.get("stock_length_m") is not None else 6))
        self.stock_length_input.setPlaceholderText("เช่น 6")
        self.stock_length_input.setToolTip(
            "ใช้ประเมินจำนวนท่อนในแท็บ Cut List; ไม่กระทบสูตรน้ำหนักรวม")
        self.form_layout.addRow("ความยาวเหล็กมาตรฐาน (m)", self.stock_length_input)

        reference_length = values.get("weight_reference_length_m")
        reference_weight = values.get("weight_reference_kg")
        kg_per_m = ""
        try:
            if (reference_length is not None and str(reference_length).strip()
                    and reference_weight is not None and str(reference_weight).strip()):
                ref_len = float(reference_length)
                ref_kg = float(reference_weight)
                if ref_len > 0 and ref_kg > 0:
                    kg_per_m = f"{ref_kg / ref_len:.6f}".rstrip("0").rstrip(".")
        except (TypeError, ValueError, ZeroDivisionError):
            kg_per_m = ""
        self.kg_per_m_input = QLineEdit(kg_per_m)
        self.kg_per_m_input.setPlaceholderText("น้ำหนักต่อเมตรจากสเปกจริง เช่น 1.25")
        self.kg_per_m_input.setToolTip(
            "กรอกค่า kg/m จากผู้ขายหรือข้อมูลชั่งจริง ไม่ได้เดาจากขนาดหน้าตัด")
        self.form_layout.addRow("น้ำหนักอ้างอิง (kg/m) *", self.kg_per_m_input)

        manual_weight = values.get("manual_unit_weight_kg")
        self.manual_weight_input = QLineEdit(
            "" if manual_weight is None else str(manual_weight))
        self.manual_weight_input.setPlaceholderText("น้ำหนักของ 1 ชิ้น เช่น 0.850")
        self.manual_weight_input.setToolTip("กรอกน้ำหนักจริงของหนึ่งชิ้น ไม่ใช่น้ำหนักรวม")
        self.form_layout.addRow("น้ำหนักต่อชิ้น (kg) *", self.manual_weight_input)

        self.link_input = QLineEdit(str(values.get("link") or ""))
        self.link_input.setPlaceholderText("https://... (ไม่บังคับ)")
        self.form_layout.addRow("ลิงก์สินค้า / ร้านค้า", self.link_input)

        self.notes_input = QLineEdit(str(values.get("notes") or ""))
        self.notes_input.setPlaceholderText("หมายเหตุ (ไม่บังคับ)")
        self.form_layout.addRow("หมายเหตุ", self.notes_input)
        root.addLayout(self.form_layout)

        self.mode_hint = QLabel()
        self.mode_hint.setObjectName("hint")
        self.mode_hint.setWordWrap(True)
        root.addWidget(self.mode_hint)
        self.preview = QLabel("น้ำหนักรวมจะแสดงเมื่อกรอกข้อมูลครบ")
        self.preview.setObjectName("sectionTitle")
        self.preview.setWordWrap(True)
        root.addWidget(self.preview)

        self.mode_input.currentIndexChanged.connect(self._update_mode_fields)
        for field in (self.qty_input, self.length_input, self.kg_per_m_input,
                      self.manual_weight_input):
            field.textChanged.connect(self.update_preview)
        self._last_mode = self.mode_input.currentData()
        self._update_mode_fields()
        self.update_preview()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _set_field_visible(self, widget, visible):
        widget.setVisible(visible)
        label = self.form_layout.labelForField(widget)
        if label is not None:
            label.setVisible(visible)

    def _update_mode_fields(self, *_):
        current_mode = self.mode_input.currentData()
        length_mode = current_mode == bom_steel.WEIGHT_MODE_LENGTH
        if current_mode != getattr(self, "_last_mode", current_mode):
            if not length_mode:
                self.profile_input.setCurrentText("ชิ้นส่วนอื่น")
            elif self.profile_input.currentText() == "ชิ้นส่วนอื่น":
                self.profile_input.setCurrentText(bom_steel.PROFILE_OPTIONS[0])
        self._last_mode = current_mode
        for widget in (self.profile_input, self.length_input,
                       self.stock_length_input, self.kg_per_m_input):
            self._set_field_visible(widget, length_mode)
        self._set_field_visible(self.manual_weight_input, not length_mode)
        if length_mode:
            self.mode_hint.setText(
                "เหล็กกล่อง/หน้าตัด: น้ำหนักรวม (kg) = จำนวนชิ้น × "
                "(ความยาวต่อชิ้น mm ÷ 1,000) × น้ำหนักต่อเมตร (kg/m). "
                "ใช้ค่า kg/m จากสเปกจริง")
        else:
            self.mode_hint.setText(
                "ชิ้นส่วนอื่น เช่น แผ่นยึด ขายึด ฐานมอเตอร์ ล้อ หรือชุดอุปกรณ์: "
                "น้ำหนักรวม (kg) = จำนวนชิ้น × น้ำหนักต่อชิ้น (kg). "
                "ไม่ต้องกรอกความยาวหรือ kg/m")
        self.update_preview()

    @staticmethod
    def _positive_float(widget):
        value = float(widget.text().replace(",", "").strip())
        if not math.isfinite(value) or value <= 0:
            raise ValueError("value must be positive")
        return value

    def update_preview(self, *_):
        try:
            qty = self._positive_float(self.qty_input)
            if qty != int(qty):
                raise ValueError("quantity must be an integer")
            if self.mode_input.currentData() == bom_steel.WEIGHT_MODE_MANUAL:
                weight = self._positive_float(self.manual_weight_input)
                self.preview.setText(
                    f"น้ำหนักรวมที่บันทึก: {qty * weight:,.3f} kg "
                    f"({qty:g} ชิ้น × {weight:,.3f} kg/ชิ้น)")
            else:
                length_mm = self._positive_float(self.length_input)
                kg_per_m = self._positive_float(self.kg_per_m_input)
                total_length = qty * length_mm / 1000.0
                total_weight = total_length * kg_per_m
                self.preview.setText(
                    f"ความยาวรวม: {total_length:,.3f} m  •  "
                    f"น้ำหนักรวม: {total_weight:,.3f} kg "
                    f"({qty:g} × {length_mm:g} mm × {kg_per_m:g} kg/m)")
        except (ValueError, TypeError):
            self.preview.setText("กรอกจำนวนและข้อมูลน้ำหนักที่จำเป็นให้ครบ เพื่อดูยอดรวม (kg)")

    def get_values(self):
        mode = self.mode_input.currentData()
        common = {
            "weight_mode": mode,
            "member": self.member_input.text().strip(),
            "material": self.material_input.text().strip() or bom_steel.DEFAULT_MATERIAL,
            "size": self.size_input.text().strip(),
            "qty": self.qty_input.text().strip(),
            "link": self.link_input.text().strip(),
            "notes": self.notes_input.text().strip(),
        }
        if mode == bom_steel.WEIGHT_MODE_MANUAL:
            return {
                **common,
                "profile": "ชิ้นส่วนอื่น",
                "length_mm": "",
                "stock_length_m": "",
                "weight_reference_length_m": "",
                "weight_reference_kg": "",
                "manual_unit_weight_kg": self.manual_weight_input.text().strip(),
            }
        return {
            **common,
            "profile": self.profile_input.currentText().strip(),
            "length_mm": self.length_input.text().strip(),
            "stock_length_m": self.stock_length_input.text().strip() or "6",
            # Store the user-entered kg/m as the weight of a 1 m reference.
            "weight_reference_length_m": "1",
            "weight_reference_kg": self.kg_per_m_input.text().strip(),
            "manual_unit_weight_kg": "",
        }


class WeightEntryDialog(QDialog):
    """Assign per-unit weights to BOM rows; weighted rows leave the available picker."""
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle("บันทึกน้ำหนักอุปกรณ์จาก BOM")
        self.setMinimumSize(820, 640)
        self.resize(980, 720)
        root = QVBoxLayout(self)
        root.setSpacing(12)
        title = QLabel("น้ำหนักอุปกรณ์ / BOM WEIGHT REGISTER")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        help_text = QLabel(
            "เลือกอุปกรณ์ที่ยังไม่ได้ใส่น้ำหนัก แล้วกรอกน้ำหนักต่อ 1 หน่วย (kg) "
            "โปรแกรมจะคูณจำนวนจาก BOM ให้อัตโนมัติ เมื่อบันทึกแล้วรายการนั้นจะหายจากตัวเลือก "
            "เพื่อป้องกันการกรอกซ้ำ")
        help_text.setWordWrap(True)
        help_text.setObjectName("hint")
        root.addWidget(help_text)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)
        form.addWidget(QLabel("อุปกรณ์ที่ยังไม่มีน้ำหนัก"), 0, 0)
        self.item_combo = QComboBox()
        self.item_combo.setMinimumWidth(400)
        self.item_combo.currentIndexChanged.connect(self._update_selected_item)
        form.addWidget(self.item_combo, 0, 1, 1, 3)
        form.addWidget(QLabel("น้ำหนักต่อหน่วย (kg)"), 1, 0)
        self.weight_input = QLineEdit()
        self.weight_input.setPlaceholderText("กรอกตัวเลข เช่น 2.500")
        self.weight_input.setToolTip("น้ำหนักของอุปกรณ์หนึ่งชิ้น ไม่ใช่น้ำหนักรวมทุกชิ้น")
        form.addWidget(self.weight_input, 1, 1)
        self.item_info = QLabel("เลือกอุปกรณ์เพื่อดูจำนวนและหน่วย")
        self.item_info.setWordWrap(True)
        form.addWidget(self.item_info, 1, 2, 1, 2)
        self.save_weight_btn = QPushButton("บันทึกน้ำหนัก")
        self.save_weight_btn.setObjectName("primary")
        self.save_weight_btn.clicked.connect(self.save_weight)
        form.addWidget(self.save_weight_btn, 2, 1)
        root.addLayout(form)

        root.addWidget(QLabel("อุปกรณ์ที่บันทึกน้ำหนักแล้ว"))
        self.weight_table = QTableWidget(0, 5)
        self.weight_table.setHorizontalHeaderLabels(
            ["BOM ID", "อุปกรณ์", "จำนวน", "น้ำหนัก/หน่วย (kg)", "น้ำหนักรวม (kg)"])
        self.weight_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.weight_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.weight_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.weight_table.setAlternatingRowColors(True)
        self.weight_table.setColumnWidth(0, 80)
        self.weight_table.setColumnWidth(1, 360)
        self.weight_table.setColumnWidth(2, 90)
        self.weight_table.setColumnWidth(3, 160)
        self.weight_table.setColumnWidth(4, 160)
        self.weight_table.horizontalHeader().setStretchLastSection(True)
        root.addWidget(self.weight_table, 1)

        actions = QHBoxLayout()
        self.edit_weight_btn = QPushButton("แก้ไขน้ำหนักที่เลือก")
        self.edit_weight_btn.clicked.connect(self.edit_selected_weight)
        actions.addWidget(self.edit_weight_btn)
        self.clear_weight_btn = QPushButton("ล้างน้ำหนักที่เลือก")
        self.clear_weight_btn.clicked.connect(self.clear_selected_weight)
        actions.addWidget(self.clear_weight_btn)
        actions.addStretch()
        close_btn = QPushButton("ปิด")
        close_btn.clicked.connect(self.accept)
        actions.addWidget(close_btn)
        root.addLayout(actions)
        self.refresh()

    @staticmethod
    def _has_weight(item):
        value = item.get("unitWeightKg")
        if value is None or str(value).strip() == "":
            return False
        try:
            return float(value) > 0
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _number(value):
        try:
            result = float(str(value).replace(",", "").strip())
        except (TypeError, ValueError):
            return None
        return result if result > 0 and math.isfinite(result) else None

    def _find_item(self, item_id):
        return next((row for row in self.owner.payload.get("items", [])
                     if str(row.get("id")) == str(item_id)), None)

    def refresh(self):
        selected_id = self.item_combo.currentData() if self.item_combo.count() else None
        self.item_combo.blockSignals(True)
        self.item_combo.clear()
        available = [row for row in self.owner.payload.get("items", [])
                     if not self._has_weight(row)]
        if not available:
            self.item_combo.addItem("กรอกน้ำหนักครบทุกอุปกรณ์แล้ว", None)
        else:
            for row in available:
                item_id = str(row.get("id") or "")
                label = (f'BOM {item_id}  |  {row.get("name") or "ไม่ระบุชื่อ"}'
                         f'  •  จำนวน {row.get("qty", 1)} {row.get("unit") or ""}')
                self.item_combo.addItem(label, item_id)
            old_index = self.item_combo.findData(selected_id)
            if old_index >= 0:
                self.item_combo.setCurrentIndex(old_index)
        self.item_combo.blockSignals(False)
        self._update_selected_item()

        weighted = [row for row in self.owner.payload.get("items", [])
                    if self._has_weight(row)]
        self.weight_table.setRowCount(len(weighted))
        for index, row in enumerate(weighted):
            qty = float(row.get("qty") or 0)
            weight = float(row.get("unitWeightKg"))
            values = [
                row.get("id", ""), row.get("name", ""), f"{qty:g}",
                f"{weight:,.3f}", f"{qty * weight:,.3f}",
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setData(Qt.ItemDataRole.UserRole, str(row.get("id") or ""))
                self.weight_table.setItem(index, column, cell)
        self.edit_weight_btn.setEnabled(bool(weighted))
        self.clear_weight_btn.setEnabled(bool(weighted))

    def _update_selected_item(self, *_):
        item_id = self.item_combo.currentData()
        item = self._find_item(item_id) if item_id is not None else None
        available = item is not None and not self._has_weight(item)
        self.save_weight_btn.setEnabled(available)
        if not available:
            self.item_info.setText("ไม่มีรายการให้เลือก หรือรายการนี้มีน้ำหนักแล้ว")
            return
        self.item_info.setText(
            f'จำนวนใน BOM: {item.get("qty", 1)} {item.get("unit") or ""} '
            "• น้ำหนักรวม = จำนวน × น้ำหนักต่อหน่วย")
        self.weight_input.clear()

    def save_weight(self):
        item_id = self.item_combo.currentData()
        item = self._find_item(item_id) if item_id is not None else None
        if item is None or self._has_weight(item):
            QMessageBox.information(self, "เลือกรายการ", "กรุณาเลือกอุปกรณ์ที่ยังไม่มีน้ำหนัก")
            self.refresh()
            return
        weight = self._number(self.weight_input.text())
        if weight is None:
            QMessageBox.warning(self, "น้ำหนักไม่ถูกต้อง",
                                "กรุณากรอกน้ำหนักต่อหน่วยเป็นตัวเลขที่มากกว่า 0 kg")
            return
        if bom_lock.is_locked(item):
            self.owner._warn_locked(item, "แก้น้ำหนัก")
            return
        item["unitWeightKg"] = round(weight, 6)
        self.owner.changed()
        self.refresh()
        self.owner.set_status(
            f'บันทึกน้ำหนัก BOM ID {item_id} แล้ว · รายการนี้ถูกนำออกจากตัวเลือก')
    
    def _selected_weight_item(self):
        row_index = self.weight_table.currentRow()
        if row_index < 0:
            selected_rows = self.weight_table.selectionModel().selectedRows()
            if selected_rows:
                row_index = selected_rows[0].row()
        if row_index < 0:
            QMessageBox.information(self, "เลือกรายการ", "กรุณาเลือกอุปกรณ์ในตารางก่อน")
            return None
        cell = self.weight_table.item(row_index, 0)
        item_id = cell.data(Qt.ItemDataRole.UserRole) if cell else None
        item = self._find_item(item_id) if item_id is not None else None
        if item is None:
            QMessageBox.warning(self, "ไม่พบรายการ", "ไม่พบ BOM ID นี้ในรายการปัจจุบัน")
            self.refresh()
            return None
        return item

    def edit_selected_weight(self):
        item = self._selected_weight_item()
        if item is None:
            return
        old = float(item["unitWeightKg"])
        value, ok = QInputDialog.getDouble(
            self, "แก้ไขน้ำหนักต่อหน่วย",
            f'น้ำหนักต่อหน่วยของ BOM {item.get("id")} • {item.get("name")}',
            old, 0.001, 1000000.0, 3)
        if not ok:
            return
        if bom_lock.is_locked(item):
            self.owner._warn_locked(item, "แก้น้ำหนัก")
            return
        item["unitWeightKg"] = round(value, 6)
        self.owner.changed()
        self.refresh()
        self.owner.set_status(f'แก้ไขน้ำหนัก BOM ID {item.get("id")} แล้ว')

    def clear_selected_weight(self):
        item = self._selected_weight_item()
        if item is None:
            return
        if QMessageBox.question(
                self, "ยืนยันล้างน้ำหนัก",
                f'ล้างน้ำหนักของ BOM {item.get("id")} • {item.get("name")} หรือไม่?\\n'
                "รายการจะกลับไปอยู่ในตัวเลือกสำหรับกรอกน้ำหนัก") != QMessageBox.StandardButton.Yes:
            return
        if bom_lock.is_locked(item):
            self.owner._warn_locked(item, "แก้น้ำหนัก")
            return
        item["unitWeightKg"] = None
        self.owner.changed()
        self.refresh()
        self.owner.set_status(f'ล้างน้ำหนัก BOM ID {item.get("id")} แล้ว')

class ReportOptionsDialog(QDialog):
    """Simple report metadata form; saved in app settings, not in BOM JSON."""
    FIELDS = (
        ("author", "ผู้จัดทำ"),
        ("institution", "มหาวิทยาลัย / สถาบัน"),
        ("advisor", "ผู้ตรวจสอบ / อาจารย์ที่ปรึกษา"),
        ("document_no", "เลขที่เอกสาร"),
        ("revision", "Revision"),
        ("date", "วันที่จัดทำ (DD/MM/YYYY)"),
    )

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ตั้งค่ารายงานสำหรับส่งอาจารย์")
        self.setMinimumWidth(530)
        settings = QSettings("CraneVehicle", "BOMManager")
        self.inputs = {}
        form = QVBoxLayout(self)
        form.setContentsMargins(23, 23, 23, 23)
        title = QLabel("จัดทำรายงาน BOM แบบทางการ")
        title.setObjectName("sectionTitle")
        form.addWidget(title)
        hint = QLabel(
            "กรอกข้อมูลหน้าปกรายงานครั้งเดียว โปรแกรมจะจำค่าไว้สำหรับครั้งถัดไป "
            "ทั้ง PDF และ Excel จะใช้เลขที่เอกสาร Revision และวันที่ชุดเดียวกัน")
        hint.setObjectName("caption")
        hint.setWordWrap(True)
        form.addWidget(hint)
        grid = QFormLayout()
        grid.setVerticalSpacing(13)
        for key,label in self.FIELDS:
            default = ("BOM-001" if key == "document_no" else
                       "00" if key == "revision" else
                       datetime.now().strftime("%d/%m/%Y") if key == "date" else "")
            control = QLineEdit(str(settings.value("report/"+key, default)))
            control.setMinimumWidth(305)
            if key in ("author", "institution"):
                control.setPlaceholderText("กรอกข้อมูลสำหรับหน้ารายงาน")
            self.inputs[key] = control
            grid.addRow(label, control)
        form.addLayout(grid)
        note = QLabel(
            "เอกสารจัดรูปแบบสำหรับรายงานวิศวกรรม สถานะเป็น DRAFT "
            "ราคาที่ยังไม่ทราบจะแสดงเป็น — และไม่ถูกรวมเป็นศูนย์")
        note.setWordWrap(True)
        note.setObjectName("hint")
        form.addWidget(note)
        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        controls.button(QDialogButtonBox.StandardButton.Ok).setText("ต่อไป: เลือกที่บันทึก")
        controls.button(QDialogButtonBox.StandardButton.Cancel).setText("ยกเลิก")
        controls.accepted.connect(self.accept)
        controls.rejected.connect(self.reject)
        form.addWidget(controls)

    def values(self):
        settings = QSettings("CraneVehicle", "BOMManager")
        result = {key:control.text().strip() for key,control in self.inputs.items()}
        for key,value in result.items():
            settings.setValue("report/"+key, value)
        settings.sync()
        return result


class BOMWindow(QMainWindow):
    def __init__(self, auto_load=True, debugger=None):
        super().__init__()
        self.debugger = debugger or bom_debug.DebugReporter(version=VERSION)
        self.setWindowTitle(f"Crane Vehicle BOM Manager — Minimal Engineering v{VERSION}")
        self.resize(1580, 960)
        self.setMinimumSize(1180, 750)
        self.payload = {"schemaVersion": 1, "project": "รถไฟฟ้าพร้อมเครน",
                        "currency": "THB", "items": [], "steel_members": []}
        self.sha = None
        self.base_payload = None  # shared GitHub ancestor for three-way merge
        self.dirty = False
        self.revision = 0
        self.last_reorder_state = None
        self.edit_dialog_active = False
        self.busy = False
        self.jobs = set()
        try:
            self.token = keyring.get_password(SERVICE, "github-token")
        except Exception as exc:
            self.token = None
            self.debugger.exception("credentials", "CREDENTIAL_READ_FAILED", exc)
        if self.token:
            self.debugger.register_secret(self.token)
        self.update_info = None
        self.downloading = False
        self.cancel_download = threading.Event()
        self.cache_path = self._cache_path()
        self._lock_registry = None
        self._lock_notice = None
        self.nav_buttons = []
        self.zoom_factor = theme.current_scale()
        self.last_git_ok = None
        self.last_github_sync_at = None
        self.sync_paused_conflict = False
        self.auto_sync_enabled = QSettings("CraneVehicle", "BOMManager").value(
            "sync/auto_enabled", True, type=bool)
        self.auto_sync_delay_ms = 90_000  # debounce bursts of user edits
        self.auto_sync_timer = QTimer(self)
        self.auto_sync_timer.setSingleShot(True)
        self.auto_sync_timer.timeout.connect(self._autosync_if_needed)
        self.auto_sync_retry_timer = QTimer(self)
        self.auto_sync_retry_timer.setInterval(180_000)
        self.auto_sync_retry_timer.timeout.connect(self._autosync_if_needed)
        self.auto_sync_retry_timer.start()
        # GitHub is the shared source of truth across PCs. Poll only when
        # this machine has no unsynced edits, to avoid overwriting a draft.
        self.remote_refresh_timer = QTimer(self)
        self.remote_refresh_timer.setInterval(120_000)
        self.remote_refresh_timer.timeout.connect(self._refresh_remote_if_clean)
        self.remote_refresh_timer.start()
        self._make_ui()
        self._setup_readability()
        self._read_cache()
        self.render_all()
        # A crash leaves a durable local draft. Retry safely using GitHub SHA,
        # never replace a recovered dirty draft with a remote download.
        if self.dirty:
            self._schedule_auto_sync()
        self.debugger.event("INFO", "application", "APP_STARTED",
                            f"Minimal Engineering desktop v{VERSION} started")
        if auto_load:
            # Every real launch checks GitHub without requiring a click.
            # Tests can disable the delayed updater request to stay deterministic.
            QTimer.singleShot(0, self._startup_sync)
            if os.environ.get("BOM_MANAGER_DISABLE_STARTUP_UPDATE_CHECK") != "1":
                QTimer.singleShot(1500, lambda: self.check_version(silent=True))

    @staticmethod
    def _cache_path():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
        folder = Path(base) / "CraneVehicleBOMManager"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / "draft.json"

    def _read_cache(self):
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            bom_core.ensure_doc(data["payload"])
            self.payload = data["payload"]
            self.sha = data.get("sha")
            self.base_payload = data.get("base_payload")
            if not data.get("dirty") and self.base_payload is None:
                self.base_payload = copy.deepcopy(self.payload)
            self.dirty = bool(data.get("dirty"))
        except (OSError, KeyError, TypeError, ValueError):
            return

    def _write_cache(self):
        temp = self.cache_path.with_suffix(".tmp")
        data = {"payload": self.payload, "sha": self.sha, "dirty": self.dirty,
                "base_payload": self.base_payload,
                "savedAt": datetime.now(timezone.utc).isoformat()}
        try:
            with open(temp, "w", encoding="utf-8") as output:
                json.dump(data, output, ensure_ascii=False, indent=2)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temp, self.cache_path)
        except OSError as exc:
            self.set_status(f"เตือน: เก็บฉบับร่างในเครื่องไม่สำเร็จ: {exc}")

    def _button(self, text, callback, role=None):
        widget = QPushButton(text)
        if role:
            widget.setObjectName(role)
        widget.clicked.connect(callback)
        return widget

    @staticmethod
    def _label(text, object_name=None):
        label = QLabel(text)
        if object_name:
            label.setObjectName(object_name)
        return label

    def _make_ui(self):
        root = QWidget()
        root.setObjectName("main")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(282)
        self.sidebar_frame = sidebar
        left = QVBoxLayout(sidebar)
        left.setContentsMargins(17, 26, 17, 20)
        left.setSpacing(10)
        left.addWidget(self._label("◈   BOM Manager", "logo"))
        left.addWidget(self._label("CRANE VEHICLE PROJECT", "sidebarCaption"))
        left.addSpacing(18)
        left.addWidget(self._label("เมนูหลัก / WORKSPACE", "sidebarCaption"))
        labels = [
            "⌂    หน้าหลัก",
            "▤    รายการอุปกรณ์ (BOM)",
            "▦    น้ำหนักรวม / โครงสร้าง",
            "⌁    สายไฟและการเชื่อมต่อ",
            "▣    จัดซื้อและราคา",
            "⇩    รายงาน (PDF / Excel)",
            "⚙    ตรวจสอบระบบ",
        ]
        for i, name in enumerate(labels):
            button = self._button(name, lambda _checked=False, n=i: self.show_page(n))
            button.setObjectName("nav")
            button.setProperty("active", i == 0)
            button.setMinimumHeight(48)
            left.addWidget(button)
            self.nav_buttons.append(button)
        left.addStretch()
        left.addWidget(self._label("การแสดงผล / READABILITY", "sidebarCaption"))
        left.addWidget(self._label("ขนาดตัวอักษร", "caption"))
        self.font_scale_selector = QComboBox()
        for value, caption in zip(theme.SCALE_OPTIONS, theme.SCALE_LABELS):
            self.font_scale_selector.addItem(caption, value)
        self.font_scale_selector.setCurrentIndex(
            theme.SCALE_OPTIONS.index(theme.current_scale()))
        self.font_scale_selector.currentIndexChanged.connect(self.change_font_scale)
        self.font_scale_selector.setToolTip("ปรับตัวอักษรทั้งโปรแกรม และจำค่าครั้งถัดไป")
        left.addWidget(self.font_scale_selector)
        left.addWidget(self._label("ฟอนต์ภาษาไทย", "caption"))
        self.font_family_selector = QComboBox()
        self.font_family_selector.addItems(list(theme.FONT_OPTIONS))
        self.font_family_selector.setCurrentText(theme.current_font())
        self.font_family_selector.currentTextChanged.connect(self.change_font_family)
        left.addWidget(self.font_family_selector)
        left.addWidget(self._label("Ctrl + / Ctrl -  ปรับขนาด", "sidebarCaption"))
        left.addSpacing(13)
        left.addWidget(self._label("SYSTEM STATUS", "sidebarCaption"))
        self.connection = self._label("●  ใช้งานในเครื่องได้", "sideStatus")
        left.addWidget(self.connection)
        version = self._label(f"Minimal Engineering  ·  v{VERSION}", "sidebarCaption")
        left.addWidget(version)
        layout.addWidget(sidebar)

        content = QWidget()
        content.setObjectName("content")
        right = QVBoxLayout(content)
        right.setContentsMargins(25, 22, 25, 16)
        right.setSpacing(15)
        top = QFrame()
        top.setObjectName("topbar")
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(20, 15, 20, 15)
        top_layout.setSpacing(8)
        heading_row = QHBoxLayout()
        heading_row.setSpacing(16)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        titles.addWidget(self._label("BOM Manager  /  Engineering Workspace", "sectionTitle"))
        self.top_project_label = self._label("กำลังโหลดข้อมูลโครงการ…", "caption")
        titles.addWidget(self.top_project_label)
        self.cloud_header_status = self._label(
            "GitHub Cloud: กำลังตรวจสอบการเชื่อมต่อ", "caption")
        titles.addWidget(self.cloud_header_status)
        heading_row.addLayout(titles, 1)

        # Keep the updater available on EVERY page, not hidden under Reports/GitHub.
        update_controls = QVBoxLayout()
        update_controls.setSpacing(5)
        update_heading = QHBoxLayout()
        update_heading.setSpacing(9)
        self.version_label = self._label(f"เวอร์ชัน v{VERSION}", "caption")
        update_heading.addWidget(self.version_label)
        self.update_btn = self._button("ตรวจสอบอัปเดต", self.check_version)
        self.update_btn.setToolTip("ตรวจสอบเวอร์ชันใหม่จาก GitHub")
        update_heading.addWidget(self.update_btn)
        update_controls.addLayout(update_heading)
        self.install_btn = self._button("ดาวน์โหลดและอัปเดต", self.install_update, "success")
        self.install_btn.setEnabled(False)
        self.install_btn.setVisible(False)
        self.install_btn.setToolTip("จะเปิดได้เมื่อพบ BOM Manager เวอร์ชันใหม่")
        update_controls.addWidget(self.install_btn)
        heading_row.addLayout(update_controls)
        top_layout.addLayout(heading_row)
        action_row = QHBoxLayout()
        action_row.setSpacing(9)
        action_row.addStretch()
        action_row.addWidget(self._button("+ เพิ่มอุปกรณ์",
                                           lambda: self.edit_record("items"), "primary"))
        action_row.addWidget(self._button("ส่งออก PDF / Excel",
                                           lambda: self.show_page(5)))
        action_row.addWidget(self._button("รับข้อมูล GitHub ล่าสุด",
                                           self.load_remote))
        self.sync_btn = self._button("ซิงก์ข้อมูลตอนนี้", self.sync_now, "primary")
        self.sync_btn.setToolTip(
            "หากมีข้อมูลแก้ไขจะบันทึกไป GitHub; หากไม่มีจะดึงข้อมูลใหม่จาก GitHub")
        action_row.addWidget(self.sync_btn)
        top_layout.addLayout(action_row)
        right.addWidget(top)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._scrolling_dashboard(self._build_dashboard()))
        self.stack.addWidget(self._build_bom())
        self.stack.addWidget(self._scrolling_dashboard(self._build_steel()))
        self.stack.addWidget(self._build_wiring())
        self.stack.addWidget(self._build_purchases())
        self.stack.addWidget(self._scrolling_dashboard(self._build_sync()))
        self.stack.addWidget(self._build_diagnostics())
        right.addWidget(self.stack, 1)

        footer = QHBoxLayout()
        self.status = self._label("พร้อมใช้งาน", "status")
        footer.addWidget(self.status, 1)
        self.data_status = self._label("GitHub · ยังไม่ได้โหลด", "status")
        footer.addWidget(self.data_status)
        right.addLayout(footer)
        layout.addWidget(content, 1)

    @staticmethod
    def _scrolling_dashboard(page):
        """Keep the enlarged dashboard usable on 768px-high laptops."""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setStyleSheet("QScrollArea { border: 0; background: #F5F8FC; }")
        area.setWidget(page)
        return area

    def _setup_readability(self):
        for shortcut, slot in (
            ("Ctrl++", self.increase_font_scale),
            ("Ctrl+=", self.increase_font_scale),
            ("Ctrl+-", self.decrease_font_scale),
            ("Ctrl+0", self.reset_font_scale),
        ):
            action = QShortcut(QKeySequence(shortcut), self)
            action.activated.connect(slot)
        export_shortcut = QShortcut(QKeySequence("Ctrl+E"), self)
        export_shortcut.activated.connect(lambda: self.show_page(5))
        self._apply_readability_metrics()

    def _apply_readability_metrics(self):
        """Spacing follows text zoom to prevent Thai glyph clipping in rows."""
        zoom = self.zoom_factor
        self.sidebar_frame.setFixedWidth(round(245 * zoom))
        row_h = round(53 * zoom)
        header_h = round(68 * zoom)
        for table in (self.category_table, self.bom_table, self.steel_table,
                      self.steel_summary_table, self.frame_weight_table,
                      self.wire_table, self.purchase_table,
                      self.debug_checks, self.debug_events):
            table.verticalHeader().setDefaultSectionSize(row_h)
            table.horizontalHeader().setFixedHeight(header_h)
        for card in self.cards.values():
            card.setMinimumHeight(round(112 * zoom))
        for button in getattr(self, "category_buttons", {}).values():
            button.setMinimumHeight(round(67 * zoom))

    def change_font_scale(self, index):
        if index < 0:
            return
        scale = self.font_scale_selector.itemData(index)
        if scale is None:
            return
        self.zoom_factor = float(scale)
        theme.save_appearance(scale=self.zoom_factor)
        theme.apply_theme(QApplication.instance(), scale=self.zoom_factor)
        self._apply_readability_metrics()

    def change_font_family(self, family):
        if family not in theme.FONT_OPTIONS:
            return
        theme.save_appearance(font_family=family)
        theme.apply_theme(QApplication.instance(), scale=self.zoom_factor,
                          font_family=family)
        self._apply_readability_metrics()

    def increase_font_scale(self):
        index = self.font_scale_selector.currentIndex()
        if index < self.font_scale_selector.count()-1:
            self.font_scale_selector.setCurrentIndex(index+1)

    def decrease_font_scale(self):
        index = self.font_scale_selector.currentIndex()
        if index > 0:
            self.font_scale_selector.setCurrentIndex(index-1)

    def reset_font_scale(self):
        self.font_scale_selector.setCurrentIndex(
            theme.SCALE_OPTIONS.index(theme.DEFAULT_SCALE))

    def _page(self, title, caption):
        page = QWidget()
        page.setObjectName("page")
        box = QVBoxLayout(page)
        box.setContentsMargins(1, 3, 1, 2)
        box.setSpacing(14)
        box.addWidget(self._label(title, "pageTitle"))
        box.addWidget(self._label(caption, "caption"))
        return page, box

    def _panel(self, title, parent_layout, stretch=0):
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 17, 18, 19)
        layout.setSpacing(12)
        layout.addWidget(self._label(title, "sectionTitle"))
        parent_layout.addWidget(panel, stretch)
        return layout

    @staticmethod
    def _table(headers, stretch_col=0):
        table = (ReorderTable(0, len(headers)) if headers and headers[0] == "BOM ID"
                 else QTableWidget(0, len(headers)))
        table.setHorizontalHeaderLabels(headers)
        table.setWordWrap(True)
        table.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
        table.horizontalHeader().setMinimumHeight(68)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(58)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setSectionResizeMode(
            stretch_col, QHeaderView.ResizeMode.Stretch)
        table.setSortingEnabled(False)
        return table

    def filter_category(self, category):
        self.show_page(1)
        self.search.clear()
        self.price_filter.setCurrentText("ทุกราคา")
        if self.category.findText(category) >= 0:
            self.category.setCurrentText(category)
        else:
            self.category.setCurrentIndex(0)
            self.set_status(f"ยังไม่มีอุปกรณ์ในหมวด {category}")

    def _build_dashboard(self):
        """At-a-glance real BOM KPIs, actionable work queue and detail drill-down."""
        page, body = self._page(
            "ภาพรวมโครงการ",
            "PROJECT OVERVIEW   /   ตัวเลขจริงจาก BOM และงานที่ต้องติดตาม")

        hero = QFrame()
        hero.setObjectName("hero")
        line = QHBoxLayout(hero)
        line.setContentsMargins(23, 18, 23, 18)
        line.setSpacing(20)
        heading = QVBoxLayout()
        heading.setSpacing(7)
        heading.addWidget(self._label("CRANE VEHICLE  /  ENGINEERING BOM", "caption"))
        self.hero_project_label = self._label("โครงการรถขนซากสัตว์พร้อมเครน", "heroTitle")
        self.hero_project_label.setWordWrap(True)
        heading.addWidget(self.hero_project_label)
        heading.addWidget(self._label(
            "ดูภาพรวมงบประมาณและความคืบหน้าจัดซื้อได้ในหน้าเดียว",
            "heroSubtitle"))
        self.dashboard_access_label = self._label(
            "เปิดดูได้โดยไม่ต้องใช้ Token • การแก้ไขโดยไม่มีสิทธิ์จะบันทึกเป็นฉบับร่างในเครื่อง",
            "hint")
        self.dashboard_access_label.setWordWrap(True)
        heading.addWidget(self.dashboard_access_label)
        line.addLayout(heading, 1)
        quick = QVBoxLayout()
        quick.setSpacing(9)
        self.dashboard_cloud_badge = self._label("● กำลังตรวจสอบ GitHub", "syncPill")
        self.dashboard_cloud_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        quick.addWidget(self.dashboard_cloud_badge)
        self.dashboard_sync_time = self._label("ยังไม่เคยซิงก์ในรอบนี้", "caption")
        self.dashboard_sync_time.setAlignment(Qt.AlignmentFlag.AlignCenter)
        quick.addWidget(self.dashboard_sync_time)
        quick.addWidget(self._button("เปิดรายการอุปกรณ์  →",
                                     lambda: self.show_page(1), "primary"))
        quick.addWidget(self._button("ส่งออกรายงาน", lambda: self.show_page(5)))
        line.addLayout(quick)
        body.addWidget(hero)

        body.addWidget(self._label("ภาพรวมล่าสุด  /  PROJECT SNAPSHOT", "sectionTitle"))
        main_metrics = QGridLayout()
        main_metrics.setHorizontalSpacing(12)
        main_metrics.setVerticalSpacing(12)
        self.cards = {}
        for column, (key, label, tint, symbol, target) in enumerate((
            ("items", "อุปกรณ์ทั้งหมด", "#1768D2", "▣", "items"),
            ("known_cost", "มูลค่าที่ทราบ (บาท)", "#7652BB", "฿", "priced"),
        )):
            card = Card(label, tint=tint, symbol=symbol)
            card.clicked.connect(lambda t=target: self.show_metric(t))
            self.cards[key] = card
            main_metrics.addWidget(card, 0, column)
        self.pending_actions_card = Card(
            "อุปกรณ์ที่ต้องติดตาม", tint="#B05F20", symbol="!")
        self.pending_actions_card.clicked.connect(
            lambda: self.show_dashboard_task("pending_order"))
        main_metrics.addWidget(self.pending_actions_card, 0, 2)
        for col in range(3):
            main_metrics.setColumnStretch(col, 1)
        body.addLayout(main_metrics)

        tasks = self._panel("งานที่ต้องติดตาม   /   ACTION REQUIRED", body)
        self.task_summary_label = self._label(
            "กําลังตรวจสอบรายการค้างจาก BOM และการจัดซื้อ…", "hint")
        self.task_summary_label.setWordWrap(True)
        tasks.addWidget(self.task_summary_label)
        task_grid = QGridLayout()
        task_grid.setHorizontalSpacing(10)
        task_grid.setVerticalSpacing(10)
        self.task_buttons = {}
        task_info = (
            ("missing_price", "ยังไม่มีราคา", "ไปตรวจสอบราคา"),
            ("missing_supplier", "ยังไม่มีผู้ขาย", "ไปเลือกร้านค้า"),
            ("pending_order", "ยังสั่งซื้อไม่ครบ", "ดูรายการจัดซื้อ"),
            ("pending_receipt", "สั่งแล้วแต่ยังรับไม่ครบ", "ดูความคืบหน้า"),
        )
        for index, (key, label, action) in enumerate(task_info):
            button = self._button(
                f"{label}   0 รายการ     → {action}",
                lambda _checked=False, kind=key: self.show_dashboard_task(kind),
                "taskAction")
            button.setMinimumHeight(59)
            button.setToolTip("เปิดหน้ารายการที่เกี่ยวข้อง")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setProperty("taskKey", key)
            self.task_buttons[key] = button
            task_grid.addWidget(button, index//2, index%2)
        task_grid.setColumnStretch(0, 1)
        task_grid.setColumnStretch(1, 1)
        tasks.addLayout(task_grid)
        self.task_footer = self._label(
            "จำนวนที่ยังไม่ได้สั่งคำนวณจากสถานะจัดซื้อที่ยืนยันแล้ว "
            "• ไม่นับสถานะวางแผนหรือขอราคาเป็นการสั่งซื้อ", "hint")
        self.task_footer.setWordWrap(True)
        tasks.addWidget(self.task_footer)

        details = self._panel("ข้อมูลเพิ่มเติม  /  BOM DETAILS", body)
        secondary = QGridLayout()
        secondary.setHorizontalSpacing(10)
        secondary.setVerticalSpacing(10)
        for col, (key, label, tint, symbol, target) in enumerate((
            ("priced", "มีราคาแล้ว", "#13835C", "✓", "priced"),
            ("missing", "ยังไม่มีราคา", "#B74A37", "!", "missing"),
            ("wires", "รายการเชื่อมต่อสาย", "#377FB5", "⌁", "wiring"),
            ("purchase_count", "รายการจัดซื้อ", "#A46B20", "▤", "purchases"),
        )):
            card = Card(label, tint=tint, symbol=symbol)
            card.clicked.connect(lambda t=target: self.show_metric(t))
            self.cards[key] = card
            secondary.addWidget(card, 0, col)
            secondary.setColumnStretch(col, 1)
        details.addLayout(secondary)

        panel = self._panel("หมวดอุปกรณ์   ·   เลือกเพื่อดูรายการ", body)
        tabs = QTabWidget()
        self.category_tabs = tabs
        categories_page = QWidget()
        grid = QGridLayout(categories_page)
        grid.setContentsMargins(11, 13, 11, 13)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self.category_buttons = {}
        for i, category in enumerate(bom_categories.CATEGORY_ORDER):
            button = self._button(
                category, lambda _checked=False, cat=category: self.filter_category(cat),
                "categoryAction")
            button.setMinimumHeight(68)
            button.setToolTip("เปิดรายการหมวด " + category)
            grid.addWidget(button, i//4, i%4)
            self.category_buttons[category] = button
        for column in range(4):
            grid.setColumnStretch(column, 1)
        tabs.addTab(categories_page, "หมวดทั้งหมด")
        detail_page = QWidget()
        details_layout = QVBoxLayout(detail_page)
        self.category_table = self._table(["หมวดอุปกรณ์", "จำนวนรายการ"], 0)
        self.category_table.setColumnWidth(1, 150)
        self.category_table.cellDoubleClicked.connect(self.open_category_from_dashboard)
        self.category_table.setToolTip("ดับเบิลคลิกหมวดเพื่อเปิดรายการ")
        details_layout.addWidget(self.category_table)
        tabs.addTab(detail_page, "ดูเป็นตาราง")
        panel.addWidget(tabs, 1)

        quality = self._panel("ความครบถ้วนของข้อมูลราคา", body)
        progress = QHBoxLayout()
        self.price_label = self._label("กรอกราคาแล้ว 0 รายการ", "caption")
        progress.addWidget(self.price_label)
        self.price_progress = QProgressBar()
        self.price_progress.setTextVisible(False)
        progress.addWidget(self.price_progress, 1)
        quality.addLayout(progress)
        self.budget_note = self._label(
            "ยอดรวมที่ทราบราคา ไม่รวมรายการที่ยังไม่มีราคา", "hint")
        self.budget_note.setWordWrap(True)
        quality.addWidget(self.budget_note)
        purchasing = self._panel("ภาพรวมงบประมาณและความคืบหน้าจัดซื้อ", body)
        self.purchase_budget_label = self._label("กำลังสรุปงบประมาณจัดซื้อ…", "caption")
        self.purchase_budget_label.setWordWrap(True)
        purchasing.addWidget(self.purchase_budget_label)
        self.purchase_dashboard_progress = QProgressBar()
        self.purchase_dashboard_progress.setRange(0, 100)
        purchasing.addWidget(self.purchase_dashboard_progress)
        self.purchase_dashboard_note = self._label(
            "ยอดประมาณการที่ยังขาดราคาไม่ถูกนับเป็นศูนย์; กดดูรายการที่หน้า 'จัดซื้อ'", "hint")
        self.purchase_dashboard_note.setWordWrap(True)
        purchasing.addWidget(self.purchase_dashboard_note)
        return page

    def show_dashboard_task(self, kind):
        """Open a relevant real table/filter, without mutating any BOM data."""
        if kind in ("missing_price", "missing_supplier"):
            self.show_page(1)
            self.search.clear()
            self.category.setCurrentIndex(0)
            self.price_filter.setCurrentText(
                "ไม่มีราคา" if kind == "missing_price" else "ไม่มีผู้ขาย")
        elif kind in ("pending_order", "pending_receipt"):
            self.show_page(4)
            if kind == "pending_order":
                self.set_status("เปิดรายการจัดซื้อแล้ว • ใช้ปุ่มเพิ่มยอดสั่งซื้อเพื่อดำเนินการ")
            else:
                self.set_status("เปิดรายการจัดซื้อแล้ว • ตรวจสถานะและจำนวนรับจริง")
        else:
            raise ValueError("Unknown dashboard task")

    def _table_panel(self, body, title):
        return self._panel(title, body, stretch=1)

    def _build_bom(self):
        page, body = self._page(
            "รายการอุปกรณ์ (BOM)",
            "เลือกอุปกรณ์ ตรวจสอบ Part Number และราคา หรือดับเบิลคลิกเพื่อแก้ไข")

        actions = QHBoxLayout()
        actions.addWidget(self._button("+ เพิ่มอุปกรณ์", lambda: self.edit_record("items"), "primary"))
        actions.addWidget(self._button("แก้ไขรายการ", lambda: self.edit_record("items", True)))
        actions.addWidget(self._button("ลบที่เลือก", lambda: self.delete_record("items"), "danger"))
        self.lock_btn = self._button("🔒 ล็อก / 🔓 ปลดล็อก", self.toggle_item_lock)
        self.lock_btn.setToolTip("รายการที่เพิ่มในโปรแกรมจะล็อกอัตโนมัติ · ล็อกแล้วแก้/ลบไม่ได้ "
                                 "และถ้าถูกแก้จากภายนอกโปรแกรมจะกู้คืนให้")
        actions.addWidget(self.lock_btn)
        actions.addStretch()
        actions.addWidget(self._button("ออกเอกสาร PDF / Excel",
                                       lambda: self.show_page(5)))
        body.addLayout(actions)
        ordering = QHBoxLayout()
        ordering.addWidget(self._label("จัดลำดับรายการด้วย ↑ ↓ หรือลากวางแถว", "hint"))
        ordering.addStretch()
        self.move_up_btn = self._button("↑ เลื่อนขึ้น", lambda: self.move_bom_item(-1))
        self.move_down_btn = self._button("↓ เลื่อนลง", lambda: self.move_bom_item(1))
        for button in (self.move_up_btn, self.move_down_btn):
            button.setToolTip("จัดลำดับอุปกรณ์โดยไม่แก้ BOM ID")
            ordering.addWidget(button)
        ordering.addWidget(self._button("↶ ย้อนลำดับ", self.undo_bom_order))
        body.addLayout(ordering)

        filters = self._panel("ค้นหาและกรองรายการ", body)
        search_row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("ค้นหาชื่ออุปกรณ์ / รุ่น / Part Number / รหัส BOM…")
        self.search.textChanged.connect(self.render_bom)
        search_row.addWidget(self.search, 4)
        self.category = QComboBox()
        self.category.addItem("ทุกหมวด")
        self.category.currentIndexChanged.connect(self.render_bom)
        search_row.addWidget(self.category, 2)
        filters.addLayout(search_row)
        filter_row = QHBoxLayout()
        self.price_filter = QComboBox()
        self.price_filter.addItems(["ทุกราคา", "มีราคา", "ไม่มีราคา", "ไม่มีผู้ขาย"])
        self.price_filter.currentIndexChanged.connect(self.render_bom)
        filter_row.addWidget(self.price_filter)
        self.group_mode = QComboBox()
        self.group_mode.addItems(["จัดกลุ่มตามระบบ", "แสดงรายการต่อเนื่อง"])
        self.group_mode.currentIndexChanged.connect(self.render_bom)
        self.group_mode.setToolTip("ปรับรูปแบบแสดงผล โดยไม่เปลี่ยนรายการหรือหมวดจริง")
        filter_row.addWidget(self.group_mode)
        self.visible_count_label = self._label("กำลังโหลดรายการ…", "caption")
        filter_row.addWidget(self.visible_count_label)
        filter_row.addStretch()
        filters.addLayout(filter_row)

        table_box = self._table_panel(body, "รายการวัสดุและอุปกรณ์")
        self.bom_table = self._table(
            ["BOM ID", "ชื่ออุปกรณ์ / รุ่น", "หมวดระบบ", "Part Number",
             "จำนวน", "หน่วย", "ราคา/หน่วย (บาท)", "รวม (บาท)", "สถานะ",
             "น้ำหนัก/หน่วย (kg)", "น้ำหนักรวม (kg)"], 1)
        for i, w in {0: 84, 2: 170, 3: 140, 4: 74, 5: 65,
                     6: 132, 7: 135, 8: 160, 9: 135, 10: 130}.items():
            self.bom_table.setColumnWidth(i, w)
        self.bom_table.setToolTip("เลือกแถวแล้วกดแก้ไขรายการ หรือดับเบิลคลิก")
        self.bom_table.cellDoubleClicked.connect(
            lambda *_: self.edit_record("items", True))
        self.bom_table.setDragEnabled(True)
        self.bom_table.setAcceptDrops(True)
        self.bom_table.setDropIndicatorShown(True)
        self.bom_table.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.bom_table.drop_requested.connect(self.move_bom_to_display_row)
        table_box.addWidget(self.bom_table)
        footer = QHBoxLayout()
        footer.addWidget(self._label(
            "ราคา “—” หมายถึงยังไม่มีข้อมูล ไม่ใช่ราคา 0 บาท", "hint"))
        footer.addStretch()
        footer.addWidget(self._button("สร้างรายการจัดซื้อจากที่เลือก",
                                      self.purchase_selected))
        table_box.addLayout(footer)
        return page

    def _build_steel(self):
        page, body = self._page(
            "น้ำหนักรวมอุปกรณ์และโครงสร้าง",
            "TOTAL MASS REGISTER  /  บันทึกน้ำหนักจริงที่ทราบและรวมเป็นกิโลกรัม")
        tabs = QTabWidget()
        self.steel_tabs = tabs
        tabs.addTab(self._build_mass_register(), "น้ำหนักรวม")
        tabs.addTab(self._build_steel_cutlist(), "Cut List (ขั้นสูง)")
        body.addWidget(tabs, 1)
        return page

    def _build_mass_register(self):
        page = QWidget()
        body = QVBoxLayout(page)
        body.setContentsMargins(5, 8, 5, 5)
        body.setSpacing(14)

        intro = QLabel(
            "เลือกเพิ่มชิ้นส่วนได้ 2 แบบ: เหล็กกล่อง/หน้าตัดให้กรอกความยาวและน้ำหนักต่อเมตร (kg/m); "
            "ชิ้นส่วนอื่นให้กรอกน้ำหนักต่อชิ้นเอง ระบบจะรวมเป็นกิโลกรัมเท่านั้น "
            "ไม่คำนวณการพลิกคว่ำ/เสถียรภาพ")
        intro.setObjectName("hint")
        intro.setWordWrap(True)
        body.addWidget(intro)

        mass_panel = self._panel("สรุปน้ำหนัก / TOTAL MASS SUMMARY", body)
        mass_grid = QGridLayout()
        mass_grid.setHorizontalSpacing(12)
        mass_grid.setVerticalSpacing(12)
        self.mass_equipment_card = Card(
            "น้ำหนักอุปกรณ์ BOM (kg)", "—", "#1768D2", "⚖")
        self.mass_frame_card = Card(
            "น้ำหนักโครงสร้าง (kg)", "—", "#13835C", "▦")
        self.mass_total_card = Card(
            "น้ำหนักรวมที่ทราบ (kg)", "—", "#A46B20", "Σ")
        self.mass_equipment_card.clicked.connect(
            lambda: self.open_mass_details("equipment"))
        self.mass_frame_card.clicked.connect(
            lambda: self.open_mass_details("frame"))
        self.mass_total_card.clicked.connect(
            lambda: self.open_mass_details("total"))
        for col, card in enumerate((
                self.mass_equipment_card, self.mass_frame_card, self.mass_total_card)):
            mass_grid.addWidget(card, 0, col)
            mass_grid.setColumnStretch(col, 1)
        mass_panel.addLayout(mass_grid)

        weight_actions = QHBoxLayout()
        weight_actions.addWidget(self._button(
            "＋ เลือกอุปกรณ์จาก BOM แล้วใส่น้ำหนัก",
            self.open_weight_manager, "primary"))
        self.mass_weight_count_label = self._label(
            "เลือกรายการจาก BOM แล้วกรอกน้ำหนักต่อหน่วย", "caption")
        self.mass_weight_count_label.setWordWrap(True)
        weight_actions.addWidget(self.mass_weight_count_label, 1)
        mass_panel.addLayout(weight_actions)
        self.mass_rollup_note = self._label(
            "น้ำหนักรวม = จำนวนใน BOM × น้ำหนักต่อหน่วย + น้ำหนักโครงสร้างที่บันทึก", "hint")
        self.mass_rollup_note.setWordWrap(True)
        mass_panel.addWidget(self.mass_rollup_note)

        frame_panel = self._table_panel(body, "น้ำหนักโครงสร้าง / ชิ้นส่วนที่เพิ่มเอง")
        frame_actions = QHBoxLayout()
        frame_actions.addWidget(self._button(
            "＋ เพิ่มชิ้นส่วนโครงสร้าง", self.add_frame_weight, "primary"))
        frame_actions.addWidget(self._button("แก้ไขน้ำหนัก", self.edit_frame_weight))
        frame_actions.addWidget(self._button("ลบรายการ", self.delete_frame_weight, "danger"))
        frame_actions.addWidget(self._button("เปิดลิงก์สินค้า ↗", self.open_selected_frame_link))
        frame_actions.addStretch()
        frame_panel.addLayout(frame_actions)
        self.frame_weight_table = self._table(
            ["ID", "ชิ้นส่วนโครงสร้าง", "วัสดุ / ขนาด", "จำนวน",
             "น้ำหนัก/ชิ้น (kg)", "น้ำหนักรวม (kg)", "ลิงก์สินค้า", "หมายเหตุ"], 1)
        for col, width in {0: 60, 1: 190, 2: 190, 3: 75,
                           4: 125, 5: 125, 6: 115, 7: 190}.items():
            self.frame_weight_table.setColumnWidth(col, width)
        self.frame_weight_table.cellDoubleClicked.connect(
            lambda *_: self.edit_frame_weight())
        frame_panel.addWidget(self.frame_weight_table)
        body.addWidget(self._label(
            "น้ำหนักที่เว้นว่างจะไม่ถูกเดาและไม่ถูกรวมในยอดรวมที่ทราบ "
            "เพิ่มลิงก์สินค้า/ร้านเหล็กได้ในแต่ละรายการ", "hint"))
        return page

    def _build_steel_cutlist(self):
        page, body = self._page(
            "รายการตัดเหล็ก (ขั้นสูง) / Steel Cut List",
            "เพิ่มรายการเหล็กแต่ละขนาด แล้วสรุปจำนวนชิ้น ความยาวที่ต้องใช้ และจำนวนท่อนมาตรฐาน")
        actions = QHBoxLayout()
        actions.addWidget(self._button("+ เพิ่มชิ้นส่วนเหล็ก",
                                       lambda: self.edit_record("steel_members"), "primary"))
        actions.addWidget(self._button("แก้ไขรายการ",
                                       lambda: self.edit_record("steel_members", True)))
        actions.addWidget(self._button("ลบรายการ",
                                       lambda: self.delete_record("steel_members"), "danger"))
        actions.addWidget(self._button("เปิดลิงก์สินค้า ↗",
                                       self.open_selected_steel_link))
        actions.addStretch()
        body.addLayout(actions)
        intro = self._label(
            "เพิ่มรายการจากแบบ SolidWorks ได้ 2 โหมด: "
            "① เหล็กกล่อง/หน้าตัด — ใส่จำนวนและความยาวเพื่อรวมเมตรและประมาณจำนวนท่อน "
            "② ชิ้นส่วนอื่น — กรอกน้ำหนักต่อชิ้นเอง เช่น แผ่นยึดหรือฐานมอเตอร์ "
            "ทั้งสองโหมดรวมเป็นน้ำหนักโครงสร้างได้ โดยไม่แก้ BOM อุปกรณ์เดิม", "caption")
        intro.setWordWrap(True)
        body.addWidget(intro)
        mass_panel = self._panel(
            "น้ำหนักรวมอุปกรณ์และโครงสร้าง / TOTAL MASS ROLL-UP", body)
        mass_grid = QGridLayout()
        mass_grid.setHorizontalSpacing(12)
        mass_grid.setVerticalSpacing(12)
        self.cutlist_mass_equipment_card = Card(
            "น้ำหนักอุปกรณ์ BOM (kg)", "—", "#1768D2", "⚖")
        self.cutlist_mass_frame_card = Card(
            "น้ำหนักโครงสร้างที่ทราบ (kg)", "—", "#13835C", "▦")
        self.cutlist_mass_total_card = Card(
            "น้ำหนักรวมที่ทราบ (kg)", "—", "#A46B20", "Σ")
        self.cutlist_mass_equipment_card.clicked.connect(
            lambda: self.open_mass_details("equipment"))
        self.cutlist_mass_frame_card.clicked.connect(
            lambda: self.open_mass_details("frame"))
        self.cutlist_mass_total_card.clicked.connect(
            lambda: self.open_mass_details("total"))
        for col, card in enumerate((
                self.cutlist_mass_equipment_card, self.cutlist_mass_frame_card,
                self.cutlist_mass_total_card)):
            mass_grid.addWidget(card, 0, col)
            mass_grid.setColumnStretch(col, 1)
        mass_panel.addLayout(mass_grid)
        weight_actions = QHBoxLayout()
        weight_actions.addWidget(self._button(
            "＋ เลือกอุปกรณ์จาก BOM แล้วใส่น้ำหนัก",
            self.open_weight_manager, "primary"))
        self.cutlist_mass_weight_count_label = self._label(
            "บันทึกน้ำหนักต่อหน่วยจาก BOM เพื่อรวมอัตโนมัติ", "caption")
        self.cutlist_mass_weight_count_label.setWordWrap(True)
        weight_actions.addWidget(self.cutlist_mass_weight_count_label, 1)
        mass_panel.addLayout(weight_actions)
        self.cutlist_mass_rollup_note = self._label(
            "อุปกรณ์ BOM: กรอกน้ำหนักต่อหน่วย · เหล็กกล่อง: กรอกน้ำหนักอ้างอิง · "
            "ชิ้นส่วนอื่น: กรอกน้ำหนักต่อชิ้นเอง", "hint")
        self.cutlist_mass_rollup_note.setWordWrap(True)
        mass_panel.addWidget(self.cutlist_mass_rollup_note)
        dashboard = self._panel("Steel Weight Dashboard / ภาพรวมน้ำหนักเหล็ก", body)
        steel_kpis = QGridLayout()
        steel_kpis.setHorizontalSpacing(12)
        steel_kpis.setVerticalSpacing(12)
        self.steel_member_count_card = Card("รายการเหล็ก", "0", "#1768D2", "▤")
        self.steel_piece_count_card = Card("จำนวนชิ้นรวม", "0", "#13835C", "▦")
        self.steel_length_card = Card("ความยาวรวม (m)", "0.000", "#377FB5", "↔")
        self.steel_weight_card = Card("น้ำหนักที่คำนวณได้ (kg)", "—", "#A46B20", "⚖")
        self.steel_unknown_weight_card = Card("ความยาวที่ยังไม่ทราบน้ำหนัก (m)", "0.000", "#B74A37", "!")
        self.steel_member_count_card.setToolTip("จำนวนบรรทัดใน Cut List ไม่ใช่จำนวนชิ้นเหล็ก")
        self.steel_weight_card.setToolTip("รวมเฉพาะรายการที่กรอกข้อมูลความยาวและน้ำหนักอ้างอิงครบ")
        self.steel_unknown_weight_card.setToolTip("รายการนี้ยังไม่ถูกรวมในน้ำหนักรวม")
        for index, card in enumerate((
            self.steel_member_count_card, self.steel_piece_count_card,
            self.steel_length_card, self.steel_weight_card,
            self.steel_unknown_weight_card)):
            steel_kpis.addWidget(card, index // 3, index % 3)
        for col in range(3):
            steel_kpis.setColumnStretch(col, 1)
        dashboard.addLayout(steel_kpis)
        self.steel_totals_label = self._label("กำลังคำนวณรายการเหล็ก…", "sectionTitle")
        dashboard.addWidget(self.steel_totals_label)
        estimate = self._panel("ประมาณการจัดซื้อเหล็ก (แยกจากงบ BOM)", body)
        form = QGridLayout()
        self.steel_waste_input = QComboBox()
        for value in (0, 5, 10, 15, 20):
            self.steel_waste_input.addItem(f"{value}%", value)
        self.steel_waste_input.setCurrentIndex(1)
        self.steel_waste_input.currentIndexChanged.connect(self.render_steel)
        self.steel_unit_price_input = QLineEdit()
        self.steel_unit_price_input.setPlaceholderText("ไม่บังคับ เช่น 350")
        self.steel_unit_price_input.setToolTip("ราคาเหล็กต่อท่อนมาตรฐาน ใช้เป็นประมาณการคร่าว ๆ เท่านั้น")
        self.steel_unit_price_input.textChanged.connect(self.render_steel)
        form.addWidget(self._label("เผื่อเศษตัด", "caption"), 0, 0)
        form.addWidget(self.steel_waste_input, 0, 1)
        form.addWidget(self._label("ราคาเหล็กต่อท่อน (บาท)", "caption"), 0, 2)
        form.addWidget(self.steel_unit_price_input, 0, 3)
        estimate.addLayout(form)
        self.steel_estimate_label = self._label("ยังไม่มีข้อมูล", "hint")
        self.steel_estimate_label.setWordWrap(True)
        estimate.addWidget(self.steel_estimate_label)
        summary_panel = self._table_panel(body, "สรุปจำนวนและน้ำหนักตามชนิดชิ้นส่วน")
        self.steel_summary_table = self._table(
            ["วิธีน้ำหนัก", "วัสดุ / เกรด", "หน้าตัด", "ขนาด", "ท่อนมาตรฐาน\n(m)",
             "จำนวน\n(ชิ้น)", "ยาวรวม\n(m)", "น้ำหนักที่ทราบ\n(kg)",
             "ยังไม่ทราบน้ำหนัก\n(m)", "ยาวรวมเผื่อเศษ\n(m)", "จำนวนท่อน\n(ประมาณ)"], 2)
        self.steel_summary_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for col, width in {0: 150, 1: 180, 2: 145, 3: 145, 4: 110, 5: 85,
                           6: 105, 7: 125, 8: 130, 9: 120, 10: 125}.items():
            self.steel_summary_table.setColumnWidth(col, width)
        summary_panel.addWidget(self.steel_summary_table)
        detail = self._table_panel(body, "รายการโครงสร้าง / รายชิ้นส่วน")
        self.steel_table = self._table(
            ["ID", "ตำแหน่ง / ชิ้นส่วน", "วิธีน้ำหนัก", "วัสดุ / เกรด", "หน้าตัด",
             "ขนาดหน้าตัด", "จำนวน\n(ชิ้น)", "ยาว/ชิ้น\n(mm)", "ยาวรวม\n(m)",
             "อ้างอิงยาว\n(m)", "อ้างอิงหนัก\n(kg)", "น้ำหนัก/เมตร\n(kg/m)",
             "น้ำหนัก/ชิ้น\n(kg)", "น้ำหนักรวม\n(kg)", "ท่อนมาตรฐาน\n(m)",
             "ลิงก์สินค้า", "หมายเหตุ"], 1)
        for col, width in {0: 55, 1: 165, 2: 155, 3: 175, 4: 135, 5: 135,
                           6: 75, 7: 100, 8: 100, 9: 100, 10: 100, 11: 110,
                           12: 110, 13: 100, 14: 105, 15: 125, 16: 170}.items():
            self.steel_table.setColumnWidth(col, width)
        self.steel_table.cellDoubleClicked.connect(lambda *_: self.edit_record("steel_members", True))
        detail.addWidget(self.steel_table)
        note = self._label(
            "หมายเหตุ: จำนวนท่อนเป็นค่าประมาณจากความยาวรวมและเปอร์เซ็นต์เผื่อเศษ "
            "ยังไม่ใช่แผนตัดที่เหมาะที่สุด และไม่รวม kerf, ระยะต่อ/ซ้อน หรือชิ้นเศษที่นำกลับมาใช้ได้ "
            "ตรวจ Cut List จาก SolidWorks ก่อนสั่งซื้อจริง", "hint")
        note.setWordWrap(True)
        body.addWidget(note)
        return page

    def _build_wiring(self):
        page, body = self._page("Wiring Manager", "WIRING & TERMINAL SCHEDULE  /  แบบร่าง ต้องตรวจสอบก่อนประกอบ")
        actions = QHBoxLayout()
        actions.addWidget(self._button("+ เพิ่มจุดต่อ", lambda: self.edit_record("wiring"), "primary"))
        actions.addWidget(self._button("แก้ไข", lambda: self.edit_record("wiring", True)))
        actions.addWidget(self._button("ลบ", lambda: self.delete_record("wiring"), "danger"))
        actions.addStretch()
        actions.addWidget(self._button("ตรวจสอบข้อมูล", self.check_wiring))
        actions.addWidget(self._button("ดูแผนภาพ", self.preview_wiring))
        actions.addWidget(self._button("ส่งออก Draw.io", lambda: self.export("drawio")))
        body.addLayout(actions)
        section = self._table_panel(body, "รายการสายและขั้วต่อ")
        self.wire_table = self._table(
            ["ID", "ต้นทาง", "ปลายทาง", "สัญญาณ", "แรงดัน", "ขนาดสาย", "การป้องกัน", "สถานะ"], 1)
        for i, w in {0: 65, 2: 175, 3: 145, 4: 100, 5: 160, 6: 155, 7: 125}.items():
            self.wire_table.setColumnWidth(i, w)
        self.wire_table.cellDoubleClicked.connect(lambda *_: self.edit_record("wiring", True))
        section.addWidget(self.wire_table)
        body.addWidget(self._label(
            "ข้อควรระวัง: ยังไม่ใช่วงจรรับรองความปลอดภัย ต้องตรวจขั้วต่อ กระแส แรงดัน และฟิวส์จากคู่มือจริง", "hint"))
        return page

    def _build_purchases(self):
        page, body = self._page("จัดซื้อ / Purchasing", "PROCUREMENT TRACKER  /  วางแผน ซื้อ และรับสินค้า")
        actions = QHBoxLayout()
        actions.addWidget(self._button("+ เลือกอุปกรณ์จาก BOM", lambda: self.edit_record("purchases"), "primary"))
        actions.addWidget(self._button("+ สั่งเพิ่มส่วนที่ขาด", self.purchase_remaining))
        actions.addWidget(self._button("แก้ไข", lambda: self.edit_record("purchases", True)))
        actions.addWidget(self._button("ลบ", lambda: self.delete_record("purchases"), "danger"))
        info = self._label("เลือกรายการจาก BOM ในหน้าต่างใหม่ แล้วตรวจราคา/จำนวนสั่งซื้อจริง", "hint")
        info.setWordWrap(True)
        actions.addStretch()
        self.purchase_total = self._label("ยอดรวมจัดซื้อ: —", "sectionTitle")
        actions.addWidget(self.purchase_total)
        body.addLayout(actions)
        body.addWidget(info)
        self.purchase_progress_label = self._label("กำลังสรุปสถานะจัดซื้อ…", "caption")
        body.addWidget(self.purchase_progress_label)
        section = self._table_panel(body, "Purchase Orders / รายการสั่งซื้อ")
        self.purchase_table = self._table(
            ["BOM ID", "รายการ", "ผู้ขาย", "จำนวน", "ราคา/หน่วย", "ยอดรวม", "สถานะ", "PO", "กำหนดรับ"], 1)
        for i, w in {0: 76, 2: 145, 3: 68, 4: 100, 5: 120, 6: 120, 7: 110, 8: 116}.items():
            self.purchase_table.setColumnWidth(i, w)
        self.purchase_table.cellDoubleClicked.connect(lambda *_: self.edit_record("purchases", True))
        section.addWidget(self.purchase_table)
        footer = QHBoxLayout()
        footer.addWidget(self._label("เลือกแถวจัดซื้อที่ต้องการออกเป็นใบสั่งซื้อ", "hint"))
        footer.addStretch()
        footer.addWidget(self._button("สร้างใบสั่งซื้อ PDF", self.export_purchase_order))
        section.addLayout(footer)
        return page

    def _build_sync(self):
        page, body = self._page(
            "รายงานและการจัดเก็บข้อมูล",
            "ส่งออกเอกสารสำหรับใส่รายงาน หรือจัดการข้อมูล GitHub")
        body.addWidget(self._label(
            "เปิดโปรแกรมได้ทันทีโดยไม่ต้องมี Token • ข้อมูล BOM จาก GitHub สาธารณะจะโหลดอัตโนมัติ "
            "• ต้องมีสิทธิ์เฉพาะเมื่อต้องการบันทึกการแก้ไขขึ้น GitHub",
            "caption"))
        body.addWidget(self._label(
            "ขั้นตอน: เลือก PDF หรือ Excel → กรอกข้อมูลหน้าปก (ผู้จัดทำ/สถาบัน/อาจารย์/เลขที่เอกสาร/Revision/วันที่) "
            "→ เลือกที่บันทึก", "caption"))
        group = self._panel("1  ส่งออกรายงานแบบทางการ (แนะนำสำหรับส่งอาจารย์)", body)
        text = self._label(
            "PDF แบบที่ 1: หน้าปก + สรุปงบ + ตารางแยกหน้าเป็น 3 หมวด + ภาคผนวก + ช่องลงชื่อ "
            "• Excel แบบที่ 2: Summary + ตารางกรองได้/สูตรยอดรวม + สเปก/Wiring/จัดซื้อ/อ้างอิง/หน้าตรวจเอกสาร", "caption")
        text.setWordWrap(True)
        group.addWidget(text)
        export_cards = QGridLayout()
        export_cards.setHorizontalSpacing(13)
        for column, (heading, description, title, action, role) in enumerate((
            ("PDF แบบที่ 1 · รายงานส่งอาจารย์",
             "หน้าปกและข้อมูลเอกสาร • สรุปงบ • ตารางแยกหมวดหลัก • ภาคผนวก • ช่องลงชื่อ",
             "สร้าง PDF ทางการ", lambda: self.export("pdf"), "primary"),
            ("Excel แบบที่ 2 · ตารางวิศวกรรม",
             "Summary • BOM พร้อมตัวกรอง/สูตร • สเปก • Wiring • จัดซื้อ • แหล่งอ้างอิง • Approval",
             "สร้าง Excel ทางการ", lambda: self.export("xlsx"), "success"),
            ("ชุดเอกสาร PDF + Excel",
             "ใช้ข้อมูลหน้าปกชุดเดียวกันและสร้างไฟล์ชื่อเวอร์ชันใหม่ทั้งสองไฟล์",
             "สร้างทั้งสองไฟล์", self.export_report_pair, None),
        )):
            card = QFrame()
            card.setObjectName("formPanel")
            stack = QVBoxLayout(card)
            stack.setContentsMargins(17, 16, 17, 16)
            stack.setSpacing(10)
            stack.addWidget(self._label(heading, "sectionTitle"))
            description_label = self._label(description, "caption")
            description_label.setWordWrap(True)
            stack.addWidget(description_label)
            stack.addStretch()
            stack.addWidget(self._button(title, action, role))
            export_cards.addWidget(card, 0, column)
            export_cards.setColumnStretch(column, 1)
        group.addLayout(export_cards)
        text = self._label(
            "หมวดหลักมี 3 กลุ่ม: เครื่องกล (โครงสร้าง/ล้อ/เครน) • ไฟฟ้ากำลัง (แบตเตอรี่/มอเตอร์/ฟิวส์/คอนแทคเตอร์/สายไฟ) • อิเล็กทรอนิกส์/ควบคุม (ESP32/เซนเซอร์/CAN/สัญญาณ). "
            "PDF: A4 แนวนอน ตารางหลักลดคอลัมน์ที่ไม่จำเป็นและย้ายสเปกไปภาคผนวก • Excel: ตารางกรองได้ แถวรวมยอดและสูตรคำนวณ", "hint")
        text.setWordWrap(True)
        group.addWidget(text)

        group = self._panel("2  บันทึกและซิงก์ GitHub", body)
        row = QHBoxLayout()
        row.addWidget(self._button("ซิงก์ข้อมูลตอนนี้", self.sync_now, "primary"))
        row.addWidget(self._button("โหลดข้อมูลล่าสุด", self.load_remote))
        row.addWidget(self._button("บันทึก GitHub", self.save_remote))
        row.addWidget(self._button("ตั้งค่า Token", self.configure_token))
        row.addWidget(self._button("ประวัติ / กู้คืน", self.show_history))
        row.addWidget(self._button("เปรียบเทียบข้อมูล", self.reconcile_remote))
        group.addLayout(row)
        sync_settings = QHBoxLayout()
        self.auto_sync_toggle = QCheckBox("Auto Save ไป GitHub เมื่อแก้ไขรายการ")
        self.auto_sync_toggle.setToolTip(
            "บันทึกฉบับร่างในเครื่องทันที และซิงก์หลังหยุดแก้ไขประมาณ 90 วินาที "
            "หากเน็ตหลุดจะเก็บฉบับร่างไว้และลองใหม่โดยไม่ทับข้อมูลเครื่องอื่น")
        self.auto_sync_toggle.setChecked(self.auto_sync_enabled)
        self.auto_sync_toggle.toggled.connect(self.set_auto_sync)
        sync_settings.addWidget(self.auto_sync_toggle)
        self.sync_state = self._label("บันทึกในเครื่อง · ยังไม่ซิงก์", "status")
        sync_settings.addWidget(self.sync_state)
        sync_settings.addStretch()
        group.addLayout(sync_settings)
        guide = self._label(
            "ฉบับร่างเก็บในเครื่องทันทีเพื่อกู้คืนหากไฟดับ · Auto Save ส่งขึ้น GitHub "
            "หลังหยุดแก้ไข ~90 วินาที · อีกเครื่องจะตรวจดึงข้อมูลใหม่ทุก 2 นาที "
            "เมื่อไม่มีข้อมูลแก้ไขค้าง · หากข้อมูลชนกันจะหยุดซิงก์ ไม่ทับงานของเครื่องอื่น", "hint")
        guide.setWordWrap(True)
        group.addWidget(guide)

        group = self._panel("3  เครื่องมืออื่นและสำรองข้อมูล", body)
        row = QHBoxLayout()
        for kind, title in [("csv","CSV"), ("json","JSON Backup"),
                            ("drawio","Draw.io")]:
            row.addWidget(self._button(title,
                                       lambda _checked=False, k=kind: self.export(k)))
        row.addWidget(self._button("นำเข้า JSON Backup", self.import_backup))
        row.addWidget(self._button("นำเข้า Excel (.xlsx)", self.import_excel))
        row.addWidget(self._button("ตรวจสอบ BOM", self.validate_bom))
        row.addWidget(self._button("เปิดโฟลเดอร์ฉบับร่าง", self.open_cache_dir))
        group.addLayout(row)
        group.addWidget(self._label(
            "ตรวจสอบเวอร์ชันหรืออัปเดตโปรแกรมได้จากมุมขวาบนทุกหน้า", "hint"))
        body.addWidget(self._label(
            "ข้อควรทราบ: ข้อมูลราคาที่ไม่ครบจะไม่ถูกคิดเป็นศูนย์ "
            "และรายงานไม่มีลายเซ็นอนุมัติที่ไม่ได้ให้ข้อมูล", "hint"))
        body.addStretch(1)
        return page


    def _build_diagnostics(self):
        page, body = self._page(
            "Debug Report / ตรวจสอบระบบ",
            "DIAGNOSTICS  /  ตรวจสถานะโปรแกรมและส่งออกรายงานแบบไม่เปิดเผย GitHub Token")
        row = QHBoxLayout()
        row.addWidget(self._button("ตรวจสอบระบบตอนนี้", self.refresh_diagnostics, "primary"))
        row.addWidget(self._button("ทดสอบเชื่อมต่อ GitHub", self.debug_check_github))
        row.addWidget(self._button("ส่งออก Debug Report (.json)", self.export_debug))
        row.addStretch()
        body.addLayout(row)
        summary = self._panel("สถานะการตรวจสอบ", body)
        self.debug_summary = self._label("กำลังเตรียมข้อมูล", "caption")
        summary.addWidget(self.debug_summary)
        self.debug_checks = self._table(["ตรวจสอบ", "ผล", "รายละเอียด"], 2)
        self.debug_checks.setMaximumHeight(260)
        self.debug_checks.setColumnWidth(0, 205)
        self.debug_checks.setColumnWidth(1, 90)
        summary.addWidget(self.debug_checks)
        events = self._panel("บันทึกเหตุการณ์ล่าสุด (เก็บเฉพาะข้อมูลเทคนิค)", body, stretch=1)
        self.debug_events = self._table(["เวลา UTC", "ระดับ", "ระบบ", "รหัส", "รายละเอียด"], 4)
        self.debug_events.setColumnWidth(0, 178)
        self.debug_events.setColumnWidth(1, 75)
        self.debug_events.setColumnWidth(2, 125)
        self.debug_events.setColumnWidth(3, 195)
        events.addWidget(self.debug_events)
        extra = QHBoxLayout()
        extra.addWidget(self._button("เปิดโฟลเดอร์ Log", self.open_log_dir))
        extra.addWidget(self._button("ล้าง Log ในเครื่อง", self.clear_debug_logs, "danger"))
        extra.addStretch()
        events.addLayout(extra)
        body.addWidget(self._label(
            "ความเป็นส่วนตัว: รายงานไม่มี GitHub Token, รายละเอียด BOM รายชิ้น หรือรหัสผ่าน "
            "· บันทึกเฉพาะสรุปจำนวนรายการและเหตุการณ์ระบบ · ไม่อัปโหลดรายงานอัตโนมัติ", "hint"))
        return page

    def _debug_state(self):
        return {
            "dirty": self.dirty,
            "remote_loaded": self.sha is not None,
            "github_token_present": bool(self.token),
            "github_connected": self.last_git_ok,
        }

    def refresh_diagnostics(self):
        data = self.debugger.snapshot(self.payload, **self._debug_state())
        checks = data["checks"]
        self.debug_checks.setRowCount(len(checks))
        for i, item in enumerate(checks):
            color = {"PASS": "#29D7A3", "WARN": "#F5BA55",
                     "FAIL": "#FF7891"}.get(item["status"], "#AFC2D8")
            for col, key in enumerate(("name", "status", "detail")):
                cell = QTableWidgetItem(item[key])
                if key == "status":
                    cell.setForeground(QBrush(QColor(color)))
                self.debug_checks.setItem(i, col, cell)
        logs = data["events"]
        self.debug_events.setRowCount(len(logs))
        for i, item in enumerate(reversed(logs)):
            values = [item.get(k, "") for k in
                      ("timestamp", "level", "area", "code", "message")]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if col == 1:
                    cell.setForeground(QBrush(QColor(
                        "#FF7891" if value == "ERROR" else
                        "#F5BA55" if value == "WARN" else "#AFC2D8")))
                self.debug_events.setItem(i, col, cell)
        errors = sum(e.get("level") == "ERROR" for e in logs)
        warns = sum(x["status"] == "WARN" for x in checks)
        fails = sum(x["status"] == "FAIL" for x in checks)
        self.debug_summary.setText(
            f"ระบบ: {len(checks)} รายการตรวจสอบ · FAIL {fails} / WARN {warns} "
            f"· เหตุการณ์ {len(logs)} รายการ (ERROR {errors}) · "
            f"{'ข้อมูลยังไม่บันทึก GitHub' if self.dirty else 'ข้อมูลไม่มีการแก้ไขค้าง'}")
        return data

    def debug_check_github(self):
        self.set_status("กำลังทดสอบ GitHub API โดยไม่ส่งข้อมูล BOM…")
        def success(_):
            self.last_git_ok = True
            self.debugger.event("INFO", "github", "CONNECTIVITY_OK",
                                "GitHub API ตอบกลับสำเร็จ")
            self.set_status("ตรวจสอบ GitHub API ผ่าน")
            self.refresh_diagnostics()
        def failed(msg):
            self.last_git_ok = False
            self.debugger.event("ERROR", "github", "CONNECTIVITY_FAILED", msg)
            self._message_error(msg)
            self.refresh_diagnostics()
        self._job(lambda: github_api("GET", token=self.token, url=API),
                  success, failed, context="github")

    def export_debug(self):
        filename = f"BOM_Debug_Report_v{VERSION}.json"
        path, _ = QFileDialog.getSaveFileName(
            self, "บันทึก Debug Report", filename, "JSON report (*.json)")
        if not path:
            return
        try:
            self.debugger.export_json(path, self.payload, **self._debug_state())
        except Exception as exc:
            self.debugger.exception("diagnostics", "REPORT_EXPORT_FAILED", exc)
            self._message_error("ส่งออก Debug Report ไม่สำเร็จ")
            return
        self.refresh_diagnostics()
        self.set_status("สร้าง Debug Report เรียบร้อย (ไม่ได้อัปโหลด GitHub)")
        QMessageBox.information(self, "ส่งออก Debug Report สำเร็จ",
                                "ไฟล์ถูกบันทึกไว้ในเครื่องตามที่คุณเลือก\n"
                                "ตรวจเนื้อหาก่อนส่งให้ผู้อื่นได้")

    def open_log_dir(self):
        path = self.debugger.folder
        try:
            path.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(path))
            else:
                webbrowser.open(path.as_uri())
        except OSError as exc:
            self._message_error(f"เปิดโฟลเดอร์ Log ไม่สำเร็จ: {type(exc).__name__}")

    def clear_debug_logs(self):
        if QMessageBox.question(self, "ยืนยันล้าง Log",
                "ลบบันทึกข้อผิดพลาดเก่าในเครื่องหรือไม่?\n"
                "ข้อมูล BOM และ GitHub จะไม่ถูกลบ") != QMessageBox.StandardButton.Yes:
            return
        self.debugger.clear_logs()
        self.debugger.event("INFO", "diagnostics", "LOGS_CLEARED",
                            "ล้าง Log เก่าในเครื่องแล้ว")
        self.refresh_diagnostics()

    def show_page(self, number):
        self.stack.setCurrentIndex(number)
        if number == 6:
            self.refresh_diagnostics()
        for i, button in enumerate(self.nav_buttons):
            button.setProperty("active", number == i)
            button.style().unpolish(button)
            button.style().polish(button)

    def show_metric(self, target):
        if target == "wiring":
            self.show_page(3)
        elif target == "purchases":
            self.show_page(4)
        else:
            self.show_page(1)
            self.search.clear()
            self.category.setCurrentIndex(0)
            self.price_filter.setCurrentText(
                "ไม่มีราคา" if target == "missing" else "มีราคา" if target == "priced" else "ทุกราคา")

    def set_status(self, message):
        self.status.setText(message)

    def render_all(self):
        self._enforce_locks()
        self.render_dashboard()
        self.render_bom()
        self.render_steel()
        self.render_wiring()
        self.render_purchases()
        self.top_project_label.setText(str(self.payload.get("project") or "ยังไม่ได้ตั้งชื่อโครงการ"))
        self.hero_project_label.setText(str(self.payload.get("project") or "ยังไม่ได้ตั้งชื่อโครงการ"))
        if hasattr(self, "debug_checks"):
            self.refresh_diagnostics()
        sync_text = ("รอซิงก์ GitHub" if self.dirty else
                     "ข้อมูลซิงก์ GitHub แล้ว" if self.sha else
                     "ข้อมูลอยู่ในเครื่อง")
        self.data_status.setText(
            f"{sync_text}  •  {len(self.payload.get('items', []))} รายการ")
        self._refresh_sync_state()

    def render_dashboard(self):
        info = bom_core.metrics(self.payload)
        for key in ("items", "priced", "missing", "wires", "purchase_count"):
            self.cards[key].figure.setText(str(info[key]))
        self.cards["known_cost"].figure.setText(money(info["known_cost"]))
        purchase_progress = bom_advanced.purchase_progress(self.payload)
        missing_price = {
            str(i["id"]) for i in self.payload.get("items", [])
            if i.get("unitPrice") is None or str(i.get("unitPrice")).strip() == ""
        }
        missing_supplier = {
            str(i["id"]) for i in self.payload.get("items", [])
            if not str(i.get("supplier") or "").strip()
        }
        pending_order = {
            key for key, qty in purchase_progress["remaining_to_order"].items()
            if qty > 0
        }
        placed_ids = {
            str(order.get("itemId") or "")
            for order in self.payload.get("purchases", [])
            if order.get("status") in ("สั่งแล้ว", "ได้รับบางส่วน", "ได้รับแล้ว")
        }
        pending_receipt = {
            key for key, qty in purchase_progress["remaining_to_receive"].items()
            if key in placed_ids and qty > 0
        }
        counts = {
            "missing_price": len(missing_price),
            "missing_supplier": len(missing_supplier),
            "pending_order": len(pending_order),
            "pending_receipt": len(pending_receipt),
        }
        unique_pending = missing_price | missing_supplier | pending_order | pending_receipt
        self.pending_actions_card.figure.setText(str(len(unique_pending)))
        self.dashboard_task_counts = counts
        captions = {
            "missing_price": ("ยังไม่มีราคา", "ไปตรวจสอบราคา"),
            "missing_supplier": ("ยังไม่มีผู้ขาย", "ไปเลือกร้านค้า"),
            "pending_order": ("ยังสั่งซื้อไม่ครบ", "ดูรายการจัดซื้อ"),
            "pending_receipt": ("สั่งแล้วแต่ยังรับไม่ครบ", "ดูความคืบหน้า"),
        }
        for key, button in self.task_buttons.items():
            label, action = captions[key]
            button.setText(f"{label}   {counts[key]} รายการ    → {action}")
            button.setEnabled(counts[key] > 0)
        self.task_summary_label.setText(
            f"ต้องติดตาม {len(unique_pending)} จาก {info['items']} อุปกรณ์"
            "   •   หนึ่งอุปกรณ์อาจมีงานค้างมากกว่าหนึ่งประเภท")
        cats = [(cat, info["categories"][cat]) for cat in
                bom_categories.sorted_categories(info["categories"].keys())]
        self.category_table.setRowCount(len(cats))
        for row, (category, count) in enumerate(cats):
            self.category_table.setItem(row, 0, QTableWidgetItem(category))
            self.category_table.setItem(row, 1, QTableWidgetItem(str(count)))
        self.category_table.clearSelection()
        for cat, button in self.category_buttons.items():
            count = info["categories"].get(cat, 0)
            button.setText(f"{cat}\n{count} รายการ")
        percent = int(round(100 * info["priced"] / max(info["items"], 1)))
        self.price_label.setText(f"กรอกราคาแล้ว {info['priced']}/{info['items']} รายการ  ·  {percent}%")
        self.price_progress.setValue(percent)
        self.budget_note.setText(
            f"ยอดรวมที่ทราบราคา {money(info['known_cost'])} บาท · ยังไม่มีราคา {info['missing']} รายการ "
            "· ยอดนี้ยังไม่ใช่งบประมาณสุดท้าย")
        progress = bom_advanced.purchase_progress(self.payload)
        placed = progress["ordered_lines"]
        total = progress["lines"]
        self.purchase_dashboard_progress.setValue(round(100 * placed / max(total, 1)))
        self.purchase_budget_label.setText(
            f"ประมาณการ BOM ที่ทราบราคา ฿ {money(info['known_cost'])}   •   "
            f"ยอดจัดซื้อที่บันทึก ฿ {money(info['purchase_total'])}   •   "
            f"สั่งครบ {placed}/{total} รายการ   •   รับครบ {progress['received_lines']}/{total}")
        remaining_estimate = 0.0
        unknown = 0
        for item in self.payload.get("items", []):
            remainder = progress["remaining_to_order"].get(str(item["id"]), 0)
            if remainder > 0:
                if item.get("unitPrice") is None:
                    unknown += 1
                else:
                    remaining_estimate += float(remainder) * float(item["unitPrice"])
        self.purchase_dashboard_note.setText(
            f"มูลค่ารายการที่ยังต้องสั่ง (เฉพาะที่ทราบราคา) ฿ {money(remaining_estimate)}"
            f"   •   รายการคงเหลือที่ยังไม่ทราบราคา {unknown} รายการ")

    def open_category_from_dashboard(self, row, _column):
        cell = self.category_table.item(row, 0)
        if cell:
            self.show_page(1)
            self.search.clear()
            self.price_filter.setCurrentText("ทุกราคา")
            self.category.setCurrentText(cell.text())

    def render_bom(self):
        values = self.payload.get("items", [])
        selected = self.category.currentText()
        cats = bom_categories.sorted_categories(
            x.get("category") or bom_categories.UNCATEGORIZED for x in values)
        if self.category.count() != len(cats) + 1 or any(
                self.category.itemText(i + 1) != name for i, name in enumerate(cats)):
            self.category.blockSignals(True)
            self.category.clear()
            self.category.addItems(["ทุกหมวด"] + cats)
            self.category.setCurrentText(selected if selected in cats else "ทุกหมวด")
            self.category.blockSignals(False)
        query = self.search.text().strip().casefold()
        cat = self.category.currentText()
        price_filter = self.price_filter.currentText()
        entries = []
        for index, item in enumerate(values):
            item_cat = bom_categories.normalize_category(item.get("category"))
            if cat != "ทุกหมวด" and item_cat != cat:
                continue
            has_price = item.get("unitPrice") is not None and str(item.get("unitPrice")).strip() != ""
            if price_filter == "มีราคา" and not has_price:
                continue
            if price_filter == "ไม่มีราคา" and has_price:
                continue
            if price_filter == "ไม่มีผู้ขาย" and str(item.get("supplier") or "").strip():
                continue
            if query and query not in " ".join(str(x or "") for x in item.values()).casefold():
                continue
            entries.append((index, item))
        self.bom_table.clearSpans()
        grouped = self.group_mode.currentIndex() == 0
        if grouped:
            # Stable sort preserves user-defined order inside each category.
            entries.sort(key=lambda x: bom_categories.sort_key(x[1].get("category")))
            display = []
            previous = None
            for index, item in entries:
                item_cat = bom_categories.normalize_category(item.get("category"))
                if item_cat != previous:
                    count = sum(1 for _, row in entries if
                                bom_categories.normalize_category(row.get("category")) == item_cat)
                    display.append(("heading", item_cat, count))
                    previous = item_cat
                display.append(("item", index, item))
        else:
            display = [("item", index, item) for index, item in entries]
        self.bom_table.setRowCount(len(display))
        self.visible_count_label.setText(
            f"แสดง {len(entries)} จาก {len(values)} รายการ")
        category_palette = {
            "เครื่องกล": ("#E4F0F8", "#174F8C"),
            "ไฟฟ้ากำลัง": ("#FFF0D9", "#805000"),
            "อิเล็กทรอนิกส์/ควบคุม": ("#E1F5EE", "#176650"),
            "อื่น ๆ": ("#EEE8F8", "#6546A5"),
        }
        for i, row in enumerate(display):
            if row[0] == "heading":
                header = QTableWidgetItem(f"▣  {row[1]}    ·    {row[2]} รายการ")
                fill, ink = category_palette.get(row[1], ("#E7F1FC", "#174F8C"))
                header.setBackground(QBrush(QColor(fill)))
                header.setForeground(QBrush(QColor(ink)))
                font = header.font()
                font.setBold(True)
                header.setFont(font)
                header.setFlags(Qt.ItemFlag.NoItemFlags)
                self.bom_table.setItem(i, 0, header)
                self.bom_table.setSpan(i, 0, 1, self.bom_table.columnCount())
                self.bom_table.setRowHeight(i, round(48*self.zoom_factor))
                continue
            _, index, item = row
            qty = item.get("qty", 0)
            price = item.get("unitPrice")
            unit_weight = item.get("unitWeightKg")
            has_unit_weight = (unit_weight is not None and
                               str(unit_weight).strip() != "")
            try:
                line_weight = (float(qty) * float(unit_weight)
                               if has_unit_weight else None)
            except (TypeError, ValueError):
                has_unit_weight = False
                line_weight = None
            columns = [item.get("id", ""), item.get("name", ""),
                       bom_categories.normalize_category(item.get("category")),
                       item.get("partNumber", "") or "—",
                       qty, item.get("unit", ""), money(price),
                       money(float(qty) * float(price)) if price is not None else "—",
                       item.get("status", ""),
                       f"{float(unit_weight):,.3f}" if has_unit_weight else "—",
                       f"{line_weight:,.3f}" if line_weight is not None else "—"]
            for col, val in enumerate(columns):
                cell = QTableWidgetItem(str(val if val is not None else ""))
                cell.setData(Qt.ItemDataRole.UserRole, index)
                if col in (4, 6, 7, 9, 10):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignVCenter |
                                          Qt.AlignmentFlag.AlignRight)
                if col == 2:
                    fill, ink = category_palette.get(
                        bom_categories.normalize_category(item.get("category")),
                        ("#F0F3F7", "#526579"))
                    cell.setBackground(QBrush(QColor(fill)))
                    cell.setForeground(QBrush(QColor(ink)))
                    category_font = cell.font()
                    category_font.setBold(True)
                    cell.setFont(category_font)
                if col in (6, 7) and price is None:
                    cell.setForeground(QBrush(QColor("#A86521")))
                if col in (9, 10) and (not has_unit_weight or line_weight is None):
                    cell.setForeground(QBrush(QColor("#A86521")))
                if col == 8 and "ยัง" in str(val):
                    cell.setForeground(QBrush(QColor("#A86521")))
                owner_text = bom_lock.owner_label(item)
                if owner_text:
                    cell.setToolTip(owner_text)
                    if col == 1:
                        mark = "🔒 " if bom_lock.is_locked(item) else "👤 "
                        cell.setText(mark + cell.text())
                        cell.setBackground(QBrush(QColor("#FFF6D6")))
                self.bom_table.setItem(i, col, cell)
        self.bom_table.clearSelection()

    def move_bom_item(self, direction):
        """Move the selected row in the *visible* order, persisting to GitHub.

        Category headings cannot move. Grouped display only allows movement
        inside the same category; continuous display allows all categories.
        """
        row = self.bom_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "เรียงลำดับ", "กรุณาเลือกรายการอุปกรณ์ก่อน")
            return
        cell = self.bom_table.item(row, 0)
        source_index = cell.data(Qt.ItemDataRole.UserRole) if cell else None
        if source_index is None:
            QMessageBox.information(self, "เรียงลำดับ", "กรุณาเลือกแถวอุปกรณ์ ไม่ใช่ชื่อหมวด")
            return
        target_row = row + direction
        while 0 <= target_row < self.bom_table.rowCount():
            target_cell = self.bom_table.item(target_row, 0)
            target_index = (target_cell.data(Qt.ItemDataRole.UserRole)
                            if target_cell else None)
            if target_index is not None:
                break
            target_row += direction
        else:
            self.set_status("รายการอยู่สุดลำดับแล้ว")
            return
        source = self.payload["items"][int(source_index)]
        target = self.payload["items"][int(target_index)]
        if (self.group_mode.currentIndex() == 0 and
                bom_categories.normalize_category(source.get("category")) !=
                bom_categories.normalize_category(target.get("category"))):
            self.set_status("การจัดกลุ่มเลื่อนได้เฉพาะในหมวดเดียวกัน · เลือก 'แสดงรายการต่อเนื่อง' เพื่อเลื่อนข้ามหมวด")
            return
        source_id = str(source["id"])
        self.last_reorder_state = [str(row["id"]) for row in self.payload["items"]]
        if bom_core.move_item_next_to(self.payload, source_id, target["id"]):
            self.changed()
            # render_all() clears selection, so restore it using stable BOM ID.
            for display_row in range(self.bom_table.rowCount()):
                display_cell = self.bom_table.item(display_row, 0)
                item_index = (display_cell.data(Qt.ItemDataRole.UserRole)
                              if display_cell else None)
                if (item_index is not None and
                        str(self.payload["items"][int(item_index)]["id"]) == source_id):
                    self.bom_table.selectRow(display_row)
                    self.bom_table.scrollToItem(display_cell)
                    break
            self.set_status("เปลี่ยนลำดับแล้ว · เก็บในเครื่อง และจะซิงก์ GitHub อัตโนมัติ")

    def move_bom_to_display_row(self, from_row, to_row):
        """Drag & Drop: persist the new order while keeping every BOM ID stable."""
        a = self.bom_table.item(from_row, 0)
        b = self.bom_table.item(to_row, 0)
        ai = a.data(Qt.ItemDataRole.UserRole) if a else None
        bi = b.data(Qt.ItemDataRole.UserRole) if b else None
        if ai is None or bi is None:
            self.set_status("ลากวางรายการได้ แต่ไม่สามารถย้ายชื่อหมวด")
            return
        ai, bi = int(ai), int(bi)
        items = self.payload["items"]
        if self.group_mode.currentIndex() == 0 and (
                items[ai].get("category") != items[bi].get("category")):
            self.set_status("การลากข้ามหมวดให้เลือกโหมดแสดงรายการต่อเนื่อง")
            return
        selected_id = str(items[ai]["id"])
        self.last_reorder_state = [str(row["id"]) for row in items]
        moved = items.pop(ai)
        items.insert(bi, moved)
        self.changed()
        for row in range(self.bom_table.rowCount()):
            item = self.bom_table.item(row, 0)
            idx = item.data(Qt.ItemDataRole.UserRole) if item else None
            if idx is not None and str(items[int(idx)]["id"]) == selected_id:
                self.bom_table.selectRow(row)
                self.bom_table.scrollToItem(item)
                break
        self.set_status("บันทึกลำดับจากการลากวางแล้ว • เตรียมซิงก์ GitHub")

    def undo_bom_order(self):
        """One-step Undo of a manual reorder, respecting current BOM IDs."""
        previous = self.last_reorder_state
        if not previous:
            self.set_status("ยังไม่มีการเรียงลำดับให้ย้อนกลับ")
            return
        items = self.payload.get("items", [])
        if set(previous) != {str(item["id"]) for item in items}:
            self.set_status("รายการอุปกรณ์ถูกเพิ่มหรือลบแล้ว ไม่สามารถย้อนลำดับเก่าได้")
            return
        by_id = {str(row["id"]): row for row in items}
        self.payload["items"] = [by_id[key] for key in previous]
        self.last_reorder_state = None
        self.changed()
        self.set_status("ย้อนลำดับอุปกรณ์แล้ว • จะซิงก์ GitHub อัตโนมัติ")

    def open_selected_steel_link(self):
        """Open the selected steel member's product/supplier reference URL."""
        row = self.steel_table.currentRow()
        cell = self.steel_table.item(row, 0) if row >= 0 else None
        index = cell.data(Qt.ItemDataRole.UserRole) if cell is not None else None
        members = self.payload.get("steel_members", [])
        if index is None or not (0 <= int(index) < len(members)):
            QMessageBox.information(
                self, "เลือกรายการเหล็ก",
                "กรุณาเลือกแถวชิ้นส่วนเหล็กที่ต้องการเปิดลิงก์ก่อน")
            return
        link = str(members[int(index)].get("link") or "").strip()
        if not link:
            QMessageBox.information(
                self, "ยังไม่มีลิงก์สินค้า",
                "รายการนี้ยังไม่มีลิงก์สินค้า/ร้านค้า ให้กดแก้ไขรายการแล้วใส่ลิงก์ก่อน")
            return
        if not link.lower().startswith(("https://", "http://")):
            QMessageBox.warning(
                self, "รูปแบบลิงก์ไม่ถูกต้อง",
                "ลิงก์สินค้าต้องขึ้นต้นด้วย http:// หรือ https://")
            return
        if not webbrowser.open(link):
            self.set_status("ส่งลิงก์สินค้าให้เบราว์เซอร์แล้ว หากไม่เปิดให้ตรวจสอบโปรแกรมเบราว์เซอร์")

    def render_steel(self):
        rows = self.payload.get("steel_members", [])
        self.steel_table.setRowCount(len(rows))
        for index, raw in enumerate(rows):
            try:
                entry = bom_steel.normalize_member(raw)
                mode = entry["weight_mode"]
                manual = mode == bom_steel.WEIGHT_MODE_MANUAL
                total_m = bom_steel.total_length_m(entry)
                total_text = (bom_steel.format_length(total_m)
                              if entry.get("length_mm") is not None else "—")
                rate = bom_steel.weight_per_m(entry)
                rate_text = (bom_steel.format_length(rate, 3)
                             if rate is not None else "—")
                unit_weight = entry.get("manual_unit_weight_kg")
                unit_weight_text = (bom_steel.format_length(unit_weight, 3)
                                    if manual and unit_weight is not None else "—")
                mass = bom_steel.total_weight_kg(entry)
                mass_text = bom_steel.format_length(mass, 3) if mass is not None else "—"
                mode_text = "กรอกน้ำหนักเอง" if manual else "ตามความยาว"
            except bom_steel.SteelDataError:
                entry = raw
                total_text = rate_text = unit_weight_text = mass_text = "ตรวจข้อมูล"
                mode_text = "ตรวจข้อมูล"
            values = [
                entry.get("id", ""), entry.get("member", ""), mode_text,
                entry.get("material", bom_steel.DEFAULT_MATERIAL), entry.get("profile", ""),
                entry.get("size", ""), entry.get("qty", ""),
                entry.get("length_mm") if entry.get("length_mm") is not None else "",
                total_text, entry.get("weight_reference_length_m") or "",
                entry.get("weight_reference_kg") or "", rate_text, unit_weight_text, mass_text,
                entry.get("stock_length_m") if entry.get("stock_length_m") is not None else "—",
                "เปิดลิงก์ ↗" if str(entry.get("link") or "").strip() else "—",
                entry.get("notes", ""),
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value if value is not None else ""))
                cell.setData(Qt.ItemDataRole.UserRole, index)
                if col == 15 and str(entry.get("link") or "").strip():
                    cell.setToolTip("ลิงก์สินค้า: " + str(entry["link"]).strip()
                                    + "\nกดปุ่ม 'เปิดลิงก์สินค้า' เพื่อเปิด")
                    cell.setForeground(QBrush(QColor("#1768D2")))
                self.steel_table.setItem(index, col, cell)
        self.steel_table.clearSelection()

        # Simple mass-only table shown on the first tab. The older cut list is
        # preserved as an optional advanced tab, not the default workflow.
        if hasattr(self, "frame_weight_table"):
            self.frame_weight_table.setRowCount(len(rows) if rows else 1)
            if not rows:
                empty = QTableWidgetItem("ยังไม่มีชิ้นส่วนโครงสร้าง · กด “เพิ่มชิ้นส่วนโครงสร้าง”")
                empty.setFlags(empty.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                self.frame_weight_table.setItem(0, 0, empty)
            for index, raw in enumerate(rows):
                try:
                    entry = bom_steel.normalize_member(raw)
                    qty = float(entry.get("qty") or 0)
                    total_mass = bom_steel.total_weight_kg(entry)
                    if total_mass is None:
                        unit_mass_text = "—"
                        total_mass_text = "ยังไม่ทราบ"
                    else:
                        unit_mass_text = bom_steel.format_length(
                            float(total_mass) / qty if qty else 0, 3)
                        total_mass_text = bom_steel.format_length(total_mass, 3)
                    mode_label = ("เหล็กกล่อง/หน้าตัด"
                                  if entry.get("weight_mode") != bom_steel.WEIGHT_MODE_MANUAL
                                  else "ชิ้นส่วนอื่น")
                    detail = " • ".join(x for x in (
                        mode_label, str(entry.get("profile") or ""),
                        str(entry.get("material") or ""),
                        str(entry.get("size") or "")) if x and x != "ไม่ระบุขนาด")
                    link = str(entry.get("link") or "").strip()
                    values = [
                        entry.get("id", ""), entry.get("member", ""), detail or "—",
                        f"{qty:g}", unit_mass_text, total_mass_text,
                        "เปิดลิงก์ ↗" if link else "—", entry.get("notes", ""),
                    ]
                except (ValueError, bom_steel.SteelDataError):
                    entry = raw
                    link = str(entry.get("link") or "").strip()
                    values = [entry.get("id", ""), entry.get("member", ""),
                              entry.get("size", "—"), entry.get("qty", ""),
                              "ตรวจข้อมูล", "ตรวจข้อมูล", "เปิดลิงก์ ↗" if link else "—",
                              entry.get("notes", "")]
                for col, value in enumerate(values):
                    cell = QTableWidgetItem(str(value if value is not None else ""))
                    cell.setData(Qt.ItemDataRole.UserRole, index)
                    if col == 6 and link:
                        cell.setToolTip("ลิงก์สินค้า: " + link)
                        cell.setForeground(QBrush(QColor("#36A8FF")))
                    self.frame_weight_table.setItem(index, col, cell)
            self.frame_weight_table.clearSelection()

        import bom_steel_bom
        try:
            waste = self.steel_waste_input.currentData() if hasattr(self, "steel_waste_input") else 5
            unit_price = self.steel_unit_price_input.text() if hasattr(self, "steel_unit_price_input") else ""
            summary = bom_steel_bom.summarize_bom_and_steel(
                self.payload, steel_purchase_unit_price=unit_price, waste_percent=waste)
        except (ValueError, bom_steel.SteelDataError) as exc:
            self.steel_totals_label.setText(f"ตรวจข้อมูลเหล็ก: {exc}")
            return
        self.steel_summary_table.setRowCount(len(summary["steel_groups"]))
        for index, group in enumerate(summary["steel_groups"]):
            values = [
                "กรอกน้ำหนักเอง" if group.get("weight_mode") == bom_steel.WEIGHT_MODE_MANUAL
                else "ตามความยาว",
                group.get("material", bom_steel.DEFAULT_MATERIAL),
                group["profile"], group["size"],
                f'{group["stock_length_m"]:g}' if group.get("stock_length_m") is not None else "—",
                group["pieces"],
                ("—" if group.get("weight_mode") == bom_steel.WEIGHT_MODE_MANUAL
                 and not group["total_length_m"] else
                 bom_steel.format_length(group["total_length_m"])),
                bom_steel.format_length(group["known_weight_kg"], 3),
                bom_steel.format_length(group["unknown_weight_length_m"]),
                bom_steel.format_length(group["length_with_waste_m"]),
                group["estimated_bars_with_waste"],
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setData(Qt.ItemDataRole.UserRole, index)
                self.steel_summary_table.setItem(index, col, cell)
        if not summary["steel_groups"]:
            self.steel_summary_table.setRowCount(1)
            empty = QTableWidgetItem("ยังไม่มีรายการโครงสร้างเหล็ก")
            empty.setFlags(empty.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.steel_summary_table.setItem(0, 0, empty)
        self.steel_summary_table.clearSelection()
        self.steel_member_count_card.figure.setText(f'{len(rows):,}')
        self.steel_piece_count_card.figure.setText(f'{summary["steel_pieces"]:,}')
        self.steel_length_card.figure.setText(
            bom_steel.format_length(summary["steel_required_length_m"], 3))
        self.steel_weight_card.figure.setText(
            bom_steel.format_length(summary["steel_known_weight_kg"], 3))
        self.steel_unknown_weight_card.figure.setText(
            bom_steel.format_length(summary["steel_unknown_weight_length_m"], 3))
        equipment_mass = summary["equipment_known_weight_kg"]
        steel_mass = summary["steel_known_weight_kg"]
        equipment_known_count = summary["equipment_weighted_items"]
        equipment_missing_count = summary["equipment_missing_weight_count"]
        progress_text = (
            f"อุปกรณ์มีน้ำหนักแล้ว {equipment_known_count} / "
            f"{len(self.payload.get('items', []))} รายการ · "
            f"ยังเหลือ {equipment_missing_count} รายการ")
        if hasattr(self, "mass_weight_count_label"):
            self.mass_weight_count_label.setText(progress_text)
        if hasattr(self, "cutlist_mass_weight_count_label"):
            self.cutlist_mass_weight_count_label.setText(progress_text)
        self.mass_equipment_card.figure.setText(
            bom_steel.format_length(equipment_mass, 3)
            if equipment_known_count else "—")
        self.mass_frame_card.figure.setText(
            bom_steel.format_length(steel_mass, 3)
            if steel_mass > 0 else "—")
        total_mass_text = (bom_steel.format_length(summary["combined_known_weight_kg"], 3)
                           if equipment_known_count or steel_mass > 0 else "—")
        self.mass_total_card.figure.setText(total_mass_text)
        self.mass_rollup_note.setText(
            f"น้ำหนักรวมที่ทราบ {total_mass_text} kg · "
            f"อุปกรณ์ยังไม่กรอกน้ำหนัก {equipment_missing_count} รายการ · "
            "น้ำหนักที่ยังไม่ทราบจะไม่ถูกเดาและไม่ถูกรวม")
        if hasattr(self, "cutlist_mass_equipment_card"):
            self.cutlist_mass_equipment_card.figure.setText(
                bom_steel.format_length(equipment_mass, 3) if equipment_known_count else "—")
            self.cutlist_mass_frame_card.figure.setText(
                bom_steel.format_length(steel_mass, 3) if steel_mass > 0 else "—")
            self.cutlist_mass_total_card.figure.setText(total_mass_text)
        if hasattr(self, "cutlist_mass_rollup_note"):
            self.cutlist_mass_rollup_note.setText(
                f'อุปกรณ์มีน้ำหนักกรอกแล้ว {equipment_known_count} รายการ · '
                f'ยังไม่กรอกน้ำหนัก {equipment_missing_count} รายการ · '
                f'โครงเหล็กยังไม่ทราบน้ำหนัก '
                f'{bom_steel.format_length(summary["steel_unknown_weight_length_m"])} m. '
                + ("น้ำหนักรวมครบตามรายการที่บันทึก" if summary["combined_weight_complete"]
                   else "ยอดรวมนี้รวมเฉพาะน้ำหนักที่ทราบ ยังไม่ใช่น้ำหนักรวมจริงทั้งหมด")
                + " • หากชิ้นส่วนเดียวกันถูกลงน้ำหนักซ้ำใน BOM และ Cut List ต้องเว้นรายการซ้ำ")
        self.steel_totals_label.setText(
            f'จำนวนชิ้น: {summary["steel_pieces"]:,}  •  '
            f'ความยาวใช้จริง: {bom_steel.format_length(summary["steel_required_length_m"])} m  •  '
            f'น้ำหนักที่คำนวณได้: {bom_steel.format_length(summary["steel_known_weight_kg"], 3)} kg  •  '
            f'ความยาวที่ยังไม่ทราบน้ำหนัก: {bom_steel.format_length(summary["steel_unknown_weight_length_m"])} m  •  '
            f'ความยาวรวมเผื่อเศษ: {bom_steel.format_length(summary["steel_length_with_waste_m"])} m  •  '
            f'ท่อนที่ควรเตรียม: {summary["steel_stock_bars"]:,} ท่อน')
        if hasattr(self, "steel_estimate_label"):
            price_text = (f'{summary["steel_cost_estimate"]:,.2f} บาท'
                          if summary["steel_cost_estimate"] is not None
                          else "ยังไม่คำนวณราคา (กรอกราคา/ท่อน)")
            self.steel_estimate_label.setText(
                f'ความยาวท่อนที่ต้องซื้อรวม: {bom_steel.format_length(summary["steel_procurement_length_m"])} m'
                f'  •  ประมาณการค่าเหล็ก: {price_text}'
                f'  •  เผื่อเศษ {summary["waste_percent"]:g}%'
                '  |  แยกจากงบ BOM เพื่อป้องกันการนับวัสดุซ้ำ')

    def render_wiring(self):
        rows = self.payload.get("wiring", [])
        self._fill_table(self.wire_table, rows, [
            "id", "from", "to", "signal", "voltage", "cable", "protection", "status"])

    def render_purchases(self):
        rows = self.payload.get("purchases", [])
        self.purchase_table.setRowCount(len(rows))
        for row, entry in enumerate(rows):
            qty = float(entry.get("qty") or 0)
            price = entry.get("unitPrice")
            cols = [entry.get("itemId", ""), entry.get("description", ""),
                    entry.get("supplier", ""), entry.get("qty", ""),
                    money(price), money(qty * float(price)) if price is not None else "—",
                    entry.get("status", ""), entry.get("po", ""),
                    entry.get("dueDate", "")]
            for col, value in enumerate(cols):
                item = QTableWidgetItem(str(value if value is not None else ""))
                item.setData(Qt.ItemDataRole.UserRole, row)
                self.purchase_table.setItem(row, col, item)
        self.purchase_table.clearSelection()
        total = bom_core.metrics(self.payload)["purchase_total"]
        self.purchase_total.setText(f"ยอดรวมที่มีราคา: ฿ {money(total)}")
        info = bom_advanced.purchase_progress(self.payload)
        remaining = sum(1 for q in info["remaining_to_order"].values() if q > 0)
        self.purchase_progress_label.setText(
            f"สั่งครบ {info['ordered_lines']}/{info['lines']} รายการ   •   "
            f"รับครบ {info['received_lines']}/{info['lines']} รายการ   •   "
            f"ยังสั่งไม่ครบ {remaining} รายการ")

    @staticmethod
    def _fill_table(table, rows, keys):
        table.setRowCount(len(rows))
        for i, entry in enumerate(rows):
            for col, key in enumerate(keys):
                item = QTableWidgetItem(str(entry.get(key) or ""))
                item.setData(Qt.ItemDataRole.UserRole, i)
                table.setItem(i, col, item)
        table.clearSelection()

    def _selected_index(self, kind):
        table = {"items": self.bom_table,
                 "steel_members": self.steel_table,
                 "wiring": self.wire_table,
                 "purchases": self.purchase_table}[kind]
        row = table.currentRow()
        if row < 0:
            QMessageBox.information(self, "เลือกรายการ", "กรุณาเลือกรายการจากตารางก่อน")
            return None
        item = table.item(row, 0)
        original_index = item.data(Qt.ItemDataRole.UserRole) if item else None
        if original_index is None:
            QMessageBox.information(self, "เลือกอุปกรณ์", "กรุณาเลือกแถวอุปกรณ์ ไม่ใช่แถวชื่อหมวด")
            return None
        return int(original_index)

    def _refresh_sync_state(self):
        if not hasattr(self, "sync_state"):
            return
        if self.sync_paused_conflict:
            state = "ข้อมูลชนกัน · หยุด Auto Save จนกว่าจะตรวจสอบ"
        elif not self.dirty and not self.token and self.sha and self.last_git_ok is True:
            state = "ดู BOM สาธารณะ · โหลดจาก GitHub อัตโนมัติ · ไม่ต้อง Token"
        elif not self.dirty:
            state = ("ซิงก์ GitHub แล้ว · ตรวจข้อมูลใหม่ทุก 2 นาที"
                     if self.sha and self.last_git_ok is True else
                     "ใช้ข้อมูลในเครื่อง · GitHub ติดต่อไม่ได้" if
                     self.last_git_ok is False else
                     "มีข้อมูลในเครื่อง · กำลังตรวจ GitHub" if self.sha else
                     "ข้อมูลในเครื่อง · รอโหลด GitHub")
        elif not self.token:
            state = "แก้ไขฉบับร่างในเครื่อง · GitHub ส่วนกลางเป็นโหมดอ่านอย่างเดียว"
        elif not self.auto_sync_enabled:
            state = "บันทึกในเครื่อง · Auto Save GitHub ปิด"
        elif not self.sha:
            state = "บันทึกในเครื่อง · ต้องโหลด GitHub ก่อน"
        elif self.busy:
            state = "บันทึกในเครื่อง · รอซิงก์"
        else:
            state = "บันทึกในเครื่อง · รอซิงก์ GitHub อัตโนมัติ"
        self.sync_state.setText(state)
        if hasattr(self, "dashboard_cloud_badge"):
            if self.sync_paused_conflict:
                badge = "● มีข้อมูลชนกัน ต้องตรวจสอบ"
            elif self.dirty:
                badge = "● มีฉบับร่างที่ยังไม่ซิงก์"
            elif self.last_git_ok is False:
                badge = "● ใช้ข้อมูลในเครื่อง (ออฟไลน์)"
            elif self.sha and self.last_git_ok is True:
                badge = "● GitHub Connected"
            elif self.sha:
                badge = "● มีข้อมูล GitHub ในเครื่อง"
            else:
                badge = "● ยังไม่ได้โหลด GitHub"
            self.dashboard_cloud_badge.setText(badge)
            self.dashboard_access_label.setText(
                "โหมดผู้แก้ไข: Auto Save ผ่าน GitHub เมื่อมีการเปลี่ยนแปลง"
                if self.token else
                "โหมดผู้ชม: อ่าน BOM ได้ทันที • การแก้ไขจะเก็บเป็นฉบับร่างในเครื่อง")
            self.dashboard_sync_time.setText(
                "ซิงก์ล่าสุด: " + self.last_github_sync_at.astimezone().strftime("%d/%m %H:%M")
                if self.last_github_sync_at else "ยังไม่มีเวลาซิงก์ที่ยืนยัน")
        if hasattr(self, "cloud_header_status"):
            updated = (self.last_github_sync_at.astimezone().strftime("%d/%m %H:%M")
                       if self.last_github_sync_at else "ยังไม่เคยซิงก์ในรอบนี้")
            self.cloud_header_status.setText(
                "GitHub Cloud: " + state + "  |  ล่าสุด: " + updated)

    def sync_now(self):
        """One button: push local edits or pull new edits from other PCs."""
        if self.sync_paused_conflict:
            QMessageBox.warning(
                self, "มีข้อมูลจากหลายเครื่องชนกัน",
                "โปรแกรมเก็บฉบับร่างไว้ในเครื่องแล้ว ไม่สามารถซิงก์ทับได้ทันที\n"
                "ให้ส่งออก JSON Backup แล้วตรวจสอบข้อมูล GitHub ล่าสุดก่อน")
            return
        if self.dirty:
            self.save_remote()
        else:
            self.load_remote(silent=False)

    def set_auto_sync(self, enabled):
        self.auto_sync_enabled = bool(enabled)
        QSettings("CraneVehicle", "BOMManager").setValue(
            "sync/auto_enabled", self.auto_sync_enabled)
        if self.auto_sync_enabled:
            self._schedule_auto_sync()
        else:
            self.auto_sync_timer.stop()
        self._refresh_sync_state()

    def _schedule_auto_sync(self):
        if (self.auto_sync_enabled and self.dirty and
                not self.sync_paused_conflict and self.token and self.sha):
            self.auto_sync_timer.start(self.auto_sync_delay_ms)
        self._refresh_sync_state()

    def _autosync_if_needed(self):
        if not (self.auto_sync_enabled and self.dirty and self.token
                and self.sha and not self.sync_paused_conflict):
            self._refresh_sync_state()
            return
        if self.busy or self.downloading or self.edit_dialog_active:
            # Another network job or an open editor: retry after changes settle.
            self.auto_sync_timer.start(60_000)
            return
        self.save_remote(automatic=True)

    def _startup_sync(self):
        """Always check latest GitHub data at startup; never erase a dirty draft."""
        if not self.dirty:
            self.load_remote(silent=True)
            return
        if self.busy:
            return
        local_sha = self.sha
        self.busy = True
        self.set_status("กู้คืนฉบับร่างในเครื่องแล้ว · กำลังตรวจ GitHub อัตโนมัติ…")

        def work():
            raw = github_api("GET", token=self.token)
            document = json.loads(base64.b64decode(raw["content"]).decode("utf-8-sig"))
            bom_core.ensure_doc(document)
            return document, raw["sha"]
        def success(result):
            self.busy = False
            self.last_github_sync_at = datetime.now(timezone.utc)
            self.last_git_ok = True
            document, remote_sha = result
            if not self.dirty:
                self._merge_with_remote(document, remote_sha, automatic=True)
            elif local_sha != remote_sha:
                self._merge_with_remote(document, remote_sha, automatic=True)
            else:
                self.set_status("ตรวจ GitHub แล้ว · ฉบับร่างพร้อมซิงก์อัตโนมัติ")
                self._schedule_auto_sync()
            self._refresh_sync_state()

        def failed(message):
            self.busy = False
            self.last_git_ok = False
            self.set_status("เปิดฉบับร่างในเครื่องแล้ว · ตรวจ GitHub ไม่ได้ จะลองใหม่")
            self._refresh_sync_state()
        self._job(work, success, failed, context="github")

    def _refresh_remote_if_clean(self):
        """Fetch changed GitHub documents across PCs without clobbering drafts."""
        if (self.busy or self.downloading or self.dirty or
                self.edit_dialog_active or self.sync_paused_conflict):
            return
        current_sha = self.sha
        if current_sha is None:
            self.load_remote(silent=True)
            return
        self.busy = True

        def work():
            remote = github_api("GET", token=self.token)
            if remote["sha"] == current_sha:
                return None
            document = json.loads(
                base64.b64decode(remote["content"]).decode("utf-8-sig"))
            bom_core.ensure_doc(document)
            return document, remote["sha"]

        def success(result):
            self.busy = False
            if result is None:
                self.last_git_ok = True
                self.last_github_sync_at = datetime.now(timezone.utc)
                self._refresh_sync_state()
                return
            # A user may edit while the request is in flight; preserve it.
            if self.dirty or self.edit_dialog_active or self.sha != current_sha:
                self._refresh_sync_state()
                return
            self.payload, self.sha = result
            self.base_payload = copy.deepcopy(self.payload)
            self.last_github_sync_at = datetime.now(timezone.utc)
            self.last_git_ok = True
            self.revision += 1
            self._write_cache()
            self.render_all()
            self.debugger.event("INFO", "github", "REMOTE_REFRESH",
                                "พบ BOM เวอร์ชันใหม่จาก GitHub และอัปเดตในเครื่องแล้ว")
            self.set_status("รับข้อมูลใหม่จาก GitHub แล้ว · ทุกเครื่องใช้ข้อมูลชุดเดียวกัน")

        def failed(message):
            self.busy = False
            self.last_git_ok = False
            self._refresh_sync_state()
            # Silent refresh failures must not interrupt editing.
            self.debugger.event("WARNING", "github", "REMOTE_REFRESH_FAILED",
                                "ตรวจสอบข้อมูลใหม่จาก GitHub ไม่สำเร็จ")
        self._job(work, success, failed, context="github")


    def open_mass_details(self, mode="total"):
        """Display the item-level breakdown behind the clickable mass summary cards."""
        dialog = self._build_mass_details_dialog(mode)
        dialog.exec()

    def _build_mass_details_dialog(self, mode="total"):
        """Build a testable detail dialog without starting a nested event loop."""
        dialog = QDialog(self)
        dialog.setWindowTitle("รายละเอียดน้ำหนักอุปกรณ์และโครงสร้าง")
        dialog.resize(1120, 700)
        layout = QVBoxLayout(dialog)
        layout.setSpacing(12)
        title = QLabel("รายละเอียดน้ำหนัก / MASS BREAKDOWN")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        equipment_rows = []
        equipment_total = 0.0
        equipment_known = 0
        equipment_missing = 0
        for item in self.payload.get("items", []):
            try:
                qty = float(str(item.get("qty", 1)).replace(",", ""))
            except (TypeError, ValueError):
                qty = 0.0
            raw_weight = item.get("unitWeightKg")
            try:
                unit_weight = float(str(raw_weight).replace(",", ""))
                if not math.isfinite(unit_weight) or unit_weight <= 0:
                    unit_weight = None
            except (TypeError, ValueError):
                unit_weight = None
            total_weight = qty * unit_weight if unit_weight is not None else None
            if total_weight is None:
                equipment_missing += 1
                status = "ยังไม่ทราบน้ำหนัก"
                unit_text = total_text = "—"
            else:
                equipment_known += 1
                equipment_total += total_weight
                status = "มีน้ำหนักแล้ว"
                unit_text = f"{unit_weight:,.3f}"
                total_text = f"{total_weight:,.3f}"
            equipment_rows.append([
                str(item.get("id", "")),
                bom_categories.normalize_category(item.get("category")),
                str(item.get("name", "ไม่ระบุชื่อ")),
                f"{qty:g}", str(item.get("unit") or "ชิ้น"),
                unit_text, total_text, status,
            ])

        frame_rows = []
        frame_total = 0.0
        frame_known = 0
        frame_missing = 0
        for row in self.payload.get("steel_members", []):
            try:
                entry = bom_steel.normalize_member(row)
                qty = int(entry.get("qty") or 0)
                total = bom_steel.total_weight_kg(entry)
                total_value = float(total) if total is not None else None
                per_piece = total_value / qty if total_value is not None and qty else None
                length = bom_steel.total_length_m(entry)
                length_text = f"{float(length):,.3f}" if length > 0 else "—"
                profile = str(entry.get("profile") or "—")
                size = str(entry.get("size") or "—")
                material = str(entry.get("material") or "—")
                details = " / ".join(x for x in (profile, size, material) if x and x != "—")
                if total_value is None:
                    frame_missing += 1
                    per_text = total_text = "—"
                    status = "ยังไม่ทราบน้ำหนัก"
                else:
                    frame_known += 1
                    frame_total += total_value
                    per_text = f"{per_piece:,.3f}"
                    total_text = f"{total_value:,.3f}"
                    status = "มีน้ำหนักแล้ว"
                frame_rows.append([
                    str(entry.get("id", "")), str(entry.get("member", "")),
                    details, f"{qty:g}", length_text, per_text, total_text, status,
                ])
            except (ValueError, TypeError, bom_steel.SteelDataError):
                frame_missing += 1
                frame_rows.append([str(row.get("id", "")), str(row.get("member", "")),
                                   str(row.get("size", "—")), str(row.get("qty", "")),
                                   "—", "—", "—", "ตรวจข้อมูล"]) 

        combined = equipment_total + frame_total
        summary = QLabel(
            f"อุปกรณ์ BOM: {equipment_total:,.3f} kg ({equipment_known} รายการมีน้ำหนัก, "
            f"{equipment_missing} รายการยังไม่ทราบ)    |    "
            f"โครงสร้าง: {frame_total:,.3f} kg ({frame_known} รายการมีน้ำหนัก, "
            f"{frame_missing} รายการยังไม่ทราบ)    |    "
            f"รวมที่ทราบ: {combined:,.3f} kg")
        summary.setObjectName("sectionTitle")
        summary.setWordWrap(True)
        layout.addWidget(summary)
        tabs = QTabWidget()

        def make_table(headers, rows, widths):
            table = QTableWidget(0, len(headers))
            table.setHorizontalHeaderLabels(headers)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            table.setAlternatingRowColors(True)
            table.setSortingEnabled(False)
            for col, width in enumerate(widths):
                table.setColumnWidth(col, width)
            table.horizontalHeader().setStretchLastSection(True)
            table.setRowCount(max(1, len(rows)))
            if not rows:
                blank = QTableWidgetItem("ยังไม่มีรายการ")
                blank.setFlags(blank.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                table.setItem(0, 0, blank)
            for row_index, values in enumerate(rows):
                for col, value in enumerate(values):
                    cell = QTableWidgetItem(str(value))
                    if col in (3, 4, 5, 6) and str(value) not in ("—", ""):
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    table.setItem(row_index, col, cell)
            return table

        equipment_tab = QWidget()
        equipment_layout = QVBoxLayout(equipment_tab)
        equipment_layout.addWidget(QLabel(
            "น้ำหนักต่อหน่วยคูณจำนวนใน BOM; เครื่องหมาย — หมายถึงยังไม่ได้กรอกน้ำหนัก"))
        equipment_layout.addWidget(make_table(
            ["BOM ID", "หมวดหลัก", "อุปกรณ์ / รุ่น", "จำนวน", "หน่วย",
             "น้ำหนัก/หน่วย (kg)", "น้ำหนักรวม (kg)", "สถานะ"],
            equipment_rows, [75, 145, 280, 75, 65, 140, 140, 140]))
        equipment_layout.addWidget(QLabel(
            f"รวมอุปกรณ์ที่ทราบ: {equipment_total:,.3f} kg · "
            f"มีน้ำหนัก {equipment_known} รายการ · ยังไม่ทราบ {equipment_missing} รายการ"))
        tabs.addTab(equipment_tab, "อุปกรณ์ BOM")

        frame_tab = QWidget()
        frame_layout = QVBoxLayout(frame_tab)
        frame_layout.addWidget(QLabel(
            "แสดงเฉพาะน้ำหนักที่บันทึกจริง; ความยาวรวมคำนวณจากจำนวน × ความยาวต่อชิ้น"))
        frame_layout.addWidget(make_table(
            ["ID", "ชิ้นส่วนโครงสร้าง", "วัสดุ / หน้าตัด / ขนาด", "จำนวน",
             "ความยาวรวม (m)", "น้ำหนัก/ชิ้น (kg)", "น้ำหนักรวม (kg)", "สถานะ"],
            frame_rows, [65, 190, 240, 70, 125, 135, 135, 135]))
        frame_layout.addWidget(QLabel(
            f"รวมน้ำหนักโครงสร้างที่ทราบ: {frame_total:,.3f} kg · "
            f"มีน้ำหนัก {frame_known} รายการ · ยังไม่ทราบ {frame_missing} รายการ"))
        tabs.addTab(frame_tab, "โครงสร้าง")
        layout.addWidget(tabs, 1)
        if mode == "frame":
            tabs.setCurrentWidget(frame_tab)
        else:
            tabs.setCurrentWidget(equipment_tab)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        return dialog

    def open_weight_manager(self):
        """Open a focused weight-only workflow; no stability/tipping calculations."""
        dialog = WeightEntryDialog(self)
        self.edit_dialog_active = True
        try:
            dialog.exec()
        finally:
            self.edit_dialog_active = False
        self.render_steel()
        self._schedule_auto_sync()

    def _selected_frame_index(self, show_message=True):
        row = self.frame_weight_table.currentRow()
        cell = self.frame_weight_table.item(row, 0) if row >= 0 else None
        index = cell.data(Qt.ItemDataRole.UserRole) if cell is not None else None
        if index is None or not (0 <= int(index) < len(self.payload.get("steel_members", []))):
            if show_message:
                QMessageBox.information(
                    self, "เลือกชิ้นส่วน", "กรุณาเลือกชิ้นส่วนโครงสร้างจากตารางก่อน")
            return None
        return int(index)

    def add_frame_weight(self):
        dialog = FrameWeightDialog(self)
        self.edit_dialog_active = True
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            self.edit_dialog_active = False
        if not accepted:
            return
        values = dialog.get_values()
        try:
            if not values["member"]:
                raise bom_core.DataError("กรุณากรอกชื่อชิ้นส่วนโครงสร้าง")
            link = values["link"]
            if link and not link.lower().startswith(("https://", "http://")):
                raise bom_core.DataError("ลิงก์สินค้าต้องขึ้นต้นด้วย https:// หรือ http://")
            if (values.get("weight_mode") == bom_steel.WEIGHT_MODE_LENGTH
                    and not str(values.get("weight_reference_kg") or "").strip()):
                raise bom_core.DataError(
                    "กรุณากรอกน้ำหนักต่อเมตร (kg/m) จากสเปกจริงของเหล็ก")
            row = bom_steel.normalize_member({
                "id": bom_core.next_id(self.payload.setdefault("steel_members", [])),
                **values,
            })
        except (ValueError, bom_core.DataError, bom_steel.SteelDataError) as exc:
            QMessageBox.warning(self, "ข้อมูลน้ำหนักไม่ถูกต้อง", str(exc))
            return
        self.payload["steel_members"].append(row)
        self.changed()
        total = bom_steel.total_weight_kg(row)
        total_text = f"{float(total):,.3f} kg" if total is not None else "ยังไม่ทราบน้ำหนัก"
        mode_text = ("เหล็กกล่อง/หน้าตัด" if row["weight_mode"] == bom_steel.WEIGHT_MODE_LENGTH
                     else "ชิ้นส่วนอื่น")
        self.set_status(f'เพิ่ม {mode_text} "{row["member"]}" · น้ำหนักรวม {total_text}')

    def edit_frame_weight(self):
        index = self._selected_frame_index()
        if index is None:
            return
        previous = self.payload["steel_members"][index]
        dialog = FrameWeightDialog(self, previous)
        self.edit_dialog_active = True
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            self.edit_dialog_active = False
        if not accepted:
            return
        values = dialog.get_values()
        try:
            if not values["member"]:
                raise bom_core.DataError("กรุณากรอกชื่อชิ้นส่วนโครงสร้าง")
            link = values["link"]
            if link and not link.lower().startswith(("https://", "http://")):
                raise bom_core.DataError("ลิงก์สินค้าต้องขึ้นต้นด้วย https:// หรือ http://")
            if (values.get("weight_mode") == bom_steel.WEIGHT_MODE_LENGTH
                    and not str(values.get("weight_reference_kg") or "").strip()):
                raise bom_core.DataError(
                    "กรุณากรอกน้ำหนักต่อเมตร (kg/m) จากสเปกจริงของเหล็ก")
            updated = bom_steel.normalize_member({
                **previous, **values, "id": previous.get("id"),
            })
        except (ValueError, bom_core.DataError, bom_steel.SteelDataError) as exc:
            QMessageBox.warning(self, "ข้อมูลน้ำหนักไม่ถูกต้อง", str(exc))
            return
        self.payload["steel_members"][index] = updated
        self.changed()
        total = bom_steel.total_weight_kg(updated)
        total_text = f"{float(total):,.3f} kg" if total is not None else "ยังไม่ทราบน้ำหนัก"
        mode_text = ("เหล็กกล่อง/หน้าตัด" if updated["weight_mode"] == bom_steel.WEIGHT_MODE_LENGTH
                     else "ชิ้นส่วนอื่น")
        self.set_status(f'แก้ไข {mode_text} "{updated["member"]}" · น้ำหนักรวม {total_text}')

    def delete_frame_weight(self):
        index = self._selected_frame_index()
        if index is None:
            return
        row = self.payload["steel_members"][index]
        if QMessageBox.question(
                self, "ยืนยันลบชิ้นส่วน",
                f'ลบ "{row.get("member", "ชิ้นส่วน")}" ออกจากรายการน้ำหนักหรือไม่?'
        ) != QMessageBox.StandardButton.Yes:
            return
        del self.payload["steel_members"][index]
        self.changed()
        self.set_status("ลบชิ้นส่วนโครงสร้างแล้ว")

    def open_selected_frame_link(self):
        index = self._selected_frame_index()
        if index is None:
            return
        link = str(self.payload["steel_members"][index].get("link") or "").strip()
        if not link:
            QMessageBox.information(
                self, "ยังไม่มีลิงก์สินค้า",
                "ดับเบิลคลิกแก้ไขรายการแล้วใส่ลิงก์ร้านค้า/สินค้าได้")
            return
        if not link.lower().startswith(("https://", "http://")):
            QMessageBox.warning(self, "ลิงก์ไม่ถูกต้อง",
                                "ลิงก์สินค้าต้องขึ้นต้นด้วย http:// หรือ https://")
            return
        if not webbrowser.open(link):
            self.set_status("ส่งลิงก์สินค้าให้เบราว์เซอร์แล้ว")

    def changed(self):
        self.dirty = True
        self.revision += 1
        self._write_cache()
        self.debugger.event("INFO", "bom", "LOCAL_DRAFT_UPDATED",
                            "ฉบับร่างถูกแก้ไขและบันทึกในเครื่อง")
        self.render_all()
        self._schedule_auto_sync()
        self.set_status("บันทึกในเครื่องแล้ว · "+(
            "จะซิงก์ GitHub อัตโนมัติ" if self.auto_sync_enabled
            else "Auto Save GitHub ปิดอยู่"))

    def edit_record(self, kind, existing=False, defaults=None, allow_repeat=False):
        data = self.payload.setdefault(kind, [])
        index = self._selected_index(kind) if existing else None
        if existing and index is None:
            return
        prev = data[index] if index is not None else {}
        if kind == "items" and index is not None and bom_lock.is_locked(prev):
            self._warn_locked(prev, "แก้ไข")
            return
        row = {**(defaults or {}), **prev}
        if kind == "items" and index is None:
            row.setdefault("category", bom_categories.UNCATEGORIZED)
            row.setdefault("qty", 1)
        if kind == "steel_members" and index is None:
            row.setdefault("weight_mode", bom_steel.WEIGHT_MODE_LENGTH)
            row.setdefault("material", bom_steel.DEFAULT_MATERIAL)
            row.setdefault("profile", bom_steel.PROFILE_OPTIONS[0])
            row.setdefault("qty", 1)
            row.setdefault("stock_length_m", 6)
            row.setdefault("weight_reference_length_m", "")
            row.setdefault("weight_reference_kg", "")
            row.setdefault("manual_unit_weight_kg", "")
        title = {
            "items": ("แก้ไขอุปกรณ์" if existing else "เพิ่มอุปกรณ์"),
            "wiring": ("แก้ไขจุดต่อสาย" if existing else "เพิ่มจุดต่อสาย"),
            "purchases": ("แก้ไขการจัดซื้อ" if existing else "เพิ่มการจัดซื้อ"),
            "steel_members": ("แก้ไขชิ้นส่วนโครงสร้างเหล็ก" if existing
                              else "เพิ่มชิ้นส่วนโครงสร้างเหล็ก"),
        }[kind]
        dlg = RecordDialog(title, FIELD_SET[kind], row, self,
                           allow_repeat=allow_repeat)
        self.edit_dialog_active = True
        try:
            accepted = dlg.exec() == QDialog.DialogCode.Accepted
        finally:
            self.edit_dialog_active = False
        if not accepted:
            return
        values = dlg.get_values()
        try:
            if kind == "items":
                values = bom_core.normalize_dialog_values(values)
            elif kind == "steel_members":
                link = str(values.get("link") or "").strip()
                if link and not link.lower().startswith(("https://", "http://")):
                    raise bom_core.DataError(
                        "ลิงก์สินค้าโครงเหล็กต้องขึ้นต้นด้วย https:// หรือ http://")
                values["link"] = link
                values = bom_steel.normalize_member(values)
            elif kind == "wiring":
                if not values["from"] or not values["to"]:
                    raise bom_core.DataError("ต้องระบุจุดต้นทางและปลายทาง")
            else:
                if (not allow_repeat and values.get("itemId") in bom_core.purchased_item_ids(
                        self.payload, excluding_purchase_id=prev.get("id"))):
                    raise bom_core.DataError(
                        "อุปกรณ์นี้อยู่ในรายการจัดซื้อแล้ว กรุณาเลือกรายการอื่น")
                if not values.get("itemId") and index is None:
                    raise bom_core.DataError("กรุณาเลือกอุปกรณ์จากรายการ BOM ก่อนบันทึกการจัดซื้อ")
                if values.get("itemId") and not any(
                    str(i.get("id")) == values["itemId"] for i in
                    self.payload.get("items", [])):
                    if index is None:
                        raise bom_core.DataError("ไม่พบ BOM ID ที่เลือก กรุณาเลือกใหม่")
                if not values["description"]:
                    raise bom_core.DataError("ต้องกรอกชื่ออุปกรณ์ที่สั่งซื้อ")
                values["qty"] = bom_core.valid_qty(values["qty"])
                values["unitPrice"] = bom_core.valid_price(values["unitPrice"])
                if values.get("receivedQty"):
                    received = bom_core.decimal_or_none(values["receivedQty"])
                    if received > bom_core.decimal_or_none(values["qty"]):
                        raise bom_core.DataError("จำนวนรับจริงต้องไม่มากกว่าจำนวนสั่ง")
                    values["receivedQty"] = float(received)
                else:
                    values["receivedQty"] = None
                if values.get("dueDate"):
                    datetime.strptime(values["dueDate"], "%Y-%m-%d")
        except (ValueError, bom_core.DataError) as exc:
            QMessageBox.warning(self, "ข้อมูลไม่ถูกต้อง", str(exc))
            return
        if index is None:
            data.append({"id": bom_core.next_id(data), **values})
            if kind == "items":
                bom_lock.mark_new_item(data[-1], self._lock_owner())
                self.lock_registry.remember(data[-1])
        else:
            data[index] = {**prev, **values}
        self.changed()

    @property
    def lock_registry(self):
        """Locked-item copy kept next to the current draft file."""
        path = Path(self.cache_path).with_name("locked_items.json")
        if self._lock_registry is None or self._lock_registry.path != path:
            self._lock_registry = bom_lock.LockRegistry(path)
        return self._lock_registry

    def _lock_owner(self):
        author = QSettings("CraneVehicle", "BOMManager").value("report/author", "")
        return bom_lock.default_owner(author)

    def _warn_locked(self, item, action):
        QMessageBox.information(
            self, "รายการนี้ล็อกอยู่",
            f'BOM {item.get("id")} • {item.get("name", "")}\n'
            f'{bom_lock.owner_label(item)}\n\n'
            f'ต้องกด "🔒 ล็อก / 🔓 ปลดล็อก" เพื่อปลดล็อกก่อน จึงจะ{action}ได้')

    def toggle_item_lock(self):
        index = self._selected_index("items")
        if index is None:
            return
        item = self.payload["items"][index]
        if bom_lock.is_locked(item):
            if QMessageBox.question(
                    self, "ยืนยันปลดล็อก",
                    f'ปลดล็อก BOM {item.get("id")} • {item.get("name", "")} หรือไม่?\n'
                    "หลังปลดล็อก รายการนี้แก้ไขและลบได้ และจะไม่ถูกกู้คืนอัตโนมัติ"
            ) != QMessageBox.StandardButton.Yes:
                return
            item[bom_lock.LOCKED] = False
            item.pop(bom_lock.LOCKED_BY, None)
            self.lock_registry.forget(item.get("id"))
            self.changed()
            self.set_status(f'ปลดล็อก BOM ID {item.get("id")} แล้ว')
        else:
            item[bom_lock.LOCKED] = True
            item[bom_lock.LOCKED_BY] = self._lock_owner()
            self.lock_registry.remember(item)
            self.changed()
            self.set_status(f'ล็อก BOM ID {item.get("id")} แล้ว · ห้ามแก้/ลบจนกว่าจะปลดล็อก')

    def _enforce_locks(self):
        """Put back locked items changed or removed outside the app's own lock flow."""
        if not hasattr(self, "_lock_registry") or not hasattr(self, "cache_path"):
            return []
        repairs = self.lock_registry.enforce(self.payload)
        if not repairs:
            return repairs
        self.dirty = True
        self.revision += 1
        self._write_cache()
        lines = [f"BOM {bom_id} • {name}: {what}" for bom_id, name, what in repairs]
        self.debugger.event("WARNING", "bom", "LOCKED_ITEMS_RESTORED", " | ".join(lines))
        self.set_status(f"กู้คืนรายการที่ล็อก {len(repairs)} รายการ · รอซิงก์ GitHub")
        if hasattr(self, "auto_sync_timer"):
            self._schedule_auto_sync()
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("กู้คืนรายการที่ล็อกไว้")
        box.setText("พบรายการที่ล็อกไว้ถูกลบหรือถูกแก้จากภายนอกโปรแกรม\n"
                    "โปรแกรมกู้คืนให้แล้ว:\n\n" + "\n".join(lines[:15]) +
                    (f"\n... อีก {len(lines) - 15} รายการ" if len(lines) > 15 else ""))
        box.setModal(False)
        box.show()
        self._lock_notice = box
        return repairs

    def delete_record(self, kind):
        index = self._selected_index(kind)
        if index is None:
            return
        if kind == "items" and bom_lock.is_locked(self.payload["items"][index]):
            self._warn_locked(self.payload["items"][index], "ลบ")
            return
        if QMessageBox.question(self, "ยืนยันลบ", "ต้องการลบรายการที่เลือกหรือไม่?") != QMessageBox.StandardButton.Yes:
            return
        del self.payload[kind][index]
        self.changed()

    def purchase_remaining(self):
        """Explicit exception to hidden duplicates: order only remaining quantity."""
        progress = bom_advanced.purchase_progress(self.payload)
        candidates = []
        for item in self.payload.get("items", []):
            remaining = progress["remaining_to_order"].get(str(item["id"]), 0)
            if remaining > 0:
                candidates.append((f"{item['id']} | {item.get('name','')} | ขาด {remaining} {item.get('unit','')}",
                                   item, remaining))
        if not candidates:
            QMessageBox.information(self, "รายการจัดซื้อครบแล้ว",
                                    "ไม่พบอุปกรณ์ที่ยังต้องสั่งเพิ่ม")
            return
        label, ok = QInputDialog.getItem(
            self, "เพิ่มยอดสั่งซื้อ", "เลือกอุปกรณ์ที่ยังมีจำนวนขาด",
            [x[0] for x in candidates], 0, False)
        if not ok:
            return
        chosen = next(row for row in candidates if row[0] == label)
        _, item, remaining = chosen
        self.edit_record("purchases", defaults={
            "itemId": str(item["id"]),
            "description": str(item.get("name") or ""),
            "supplier": str(item.get("supplier") or ""),
            "qty": float(remaining),
            "unitPrice": item.get("unitPrice"),
            "link": str(item.get("link") or ""),
            "status": "วางแผน",
        }, allow_repeat=True)

    def purchase_selected(self):
        index = self._selected_index("items")
        if index is None:
            return
        item = self.payload["items"][index]
        if str(item.get("id") or "") in bom_core.purchased_item_ids(self.payload):
            self.show_page(4)
            QMessageBox.information(self, "มีในรายการจัดซื้อแล้ว",
                                    "อุปกรณ์นี้ถูกเพิ่มในรายการจัดซื้อแล้ว จึงไม่แสดงให้เลือกซ้ำ\n"
                                    "หากต้องการแก้จำนวนหรือราคา ให้แก้ในตารางจัดซื้อ")
            return
        self.show_page(4)
        self.edit_record("purchases", defaults={
            "itemId": str(item.get("id") or ""),
            "description": str(item.get("name") or ""),
            "supplier": str(item.get("supplier") or ""),
            "qty": item.get("qty", 1),
            "unitPrice": item.get("unitPrice"),
            "link": str(item.get("link") or ""),
            "status": PURCHASE_STATUS[0],
        })

    def check_wiring(self):
        issues = bom_core.connection_warnings(self.payload)
        text = ("\n".join(issues[:20]) + f"\n... อีก {max(0, len(issues)-20)} รายการ"
                if issues else "ไม่พบปัญหาโครงสร้างข้อมูลที่ตรวจโดยอัตโนมัติ")
        QMessageBox.information(
            self, "ตรวจสอบ Wiring", text +
            "\n\nผลตรวจนี้ไม่ใช่การรับรองวงจรและพิกัดอุปกรณ์ทางไฟฟ้า")

    def preview_wiring(self):
        dialog = QDialog(self)
        dialog.resize(1120, 740)
        dialog.setWindowTitle("Wiring Connection View — Engineering Draft")
        layout = QVBoxLayout(dialog)
        layout.addWidget(self._label(
            "แสดงแต่ละจุดต่อแยกแถวเพื่อลดเส้นทับ ไม่ใช่ผังวงจรที่ผ่านการรับรอง", "caption"))
        scene = QGraphicsScene(dialog)
        wires = self.payload.get("wiring", [])
        for index, wire in enumerate(wires):
            y = 42 + index * 122
            scene.addRect(QRectF(15, y, 270, 62),
                          QPen(QColor("#35719C"), 1.4), QBrush(QColor("#172E48")))
            scene.addRect(QRectF(790, y, 270, 62),
                          QPen(QColor("#35719C"), 1.4), QBrush(QColor("#172E48")))
            for x, value in ((25, wire.get("from") or "ไม่ระบุต้นทาง"),
                             (800, wire.get("to") or "ไม่ระบุปลายทาง")):
                label = scene.addText(str(value), QFont("Leelawadee UI", 11))
                label.setDefaultTextColor(QColor("#E7F2FF"))
                label.setTextWidth(245)
                label.setPos(x, y+13)
            scene.addLine(285, y+33, 788, y+33, QPen(QColor("#36A8FF"), 2.4))
            scene.addLine(777, y+26, 789, y+33, QPen(QColor("#36A8FF"), 2.4))
            scene.addLine(777, y+40, 789, y+33, QPen(QColor("#36A8FF"), 2.4))
            description = " / ".join(str(wire.get(k) or "—")
                                     for k in ("signal", "voltage", "cable", "protection"))
            line = scene.addText(description, QFont("Leelawadee UI", 9))
            line.setDefaultTextColor(QColor("#AFC2D8"))
            line.setTextWidth(490)
            line.setPos(290, y-10)
        if not wires:
            line = scene.addText("ยังไม่มีรายการสาย กรุณาเพิ่มจุดต่อใน Wiring Manager", QFont("Leelawadee UI", 12))
            line.setDefaultTextColor(QColor("#AFC2D8"))
        scene.setSceneRect(0, 0, 1080, max(420, len(wires)*122+110))
        view = QGraphicsView(scene)
        view.setRenderHint(__import__("PySide6.QtGui", fromlist=["QPainter"]).QPainter.RenderHint.Antialiasing)
        layout.addWidget(view, 1)
        layout.addWidget(self._button("ปิด", dialog.accept))
        dialog.exec()

    def _job(self, task, on_success, on_error=None, context="background"):
        job = Job(task, self, reporter=self.debugger, context=context)
        self.jobs.add(job)
        job.succeeded.connect(on_success)
        def job_failed(message):
            self.debugger.event("ERROR", context, "BACKGROUND_JOB_FAILED", message)
            (on_error or self._message_error)(message)
            if hasattr(self, "debug_events"):
                self.refresh_diagnostics()
        job.failed.connect(job_failed)
        job.finished.connect(lambda j=job: self.jobs.discard(j))
        job.start()

    def _message_error(self, text):
        self.set_status("ไม่สำเร็จ: " + text.splitlines()[0])
        QMessageBox.warning(self, "เกิดข้อผิดพลาด", text)

    def configure_token(self):
        from PySide6.QtWidgets import QInputDialog, QLineEdit as _LineEdit
        token, ok = QInputDialog.getText(
            self, "GitHub Token",
            "สำหรับผู้ได้รับสิทธิ์แก้ไขเท่านั้น (ผู้ชมไม่ต้องใส่ Token)\nสิทธิ์ Contents: Read and write",
            _LineEdit.EchoMode.Password)
        if not ok:
            return
        token = token.strip()
        if not token:
            QMessageBox.warning(self, "Token ว่าง", "กรุณากรอก GitHub Token")
            return
        self.debugger.register_secret(token)
        self.set_status("กำลังตรวจสิทธิ์ GitHub Token…")
        def success(_result):
            try:
                keyring.set_password(SERVICE, "github-token", token)
            except Exception as exc:
                self.debugger.exception("credentials", "CREDENTIAL_SAVE_FAILED", exc)
                self._message_error("ไม่สามารถบันทึก Token ใน Windows Credential Manager")
                return
            self.token = token
            self.debugger.event("INFO", "credentials", "TOKEN_CONFIGURED",
                                "ตั้งค่า GitHub Credential เรียบร้อย")
            self.set_status("ตรวจ Token และเก็บใน Windows Credential Manager แล้ว")
            self._startup_sync()
            QMessageBox.information(self, "เชื่อม GitHub สำเร็จ", "บันทึก GitHub Token อย่างปลอดภัยแล้ว")
        self._job(lambda: github_api("GET", token=token), success, context="github")

    def _backup_local_draft(self):
        """Keep an independent recovery copy before a deliberate remote overwrite."""
        backup_dir = self.cache_path.parent / "recovery"
        try:
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            path = backup_dir / f"BOM_local_draft_{stamp}.json"
            # Write directly with fsync before allowing GitHub to replace local data.
            with open(path, "x", encoding="utf-8") as output:
                json.dump(self.payload, output, ensure_ascii=False, indent=2)
                output.flush()
                os.fsync(output.fileno())
            return path
        except OSError as exc:
            self.debugger.exception("cache", "RECOVERY_BACKUP_FAILED", exc)
            self._message_error("ไม่สามารถสำรองฉบับร่างก่อนโหลด GitHub ได้ "
                                "จึงยกเลิกการโหลดเพื่อป้องกันข้อมูลสูญหาย")
            return None

    def load_remote(self, silent=False):
        if self.busy:
            return
        # Never silently discard recovered crash data during automatic refresh.
        if self.dirty:
            if silent or QMessageBox.question(
                    self, "มีฉบับร่างค้างอยู่",
                    "ข้อมูลที่แก้ในเครื่องยังไม่ได้บันทึกขึ้น GitHub\n"
                    "ต้องการโหลดข้อมูล GitHub ทับฉบับร่างหรือไม่?\n"
                    "ควรส่งออก JSON Backup ก่อนโหลดทับ"
            ) != QMessageBox.StandardButton.Yes:
                return
            backup = self._backup_local_draft()
            if backup is None:
                return
            self.debugger.event("INFO", "cache", "LOCAL_DRAFT_BACKED_UP",
                                "สำรองฉบับร่างก่อนโหลดข้อมูล GitHub")
        starting_revision = self.revision
        self.busy = True
        self.set_status("กำลังโหลด BOM จาก GitHub…")
        def work():
            raw = github_api("GET", token=self.token)
            content = base64.b64decode(raw["content"]).decode("utf-8-sig")
            document = json.loads(content)
            bom_core.ensure_doc(document)
            return document, raw["sha"]
        def success(result):
            self.busy = False
            if self.revision != starting_revision:
                # Editing started while remote data was in flight.
                self.sync_paused_conflict = True
                self._write_cache()
                self._refresh_sync_state()
                self.set_status("ตรวจพบการแก้ไขระหว่างโหลด GitHub "
                                "· เก็บฉบับร่างในเครื่องไว้ ไม่โหลดทับ")
                return
            self.payload, self.sha = result
            self.base_payload = copy.deepcopy(self.payload)
            self.last_github_sync_at = datetime.now(timezone.utc)
            self.last_git_ok = True
            self.debugger.event("INFO", "github", "BOM_LOADED",
                                "โหลดข้อมูล BOM จาก GitHub สำเร็จ")
            self.dirty = False
            self.sync_paused_conflict = False
            self.auto_sync_timer.stop()
            self.revision += 1
            self._write_cache()
            self.render_all()
            self.set_status("โหลดข้อมูลล่าสุดจาก GitHub สำเร็จ")
        def failed(message):
            self.busy = False
            self.last_git_ok = False
            self.set_status("ใช้ข้อมูลฉบับร่างในเครื่อง · โหลด GitHub ไม่สำเร็จ")
            if not silent:
                self._message_error(message)
        self._job(work, success, failed, context="github")

    def save_remote(self, checked=False, *, automatic=False):
        """Save one snapshot using GitHub optimistic concurrency.

        Automatic saves never open modal dialogs. A remote edit from another
        machine pauses auto sync, keeping the durable local draft unchanged.
        """
        if self.busy or self.downloading:
            if not automatic:
                QMessageBox.information(self, "กำลังทำงาน",
                                        "กรุณารอการเชื่อมต่อ GitHub ก่อนหน้าเสร็จ")
            return
        try:
            bom_core.ensure_doc(self.payload)
        except bom_core.DataError as exc:
            if automatic:
                self.set_status(f"รอแก้ข้อมูล BOM ก่อน Auto Save: {exc}")
            else:
                self._message_error(str(exc))
            return
        if not self.token:
            if not automatic:
                QMessageBox.information(self, "ยังไม่มี Token",
                                        "ผู้ชมสามารถโหลด BOM และส่งออก PDF/Excel ได้โดยไม่ต้องใช้ Token\n"
                                        "การบันทึกขึ้น GitHub ต้องใช้บัญชี/Token ของผู้ได้รับสิทธิ์")
                self.configure_token()
            self._refresh_sync_state()
            return
        if not self.sha:
            if not automatic:
                QMessageBox.warning(self, "ยังไม่มี GitHub SHA",
                                    "ต้องโหลดข้อมูล GitHub อย่างน้อยหนึ่งครั้งก่อนบันทึก")
            self._refresh_sync_state()
            return
        if automatic and (not self.auto_sync_enabled or
                          not self.dirty or self.sync_paused_conflict):
            return
        if not automatic and QMessageBox.question(
                self, "บันทึก GitHub Commit",
                f"บันทึก BOM {len(self.payload['items'])} รายการ "
                "พร้อม Wiring และ Purchasing หรือไม่?"
        ) != QMessageBox.StandardButton.Yes:
            return

        self.busy = True
        self.sync_btn.setEnabled(False)
        self.auto_sync_timer.stop()
        self._refresh_sync_state()
        self._enforce_locks()
        rev = self.revision
        snapshot = copy.deepcopy(self.payload)
        snapshot["updatedAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        expected_sha = self.sha
        body = base64.b64encode(
            json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")
        ).decode("ascii")
        saved_token = self.token

        def work():
            # Check against the live GitHub file before each attempted push.
            # GitHub PUT's SHA also protects against a race after this GET.
            remote = github_api("GET", token=saved_token)
            if remote.get("sha") != expected_sha:
                return {"conflict": True, "remote_sha": remote.get("sha"),
                        "remote_document": (json.loads(base64.b64decode(
                            remote["content"]).decode("utf-8-sig"))
                            if remote.get("content") else None)}
            result = github_api("PUT", {
                "message": ("Auto Save BOM" if automatic else "Save BOM") +
                           f" from Desktop v{VERSION}",
                "branch": "main", "sha": expected_sha, "content": body,
            }, token=saved_token)
            return {"conflict": False, "result": result}

        def conflict_detected():
            self.sync_paused_conflict = True
            self.last_git_ok = False
            self._write_cache()
            self._refresh_sync_state()
            text = ("ข้อมูลบน GitHub เปลี่ยนจากเครื่องอื่นแล้ว "
                    "ระบบหยุด Auto Save เพื่อป้องกันการบันทึกทับ "
                    "ฉบับร่างในเครื่องยังอยู่ครบ กรุณาส่งออก JSON Backup "
                    "แล้วตรวจสอบ/โหลดข้อมูล GitHub ล่าสุดก่อนซิงก์อีกครั้ง")
            self.debugger.event("WARNING", "github", "AUTO_SYNC_CONFLICT", text)
            self.set_status(text)
            if not automatic:
                QMessageBox.warning(self, "GitHub ข้อมูลชนกัน", text)

        def finish(data):
            self.busy = False
            self.sync_btn.setEnabled(True)
            if data.get("conflict"):
                if data.get("remote_document") is None:
                    conflict_detected()  # Remote response had no snapshot to merge safely.
                    return
                self._merge_with_remote(data["remote_document"],
                                        data["remote_sha"], automatic=automatic)
                if self.sync_paused_conflict and not automatic:
                    QMessageBox.warning(self, "ข้อมูลชนกัน",
                        "มีข้อมูลแก้ไขซ้ำ กรุณากดปุ่มเปรียบเทียบข้อมูลเพื่อเลือกเวอร์ชัน")
                return
            result = data["result"]
            self.sha = result["content"]["sha"]
            self.base_payload = copy.deepcopy(snapshot)
            self.last_github_sync_at = datetime.now(timezone.utc)
            self.sync_paused_conflict = False
            self.last_git_ok = True
            self.debugger.event(
                "INFO", "github",
                "AUTO_SYNC_OK" if automatic else "BOM_COMMITTED",
                "Auto Save GitHub สำเร็จ" if automatic else "บันทึก GitHub Commit สำเร็จ")
            if rev == self.revision:
                self.payload = snapshot
                self.dirty = False
            else:
                # Newer edits were made while the network was working.
                self.dirty = True
            self._write_cache()
            self.render_all()
            self.set_status("ซิงก์ GitHub สำเร็จ" +
                            (" · มีข้อมูลแก้ไขใหม่รอซิงก์" if self.dirty else ""))
            if self.dirty:
                self._schedule_auto_sync()

        def failed(message):
            self.busy = False
            self.sync_btn.setEnabled(True)
            if ("conflict" in message.casefold() or
                    "ข้อมูลใหม่กว่าที่โหลดไว้" in message):
                conflict_detected()
                return
            self.last_git_ok = False
            self._write_cache()
            self._refresh_sync_state()
            self.debugger.event(
                "WARNING", "github", "AUTO_SYNC_RETRY" if automatic else "SYNC_FAILED",
                "GitHub Sync ไม่สำเร็จ; เก็บข้อมูลไว้ในเครื่องและจะลองอีกครั้ง")
            if automatic:
                self.set_status("GitHub ไม่พร้อม · เก็บฉบับร่างในเครื่องแล้ว "
                                "· จะลองซิงก์ใหม่อัตโนมัติ")
            else:
                self._message_error(message)

        self._job(work, finish, failed, context="github")

    def validate_bom(self):
        """Review quality gaps without deleting records or guessing prices."""
        issues = bom_advanced.audit_bom(self.payload)
        dialog = QDialog(self)
        dialog.setWindowTitle("ตรวจสอบความครบถ้วน BOM / Quality Audit")
        dialog.resize(880, 620)
        layout = QVBoxLayout(dialog)
        failures = sum(x["level"] == "ERROR" for x in issues)
        layout.addWidget(self._label(
            f"พบข้อผิดพลาด {failures} จุด • ข้อควรตรวจสอบ {len(issues)-failures} จุด", "sectionTitle"))
        table = self._table(["ระดับ", "รายการ", "รายละเอียด"], 2)
        table.setColumnWidth(0, 90)
        table.setColumnWidth(1, 150)
        table.setRowCount(len(issues))
        for row, issue in enumerate(issues):
            for col, value in enumerate((issue["level"], issue["where"], issue["detail"])):
                table.setItem(row, col, QTableWidgetItem(value))
        layout.addWidget(table)
        layout.addWidget(self._label(
            "ช่องราคาและ Part Number ที่ยังว่างเป็นข้อควรตรวจสอบ ไม่ใช่ราคา 0 หรือข้อบังคับให้กรอกเดา", "hint"))
        layout.addWidget(self._button("ปิด", dialog.accept))
        dialog.exec()

    def import_excel(self):
        """Add nonduplicate XLSX BOM rows, preserving existing BOM/Wiring IDs."""
        path, _ = QFileDialog.getOpenFileName(
            self, "เลือก Excel BOM", "", "Excel files (*.xlsx)")
        if not path:
            return
        try:
            rows = bom_import_excel.read_bom_xlsx(path)
            incoming, added = bom_import_excel.add_imported_items(self.payload, rows)
        except Exception as exc:
            self._message_error("นำเข้า Excel ไม่สำเร็จ: " + str(exc))
            return
        if not added:
            QMessageBox.information(self, "ไม่มีรายการใหม่",
                                    "พบรายการที่มีชื่อและ Part Number ตรงกับ BOM เดิมทั้งหมด")
            return
        answer = QMessageBox.question(
            self, "ยืนยันนำเข้า Excel",
            f"อ่าน Excel {len(rows)} แถว • เพิ่มรายการใหม่ {added} รายการ\n"
            "ระบบจะเก็บอุปกรณ์เดิม รหัส BOM, Wiring และจัดซื้อไว้ทั้งหมด\n"
            "นำเข้าเป็นฉบับร่าง แล้ว Auto Save ไป GitHub หรือไม่?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self._backup_local_draft() is None:
            return
        self.payload = incoming
        self.changed()
        self.show_page(1)
        self.set_status(f"นำเข้า Excel สำเร็จ • เพิ่ม {added} รายการ • รอซิงก์ GitHub")

    def export_purchase_order(self):
        """Export one PO/supplier at a time; never combine unrelated vendors."""
        row = self._selected_index("purchases")
        if row is None:
            return
        selected = self.payload["purchases"][row]
        if selected.get("status") == "ยกเลิก":
            QMessageBox.warning(self, "รายการยกเลิก", "ไม่สามารถออกใบสั่งซื้อจากรายการที่ยกเลิก")
            return
        supplier = str(selected.get("supplier") or "").strip()
        po_number = str(selected.get("po") or "").strip()
        if po_number:
            orders = [p for p in self.payload.get("purchases", [])
                      if str(p.get("po") or "").strip() == po_number
                      and str(p.get("supplier") or "").strip() == supplier
                      and p.get("status") != "ยกเลิก"]
        else:
            orders = [selected]
        percent, ok = QInputDialog.getDouble(
            self, "ภาษีมูลค่าเพิ่ม", "VAT (%)", 7.0, 0.0, 100.0, 2)
        if not ok:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, "ส่งออกใบสั่งซื้อ PDF", "Purchase_Order_Draft.pdf", "PDF files (*.pdf)")
        if not filename:
            return
        try:
            bom_purchase_pdf.export_po_pdf(
                self.payload, orders, filename, vat_percent=percent)
            self.set_status("ส่งออกใบสั่งซื้อฉบับร่างสำเร็จ")
            QMessageBox.information(self, "ส่งออก PO สำเร็จ",
                                    "ไฟล์นี้เป็นใบสั่งซื้อฉบับร่าง ตรวจรายละเอียดก่อนอนุมัติ")
        except Exception as exc:
            self._message_error("ไม่สามารถส่งออก PO: " + str(exc))

    def _merge_with_remote(self, remote_doc, remote_sha, automatic=True):
        """Resolve safe edits automatically; require a person for true conflicts."""
        if not self.dirty:
            self.payload = remote_doc
            self.sha = remote_sha
            self.base_payload = copy.deepcopy(remote_doc)
            self.revision += 1
            self._write_cache()
            self.render_all()
            return
        if self.base_payload is None:
            self.sync_paused_conflict = True
            self._refresh_sync_state()
            self.set_status("ไม่พบข้อมูลฐานเปรียบเทียบ GitHub • โปรดสำรองฉบับร่างก่อนรวม")
            if not automatic:
                QMessageBox.warning(self, "ไม่สามารถรวมอัตโนมัติ",
                                    "ไม่มี GitHub รุ่นฐานของฉบับร่างนี้ กรุณาส่งออก JSON Backup ก่อน")
            return
        try:
            merged, conflicts = bom_advanced.merge_docs(
                self.base_payload, self.payload, remote_doc)
        except (ValueError, bom_core.DataError) as exc:
            self.sync_paused_conflict = True
            self.set_status("รวมข้อมูลไม่สำเร็จ: " + str(exc))
            return
        if conflicts and automatic:
            self.sync_paused_conflict = True
            self._write_cache()
            self._refresh_sync_state()
            self.set_status(
                f"มีข้อมูลแก้ซ้ำ {len(conflicts)} จุด • กด 'เปรียบเทียบข้อมูล' เพื่อเลือกเก็บ")
            return
        if conflicts:
            msg = ("พบการแก้ไขซ้ำ " + str(len(conflicts)) + " จุด:\n" +
                   "\n".join(conflicts[:12]) +
                   ("\n…" if len(conflicts) > 12 else "") +
                   "\n\nYes = เก็บค่าจากเครื่องนี้\nNo = ใช้ค่าบน GitHub"
                   "\nCancel = ยังไม่รวมข้อมูล")
            answer = QMessageBox.question(
                self, "GitHub Conflict — เลือกวิธีรวมข้อมูล", msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No |
                QMessageBox.StandardButton.Cancel)
            if answer == QMessageBox.StandardButton.Cancel:
                return
            preference = ("local" if answer == QMessageBox.StandardButton.Yes
                          else "remote")
            merged, _ = bom_advanced.merge_docs(
                self.base_payload, self.payload, remote_doc, preference=preference)
        try:
            bom_core.ensure_doc(merged)
        except bom_core.DataError as exc:
            self.set_status("รวม BOM แล้วข้อมูลไม่ผ่านตรวจสอบ: " + str(exc))
            return
        if self._backup_local_draft() is None:
            return
        self.payload = merged
        self.sha = remote_sha
        self.base_payload = copy.deepcopy(remote_doc)
        self.sync_paused_conflict = False
        self.dirty = True
        self.changed()
        self.set_status(
            "รวมข้อมูลต่างเครื่องแล้ว • เก็บสำรองฉบับเก่าและเตรียมซิงก์ GitHub")

    def reconcile_remote(self):
        if self.busy:
            return
        start_revision = self.revision
        self.busy = True
        self.set_status("กำลังดึง GitHub เพื่อเปรียบเทียบการแก้ไข…")
        def task():
            raw = github_api("GET", token=self.token)
            document = json.loads(base64.b64decode(raw["content"]).decode("utf-8-sig"))
            bom_core.ensure_doc(document)
            return document, raw["sha"]
        def success(result):
            self.busy = False
            if self.revision != start_revision:
                self.set_status("พบการแก้ข้อมูลขณะตรวจ GitHub • เก็บฉบับร่างเดิมไว้")
                return
            document, sha = result
            if sha == self.sha:
                self.sync_paused_conflict = False
                self.set_status("ข้อมูล GitHub ยังเป็นรุ่นเดียวกับในเครื่อง")
                if self.dirty:
                    self._schedule_auto_sync()
            else:
                self._merge_with_remote(document, sha, automatic=False)
        def failed(message):
            self.busy = False
            self._message_error(message)
        self._job(task, success, failed, context="github")

    def show_history(self):
        self.set_status("กำลังอ่าน GitHub Commit History…")
        def display(data):
            dlg = QDialog(self)
            dlg.setWindowTitle("ประวัติ GitHub Commit — BOM")
            dlg.resize(950, 590)
            l = QVBoxLayout(dlg)
            history = self._table(["Commit", "วันที่", "รายละเอียด"], 2)
            history.setColumnWidth(0, 145)
            history.setColumnWidth(1, 200)
            history.setRowCount(len(data))
            for i, entry in enumerate(data):
                row = [entry.get("sha", "")[:12],
                       entry.get("commit", {}).get("author", {}).get("date", ""),
                       entry.get("commit", {}).get("message", "").splitlines()[0]]
                for j, text in enumerate(row):
                    history.setItem(i, j, QTableWidgetItem(text))
            l.addWidget(history)
            def open_commit():
                row = history.currentRow()
                if 0 <= row < len(data):
                    webbrowser.open(data[row]["html_url"])
            l.addWidget(self._button("เปิด Commit ที่เลือก", open_commit))
            def restore_selected():
                index = history.currentRow()
                if not (0 <= index < len(data)):
                    QMessageBox.information(dlg, "เลือกเวอร์ชัน", "กรุณาเลือก Commit ก่อน")
                    return
                selected_commit = data[index]["sha"]
                answer = QMessageBox.question(
                    dlg, "กู้คืนข้อมูล BOM",
                    "นำ BOM จาก Commit นี้กลับมาเป็นฉบับร่างหรือไม่?\n"
                    "โปรแกรมจะสำรองข้อมูลปัจจุบันก่อน และการกู้คืนจะสร้าง Commit ใหม่\n"
                    "ข้อมูลเก่าใน GitHub จะยังมีอยู่ในประวัติ")
                if answer != QMessageBox.StandardButton.Yes:
                    return
                dlg.accept()
                self.restore_commit(selected_commit)
            l.addWidget(self._button("กู้คืน Commit ที่เลือกเป็นฉบับร่าง", restore_selected))
            self.set_status(f"พบประวัติการเปลี่ยนแปลง {len(data)} Commit")
            dlg.exec()
        self._job(lambda: github_api(
            "GET", token=self.token,
            url=f"{API}/commits?path=bom-manager%2Fbom.json&per_page=30"), display)

    def restore_commit(self, sha):
        if self.busy:
            return
        revision = self.revision
        self.busy = True
        self.set_status("กำลังอ่านไฟล์ BOM จาก GitHub Commit ที่เลือก…")
        def work():
            raw = github_api("GET", token=self.token,
                             url=f"{BOM_URL}?ref={sha}")
            document = json.loads(base64.b64decode(raw["content"]).decode("utf-8-sig"))
            bom_core.ensure_doc(document)
            return document
        def done(document):
            self.busy = False
            if self.revision != revision:
                self.set_status("มีการแก้ข้อมูลระหว่างกู้คืน • ยังไม่เปลี่ยน BOM")
                return
            if self._backup_local_draft() is None:
                return
            self.payload = document
            self.changed()
            self.set_status("กู้คืน GitHub รุ่นเก่าเป็นฉบับร่างแล้ว • Auto Save จะสร้าง Commit ใหม่")
        def failed(error):
            self.busy = False
            self._message_error(error)
        self._job(work, done, failed, context="github")

    def _report_options(self):
        dialog = ReportOptionsDialog(self.payload, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.values()

    def _export_safely(self, export_function, destination, options=None):
        """Export to a temporary file first; if the target is locked, save a copy."""
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix="." + target.stem + "_", suffix=target.suffix,
            dir=str(target.parent))
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            temporary.unlink(missing_ok=True)
            if options is None:
                export_function(self.payload, temporary)
            else:
                export_function(self.payload, temporary, options)
            try:
                os.replace(temporary, target)
                return target
            except PermissionError:
                # Excel/PDF viewers often lock the previous export. Keep it and
                # write a numbered sibling instead of failing or deleting user data.
                for number in range(1, 100):
                    alternative = target.with_name(
                        f"{target.stem}_{number}{target.suffix}")
                    if alternative.exists():
                        continue
                    try:
                        os.replace(temporary, alternative)
                        return alternative
                    except FileExistsError:
                        continue
                raise PermissionError(
                    f"ไม่สามารถเขียนทับ {target.name} และหาชื่อไฟล์สำรองไม่ได้")
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def export_report_pair(self):
        options = self._report_options()
        if options is None:
            return
        folder = QFileDialog.getExistingDirectory(self, "เลือกโฟลเดอร์บันทึกรายงาน PDF + Excel")
        if not folder:
            return
        base = Path(folder) / ("Engineering_BOM_Report_v" + VERSION)
        try:
            pdf_path = self._export_safely(
                bom_official_reports.export_pdf, base.with_suffix(".pdf"), options)
            excel_path = self._export_safely(
                bom_official_reports.export_excel, base.with_suffix(".xlsx"), options)
            self.debugger.event("INFO", "export", "OFFICIAL_PAIR_EXPORTED",
                                "บันทึกรายงาน PDF และ Excel แล้ว")
            self.set_status("ส่งออกรายงานทางการครบทั้ง PDF และ Excel")
            QMessageBox.information(
                self, "ส่งออกรายงานสำเร็จ",
                "สร้างรายงานแล้ว:\nPDF: " + str(pdf_path) + "\nExcel: " + str(excel_path) +
                "\n\nหากไฟล์เดิมเปิดอยู่ ระบบจะบันทึกเป็นชื่อ _1, _2 แทน")
        except Exception as exc:
            self.debugger.exception("export", "OFFICIAL_PAIR_FAILED", exc)
            self._message_error(
                "ส่งออกรายงานไม่สำเร็จ: " + str(exc) +
                "\nปิดไฟล์ Excel/PDF ที่เปิดค้าง แล้วลองบันทึกในโฟลเดอร์ที่เขียนได้")

    def export(self, kind):
        formats = {
            "xlsx": ("Excel files (*.xlsx)", bom_official_reports.export_excel),
            "pdf": ("PDF files (*.pdf)", bom_official_reports.export_pdf),
            "csv": ("CSV files (*.csv)", bom_reports.export_csv),
            "json": ("JSON backup (*.json)", bom_reports.export_json),
            "drawio": ("Draw.io (*.drawio)", bom_reports.export_drawio),
        }
        if kind not in formats:
            return
        options = None
        if kind in ("xlsx", "pdf"):
            options = self._report_options()
            if options is None:
                return
        filters, func = formats[kind]
        name = ("Engineering_BOM_Report" if kind in ("xlsx","pdf") else
                "CraneVehicle_BOM") + "_v" + VERSION + "." + kind
        path, _ = QFileDialog.getSaveFileName(self, "ส่งออกรายงาน",
                                              name, filters)
        if not path:
            return
        try:
            if kind in ("xlsx", "pdf"):
                actual_path = self._export_safely(func, path, options)
            else:
                actual_path = self._export_safely(func, path)
            self.debugger.event("INFO", "export", "EXPORT_OK",
                                f"ส่งออกรายงานประเภท {kind} สำเร็จ")
            self.set_status("ส่งออกสำเร็จ: " + str(actual_path))
            QMessageBox.information(
                self, "ส่งออกสำเร็จ", "บันทึกไฟล์แล้ว:\n" + str(actual_path) +
                "\n\nหากไฟล์เดิมเปิดอยู่ ระบบจะบันทึกเป็นชื่อสำรองให้อัตโนมัติ")
        except Exception as exc:
            self.debugger.exception("export", "EXPORT_FAILED", exc)
            self._message_error(
                f"ส่งออก {kind} ไม่สำเร็จ: {exc}\n"
                "ตรวจว่าปลายทางเป็นโฟลเดอร์ที่เขียนได้ และปิดไฟล์ที่เปิดค้าง")


    def import_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, "เลือก JSON Backup", "", "JSON files (*.json)")
        if not path:
            return
        try:
            document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            bom_core.ensure_doc(document)
        except (OSError, ValueError) as exc:
            self.debugger.exception("import", "IMPORT_FAILED", exc)
            self._message_error("นำเข้า JSON ไม่สำเร็จ กรุณาดู Debug Report")
            return
        if QMessageBox.question(
                self, "ยืนยันนำเข้า Backup",
                f"นำเข้า BOM {len(document['items'])} รายการหรือไม่?\n"
                "ข้อมูลใหม่จะอยู่เป็นฉบับร่างในเครื่อง ยังไม่ Commit ขึ้น GitHub") != QMessageBox.StandardButton.Yes:
            return
        self.payload = document
        self.debugger.event("INFO", "import", "BACKUP_IMPORTED", "นำเข้า JSON Backup แล้ว")
        self.changed()
        self.show_page(1)

    def open_cache_dir(self):
        folder = self.cache_path.parent
        if sys.platform == "win32":
            os.startfile(str(folder))
        else:
            webbrowser.open(folder.as_uri())

    def check_version(self, silent=False):
        if self.downloading or not self.update_btn.isEnabled():
            return
        self.update_btn.setEnabled(False)
        self.set_status("กำลังตรวจสอบเวอร์ชันใหม่จาก GitHub…")
        def success(info):
            self.update_btn.setEnabled(True)
            self.update_info = info
            self.debugger.event("INFO", "updater", "VERSION_CHECK_OK",
                                "พบเวอร์ชันใหม่" if info else "ใช้เวอร์ชันล่าสุด")
            self.install_btn.setEnabled(info is not None)
            self.install_btn.setVisible(info is not None)
            self.version_label.setText(
                f"มี v{info['version']} ใหม่" if info else f"เวอร์ชัน v{VERSION} • ล่าสุด")
            self.set_status(f"พบเวอร์ชันใหม่ v{info['version']}" if info
                            else f"BOM Manager v{VERSION} เป็นเวอร์ชันล่าสุด")
            if info and not silent:
                QMessageBox.information(self, "พบเวอร์ชันใหม่",
                                        f"พร้อมอัปเดตจาก v{VERSION} เป็น v{info['version']}")
        def failed(msg):
            self.update_btn.setEnabled(True)
            self.set_status("ตรวจเวอร์ชันไม่ได้ · " + msg.splitlines()[0])
            if not silent:
                self._message_error(msg)
        self._job(lambda: updater.find_update(VERSION), success, failed, context="updater")

    def install_update(self):
        if self.downloading or not self.update_info or self.busy:
            return
        if self.dirty:
            QMessageBox.warning(self, "ยังไม่ได้บันทึก GitHub",
                                "กรุณาบันทึก BOM ที่แก้ไขขึ้น GitHub ก่อนอัปเดต")
            return
        if sys.platform != "win32" or not getattr(sys, "frozen", False):
            QMessageBox.warning(self, "ติดตั้งอัตโนมัติไม่ได้",
                                "การติดตั้งอัปเดตรองรับโปรแกรม .exe ที่ติดตั้งบน Windows เท่านั้น")
            return
        info = self.update_info
        if QMessageBox.question(
                self, "ยืนยันอัปเดต",
                f"ดาวน์โหลดและติดตั้ง BOM Manager v{info['version']} หรือไม่?\n"
                "ไฟล์จะผ่านการตรวจขนาดและ SHA256 ก่อนเปิดตัวติดตั้ง") != QMessageBox.StandardButton.Yes:
            return
        from PySide6.QtWidgets import QProgressDialog
        progress = QProgressDialog("กำลังดาวน์โหลดตัวติดตั้ง…", "ยกเลิก", 0, 100, self)
        progress.setWindowTitle("BOM Manager Update")
        progress.setMinimumDuration(0)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        self.downloading = True
        self.cancel_download.clear()
        self.install_btn.setEnabled(False)
        progress.canceled.connect(self.cancel_download.set)

        class UpdaterJob(QThread):
            amount = Signal(int)
            succeeded = Signal(object)
            failed = Signal(str)
            def run(inner):
                try:
                    def percent(done, size):
                        inner.amount.emit(min(100, int(done * 100 / max(1, size))))
                    path = updater.download_update(
                        info, progress=percent, cancelled=self.cancel_download)
                    inner.succeeded.emit(path)
                except Exception as exc:
                    self.debugger.exception("updater", "INSTALLER_DOWNLOAD_FAILED", exc)
                    inner.failed.emit(friendly_error(exc))
        job = UpdaterJob(self)
        self.jobs.add(job)
        job.amount.connect(progress.setValue)
        def end():
            self.downloading = False
            progress.close()
            self.install_btn.setEnabled(True)
        def done(path):
            end()
            try:
                subprocess.Popen([str(path), "/NORESTART"], cwd=str(path.parent),
                                 close_fds=True)
            except Exception as exc:
                shutil.rmtree(path.parent, ignore_errors=True)
                self._message_error(str(exc))
                return
            self.debugger.event("INFO", "updater", "INSTALLER_STARTED",
                                "ดาวน์โหลดและเปิดตัวติดตั้งอัปเดตแล้ว")
            self.set_status("เปิดตัวติดตั้งแล้ว · กำลังปิดเวอร์ชันเก่า")
            QApplication.instance().quit()
        def failed(msg):
            end()
            if "ยกเลิก" not in msg:
                self._message_error(msg)
        job.succeeded.connect(done)
        job.failed.connect(failed)
        job.finished.connect(lambda j=job: self.jobs.discard(j))
        job.start()

    def closeEvent(self, event):
        if self.busy or self.downloading:
            QMessageBox.information(self, "ยังทำงานอยู่",
                                    "กรุณารอการเชื่อมต่อ/ดาวน์โหลดให้เสร็จก่อนปิด")
            event.ignore()
            return
        if self.dirty:
            self._write_cache()
            if QMessageBox.question(
                    self, "ยังไม่บันทึก GitHub",
                    "มีฉบับร่างที่ยังไม่ได้บันทึกขึ้น GitHub\n"
                    "โปรแกรมเก็บฉบับร่างในเครื่องแล้ว ต้องการปิดหรือไม่?") != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        event.accept()


def main():
    # Qt 6 is per-monitor DPI aware. Keep fractional Windows display scaling
    # accurate so glyphs are rasterized for the real device scale.
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    reporter = bom_debug.DebugReporter(version=VERSION)
    bom_debug.install_hooks(reporter)
    app = QApplication(sys.argv)
    app.setApplicationName("Crane Vehicle BOM Manager")
    theme.apply_theme(app)
    window = BOMWindow(debugger=reporter)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
