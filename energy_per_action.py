"""Energy per action: how much battery each lift, slew and drive uses, for the 12 V and 72 V packs.

calculate() and steps() are plain Python. EnergyPerActionPage is the Qt page around them.
"""
import math
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QPushButton, QVBoxLayout, QWidget)
from page_kit import BLUE, INK, MUTED, Meter, card, label, page_scroll, set_pill

G = 9.81
WINCH_REF_KG = 454.0
# key, label, unit, default, battery (0 = both)
MAIN = [
    ("T", "ทำงานกี่ชั่วโมง", "ชม.", 3, 0), ("N", "ทำกี่รอบ", "รอบ", 28, 0), ("mL", "ของหนัก", "kg", 100, 0),
    ("h", "ยกสูง", "m", 1.5, 12), ("d", "วิ่งเที่ยวละ", "m", 30, 72),
    ("B12", "แบต 12 V ที่มี", "Ah", 50, 12), ("B72", "แบต 72 V ที่มี", "Ah", 20, 72)]
TECH = [
    ("D12", "ใช้แบตได้ไม่เกิน", "%", 80, 12), ("V12", "แรงดันที่ใช้คิด", "V", 12, 12),
    ("Ik", "คอยล์รีเลย์วินช์ K3 กินตลอด", "A", 1, 12), ("sp", "ความเร็วหมุนเครน", "%", 30, 12),
    ("Im", "กระแสมอเตอร์หมุน", "A", 6.2, 12), ("rpm", "รอบมอเตอร์หมุนที่ 100%", "rpm", 18, 12),
    ("gr", "อัตราทดโซ่", ": 1", 4, 12), ("I0", "กระแสวินช์ที่ 0 kg", "A", 12, 12),
    ("I1", "กระแสวินช์ที่ 454 kg", "A", 60, 12), ("w0", "ความเร็ววินช์ที่ 0 kg", "ม./นาที", 3.3, 12),
    ("w1", "ความเร็ววินช์ที่ 454 kg", "ม./นาที", 2.5, 12),
    ("D72", "ใช้แบตได้ไม่เกิน", "%", 80, 72), ("V72", "แรงดันที่ใช้คิด", "V", 72, 72),
    ("Pa", "ตู้ควบคุม จอ บอร์ด กินตลอด", "W", 50, 72), ("mc", "น้ำหนักรถเปล่ารวมเครน", "kg", 348.15, 72),
    ("L", "ความยาวทางลาด", "m", 2.85, 72), ("an", "มุมทางลาด", "องศา", 11.11, 72), ("v", "ความเร็วรถ", "กม./ชม.", 1, 72),
    ("cr", "แรงเสียดทานล้อ", "", 0.02, 72), ("ef", "ประสิทธิภาพระบบขับ", "%", 60, 72),
    ("R", "เผื่อสำรอง", "%", 20, 0), ("tie", "ผูกหรือปลดของ ครั้งละ", "นาที", 3, 0)]
# key, label, times per round, battery, rarely used
ACTIONS = [
    ("up", "วินช์ยกของขึ้น", 2, 12, False), ("lo", "วินช์วางของลง", 2, 12, False), ("sl", "หมุนเครน 90°", 4, 12, False),
    ("fl", "วิ่งทางราบ ตอนมีของ", 2, 72, False), ("ul", "ขึ้นทางลาด ตอนมีของ", 1, 72, False), ("dn", "ลงทางลาด", 1, 72, False),
    ("ho", "ปล่อยหรือเก็บตะขอเปล่า", 0, 12, True), ("fe", "วิ่งทางราบ รถเปล่า", 0, 72, True),
    ("ue", "ขึ้นทางลาด รถเปล่า", 0, 72, True), ("ti", "ผูกหรือปลดของ", 0, 0, True)]
DEFAULTS = {f[0]: float(f[3]) for f in MAIN + TECH}
DEFAULTS.update({"n_" + a[0]: float(a[2]) for a in ACTIONS})
DEFAULTS["by_rounds"] = False


