"""Speichert die gemerkten Lesezeichen-Ordner, Collections und Titel (Abos), ihre Dateilisten und die letzte Auto-Aktualisierung."""
import json
import os


def item_sub_id(item_id):
    """Eindeutige Abo-ID fuer einzelne Serien/Filme (kollidiert nie mit Ordner-IDs)."""
    return "item:%s" % str(item_id)


def collection_sub_id(collection_id):
    """Eindeutige Abo-ID fuer Collections (kollidiert nie mit Lesezeichen-Ordnern)."""
    return "collection:%s" % str(collection_id)


class Store:
    def __init__(self, path):
        self.path = path  # lokaler Pfad zur JSON-Datei

    # -------------------------------------------------------------- Datei
    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data.setdefault("subs", [])
        data.setdefault("last_auto", 0)
        return data

    def _save(self, data):
        folder = os.path.dirname(self.path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    # ---------------------------------------------------------------- Abos
    def subscriptions(self):
        return self._load()["subs"]

    def get(self, sub_id):
        for sub in self._load()["subs"]:
            if sub["id"] == sub_id:
                return sub
        return None

    def add(self, sub_id, label, mirror=False, kind="folder", item_id=None, collection_id=None, media_kind=None):
        """True, wenn neu hinzugefuegt; False, wenn der Eintrag schon ein Abo ist."""
        data = self._load()
        if any(s["id"] == sub_id for s in data["subs"]):
            return False
        entry = {
            "id": sub_id,
            "kind": kind,
            "label": label,
            "last_run": 0,
            "last_new": 0,
            "mirror": bool(mirror),
            "files": [],
        }
        if item_id is not None:
            entry["item_id"] = str(item_id)
        if collection_id is not None:
            entry["collection_id"] = str(collection_id)
        if media_kind:
            entry["media_kind"] = media_kind
        data["subs"].append(entry)
        self._save(data)
        return True

    def update(self, sub_id, **fields):
        data = self._load()
        for sub in data["subs"]:
            if sub["id"] == sub_id:
                sub.update(fields)
        self._save(data)

    def remove(self, sub_ids):
        data = self._load()
        sub_ids = set(sub_ids)
        data["subs"] = [s for s in data["subs"] if s["id"] not in sub_ids]
        self._save(data)

    def owned_elsewhere(self, sub_id):
        """Dateien, die einem anderen Abo als `sub_id` gehoeren."""
        owned = set()
        for sub in self._load()["subs"]:
            if sub["id"] != sub_id:
                owned.update(sub.get("files", []))
        return owned

    # ------------------------------------------------------- Auto-Zeitpunkt
    def last_auto(self):
        return self._load()["last_auto"]

    def set_last_auto(self, timestamp):
        data = self._load()
        data["last_auto"] = int(timestamp)
        self._save(data)
