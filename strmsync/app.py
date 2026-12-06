# -*- coding: utf-8 -*-
"""Kodi-Anbindung: Export einzelner Titel/Ordner/Collections, Abos, Synchronisation, Verwaltung."""
import re
import sys
import time
from urllib.parse import parse_qs, urlparse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import api, mirror, schedule
from .exporter import Exporter, clean_text, get_clean_title, item_kind, plan_item
from .subscriptions import Store, collection_sub_id, item_sub_id

ADDON_ID = "context.kino.pub.strm"
DEFAULT_OUTPUT_DIR = "special://profile/KinoWatch-Library"  # Standard-Zielordner, auf jedem System gueltig (darunter Movies/ und Shows/)
LEGACY_OUTPUT_DIRS = ("special://profile/Kino.watch.library",)
STARTUP_DELAY = 30  # Sekunden nach Kodi-Start bis zur ersten automatischen Aktualisierung


def addon():
    return xbmcaddon.Addon(ADDON_ID)  # jedes Mal neu, damit Einstellungen aktuell sind


def L(string_id):
    return addon().getLocalizedString(string_id)


def log(msg):
    xbmc.log("[%s] %s" % (ADDON_ID, msg), xbmc.LOGINFO)


def get_store():
    folder = xbmcvfs.translatePath("special://profile/addon_data/%s/" % ADDON_ID)
    return Store(folder.rstrip("/\\") + "/subscriptions.json")


class KodiFS:
    """Dateizugriff ueber xbmcvfs (auch smb://, nfs:// usw.)."""

    @staticmethod
    def join(base, *parts):
        return "/".join([base.replace("\\", "/").rstrip("/")] + list(parts))

    @staticmethod
    def exists(path):
        return xbmcvfs.exists(path)

    @staticmethod
    def write(path, text):
        xbmcvfs.mkdirs(path.rsplit("/", 1)[0])
        handle = xbmcvfs.File(path, "w")
        try:
            handle.write(text)
        finally:
            handle.close()

    @staticmethod
    def read(path):
        if not xbmcvfs.exists(path):
            return None
        handle = xbmcvfs.File(path)
        try:
            return handle.read()
        finally:
            handle.close()

    @staticmethod
    def delete(path):
        return xbmcvfs.delete(path)

    @classmethod
    def delete_tree(cls, path):
        """Ordner mit Inhalt rekursiv loeschen."""
        path = path.replace("\\", "/").rstrip("/") + "/"
        dirs, files = xbmcvfs.listdir(path)
        for name in files:
            xbmcvfs.delete(path + name)
        for name in dirs:
            cls.delete_tree(path + name)
        xbmcvfs.rmdir(path)

    @classmethod
    def remove_empty_dirs(cls, path):
        """Leere Ordner oberhalb einer geloeschten Datei entfernen (bis Movies/Shows/Other)."""
        folder = path.rsplit("/", 1)[0] if "/" in path else ""
        while folder and "/" in folder and folder.rsplit("/", 1)[1] not in ("Movies", "Shows", "Other"):
            dirs, files = xbmcvfs.listdir(folder)
            if dirs or files:
                break
            xbmcvfs.rmdir(folder)
            folder = folder.rsplit("/", 1)[0]


def make_exporter(kino, out_dir, overwrite, progress=None):
    return Exporter(
        lambda folder_id: api.folder_pages(kino, folder_id),
        lambda item_id: api.load_item(kino, item_id),
        KodiFS,
        out_dir,
        overwrite,
        progress,
        log,
        collection_pages=lambda collection_id: api.collection_pages(kino, collection_id),
    )


def _run_sub_export(exporter, sub):
    """Startet den Export fuer ein Abo (Lesezeichen-Ordner, Collection oder einzelner Titel)."""
    kind = sub.get("kind")
    if kind == "item":
        raw_id = sub.get("item_id") or sub["id"].split(":", 1)[-1]
        return exporter.run_item(raw_id, sub.get("label", ""))
    if kind == "collection":
        raw_id = sub.get("collection_id") or sub["id"].split(":", 1)[-1]
        return exporter.run_collection(raw_id, sub.get("label", ""))
    return exporter.run_folder(sub["id"], sub.get("label", ""))


def _sub_type_badge(sub):
    kind = sub.get("kind")
    if kind == "item":
        if sub.get("media_kind") == "movie":
            return L(30267)
        return L(30266)
    if kind == "collection":
        return L(30273)
    return L(30265)


