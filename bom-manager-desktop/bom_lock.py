"""User-owned BOM items: who added an item, and a lock against changes.

An item added in the app gets ``addedBy`` / ``addedAt`` and ``locked=True``.
A locked item cannot be edited or deleted in the app until it is unlocked.

The app also keeps a local copy of every locked item (``locked_items.json``
next to the draft). When BOM data is loaded or merged — from GitHub, from a
JSON/Excel import, or from a draft edited outside the app — any locked item
that went missing or was changed is put back from that copy. Only the app's
own lock/unlock actions update the copy.
"""

import copy
import getpass
import json
from datetime import datetime
from pathlib import Path

ADDED_BY = "addedBy"
ADDED_AT = "addedAt"
LOCKED = "locked"
LOCKED_BY = "lockedBy"


def is_locked(item):
    return bool(item.get(LOCKED))


def default_owner(report_author=""):
    name = str(report_author or "").strip()
    if name:
        return name
    try:
        return getpass.getuser() or "ผู้ใช้"
    except Exception:  # pragma: no cover - platform dependent
        return "ผู้ใช้"


def mark_new_item(item, owner, now=None):
    """Stamp an item the user just added in the app and lock it."""
    stamp = (now or datetime.now()).strftime("%Y-%m-%d %H:%M")
    item[ADDED_BY] = owner
    item[ADDED_AT] = stamp
    item[LOCKED] = True
    item[LOCKED_BY] = owner
    return item


def owner_label(item):
    who = str(item.get(ADDED_BY) or "").strip()
    when = str(item.get(ADDED_AT) or "").strip()
    parts = []
    if who:
        parts.append(f"เพิ่มโดย {who}" + (f" ({when})" if when else ""))
    if is_locked(item):
        by = str(item.get(LOCKED_BY) or who or "").strip()
        parts.append("ล็อกอยู่" + (f" โดย {by}" if by else ""))
    return " · ".join(parts)


def _next_free_id(items):
    occupied = {str(x.get("id")) for x in items}
    candidate = 1
    while str(candidate) in occupied:
        candidate += 1
    return str(candidate)


class LockRegistry:
    """Local snapshot of locked items, keyed by BOM ID."""

    def __init__(self, path):
        self.path = Path(path)
        self.items = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), dict):
                self.items = {str(k): v for k, v in data["items"].items()
                              if isinstance(v, dict)}
        except (OSError, ValueError):
            self.items = {}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"items": self.items}, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(self.path)

    def remember(self, item):
        self.items[str(item.get("id"))] = copy.deepcopy(item)
        self.save()

    def forget(self, item_id):
        if self.items.pop(str(item_id), None) is not None:
            self.save()

    def enforce(self, payload):
        """Put back locked items that are missing or changed.

        Returns a list of ``(bom_id, name, what_happened)`` for every repair.
        Locked items seen for the first time (e.g. added on another PC) are
        adopted into the registry, not reported.
        """
        items = payload.setdefault("items", [])
        repairs = []
        changed_registry = False
        for key, snap in list(self.items.items()):
            index = next((i for i, x in enumerate(items) if str(x.get("id")) == key), None)
            if index is None:
                items.append(copy.deepcopy(snap))
                repairs.append((key, snap.get("name", ""), "ถูกลบ → กู้คืนแล้ว"))
                continue
            current = items[index]
            if current == snap:
                continue
            same_item = (str(current.get(ADDED_AT) or "") == str(snap.get(ADDED_AT) or "")
                         and str(current.get(ADDED_BY) or "") == str(snap.get(ADDED_BY) or ""))
            if same_item:
                items[index] = copy.deepcopy(snap)
                repairs.append((key, snap.get("name", ""), "ถูกแก้ → ย้อนกลับแล้ว"))
            else:
                # The ID now belongs to a different item: keep that item and
                # put the locked one back under a free ID.
                new_id = _next_free_id(items)
                restored = copy.deepcopy(snap)
                restored["id"] = new_id
                items.append(restored)
                self.items.pop(key)
                self.items[new_id] = copy.deepcopy(restored)
                changed_registry = True
                repairs.append((new_id, snap.get("name", ""),
                                f"ID {key} ถูกใช้กับรายการอื่น → กู้คืนเป็น ID {new_id}"))
        for item in items:
            key = str(item.get("id"))
            if is_locked(item) and key not in self.items:
                self.items[key] = copy.deepcopy(item)
                changed_registry = True
        if changed_registry:
            self.save()
        return repairs