def _div(a, b):
    return a / b if b > 0 else (math.inf if a > 0 else 0.0)


def calculate(p):
    v, th, ef, flat = p["v"] / 3.6, math.radians(p["an"]), p["ef"] / 100, max(p["d"] - p["L"], 0)
    force_flat = lambda m: m * G * p["cr"]
    force_ramp = lambda m: m * G * (math.sin(th) + p["cr"] * math.cos(th))

    def drive(force, dist):
        return {"t": _div(dist, v), "e": _div(force * dist, ef * 3600)}

    def winch(m):
        speed = p["w0"] + (p["w1"] - p["w0"]) * m / WINCH_REF_KG
        amp = p["I0"] + (p["I1"] - p["I0"]) * m / WINCH_REF_KG
        t = _div(p["h"] * 60, max(speed, 0))
        return {"t": t, "e": p["V12"] * amp * t / 3600, "I": amp, "speed": speed}

    full, empty = p["mc"] + p["mL"], p["mc"]
    ts = _div(15, _div(p["rpm"], p["gr"]) * p["sp"] / 100)
    acts = {"up": winch(p["mL"]), "lo": winch(p["mL"]), "ho": winch(0),
            "sl": {"t": ts, "e": p["V12"] * p["Im"] * ts / 3600},
            "fl": drive(force_flat(full), flat), "ul": drive(force_ramp(full), p["L"]),
            "fe": drive(force_flat(empty), flat), "ue": drive(force_ramp(empty), p["L"]),
            "dn": {"t": _div(p["L"], v), "e": 0.0}, "ti": {"t": p["tie"] * 60, "e": 0.0}}
    trip, energy = 0.0, {12: 0.0, 72: 0.0, 0: 0.0}
    for key, _l, _n, batt, _x in ACTIONS:
        n = p["n_" + key]
        if n:
            trip += n * acts[key]["t"]
            energy[batt] += n * acts[key]["e"]
    if p["by_rounds"]:
        rounds = math.floor(p["N"])
        hours = rounds * trip / 3600 if rounds else 0.0
    else:
        rounds = math.floor(p["T"] * 3600 / trip + 1e-9) if 0 < trip < math.inf else 0
        hours = p["T"]
    out = {"acts": acts, "trip": trip, "rounds": rounds, "hours": hours, "flat": flat, "full": full,
           "force_flat": force_flat(full), "force_ramp": force_ramp(full)}
    for batt, idle in ((12, p["V12"] * p["Ik"]), (72, p["Pa"])):
        volt, dod, ah, e = p[f"V{batt}"], p[f"D{batt}"] / 100, p[f"B{batt}"], energy[batt]
        wh = (e * rounds if rounds else 0.0) + idle * hours
        used = _div(wh, volt)
        out[batt] = {"round_wh": e, "idle": idle, "wh": wh, "used": used, "pct": _div(used, ah) * 100,
                     "need": _div(wh * (1 + p["R"] / 100), volt * dod)}
        out[batt]["ok"] = ah >= out[batt]["need"]
    return out


def warnings(p):
    w = []
    if not p["v"]: w.append("ความเร็วรถเป็น 0")
    if p["n_sl"] and not (p["sp"] and p["rpm"] and p["gr"]): w.append("ความเร็วหมุนเครนเป็น 0")
    if p["sp"] > 100: w.append("ความเร็วหมุนเครนเกิน 100%")
    elif 0 < p["sp"] < 20: w.append("โปรแกรมเครนตั้งความเร็วได้ต่ำสุด 20%")
    if p["mL"] > WINCH_REF_KG: w.append("น้ำหนักเกิน 454 kg ซึ่งเกินช่วงสเปกวินช์ที่ใช้คิด")
    elif p["mL"] > 100: w.append("รถนี้ออกแบบไว้ยก 100 kg หน้านี้คิดเฉพาะไฟ ไม่ได้เช็กความแข็งแรงหรือการคว่ำ")
    if p["L"] > p["d"]: w.append("ทางลาดยาวกว่าระยะเที่ยวเดียว")
    if any(not 0 < p[k] <= 100 for k in ("D12", "D72", "ef")): w.append("ค่า % ของแบตและประสิทธิภาพต้องอยู่ระหว่าง 1 ถึง 100")
    if not p["V12"] or not p["V72"]: w.append("แรงดันแบตเป็น 0")
    return w