# ------------------------------------------------------------------ Oberflaeche
class ModalUI:
    """Fortschrittsdialog mit Abbrechen-Knopf und Zusammenfassung (manuelle Starts)."""

    def __init__(self):
        self.dialog = xbmcgui.DialogProgress()
        self.dialog.create(L(30001), "")

    def update(self, percent, text):
        self.dialog.update(percent, text)

    def cancelled(self):
        return self.dialog.iscanceled()

    def close(self):
        self.dialog.close()

    def summary(self, long_text, short_text):
        xbmcgui.Dialog().ok(L(30001), long_text)


class AutoUI:
    """Hintergrund-Fortschritt und/oder Benachrichtigung (automatische Starts).
    level: 0 = nichts, 1 = nur Zusammenfassung, 2 = Fortschritt + Zusammenfassung."""

    def __init__(self, level):
        self.level = level
        self.monitor = xbmc.Monitor()
        self.dialog = None
        if level >= 2:
            self.dialog = xbmcgui.DialogProgressBG()
            self.dialog.create(L(30001), "")

    def update(self, percent, text):
        if self.dialog:
            self.dialog.update(percent, L(30001), text.replace("\n", " - "))

    def cancelled(self):
        return self.monitor.abortRequested()  # Kodi wird beendet

    def close(self):
        if self.dialog:
            self.dialog.close()

    def summary(self, long_text, short_text):
        if self.level >= 1:
            xbmcgui.Dialog().notification(L(30001), short_text, xbmcgui.NOTIFICATION_INFO, 6000)


# ---------------------------------------------------------------------- Helfer
def output_dir():
    """Zielordner aus den Einstellungen; ist das Feld leer oder veraltet, wird der Standard-Zielordner eingetragen."""
    path = addon().getSetting("output_dir")
    if not path or path in LEGACY_OUTPUT_DIRS:
        path = DEFAULT_OUTPUT_DIR
        addon().setSetting("output_dir", path)  # damit der Pfad auch in den Einstellungen steht
    return path


def choose_output_dir():
    """Zielordner per Ordner-Dialog waehlen und in den Einstellungen speichern."""
    path = xbmcgui.Dialog().browse(3, L(30200), "files", "", False, True, output_dir())
    if path:
        addon().setSetting("output_dir", path)
        xbmcgui.Dialog().notification(L(30001), L(30246) % path, xbmcgui.NOTIFICATION_INFO, 5000)


def refresh_library(new_total, deleted):
    cfg = addon()
    if deleted and cfg.getSettingBool("clean_library"):
        xbmc.executebuiltin("CleanLibrary(video,false)")
    if new_total and cfg.getSettingBool("update_library"):
        xbmc.executebuiltin("UpdateLibrary(video)")


def remove_subscription(store, sub):
    """Entfernt ein Abo und fragt bei vorhandenen .strm-Dateien, ob diese mit geloescht werden sollen."""
    if not xbmcgui.Dialog().yesno(L(30001), L(30220) % sub["label"]):
        return False

    others = store.owned_elsewhere(sub["id"])
    candidates = [p for p in sub.get("files", []) if p not in others and KodiFS.exists(p)]

    deleted = 0
    delete_files = False
    if candidates:
        delete_files = xbmcgui.Dialog().yesno(L(30001), L(30271) % len(candidates))
        if delete_files:
            for path in candidates:
                if mirror.is_ours(KodiFS.read(path)):
                    if KodiFS.delete(path):
                        deleted += 1
                        KodiFS.remove_empty_dirs(path)

    store.remove([sub["id"]])

    if deleted:
        xbmcgui.Dialog().notification(L(30001), L(30272) % deleted, xbmcgui.NOTIFICATION_INFO, 5000)
        refresh_library(0, deleted)
    else:
        xbmcgui.Dialog().notification(L(30001), L(30270), xbmcgui.NOTIFICATION_INFO, 4000)
    return True


