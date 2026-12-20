"""User-added BOM items: owner stamp, lock, and restore after outside edits."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bom_lock


def _doc():
    return {"schemaVersion": 1, "project": "Lock test", "currency": "THB",
            "items": [{"id": "1", "name": "ESP32", "qty": 1, "unitPrice": 300}],
            "wiring": [], "purchases": []}


class LockRegistryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "locked_items.json"
        self.reg = bom_lock.LockRegistry(self.path)
        self.doc = _doc()
        mine = bom_lock.mark_new_item({"id": "2", "name": "ของที่ผมเพิ่ม", "qty": 3}, "Suriya")
        self.doc["items"].append(mine)
        self.reg.remember(mine)

    def test_new_item_is_stamped_and_locked(self):
        item = self.doc["items"][1]
        self.assertEqual(item["addedBy"], "Suriya")
        self.assertTrue(item["locked"])
        self.assertIn("เพิ่มโดย Suriya", bom_lock.owner_label(item))
        self.assertTrue(self.path.exists())

    def test_deleted_locked_item_is_restored(self):
        del self.doc["items"][1]
        repairs = self.reg.enforce(self.doc)
        self.assertEqual(len(repairs), 1)
        self.assertEqual([x["name"] for x in self.doc["items"]], ["ESP32", "ของที่ผมเพิ่ม"])

    def test_changed_locked_item_is_reverted(self):
        self.doc["items"][1]["qty"] = 99
        self.doc["items"][1]["locked"] = False
        repairs = self.reg.enforce(self.doc)
        self.assertEqual(len(repairs), 1)
        self.assertEqual(self.doc["items"][1]["qty"], 3)
        self.assertTrue(self.doc["items"][1]["locked"])

    def test_reused_id_keeps_other_item_and_moves_locked_one(self):
        self.doc["items"][1] = {"id": "2", "name": "รายการอื่น", "qty": 1}
        repairs = self.reg.enforce(self.doc)
        names = {x["id"]: x["name"] for x in self.doc["items"]}
        self.assertEqual(names["2"], "รายการอื่น")
        self.assertIn("ของที่ผมเพิ่ม", names.values())
        self.assertEqual(len(repairs), 1)

    def test_untouched_doc_needs_no_repair_and_survives_reload(self):
        self.assertEqual(self.reg.enforce(self.doc), [])
        again = bom_lock.LockRegistry(self.path)
        self.assertIn("2", again.items)

    def test_locked_item_from_another_pc_is_adopted(self):
        other = bom_lock.mark_new_item({"id": "5", "name": "จากอีกเครื่อง", "qty": 1}, "Friend")
        self.doc["items"].append(other)
        self.assertEqual(self.reg.enforce(self.doc), [])
        self.assertIn("5", self.reg.items)

    def test_forget_stops_protection(self):
        self.reg.forget("2")
        del self.doc["items"][1]
        self.assertEqual(self.reg.enforce(self.doc), [])


class LockWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from bom_qt import BOMWindow
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.window = BOMWindow(auto_load=False)
        for timer in (self.window.auto_sync_timer, self.window.auto_sync_retry_timer,
                      self.window.remote_refresh_timer):
            timer.stop()
        self.window.cache_path = Path(self.folder.name) / "draft.json"
        self.window.payload = _doc()
        self.window.dirty = False
        self.window.render_all()

    def tearDown(self):
        for timer in (self.window.auto_sync_timer, self.window.auto_sync_retry_timer,
                      self.window.remote_refresh_timer):
            timer.stop()
        self.window.dirty = False
        self.window.busy = False
        self.window.close()
        self.window.deleteLater()

    def _add_item(self, name):
        from PySide6.QtWidgets import QDialog
        from bom_qt import RecordDialog
        values = {"name": name, "qty": "2", "unit": "ตัว", "category": "เครื่องกล",
                  "unitPrice": "", "unitWeightKg": ""}
        with patch.object(RecordDialog, "exec", return_value=QDialog.DialogCode.Accepted), \
                patch.object(RecordDialog, "get_values", return_value=values):
            self.window.edit_record("items")
        return self.window.payload["items"][-1]

    def _select(self, item_id):
        table = self.window.bom_table
        for row in range(table.rowCount()):
            cell = table.item(row, 0)
            index = cell.data(256) if cell else None  # Qt.UserRole
            if index is not None and str(self.window.payload["items"][int(index)]["id"]) == item_id:
                table.setCurrentCell(row, 0)
                return
        self.fail(f"row for {item_id} not found")

    def test_added_item_is_locked_marked_and_cannot_be_deleted_or_edited(self):
        from PySide6.QtWidgets import QMessageBox
        item = self._add_item("แผ่นรองพิเศษ")
        self.assertTrue(item["locked"])
        self.assertTrue(item["addedBy"])
        self.window.render_all()
        self._select(item["id"])
        row = self.window.bom_table.currentRow()
        self.assertTrue(self.window.bom_table.item(row, 1).text().startswith("🔒 "))
        with patch.object(QMessageBox, "question") as ask, \
                patch.object(QMessageBox, "information") as info:
            self.window.delete_record("items")
            self.window.edit_record("items", True)
        ask.assert_not_called()
        self.assertEqual(info.call_count, 2)
        self.assertIn(item["id"], [x["id"] for x in self.window.payload["items"]])

    def test_outside_edit_of_draft_is_restored(self):
        item = self._add_item("ของผม")
        self.window.payload["items"] = [x for x in self.window.payload["items"]
                                        if x["id"] != item["id"]]
        self.window.render_all()
        self.assertIn("ของผม", [x["name"] for x in self.window.payload["items"]])
        self.assertTrue(self.window.dirty)
        saved = json.loads(self.window.cache_path.read_text(encoding="utf-8"))
        self.assertIn("ของผม", [x["name"] for x in saved["payload"]["items"]])

    def test_unlock_allows_delete(self):
        from PySide6.QtWidgets import QMessageBox
        item = self._add_item("ปลดล็อกได้")
        self.window.render_all()
        self._select(item["id"])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.window.toggle_item_lock()
            self.assertFalse(self.window.payload["items"][-1]["locked"])
            self._select(item["id"])
            self.window.delete_record("items")
        self.assertNotIn(item["id"], [x["id"] for x in self.window.payload["items"]])
        self.window.render_all()
        self.assertNotIn("ปลดล็อกได้", [x["name"] for x in self.window.payload["items"]])

    def test_registry_lives_next_to_the_current_draft(self):
        self.assertEqual(self.window.lock_registry.path,
                         Path(self.folder.name) / "locked_items.json")


if __name__ == "__main__":
    unittest.main()