def num(x, d=2):
    return f"{x:,.{d}f}" if math.isfinite(x) else "–"


def raw(x):
    return f"{x:.6g}"


def duration(s):
    if not math.isfinite(s): return "–"
    if s < 60: return num(s, 1) + " วินาที"
    m, sec = divmod(round(s), 60)
    return f"{m} นาที {sec} วินาที"


def steps(p, r, batt):
    """[(name, meaning, numbers put in, answer)] for one battery."""
    o, b, V, D = r["acts"], r[batt], raw(p[f"V{batt}"]), raw(p[f"D{batt}"])
    q = {k: raw(x) for k, x in p.items() if k != "by_rounds"}
    if batt == 12:
        up, sl = o["up"], o["sl"]
        s = [("กระแสของวินช์", "ยิ่งของหนัก วินช์ยิ่งกินกระแสมาก คิดจากสเปกที่ 0 kg และ 454 kg",
              f"{q['I0']} + ({q['I1']} − {q['I0']}) × {q['mL']} ÷ 454", num(up["I"]) + " A"),
             ("ความเร็วของวินช์", "ยิ่งของหนัก ยิ่งดึงช้า",
              f"{q['w0']} − ({q['w0']} − {q['w1']}) × {q['mL']} ÷ 454", num(up["speed"], 3) + " ม./นาที"),
             ("เวลายก 1 ครั้ง", "ความสูง ÷ ความเร็ว", f"{q['h']} ÷ {num(up['speed'], 3)} × 60", num(up["t"], 1) + " วินาที"),
             ("ไฟที่วินช์ใช้ต่อ 1 ครั้ง", "แรงดัน × กระแส × เวลา ÷ 3600 (หาร 3600 เพื่อแปลงวินาทีเป็นชั่วโมง)",
              f"{V} × {num(up['I'])} × {num(up['t'], 1)} ÷ 3600", num(up["e"]) + " Wh"),
             ("เวลาหมุนเครน 90°", "90° คือ ¼ รอบ เครนหมุนช้ากว่ามอเตอร์ตามอัตราทดโซ่",
              f"¼ × 60 ÷ ({q['rpm']} ÷ {q['gr']} × {q['sp']}%)", num(sl["t"], 1) + " วินาที"),
             ("ไฟที่หมุนใช้ต่อ 1 ครั้ง", "แรงดัน × กระแส × เวลา ÷ 3600",
              f"{V} × {q['Im']} × {num(sl['t'], 1)} ÷ 3600", num(sl["e"]) + " Wh")]
    else:
        ff, fr, m = num(r["force_flat"], 1), num(r["force_ramp"], 1), num(r["full"])
        s = [("น้ำหนักรวม", "รถเปล่ารวมเครน + ของ", f"{q['mc']} + {q['mL']}", m + " kg"),
             ("แรงที่ใช้ดันรถทางราบ", "น้ำหนัก × 9.81 × แรงเสียดทานล้อ", f"{m} × 9.81 × {q['cr']}", ff + " N"),
             ("ไฟที่วิ่งทางราบต่อ 1 ครั้ง", "แรง × ระยะ ÷ ประสิทธิภาพ ÷ 3600",
              f"{ff} × {num(r['flat'])} ÷ {q['ef']}% ÷ 3600", num(o["fl"]["e"]) + " Wh"),
             ("แรงที่ใช้ขึ้นทางลาด", "ต้องสู้ทั้งน้ำหนักที่ไหลลงและแรงเสียดทานล้อ",
              f"{m} × 9.81 × (sin {q['an']}° + {q['cr']} × cos {q['an']}°)", fr + " N"),
             ("ไฟที่ขึ้นทางลาดต่อ 1 ครั้ง", "แรง × ระยะ ÷ ประสิทธิภาพ ÷ 3600",
              f"{fr} × {q['L']} ÷ {q['ef']}% ÷ 3600", num(o["ul"]["e"]) + " Wh")]
    used = [a for a in ACTIONS if p["n_" + a[0]]]
    mine = [a for a in used if a[3] == batt and o[a[0]]["e"] > 0]
    s += [("ไฟของแบตนี้ใน 1 รอบ", "จำนวนครั้ง × ไฟต่อครั้ง ของทุกงานรวมกัน",
           " + ".join(f"{q['n_' + a[0]]} × {num(o[a[0]]['e'])}" for a in mine) or "0", num(b["round_wh"]) + " Wh"),
          ("เวลา 1 รอบ", "จำนวนครั้ง × เวลาต่อครั้ง รวมงานของอีกแบตด้วย เพราะทำต่อกัน",
           " + ".join(f"{q['n_' + a[0]]} × {num(o[a[0]]['t'], 1)}" for a in used) or "0", num(r["trip"], 1) + " วินาที"),
          ("เวลาทำงาน", "จำนวนรอบ × เวลา 1 รอบ", f"{r['rounds']} × {num(r['trip'], 1)} ÷ 3600", num(r["hours"]) + " ชั่วโมง")
          if p["by_rounds"] else
          ("จำนวนรอบ", "เวลาทำงาน ÷ เวลา 1 รอบ แล้วปัดเศษทิ้ง", f"{q['T']} × 3600 ÷ {num(r['trip'], 1)}", f"{r['rounds']} รอบ"),
          ("ไฟที่ใช้ทั้งหมด", "รอบ × ไฟต่อรอบ + " + ("คอยล์รีเลย์วินช์ K3" if batt == 12 else "ตู้ควบคุม จอ บอร์ด") + " ที่กินตลอดเวลา",
           f"{r['rounds']} × {num(b['round_wh'])} + {num(b['idle'])} × {num(r['hours'])}", num(b["wh"], 1) + " Wh"),
          ("แปลงเป็น Ah", "ไฟ ÷ แรงดัน", f"{num(b['wh'], 1)} ÷ {V}", num(b["used"], 1) + " Ah"),
          ("แบตที่ต้องมี", f"เผื่อสำรอง {q['R']}% และใช้แบตไม่เกิน {D}% เพื่อไม่ให้แบตเสื่อมเร็ว",
           f"{num(b['wh'], 1)} × {num(1 + p['R'] / 100)} ÷ ({V} × {D}%)", num(b["need"], 1) + " Ah"),
          ("เทียบกับแบตที่มี", "แบตที่มีต้องไม่น้อยกว่าที่ต้องมี",
           f"{raw(p[f'B{batt}'])} Ah เทียบกับ {num(b['need'], 1)} Ah", "แบตพอ" if b["ok"] else "แบตไม่พอ")]
    return s