# ------------------------------------------------------------ Spiegel-Modus
def finish_sub(store, sub, exporter, new_count, manual, out_dir):
    """Aktualisiert die Dateiliste des Abos; loescht im Spiegel-Modus verschwundene Dateien.
    Rueckgabe: (Zahl geloeschter Dateien, Text mit Sperrgrund oder None)"""
    sub_id = sub["id"]
    current = store.get(sub_id) or sub
    tracked = set(current.get("files", []))
    mirror_on = bool(current.get("mirror"))
    if current.get("out_dir") and current["out_dir"] != out_dir:
        tracked = set()  # Zielordner gewechselt: alte Dateien bleiben liegen und werden nicht mehr verfolgt

    if mirror_on:
        tracked = mirror.adopt(exporter.found, exporter.written, tracked, KodiFS.read)
    else:
        tracked |= exporter.written

    deleted = 0
    reason = None
    if mirror_on:
        max_percent = addon().getSettingInt("mirror_max_percent")
        others = store.owned_elsewhere(sub_id)
        result = mirror.plan(tracked, exporter.found, others, exporter.complete, max_percent)
        if manual and result["blocked"] in (mirror.EMPTY, mirror.TOO_MANY):
            question = L(30231) % (current["label"], _reason(result["blocked"], len(result["removed"]), len(tracked)), len(result["removed"]))
            if xbmcgui.Dialog().yesno(L(30001), question):
                result = mirror.plan(tracked, exporter.found, others, exporter.complete, max_percent, force=True)
        removed = result["removed"]
        if result["blocked"]:
            reason = _reason(result["blocked"], len(removed), len(tracked))
        else:
            for path in result["delete"]:
                if mirror.is_ours(KodiFS.read(path)):
                    if KodiFS.delete(path):
                        deleted += 1
                        KodiFS.remove_empty_dirs(path)
            tracked -= set(removed)  # geloescht oder fremder Besitz: nicht mehr verfolgt

    store.update(sub_id, files=sorted(tracked), last_run=int(time.time()), last_new=new_count, out_dir=out_dir)
    return deleted, reason


def _reason(blocked, removed_count, tracked_count):
    if blocked == mirror.INCOMPLETE:
        return L(30230)
    if blocked == mirror.EMPTY:
        return L(30229)
    return L(30232) % (removed_count, tracked_count)


# ------------------------------------------------------ Lesezeichen-Ordner
def export_folder(folder_id, label, subscribe=False):
    """Lesezeichen-Ordner exportieren (optional als Abo merken)."""
    out_dir = output_dir()
    cfg = addon()
    if cfg.getSettingBool("confirm"):
        text = L(30201) % (label, out_dir)
        if subscribe:
            text += "[CR]" + L(30226)
        if not xbmcgui.Dialog().yesno(L(30001), text):
            return

    store = get_store()
    mirror_on = False
    if subscribe and store.get(folder_id) is None:
        mirror_on = xbmcgui.Dialog().yesno(L(30001), L(30238))

    ui = ModalUI()
    try:
        with api.session() as kino:
            exporter = make_exporter(kino, out_dir, cfg.getSettingBool("overwrite"))

            def progress(message, percent):
                ui.update(percent, (L(30202) % message) + "\n" + (L(30203) % (exporter.stats["movies"], exporter.stats["episodes"])))
                return not ui.cancelled()

            exporter.progress = progress
            stats = exporter.run_folder(folder_id, label)

            new_total = stats["movies"] + stats["episodes"]
            ui.close()
            if exporter.cancelled:
                text = L(30205) % (stats["movies"], stats["episodes"])
            elif new_total == 0 and stats["existing"] == 0:
                text = L(30206)
            else:
                text = L(30204) % (stats["movies"], stats["episodes"], stats["existing"], stats["skipped"], out_dir)
            if exporter.errors:
                text += "[CR][CR]" + (L(30251) % (label, exporter.errors))

            deleted = 0
            if subscribe:
                added = store.add(folder_id, label, mirror=mirror_on, kind="folder")
                sub = store.get(folder_id)
                deleted, reason = finish_sub(store, sub, exporter, new_total, True, out_dir)
                text += "[CR][CR]" + (L(30212) % label if added else L(30213))
                if deleted:
                    text += "[CR]" + (L(30228) % deleted)
                if reason:
                    text += "[CR]" + (L(30233) % (label, reason))
    except Exception as exc:  # noqa: BLE001 - dem Nutzer anzeigen
        ui.close()
        log("Export fehlgeschlagen: %r" % exc)
        xbmcgui.Dialog().ok(L(30001), L(30207) % exc)
        return
    xbmcgui.Dialog().ok(L(30001), text)
    refresh_library(new_total, deleted)


