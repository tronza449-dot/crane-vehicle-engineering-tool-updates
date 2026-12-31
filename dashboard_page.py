"""Dashboard: one page that sums up every calculation in the app. It only reads; inputs stay on their own pages."""
import math
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from energy_per_action import ACTIONS, LINK, calculate, duration, num, raw
from page_kit import INK, MUTED, BarChart, Meter, card, clear, label, page_scroll, set_pill

NO_TIP = 900  # the stability page returns 999 when nothing can tip the car that way
SIDES = {"side_left": "ซ้าย", "side_right": "ขวา", "front": "หน้า", "rear": "หลัง", "slope": "ขึ้นทางลาด"}


def tipping(cases):
    """[(side, SF or inf)]"""
    return [(SIDES.get(c["key"], c["thai"]), math.inf if c["sf"] >= NO_TIP else c["sf"]) for c in cases]


class DashboardPage(QWidget):
    def __init__(self, app):
        super().__init__(); self.app, self.tiles = app, {}
        self.scroll, root = page_scroll(self)
        head = QHBoxLayout(); text = QVBoxLayout(); text.setSpacing(3)
        text.addWidget(label("สรุปการคำนวณ", 20, INK, 900)); text.addWidget(label("รวมผลจากทุกหน้า แก้ค่าที่หน้าของงานนั้น แล้วหน้านี้เปลี่ยนตาม", 10.5)); head.addLayout(text, 1)
        self.pills = {s: QLabel() for s in ("PASS", "CHECK", "FAIL")}
        for p in self.pills.values(): head.addWidget(p, 0, Qt.AlignVCenter)
        root.addLayout(head)
        self.notice = QFrame(); self.notice.setObjectName("notice"); self.notice.setStyleSheet("QFrame#notice{background:#fff6e0;border-radius:12px;}")
        lay = QVBoxLayout(self.notice); lay.setContentsMargins(18, 12, 18, 12); self.noticeText = label("", 10.3, "#6b4100", 650); lay.addWidget(self.noticeText); root.addWidget(self.notice)

        grid = QGridLayout(); grid.setSpacing(14); root.addLayout(grid)
        for i, (key, title, go) in enumerate((("b12", "แบต 12 V", self._energy(12)), ("b72", "แบต 72 V", self._energy(72)), ("work", "งานที่ทำได้", self._energy(12)),
                ("drive", "แรงบิดที่ล้อ", app.show_torque_mode), ("winch", "วินช์", app.show_winch_mode), ("tip", "การคว่ำ", app.show_stability_mode))):
            grid.addWidget(self._tile(key, title, go), i // 3, i % 3); grid.setColumnStretch(i % 3, 1)

        grid = QGridLayout(); grid.setSpacing(14); root.addLayout(grid); self.charts = {}
        for i, (key, title, note) in enumerate((("e12", "ไฟแบต 12 V ใน 1 รอบ (Wh)", "งานไหนกินไฟวินช์และมอเตอร์หมุนมากที่สุด"), ("e72", "ไฟแบต 72 V ใน 1 รอบ (Wh)", "งานไหนกินไฟขับรถมากที่สุด"),
                ("time", "เวลาใน 1 รอบ (วินาที)", "งานไหนใช้เวลามากที่สุด"), ("sf", "ค่าความปลอดภัยการคว่ำ (SF)", "ยิ่งมากยิ่งปลอดภัย ต้องไม่ต่ำกว่าเส้นแดง"))):
            box, lay = card(title, note); self.charts[key] = BarChart(); lay.addWidget(self.charts[key]); lay.addStretch(1)
            grid.addWidget(box, i // 2, i % 2); grid.setColumnStretch(i % 2, 1)

        box, lay = card("จุดที่ต้องดูต่อ", "รายการที่โปรแกรมตรวจแล้วไม่ผ่าน หรือยังขาดข้อมูล")
        self.checks = QVBoxLayout(); self.checks.setSpacing(0); lay.addLayout(self.checks); root.addWidget(box)
        root.addWidget(label("ทุกค่าเป็นผลคำนวณ ยังไม่ได้วัดจากรถจริง", 9.8)); root.addStretch(1)

    def _energy(self, batt):
        return lambda: (self.app.show_energy_mode(), self.app.energyPage.set_battery(batt))

    def _tile(self, key, title, go):
        box, lay = card(); row = QHBoxLayout(); pill = QLabel(); row.addWidget(label(title, 10.5, INK, 800), 1); row.addWidget(pill); lay.addLayout(row)
        value, meter, note = label("", 21, INK, 900), Meter(), label("", 10); lay.addWidget(value)
        meter.setVisible(key in ("b12", "b72")); lay.addWidget(meter); lay.addWidget(note); lay.addStretch(1)
        btn = QPushButton("ดูวิธีคำนวณ  →"); btn.setStyleSheet(LINK); btn.setCursor(Qt.PointingHandCursor); btn.clicked.connect(lambda: go()); lay.addWidget(btn)
        self.tiles[key] = (value, pill, meter, note, btn); return box

    def _set(self, key, value, state, note, word=None):
        v, pill, _m, n, _b = self.tiles[key]; v.setText(value); n.setText(note); pill.setVisible(bool(state))
        if state: set_pill(pill, state, word)

    def refresh(self):
        a = self.app; p = a.energyPage.values(); r = calculate(p); t, w = a.torque_results(), a.winch_core_results(); sides = tipping(a.stability_fbd_cases())
        rows = a.design_check_rows(); state = {(x[0], x[1]): x for x in rows}
        for s, pill in self.pills.items():
            count = sum(x[4] == s for x in rows); set_pill(pill, s, f"{ {'PASS': 'ผ่าน', 'CHECK': 'ต้องตรวจ', 'FAIL': 'ไม่ผ่าน'}[s] } {count}")
        for b in (12, 72):
            x = r[b]; self._set(f"b{b}", f"{num(x['need'], 1)} Ah", "PASS" if x["ok"] else "FAIL",
                f"ต้องมีอย่างน้อยเท่านี้ มีอยู่ {raw(p[f'B{b}'])} Ah ใช้ไป {num(x['used'], 1)} Ah เส้นดำคือใช้ได้ไม่เกิน {raw(p[f'D{b}'])}%", "แบตพอ" if x["ok"] else "แบตไม่พอ")
            self.tiles[f"b{b}"][2].set(x["pct"] / 100, p[f"D{b}"] / 100)
        n = r["rounds"]
        self._set("work", f"{num(n, 0)} รอบ", None, f"ใน {num(r['hours'], 1)} ชั่วโมง ยกขึ้น {num(n * p['n_up'], 0)} ครั้ง หมุน 90° {num(n * p['n_sl'], 0)} ครั้ง รอบละ {duration(r['trip'])}")
        torque = state.get(("Drive", "Wheel torque / motor"))
        self._set("drive", f"{num(t['T'], 1)} N·m", torque[4] if torque else None, f"ต่อมอเตอร์ 1 ตัว ที่ {num(t['rpm'], 1)} รอบต่อนาที รถรวมของหนัก {raw(t['m'])} kg ทางลาด {raw(t['deg'])}°")
        self._set("winch", f"{num(w['iup'], 1)} A", "PASS" if w["layer_pull_ok"] else "FAIL", f"ยก {raw(w['m'])} kg สูง {raw(w['h'])} ม. ใช้ {num(w['tu'], 1)} วินาที", None if w["layer_pull_ok"] else "เกินแรงดึง")
        tip = state.get(("Stability", "Worst-case SF")); side, sf = min(sides, key=lambda x: x[1])
        self._set("tip", f"SF {num(sf)}" if math.isfinite(sf) else "ไม่คว่ำ", tip[4] if tip else None, f"ทิศที่เสี่ยงที่สุดคือ{side} เกณฑ์ในโปรแกรม {tip[2] if tip else '–'}")

        acts = [(name, p["n_" + k], r["acts"][k], batt) for k, name, _n, batt, _x in ACTIONS if p["n_" + k]]
        for b in (12, 72):
            bars = [(name, c * x["e"], num(c * x["e"]), f"{name}: {raw(c)} ครั้ง × {num(x['e'])} Wh = {num(c * x['e'])} Wh") for name, c, x, batt in acts if batt == b and x["e"] > 0]
            idle = r[b]["idle"] * r["trip"] / 3600
            if idle > 0 and math.isfinite(idle): bars.append(("รีเลย์วินช์ K3" if b == 12 else "ตู้ควบคุมและจอ", idle, num(idle), f"กินตลอดเวลา {num(r[b]['idle'], 0)} W × {num(r['trip'], 1)} วินาที ÷ 3600"))
            self.charts[f"e{b}"].set_rows(sorted(bars, key=lambda x: -x[1]))
        self.charts["time"].set_rows(sorted(((name, c * x["t"], num(c * x["t"], 0), f"{name}: {raw(c)} ครั้ง × {num(x['t'], 1)} วินาที") for name, c, x, _b in acts), key=lambda x: -x[1]))
        target = a.inputs()["req"]
        self.charts["sf"].set_rows([(s, v, num(v) if math.isfinite(v) else "ไม่คว่ำ", "") for s, v in sides], limit=target, limit_text=f"เกณฑ์ {raw(target)}" if target else "")

        notes = []
        if abs(t["m"] - r["full"]) > 0.5: notes.append(f"น้ำหนักรถรวมของ: หน้า Drive Torque ใช้ {raw(t['m'])} kg แต่หน้าไฟต่อครั้งใช้ {raw(r['full'])} kg")
        if abs(w["m"] - p["mL"]) > 0.05: notes.append(f"น้ำหนักที่ยก: หน้า Winch ใช้ {raw(w['m'])} kg แต่หน้าไฟต่อครั้งใช้ {raw(p['mL'])} kg")
        if abs(w["h"] - p["h"]) > 0.005: notes.append(f"ระยะยก: หน้า Winch ใช้ {raw(w['h'])} ม. แต่หน้าไฟต่อครั้งใช้ {raw(p['h'])} ม.")
        self.notice.setVisible(bool(notes)); self.noticeText.setText("ค่าที่กรอกไว้แต่ละหน้าไม่ตรงกัน ผลจึงเทียบกันตรง ๆ ไม่ได้<br>" + "<br>".join(notes))

        clear(self.checks); todo = sorted((x for x in rows if x[4] != "PASS"), key=lambda x: x[4] != "FAIL")
        if not todo: self.checks.addWidget(label("ผ่านทุกรายการ", 10.5, INK, 700))
        for group, item, need, now, st, why in todo:
            line = QFrame(); line.setObjectName("chk"); line.setStyleSheet("QFrame#chk{border:0;border-top:1px solid #eaecf0;}")
            row = QHBoxLayout(line); row.setContentsMargins(0, 9, 0, 9); row.setSpacing(16); pill = QLabel(); set_pill(pill, st); pill.setFixedWidth(100)
            row.addWidget(pill, 0, Qt.AlignTop); row.addWidget(label(f"<b>{group}</b> {item}".replace("≤", "&le;"), 10.3, INK), 4)
            row.addWidget(label(f"เกณฑ์ {need}<br>ตอนนี้ {now}", 9.8), 5); self.checks.addWidget(line)