class _Spin(QDoubleSpinBox):
    """Shows 1.5, not 1.5000, and only reacts to the wheel once it has been clicked."""
    def __init__(self, value, unit="", whole=False):
        super().__init__()
        self.setRange(0, 1000000); self.setDecimals(0 if whole else 4); self.setValue(value)
        self.setSuffix(" " + unit if unit else ""); self.setAlignment(Qt.AlignRight)
        self.setFocusPolicy(Qt.StrongFocus); self.setMinimumWidth(110); self.setMaximumWidth(260)
        self.setButtonSymbols(QDoubleSpinBox.NoButtons)

    def textFromValue(self, value):
        return f"{value:.4f}".rstrip("0").rstrip(".")

    def wheelEvent(self, event):
        super().wheelEvent(event) if self.hasFocus() else event.ignore()


SEGMENT = """QPushButton{min-height:24px;padding:7px 18px;border-radius:9px;border:1px solid transparent;background:transparent;color:#475467;font-weight:750;}
QPushButton:hover{color:#175cd3;} QPushButton:checked{background:#ffffff;border-color:#c7d7ec;color:#175cd3;font-weight:900;}"""
LINK = """QPushButton{min-height:24px;border:0;background:transparent;color:#175cd3;text-align:left;padding:5px 0;font-weight:800;} QPushButton:hover{color:#0b3f97;}"""