# -------------------------------------------------------------- Collections
def export_collection(collection_id, label, subscribe=False):
    """Collection exportieren (optional als Abo merken)."""
    out_dir = output_dir()
    cfg = addon()
    sub_id = collection_sub_id(collection_id)
    if cfg.getSettingBool("confirm"):
        text = L(30201) % (label, out_dir)
        if subscribe:
            text += "[CR]" + L(30226)
        if not xbmcgui.Dialog().yesno(L(30001), text):
            return

    store = get_store()
    mirror_on = False
    if subscribe and store.get(sub_id) is None:
        mirror_on = xbmcgui.Dialog().yesno(L(30001), L(30238))

    ui = ModalUI()
    try:
        with api.session() as kino:
            exporter = make_exporter(kino, out_dir, cfg.getSettingBool("overwrite"))

            def progress(message, percent):
                ui.update(percent, (L(30202) % message) + "\n" + (L(30203) % (exporter.stats["movies"], exporter.stats["episodes"])))
                return not ui.cancelled()

            exporter.progress = progress
            stats = exporter.run_collection(collection_id, label)

            new_total = stats["movies"] + stats["episodes"]
            ui.close()
            if exporter.cancelled:
                text = L(30205) % (stats["movies"], stats["episodes"])
            elif new_total == 0 and stats["existing"] == 0:
                text = L(30206)
            else:
                text = L(30204) % (stats["movies"], stats["episodes"], stats["existing"], stats["skipped"], out_dir)
            if exporter.errors:
                text += "[CR][CR]" + (L(30251) % (label, exporter.errors))

            deleted = 0
            if subscribe:
                added = store.add(sub_id, label, mirror=mirror_on, kind="collection", collection_id=str(collection_id))
                sub = store.get(sub_id)
                deleted, reason = finish_sub(store, sub, exporter, new_total, True, out_dir)
                text += "[CR][CR]" + (L(30212) % label if added else L(30213))
                if deleted:
                    text += "[CR]" + (L(30228) % deleted)
                if reason:
                    text += "[CR]" + (L(30233) % (label, reason))
    except Exception as exc:  # noqa: BLE001 - dem Nutzer anzeigen
        ui.close()
        log("Collection-Export fehlgeschlagen: %r" % exc)
        xbmcgui.Dialog().ok(L(30001), L(30207) % exc)
        return
    xbmcgui.Dialog().ok(L(30001), text)
    refresh_library(new_total, deleted)


# ----------------------------------------------------------- Einzelner Titel
def export_item(item_id):
    """Einzelnen Film bzw. eine Serie einmalig exportieren (ohne Abo)."""
    out_dir = output_dir()
    cfg = addon()
    overwrite = cfg.getSettingBool("overwrite")

    xbmcgui.Dialog().notification(L(30001), L(30253), xbmcgui.NOTIFICATION_INFO)
    try:
        with api.session() as kino:
            item = api.load_item(kino, item_id)
    except Exception as exc:  # noqa: BLE001
        log("API fehlgeschlagen: %r" % exc)
        xbmcgui.Dialog().notification(L(30001), L(30254), xbmcgui.NOTIFICATION_ERROR)
        return

    plan = plan_item(item, out_dir, KodiFS.join)
    if not plan.entries:
        xbmcgui.Dialog().notification(L(30001), L(30206), xbmcgui.NOTIFICATION_WARNING)
        return

    if not overwrite and any(KodiFS.exists(entry.path) for entry in plan.entries):
        choice = xbmcgui.Dialog().select(L(30255), [L(30256), L(30257), L(30258)])
        if choice in (-1, 0):
            return
        if choice == 2:
            KodiFS.delete_tree(plan.root)
            xbmcgui.Dialog().notification(L(30001), L(30260), xbmcgui.NOTIFICATION_INFO)
            refresh_library(0, 1)
            return

    exporter = Exporter(None, None, KodiFS, out_dir, overwrite, None, log)
    exporter.add_item(item)
    stats = exporter.stats
    new_total = stats["movies"] + stats["episodes"]
    xbmcgui.Dialog().notification(L(30001), L(30259) % (stats["movies"], stats["episodes"]), xbmcgui.NOTIFICATION_INFO)
    refresh_library(new_total, 0)


