"""Checks the energy-per-action numbers against the thesis and the 12 V workbook, then the page itself."""
import math, os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from energy_per_action import ACTIONS, DEFAULTS, EnergyPerActionPage, calculate, steps, warnings
from PySide6.QtWidgets import QApplication

near = lambda a, b, tol: abs(a - b) <= tol
r = calculate(DEFAULTS)
assert r["rounds"] == 28 and near(r["trip"], 375.69, .01), r["trip"]
assert near(r[12]["used"], 25.4, .05) and near(r[12]["need"], 38.1, .05) and near(r[72]["need"], 5.1, .05)
r = calculate({**DEFAULTS, "n_sl": 0, "Ik": 0})  # thesis basis: no slewing, no K3 coil
assert r["rounds"] == 32 and near(r[12]["need"], 34.685, .005) and near(r[72]["need"], 5.42, .005)
assert calculate({**DEFAULTS, "n_ti": 2})["rounds"] == 14
r = calculate({**DEFAULTS, "by_rounds": True, "N": 28}); assert r["rounds"] == 28 and near(r["hours"], 2.922, .001)
for bad in ({k: 0.0 for k in DEFAULTS}, *({**DEFAULTS, k: 0.0} for k in DEFAULTS), *({**DEFAULTS, k: 1e6} for k in DEFAULTS)):
    for by in (False, True):
        p = {**bad, "by_rounds": by}; x = calculate(p); warnings(p)
        for b in (12, 72):
            assert not math.isnan(x[b]["need"]); steps(p, x, b)

app = QApplication.instance() or QApplication([])
class Owner: pass
owner = Owner(); page = EnergyPerActionPage(owner); page.show()
assert len([k for k in vars(owner) if k.startswith("pa_")]) == len(DEFAULTS)
assert page.values() == DEFAULTS and "38.1 Ah" in page.verdict.text() and page.pill.text() == "✓ แบตพอ"
assert page.fields["h"].isVisible() and not page.fields["d"].isVisible()
page.battButtons.button(72).click()
assert page.fields["d"].isVisible() and not page.fields["h"].isVisible() and "5.1 Ah" in page.verdict.text()
page.set_battery(12); owner.pa_B12.setValue(30); assert page.pill.text() == "✕ แบตไม่พอ"
page.resetBtn.click(); assert page.values() == DEFAULTS
page.undoBtn.click(); assert page.fields["B12"].value() == 30
page.modeButtons.button(1).click(); assert page.mode.currentIndex() == 1 and page.fields["N"].isVisible() and not page.fields["T"].isVisible()
page.copyBtn.click(); assert "แบตที่ต้องมี" in app.clipboard().text()
print("ENERGY_PER_ACTION_OK")
