# -*- coding: utf-8 -*-
"""Zugriff auf die kino.pub-API ueber das installierte Addon video.kino.pub.

Das Addon video.kino.pub erwartet beim Start, dass es selbst "das laufende Addon" ist
(xbmcaddon.Addon() ohne ID und sys.argv). Das wird hier nur fuer die Dauer einer
Sitzung vorgetaeuscht und danach immer wieder zurueckgesetzt.
"""
import contextlib
import sys

import xbmc
import xbmcaddon
import xbmcvfs

KINO_ID = "video.kino.pub"


class KinoError(Exception):
    pass


def log(msg, level=xbmc.LOGINFO):
    xbmc.log("[context.kino.pub.strm] %s" % msg, level)


@contextlib.contextmanager
def session():
    """Liefert das kino.pub-Plugin-Objekt. Alle API-Aufrufe muessen innerhalb des with-Blocks laufen."""
    original_addon = xbmcaddon.Addon
    original_argv = sys.argv[:]

    def patched_addon(id=None):
        if id is None:
            return original_addon(KINO_ID)
        return original_addon(id)

    xbmcaddon.Addon = patched_addon
    sys.argv[:] = ["plugin://%s/" % KINO_ID, "1", ""]
    try:
        try:
            kino_path = xbmcvfs.translatePath(original_addon(KINO_ID).getAddonInfo("path"))
            if kino_path not in sys.path:
                sys.path.append(kino_path)
            from resources.lib.plugin import Plugin
            plugin = Plugin()
        except Exception as exc:  # noqa: BLE001
            log("kino.pub konnte nicht geladen werden: %r" % exc, xbmc.LOGERROR)
            raise KinoError("kino.pub: %s" % exc)
        yield plugin
    finally:
        sys.argv[:] = original_argv
        xbmcaddon.Addon = original_addon


def bookmark_folders(kino):
    """Liste von (id, titel) aller Lesezeichen-Ordner; None bei einem Fehler."""
    try:
        response = kino.client("bookmarks").get()
    except Exception as exc:  # noqa: BLE001
        log("Lesezeichen-Ordner konnten nicht geladen werden: %r" % exc, xbmc.LOGERROR)
        return None
    folders = []
    for folder in response.get("items", []):
        folder_id = folder.get("id")
        if folder_id is None:
            continue
        folders.append((str(folder_id), str(folder.get("title") or folder_id)))
    return folders


def folder_pages(kino, folder_id):
    """Generator: (items, seite, seiten_gesamt) fuer jede Seite eines Lesezeichen-Ordners."""
    page = 1
    while True:
        response = kino.items.get("bookmarks/%s" % folder_id, data={"page": page})
        pagination = response.pagination
        total = int(pagination["total"]) if pagination else 1
        yield response.items, page, total
        if pagination and int(pagination["current"]) < total:
            page += 1
        else:
            return


def collection_pages(kino, collection_id):
    """Generator: (items, seite, seiten_gesamt) fuer eine kino.pub-Collection."""
    page = 1
    while True:
        try:
            response = kino.items.get("collections/view", data={"id": collection_id, "page": page})
        except Exception:  # noqa: BLE001
            response = kino.items.get("collections/%s" % collection_id, data={"page": page})
        pagination = response.pagination
        total = int(pagination["total"]) if pagination else 1
        yield response.items, page, total
        if pagination and int(pagination["current"]) < total:
            page += 1
        else:
            return


def load_item(kino, item_id):
    """Vollstaendiges Item (alle Staffeln/Links) laden."""
    return kino.items.instantiate_from_item_id(item_id)