def subscribe_item(item_id, fallback_label=""):
    """Einzelne Serie oder einzelnen Film als Abo anlegen und sofort synchronisieren."""
    out_dir = output_dir()
    cfg = addon()
    store = get_store()
    sub_id = item_sub_id(item_id)

    label = clean_text(get_clean_title(fallback_label)) or str(item_id)
    if cfg.getSettingBool("confirm"):
        text = (L(30201) % (label, out_dir)) + "[CR]" + L(30226)
        if not xbmcgui.Dialog().yesno(L(30001), text):
            return

    mirror_on = False
    if store.get(sub_id) is None:
        mirror_on = xbmcgui.Dialog().yesno(L(30001), L(30238))

    ui = ModalUI()
    try:
        with api.session() as kino:
            exporter = make_exporter(kino, out_dir, cfg.getSettingBool("overwrite"))

            def progress(message, percent):
                ui.update(percent, (L(30202) % message) + "\n" + (L(30203) % (exporter.stats["movies"], exporter.stats["episodes"])))
                return not ui.cancelled()

            exporter.progress = progress
            stats = exporter.run_item(item_id, label)
            if exporter.last_item is not None:
                resolved = clean_text(get_clean_title(getattr(exporter.last_item, "title", "")))
                if resolved:
                    label = resolved
                mkind = item_kind(exporter.last_item)
            else:
                mkind = None

            new_total = stats["movies"] + stats["episodes"]
            ui.close()
            if exporter.cancelled:
                text = L(30205) % (stats["movies"], stats["episodes"])
            elif new_total == 0 and stats["existing"] == 0 and not exporter.errors:
                text = L(30206)
            else:
                text = L(30204) % (stats["movies"], stats["episodes"], stats["existing"], stats["skipped"], out_dir)
            if exporter.errors:
                text += "[CR][CR]" + (L(30251) % (label, exporter.errors))

            deleted = 0
            if not exporter.errors or new_total > 0 or stats["existing"] > 0:
                added = store.add(sub_id, label, mirror=mirror_on, kind="item", item_id=str(item_id), media_kind=mkind)
                sub = store.get(sub_id)
                deleted, reason = finish_sub(store, sub, exporter, new_total, True, out_dir)
                text += "[CR][CR]" + (L(30212) % label if added else L(30213))
                if deleted:
                    text += "[CR]" + (L(30228) % deleted)
                if reason:
                    text += "[CR]" + (L(30233) % (label, reason))
    except Exception as exc:  # noqa: BLE001
        ui.close()
        log("Einzel-Abo fehlgeschlagen: %r" % exc)
        xbmcgui.Dialog().ok(L(30001), L(30207) % exc)
        return
    xbmcgui.Dialog().ok(L(30001), text)
    refresh_library(new_total, deleted)


def sync_single_sub(sub_id):
    """Ein einzelnes bestehendes Abo (Ordner, Collection, Serie oder Film) manuell aktualisieren."""
    store = get_store()
    sub = store.get(sub_id)
    if not sub:
        return
    out_dir = output_dir()
    ui = ModalUI()
    try:
        with api.session() as kino:
            exporter = make_exporter(kino, out_dir, False)

            def progress(message, percent):
                ui.update(percent, (L(30202) % message) + "\n" + (L(30203) % (exporter.stats["movies"], exporter.stats["episodes"])))
                return not ui.cancelled()

            exporter.progress = progress
            stats = _run_sub_export(exporter, sub)
            new_total = stats["movies"] + stats["episodes"]
            deleted, reason = finish_sub(store, sub, exporter, new_total, True, out_dir)
            ui.close()

            if exporter.cancelled:
                text = L(30205) % (stats["movies"], stats["episodes"])
            else:
                text = L(30204) % (stats["movies"], stats["episodes"], stats["existing"], stats["skipped"], out_dir)
            if deleted:
                text += "[CR]" + (L(30228) % deleted)
            if exporter.errors:
                text += "[CR][CR]" + (L(30251) % (sub["label"], exporter.errors))
            if reason:
                text += "[CR]" + (L(30233) % (sub["label"], reason))
    except Exception as exc:  # noqa: BLE001
        ui.close()
        log("Abo-Aktualisierung fehlgeschlagen: %r" % exc)
        xbmcgui.Dialog().ok(L(30001), L(30207) % exc)
        return
    xbmcgui.Dialog().ok(L(30001), text)
    refresh_library(new_total, deleted)


