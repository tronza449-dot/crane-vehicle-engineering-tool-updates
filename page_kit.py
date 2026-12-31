"""Small Qt pieces shared by the Energy and Dashboard pages: cards, status pills and a bar chart."""
import math
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QToolTip, QVBoxLayout, QWidget

INK, MUTED, BLUE, TRACK = "#17324d", "#667085", "#175cd3", "#eaeff5"
# state -> icon, Thai word, text colour, background
STATUS = {"PASS": ("✓", "ผ่าน", "#177245", "#ecfdf3"), "CHECK": ("!", "ต้องตรวจ", "#8a5300", "#fff6e0"),
          "FAIL": ("✕", "ไม่ผ่าน", "#b42318", "#fff0ee"), "INFO": ("", "", "#2457a6", "#eef6ff")}


def label(text="", size=10.5, color=MUTED, weight=500, wrap=True):
    lab = QLabel(text); lab.setWordWrap(wrap)
    lab.setStyleSheet(f"font-size:{size}pt;color:{color};font-weight:{weight};background:transparent;"); return lab


def set_pill(lab, state, text=None):
    icon, word, fg, bg = STATUS[state]
    lab.setText(f"{icon} {text or word}".strip()); lab.setAlignment(Qt.AlignCenter)
    lab.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    lab.setStyleSheet(f"font-size:9.5pt;font-weight:800;color:{fg};background:{bg};border-radius:9px;padding:4px 10px;")


def card(title="", note=""):
    """(frame, layout): white rounded panel with a heading."""
    frame = QFrame(); frame.setObjectName("softPanel"); lay = QVBoxLayout(frame)
    lay.setContentsMargins(20, 16, 20, 18); lay.setSpacing(9)
    if title: lay.addWidget(label(title, 12.5, INK, 800))
    if note: lay.addWidget(label(note, 9.8))
    return frame, lay


def page_scroll(page):
    outer = QVBoxLayout(page); outer.setContentsMargins(0, 0, 0, 0)
    scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
    body = QWidget(); root = QVBoxLayout(body); root.setContentsMargins(24, 20, 24, 24); root.setSpacing(14)
    scroll.setWidget(body); outer.addWidget(scroll); return scroll, root


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget(): item.widget().hide(); item.widget().deleteLater()
        elif item.layout(): clear(item.layout())


class BarChart(QWidget):
    """Horizontal bars from zero. rows: (name, value, text beside the bar, tooltip). A value of inf fills the row."""
    ROW, BAR = 36, 14

    def __init__(self):
        super().__init__(); self.rows, self.limit, self.top = [], None, 0; self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed); self.set_rows([])

    def set_rows(self, rows, limit=None, limit_text="", top=0):
        self.rows, self.limit, self.limit_text, self.top = list(rows), limit, limit_text, top
        self.setFixedHeight(max(len(self.rows), 1) * self.ROW + (24 if limit is not None else 4))
        self.setAccessibleName("; ".join(f"{r[0]} {r[2]}" for r in self.rows)); self.update()

    def _geometry(self):
        m = QFontMetricsF(self.font())
        left = max([m.horizontalAdvance(r[0]) for r in self.rows] or [0]) + 14
        right = max([m.horizontalAdvance(r[2]) for r in self.rows] or [0]) * 1.12 + 14
        peak = max([r[1] for r in self.rows if math.isfinite(r[1])] + [self.top, (self.limit or 0) * 1.25]) or 1
        return left, max(self.width() - left - right, 20), peak

    def paintEvent(self, _event):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        if not self.rows:
            p.setPen(QColor(MUTED)); p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, "ยังไม่มีงานที่กินไฟ"); return
        left, width, peak = self._geometry(); bold = QFont(self.font()); bold.setBold(True)
        if self.limit is not None:
            x = left + width * self.limit / peak; h = len(self.rows) * self.ROW
            p.setPen(QPen(QColor("#b42318"), 1.5)); p.drawLine(int(x), 2, int(x), h)
            p.setFont(self.font()); p.drawText(QRectF(x - 4, h, self.width() - x + 4, 22), Qt.AlignLeft | Qt.AlignVCenter, self.limit_text)
        for i, (name, value, text, _tip) in enumerate(self.rows):
            y = i * self.ROW; bar_y = y + (self.ROW - self.BAR) / 2
            w = width * min(value / peak, 1) if math.isfinite(value) else width
            p.setFont(self.font()); p.setPen(QColor(INK)); p.drawText(QRectF(0, y, left - 10, self.ROW), Qt.AlignVCenter | Qt.AlignLeft, name)
            if w > 0:
                path = QPainterPath(); path.setFillRule(Qt.WindingFill); path.addRoundedRect(QRectF(left, bar_y, w, self.BAR), 4, 4); path.addRect(QRectF(left, bar_y, min(4, w), self.BAR))
                p.fillPath(path, QColor(BLUE if math.isfinite(value) else "#c5d3e3"))
            p.setFont(bold); box = QRectF(left + w + 8, y, self.width() - left - w - 8, self.ROW)
            p.fillRect(QRectF(box.x() - 3, y + 9, QFontMetricsF(bold).horizontalAdvance(text) + 6, 18), QColor("white"))  # keep the limit line off the number
            p.setPen(QColor(INK)); p.drawText(box, Qt.AlignVCenter | Qt.AlignLeft, text)

    def mouseMoveEvent(self, event):
        i = int(event.position().y() // self.ROW)
        if 0 <= i < len(self.rows): QToolTip.showText(event.globalPosition().toPoint(), self.rows[i][3] or f"{self.rows[i][0]}: {self.rows[i][2]}", self)
        else: QToolTip.hideText()


class Meter(QWidget):
    """How much of one battery is used, with a tick at the share that may be used."""
    def __init__(self):
        super().__init__(); self.used = self.tick = 0; self.setFixedHeight(20)

    def set(self, used, tick):
        self.used, self.tick = min(max(used, 0), 1) if math.isfinite(used) else 1, min(max(tick, 0), 1)
        self.setAccessibleName(f"ใช้ {self.used:.0%} ใช้ได้ไม่เกิน {self.tick:.0%}"); self.update()

    def paintEvent(self, _event):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(Qt.NoPen); w = self.width()
        p.setBrush(QColor(TRACK)); p.drawRoundedRect(QRectF(0, 4, w, 12), 6, 6)
        over = self.used > self.tick
        if self.used: p.setBrush(QColor("#b42318" if over else BLUE)); p.drawRoundedRect(QRectF(0, 4, max(w * self.used, 12), 12), 6, 6)
        p.setBrush(QColor(INK)); p.drawRect(QRectF(min(w * self.tick, w - 2), 0, 2, 20))