class EnergyPerActionPage(QWidget):
    def __init__(self, owner):
        """Inputs are also set on owner as pa_<key>, so the app's own Auto Save and project files keep them."""
        super().__init__()
        self.fields, self.batt, self._quiet, self._before = {}, 12, False, None
        self._parts = {12: [], 72: []}
        self.scroll, root = page_scroll(self)

        head = QHBoxLayout(); text = QVBoxLayout(); text.setSpacing(3)
        text.addWidget(label("ไฟต่อครั้ง", 20, INK, 900)); text.addWidget(label("ยก หมุน และวิ่ง 1 ครั้งกินไฟเท่าไร และแบตพอไหม", 10.5))
        head.addLayout(text, 1)
        self.battButtons, seg = self._segment([(12, "แบต 12 V  วินช์และหมุน"), (72, "แบต 72 V  ขับรถ")])
        self.battButtons.idClicked.connect(self.set_battery); head.addWidget(seg, 0, Qt.AlignVCenter); root.addLayout(head)

        # Answer first
        box, lay = card(); row = QHBoxLayout()
        self.verdict = label("", 17, INK, 900); self.pill = QLabel(); row.addWidget(self.verdict, 1); row.addWidget(self.pill, 0, Qt.AlignVCenter); lay.addLayout(row)
        self.meter = Meter(); lay.addWidget(self.meter); self.used = label("", 10); lay.addWidget(self.used)
        row = QHBoxLayout(); row.setSpacing(28); self.numbers = []
        for _ in range(4):
            col = QVBoxLayout(); col.setSpacing(0); a, b = label("", 17, INK, 800), label("", 9.8); col.addWidget(a); col.addWidget(b); row.addLayout(col, 1); self.numbers.append((a, b))
        lay.addLayout(row); root.addWidget(box)

        box, lay = card("1. กรอกค่าหลัก")
        self.mode = QComboBox(); self.mode.addItems(["เวลาทำงาน", "จำนวนรอบ"]); self.mode.hide(); self.mode.currentIndexChanged.connect(self.refresh)
        owner.pa_mode = self.mode  # the hidden list is what Auto Save stores; the two buttons drive it
        self.modeButtons, seg = self._segment([(0, "รู้เวลาทำงาน"), (1, "รู้จำนวนรอบ")])
        self.modeButtons.idClicked.connect(self.mode.setCurrentIndex); row = QHBoxLayout(); row.addWidget(seg); row.addStretch(1); lay.addLayout(row); lay.addWidget(self.mode)
        grid = QGridLayout(); grid.setHorizontalSpacing(18); lay.addLayout(grid)
        for key, col in (("T", 0), ("N", 0), ("mL", 1), ("h", 2), ("d", 2), ("B12", 3), ("B72", 3)):
            _k, name, unit, value, batt = next(f for f in MAIN if f[0] == key)
            lab, spin = label(name, 10, INK, 650), self._field(owner, key, value, unit, whole=key == "N")
            grid.addWidget(lab, 0, col); grid.addWidget(spin, 1, col); grid.setColumnStretch(col, 1)
            if key in "TN": setattr(self, "row" + key, (lab, spin))
            if batt: self._parts[batt] += [lab, spin]
        self.warn = label("", 10.5, "#b42318", 800); lay.addWidget(self.warn); root.addWidget(box)

        box, lay = card("2. ใน 1 รอบ ทำอะไรกี่ครั้ง", "1 รอบ คือไปส่งของแล้วกลับมา กรอกเฉพาะช่องจำนวนครั้ง ตัวเลขสีน้ำเงินโปรแกรมคิดให้")
        self.info, self.energy = {}, {}
        lay.addWidget(self._action_rows(owner, False))
        self.moreBtn, self.more = self._fold(lay, "งานเพิ่มเติม (ปกติไม่ต้องกรอก)", self._action_rows(owner, True)); root.addWidget(box)

        box, lay = card("วิธีคำนวณ", "ทำทีละข้อจากบนลงล่าง ตัวเลขเปลี่ยนตามค่าที่กรอก")
        self.how = QVBoxLayout(); self.how.setSpacing(0); lay.addLayout(self.how); self._step_rows = []
        for i in range(1, 14):
            line = QFrame(); line.setObjectName("stepRow"); line.setStyleSheet("QFrame#stepRow{border:0;border-top:1px solid #eaecf0;}")
            g = QGridLayout(line); g.setContentsMargins(0, 10, 0, 10); g.setHorizontalSpacing(16); g.setVerticalSpacing(2)
            name, meaning, formula, answer = label("", 10.8, INK, 800), label("", 9.8), label("", 10.8, INK, 500), label("", 12.5, BLUE, 900)
            for x in (name, formula, answer): x.setTextInteractionFlags(Qt.TextSelectableByMouse)
            answer.setAlignment(Qt.AlignRight | Qt.AlignVCenter); answer.setMinimumWidth(130)
            g.addWidget(name, 0, 0); g.addWidget(meaning, 1, 0); g.addWidget(formula, 0, 1, 2, 1); g.addWidget(answer, 0, 2, 2, 1)
            g.setColumnStretch(0, 5); g.setColumnStretch(1, 6); g.setColumnStretch(2, 0)
            self._step_rows.append((line, name, meaning, formula, answer)); self.how.addWidget(line)
        row = QHBoxLayout()
        self.copyBtn = QPushButton("คัดลอกวิธีคำนวณ"); self.copyBtn.clicked.connect(self.copy)
        self.resetBtn = QPushButton("คืนค่าเริ่มต้น"); self.resetBtn.clicked.connect(self.reset)
        self.undoBtn = QPushButton("เอาค่าที่แก้กลับมา"); self.undoBtn.clicked.connect(self.undo); self.undoBtn.hide()
        for b in (self.copyBtn, self.resetBtn, self.undoBtn): row.addWidget(b)
        row.addStretch(1); lay.addLayout(row); root.addWidget(box)

        tech = QWidget(); grid = QGridLayout(tech); grid.setContentsMargins(0, 0, 0, 0); grid.setHorizontalSpacing(18); grid.setColumnStretch(0, 1); grid.setColumnStretch(2, 1); place = {12: 0, 72: 0}
        shared = len([f for f in TECH if f[4] == 12]) // 2 + 1
        for key, name, unit, value, batt in TECH:
            lab, spin = label(name, 10, INK), self._field(owner, key, value, unit)
            if batt:
                r, c = divmod(place[batt], 2); place[batt] += 1; self._parts[batt] += [lab, spin]
                r += 0 if batt == 12 else shared
            else:
                r, c = 2 * shared + 1, 0 if key == "R" else 1
            grid.addWidget(lab, r, c * 2); grid.addWidget(spin, r, c * 2 + 1)
        box, lay = card("ค่าเทคนิคและข้อจำกัด")
        self._fold(lay, "แก้ค่าเทคนิค เมื่อเปลี่ยนอุปกรณ์หรือวัดค่าจริงได้", tech)
        lay.addWidget(label("ลงทางลาดคิดเป็น 0 Wh • วินช์ขาลงคิดเท่าขาขึ้นเพราะสเปกไม่ได้บอก • มอเตอร์หมุนคิดกระแสเต็มแม้ตั้งความเร็วต่ำ "
            "• แบตลิเธียมใช้ได้ไม่เกิน 80% ถ้าเป็นแบตตะกั่วให้แก้เป็น 50% • ทั้งหมดเป็นค่าคำนวณ ยังไม่ได้วัดจากรถจริง "
            "• หน้านี้ใช้ค่าของตัวเอง ไม่ได้ดึงจากหน้า Battery หรือ Winch", 9.8)); root.addWidget(box)
        root.addStretch(1); self.refresh()

    def _segment(self, items):
        frame = QFrame(); frame.setObjectName("segment"); frame.setStyleSheet("QFrame#segment{background:#eaeff5;border-radius:12px;}" + SEGMENT)
        lay = QHBoxLayout(frame); lay.setContentsMargins(4, 4, 4, 4); lay.setSpacing(2); group = QButtonGroup(self)
        for i, (ident, text) in enumerate(items):
            b = QPushButton(text); b.setCheckable(True); b.setChecked(i == 0); b.setCursor(Qt.PointingHandCursor); group.addButton(b, ident); lay.addWidget(b)
        return group, frame

    def _field(self, owner, key, value, unit="", whole=False):
        spin = _Spin(value, unit, whole); spin.valueChanged.connect(self.refresh)
        self.fields[key] = spin; setattr(owner, "pa_" + key, spin); return spin

    def _fold(self, lay, text, widget):
        btn = QPushButton("▸  " + text); btn.setStyleSheet(LINK); btn.setCheckable(True); btn.setCursor(Qt.PointingHandCursor); widget.hide()
        btn.toggled.connect(lambda on: (widget.setVisible(on), btn.setText(("▾  " if on else "▸  ") + text)))
        lay.addWidget(btn); lay.addWidget(widget); return btn, widget

    def _action_rows(self, owner, rare):
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)
        if not rare:
            head = QHBoxLayout(); head.setSpacing(24); head.addWidget(label("งาน", 9.5, MUTED, 800), 1)
            for text, width in (("1 รอบทำกี่ครั้ง", 120), ("ทำ 1 ครั้งกินไฟ", 120)):
                lab = label(text, 9.5, MUTED, 800, wrap=False); lab.setAlignment(Qt.AlignRight); lab.setFixedWidth(width); head.addWidget(lab)
            lay.addLayout(head); lay.addSpacing(6)
        for key, _t, n, batt, _x in [a for a in ACTIONS if a[4] == rare]:
            line = QFrame(); line.setObjectName("actRow"); line.setStyleSheet("QFrame#actRow{border:0;border-top:1px solid #eaecf0;}")
            row = QHBoxLayout(line); row.setContentsMargins(0, 8, 0, 8); row.setSpacing(24)
            info, spin, wh = label("", 10.5, INK), self._field(owner, "n_" + key, n, "ครั้ง", whole=True), label("", 13, BLUE, 900, wrap=False)
            spin.setFixedWidth(120); wh.setFixedWidth(120); wh.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.info[key], self.energy[key] = info, wh
            row.addWidget(info, 1); row.addWidget(spin); row.addWidget(wh); lay.addWidget(line)
            if batt: self._parts[batt].append(line)
        return w

    def values(self):
        p = {k: s.value() for k, s in self.fields.items()}; p["by_rounds"] = self.mode.currentIndex() == 1; return p

    def set_values(self, p):
        self._quiet = True
        try:
            for k, s in self.fields.items(): s.setValue(p[k])
            self.mode.setCurrentIndex(int(p["by_rounds"]))
        finally:
            self._quiet = False
        self.refresh()

    def set_battery(self, batt):
        self.batt = batt; self.battButtons.button(batt).setChecked(True); self.refresh()

    def reset(self):
        self._before = self.values(); self.set_values(DEFAULTS); self.undoBtn.show()

    def undo(self):
        if self._before: self.set_values(self._before)
        self.undoBtn.hide()

    def copy(self):
        p = self.values(); rows = steps(p, calculate(p), self.batt)
        QApplication.clipboard().setText("\n".join([f"วิธีคำนวณแบต {self.batt} V"] + [f"{i}. {a}: {c} = {d}" for i, (a, _b, c, d) in enumerate(rows, 1)]))
        self.copyBtn.setText("คัดลอกแล้ว")

    def refresh(self, *_):
        if self._quiet: return
        p = self.values(); r = calculate(p); b = r[self.batt]; n = r["rounds"]
        self.copyBtn.setText("คัดลอกวิธีคำนวณ"); self.modeButtons.button(self.mode.currentIndex()).setChecked(True)
        for x in self._parts[84 - self.batt]: x.hide()
        for x in self._parts[self.batt]: x.show()
        for x in self.rowT: x.setVisible(not p["by_rounds"])
        for x in self.rowN: x.setVisible(p["by_rounds"])
        if any(p["n_" + a[0]] for a in ACTIONS if a[4]): self.moreBtn.setChecked(True)
        w = warnings(p); self.warn.setText("ตรวจค่า: " + " / ".join(w)); self.warn.setVisible(bool(w))
        lift, flat, ramp = f"{raw(p['mL'])} kg สูง {raw(p['h'])} ม. ", f"{num(r['flat'])} ม. ", f"{raw(p['L'])} ม. "
        detail = {"up": lift, "lo": lift, "ho": f"สูง {raw(p['h'])} ม. ", "sl": f"ความเร็ว {raw(p['sp'])}% ", "fl": flat, "fe": flat,
                  "ul": ramp, "ue": ramp, "dn": ramp + "ไม่ใช้ไฟขับ ", "ti": ""}
        for key, text, _n, batt, _x in ACTIONS:
            a = r["acts"][key]
            self.info[key].setText(f"<b>{text}</b><br><span style='color:{MUTED};font-size:9.5pt'>{detail[key]}ใช้เวลา {duration(a['t'])}</span>")
            self.energy[key].setText(num(a["e"]) + " Wh" if batt and key != "dn" else "ไม่กินไฟ")
        self.verdict.setText(f"ต้องมีแบตอย่างน้อย {num(b['need'], 1)} Ah มีอยู่ {raw(p[f'B{self.batt}'])} Ah")
        set_pill(self.pill, "PASS" if b["ok"] else "FAIL", "แบตพอ" if b["ok"] else "แบตไม่พอ")
        self.meter.set(b["pct"] / 100, p[f"D{self.batt}"] / 100)
        self.used.setText(f"ใช้ไป {num(b['used'], 1)} Ah ({num(b['pct'], 0)}%) เส้นดำคือใช้ได้ไม่เกิน {raw(p[f'D{self.batt}'])}%")
        km = n * ((p["n_fl"] + p["n_fe"]) * r["flat"] + (p["n_ul"] + p["n_ue"] + p["n_dn"]) * p["L"]) / 1000
        cells = [(num(n, 0), "รอบไปกลับ")] + ([(num(n * p["n_up"], 0), "ครั้งที่ยกขึ้น"), (num(n * p["n_sl"], 0), "ครั้งที่หมุน 90°")] if self.batt == 12 else
                 [(num(km), "กิโลเมตรที่วิ่ง"), (num(n * (p["n_ul"] + p["n_ue"]), 0), "ครั้งที่ขึ้นทางลาด")]) + [(duration(r["trip"]), "เวลา 1 รอบ")]
        for (a, c), (x, y) in zip(self.numbers, cells): a.setText(x); c.setText(y)
        rows = steps(p, r, self.batt)
        for i, (line, *labs) in enumerate(self._step_rows):
            line.setVisible(i < len(rows))
            if i < len(rows):
                for lab, text in zip(labs, (f"{i + 1}. {rows[i][0]}", *rows[i][1:])): lab.setText(text)