def _subscribed_context_menu(sub, folder_id="", collection_id="", item_id="", label=""):
    """Schnellmenue im Kontextmenue, wenn Ordner, Collection oder Titel bereits abonniert ist."""
    store = get_store()
    mirror_on = bool(sub.get("mirror"))
    options = [
        L(30263),
        L(30264),
        L(30234) % (L(30235) if mirror_on else L(30236)),
        L(30239),
        L(30256),
    ]
    choice = xbmcgui.Dialog().select(L(30269) % sub["label"], options)
    if choice == 0:
        sync_single_sub(sub["id"])
    elif choice == 1:
        kind = sub.get("kind")
        if kind == "item":
            raw_id = item_id or sub.get("item_id") or sub["id"].split(":", 1)[-1]
            export_item(raw_id)
        elif kind == "collection":
            raw_id = collection_id or sub.get("collection_id") or sub["id"].split(":", 1)[-1]
            export_collection(raw_id, label or sub["label"], subscribe=False)
        else:
            export_folder(folder_id or sub["id"], label or sub["label"], subscribe=False)
    elif choice == 2:
        new_mirror = not mirror_on
        store.update(sub["id"], mirror=new_mirror)
        xbmcgui.Dialog().notification(
            L(30001),
            L(30234) % (L(30235) if new_mirror else L(30236)),
            xbmcgui.NOTIFICATION_INFO,
            4000,
        )
    elif choice == 3:
        remove_subscription(store, sub)


def _ids_from_path(path):
    """Extrahiert (folder_id, collection_id, item_id) aus einer plugin://video.kino.pub/ URL."""
    if not path:
        return "", "", ""
    parsed = urlparse(path)
    params = parse_qs(parsed.query)
    url_path = parsed.path.rstrip("/")

    folder_id = (params.get("folder_id") or params.get("folder-id") or [""])[0]
    collection_id = (params.get("collection_id") or params.get("collection-id") or [""])[0]
    item_id = (params.get("item_id") or params.get("item-id") or [""])[0]
    generic_id = (params.get("id") or [""])[0]

    # 1. Lesezeichen-Ordner: /bookmarks/<id> oder /bookmarks?id=<id>
    if not folder_id:
        match = re.search(r"/bookmarks/(\d+)(?:/|$)", url_path)
        if match:
            folder_id = match.group(1)
        elif url_path.endswith("/bookmarks") and generic_id:
            folder_id = generic_id

    # 2. Collections: /collections/<id>, /collections/view/<id>, /collections/view?id=<id>, /collection/<id>
    if not collection_id and not folder_id:
        match = re.search(r"/collections?(?:/view)?/(\d+)(?:/|$)", url_path)
        if match:
            collection_id = match.group(1)
        elif re.search(r"/collections?(?:/view)?$", url_path) and generic_id:
            collection_id = generic_id

    # 3. Einzelner Titel (Film/Serie): /item/<id>, /items/<id>, /view/<id>, /play/<id>, /seasons/<id>, /videos/<id>
    if not item_id and not folder_id and not collection_id:
        match = re.search(r"/(?:items?|view|play|seasons|videos)/(\d+)(?:/|$)", url_path)
        if match:
            item_id = match.group(1)
        elif generic_id:
            item_id = generic_id

    return folder_id, collection_id, item_id


def context_action():
    """Kontextmenue-Eintrag: Lesezeichen-Ordner, Collection oder einzelner Titel."""
    listitem = sys.listitem
    folder_id = listitem.getProperty("folder-id") or listitem.getProperty("folder_id")
    collection_id = listitem.getProperty("collection-id") or listitem.getProperty("collection_id")
    item_id = listitem.getProperty("id") or listitem.getProperty("item-id") or listitem.getProperty("item_id")

    candidates = [
        listitem.getPath(),
        xbmc.getInfoLabel("ListItem.FilenameAndPath"),
        xbmc.getInfoLabel("ListItem.Path"),
        xbmc.getInfoLabel("ListItem.FolderPath"),
    ]

    # Falls video.kino.pub bei einer Collection-Ansicht Property("id") fuer die Collection setzt:
    if item_id and not folder_id and not collection_id:
        for cand in candidates:
            if cand and re.search(r"/collections?(?:/view)?(?:/|\?|$)", cand) and not re.search(r"/(?:items?|view/\d|play|seasons|videos)/", cand):
                collection_id = item_id
                item_id = ""
                break

    if not folder_id and not collection_id and not item_id:
        for candidate in candidates:
            folder_id, collection_id, item_id = _ids_from_path(candidate)
            if folder_id or collection_id or item_id:
                break

    store = get_store()

    if folder_id:
        folder_id = str(folder_id)
        label = clean_text(listitem.getLabel())
        try:
            with api.session() as kino:
                titles = dict(api.bookmark_folders(kino) or [])
            label = titles.get(folder_id, label)
        except Exception as exc:  # noqa: BLE001 - Label aus der Liste reicht
            log("Ordnername nicht ermittelt: %r" % exc)
        existing = store.get(folder_id)
        if existing:
            _subscribed_context_menu(existing, folder_id=folder_id, label=label)
        else:
            export_folder(folder_id, label, subscribe=True)
    elif collection_id:
        collection_id = str(collection_id)
        label = clean_text(listitem.getLabel()) or ("Collection %s" % collection_id)
        existing = store.get(collection_sub_id(collection_id))
        if existing:
            _subscribed_context_menu(existing, collection_id=collection_id, label=label)
        else:
            choice = xbmcgui.Dialog().select(label, [L(30261), L(30262), L(30256)])
            if choice == 0:
                export_collection(collection_id, label, subscribe=False)
            elif choice == 1:
                export_collection(collection_id, label, subscribe=True)
    elif item_id:
        item_id = str(item_id)
        raw_label = clean_text(listitem.getLabel())
        display_label = clean_text(get_clean_title(raw_label)) or raw_label or item_id
        existing = store.get(item_sub_id(item_id))
        if existing:
            _subscribed_context_menu(existing, item_id=item_id, label=display_label)
        else:
            choice = xbmcgui.Dialog().select(display_label, [L(30261), L(30262), L(30256)])
            if choice == 0:
                export_item(item_id)
            elif choice == 1:
                subscribe_item(item_id, raw_label)
    else:
        log("Keine ID ermittelt (paths=%r)" % (candidates,))
        xbmcgui.Dialog().notification(L(30001), L(30252), xbmcgui.NOTIFICATION_ERROR)


# ------------------------------------------------------------- Alle Abos
def sync_all(mode="manual"):
    """Aktualisiert alle Abos. mode: "manual" (Dialog mit Abbrechen) oder "auto" (Hintergrund)."""
    store = get_store()
    subs = store.subscriptions()
    manual = mode == "manual"
    level = 2 if manual else addon().getSettingInt("auto_notify")

    if not subs:
        if manual:
            xbmcgui.Dialog().ok(L(30001), L(30214))
        return None

    out_dir = output_dir()

    ui = ModalUI() if manual else AutoUI(level)
    totals = {"movies": 0, "episodes": 0, "existing": 0, "skipped": 0, "deleted": 0}
    warnings = []
    cancelled = False

    try:
        with api.session() as kino:
            for index, sub in enumerate(subs, 1):
                prefix = L(30211) % (index, len(subs), sub["label"])
                base = (index - 1) * 100.0 / len(subs)
                exporter = make_exporter(kino, out_dir, False)  # Auto-Update ueberschreibt nie

                def progress(message, percent, prefix=prefix, base=base, exporter=exporter):
                    done = totals["movies"] + exporter.stats["movies"], totals["episodes"] + exporter.stats["episodes"]
                    ui.update(int(base + percent / float(len(subs))), prefix + "\n" + message + "\n" + (L(30203) % done))
                    return not ui.cancelled()

                exporter.progress = progress
                stats = _run_sub_export(exporter, sub)
                for key in ("movies", "episodes", "existing", "skipped"):
                    totals[key] += stats[key]
                deleted, reason = finish_sub(store, sub, exporter, stats["movies"] + stats["episodes"], manual, out_dir)
                totals["deleted"] += deleted
                if exporter.errors:
                    warnings.append(L(30251) % (sub["label"], exporter.errors))
                if reason:
                    warnings.append(L(30233) % (sub["label"], reason))
                if exporter.cancelled:
                    cancelled = True
                    break
    except Exception as exc:  # noqa: BLE001
        log("Synchronisation fehlgeschlagen: %r" % exc)
        ui.close()
        if manual:
            xbmcgui.Dialog().ok(L(30001), L(30207) % exc)
        elif level >= 1:
            xbmcgui.Dialog().notification(L(30001), L(30207) % exc, xbmcgui.NOTIFICATION_ERROR, 8000)
        return None
    ui.close()

    new_total = totals["movies"] + totals["episodes"]
    if not cancelled:
        store.set_last_auto(time.time())
    long_text = L(30217) % (len(subs), totals["movies"], totals["episodes"], totals["existing"])
    short_text = (L(30215) % (totals["movies"], totals["episodes"])) if new_total else L(30216)
    if totals["deleted"]:
        long_text += "[CR]" + (L(30228) % totals["deleted"])
        short_text += ", " + (L(30227) % totals["deleted"])
    if warnings and manual:
        long_text += "[CR][CR]" + "[CR]".join(warnings)
    ui.summary(long_text, short_text)
    if warnings and not manual and level >= 1:
        for warning in warnings:
            xbmcgui.Dialog().notification(L(30001), warning, xbmcgui.NOTIFICATION_WARNING, 8000)

    refresh_library(new_total, totals["deleted"])
    return totals


# ------------------------------------------------------------- Verwaltung
def manage():
    store = get_store()
    first = True
    while True:
        subs = store.subscriptions()
        if not subs:
            if first:
                xbmcgui.Dialog().ok(L(30001), L(30214))
            return
        first = False

        def when(sub):
            if not sub.get("last_run"):
                return L(30221)
            return time.strftime("%Y-%m-%d %H:%M", time.localtime(sub["last_run"]))

        labels = [
            (L(30219) % (s["label"] + _sub_type_badge(s), when(s), s.get("last_new", 0)))
            + (L(30237) if s.get("mirror") else "")
            for s in subs
        ]
        index = xbmcgui.Dialog().select(L(30218), labels)
        if index < 0:
            return
        sub = subs[index]
        mirror_on = bool(sub.get("mirror"))
        options = [L(30268), L(30234) % (L(30235) if mirror_on else L(30236)), L(30239), L(30240)]
        choice = xbmcgui.Dialog().select(sub["label"], options)
        if choice == 0:
            sync_single_sub(sub["id"])
        elif choice == 1:
            store.update(sub["id"], mirror=not mirror_on)
        elif choice == 2:
            remove_subscription(store, sub)


def browse():
    """Lesezeichen-Ordner von kino.pub anzeigen und exportieren (ohne Kontextmenue)."""
    try:
        with api.session() as kino:
            folders = api.bookmark_folders(kino)
    except Exception as exc:  # noqa: BLE001
        log("Ordnerliste fehlgeschlagen: %r" % exc)
        folders = None
    if folders is None:
        xbmcgui.Dialog().ok(L(30001), L(30245))
        return
    if not folders:
        xbmcgui.Dialog().ok(L(30001), L(30247))
        return

    while True:
        index = xbmcgui.Dialog().select(L(30241), [title for _, title in folders])
        if index < 0:
            return
        folder_id, title = folders[index]
        choice = xbmcgui.Dialog().select(title, [L(30242), L(30243), L(30244)])
        if choice == 0:
            export_folder(folder_id, title, subscribe=False)
        elif choice == 1:
            export_folder(folder_id, title, subscribe=True)


def main_menu():
    choice = xbmcgui.Dialog().select(L(30001), [L(30241), L(30222), L(30223), L(30118), L(30224)])
    if choice == 0:
        browse()
    elif choice == 1:
        sync_all("manual")
    elif choice == 2:
        manage()
    elif choice == 3:
        choose_output_dir()
    elif choice == 4:
        addon().openSettings()


# ----------------------------------------------------------------- Service
def run_service():
    log("Service gestartet (Version %s)" % addon().getAddonInfo("version"))
    output_dir()  # leeres Feld sofort mit dem Standard-Zielordner fuellen
    monitor = xbmc.Monitor()
    if monitor.waitForAbort(STARTUP_DELAY):  # Kodi kurz hochfahren lassen
        return
    start_pending = True
    while not monitor.abortRequested():
        mode = addon().getSettingInt("auto_update")
        store = get_store()
        if store.subscriptions() and schedule.is_due(mode, time.time(), store.last_auto(), start_pending):
            if xbmc.Player().isPlaying():
                log("Auto-Update verschoben: Wiedergabe laeuft")
            else:
                log("Auto-Update startet (Modus %d)" % mode)
                start_pending = False
                try:
                    sync_all("auto")
                except Exception as exc:  # noqa: BLE001 - Service darf nie abstuerzen
                    log("Auto-Update fehlgeschlagen: %r" % exc)
        elif mode != schedule.ON_START:
            start_pending = False
        if monitor.waitForAbort(600):
            break
