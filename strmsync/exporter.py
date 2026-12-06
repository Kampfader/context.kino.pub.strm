# -*- coding: utf-8 -*-
"""STRM-Export-Logik (ohne Kodi-Abhaengigkeiten, daher testbar).

Die Daten kommen ueber die API des Addons video.kino.pub (Lesezeichen-Ordner, Collections und Einzeltitel).
Fuer jeden Film und jede Folge wird eine .strm-Datei mit der Plugin-URL geschrieben.

Ordnerstruktur (Kodi-Bibliothek):
  Movies/Titel (Jahr)/Titel (Jahr).strm
  Shows/Serie/Season 01/Serie - S01E02 - Titel.strm
"""
import re

TAG_RE = re.compile(r"\[/?(?:B|I|UPPERCASE|LOWERCASE|CAPITALIZE|LIGHT|CR|COLOR[^\]]*)\]", re.I)
ILLEGAL_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
SPACES_RE = re.compile(r"\s+")


def clean_text(value):
    """Kodi-Formatierung ([B], [COLOR red] ...) entfernen."""
    return TAG_RE.sub("", value or "").strip()


def clean_name(value, default="Unbenannt"):
    """Dateisystem-taugliche Namen (Windows/Linux)."""
    name = ILLEGAL_RE.sub("", clean_text(value))
    name = SPACES_RE.sub(" ", name).strip(" .")
    return name or default


def get_clean_title(title):
    """Zweisprachige Titel ("Original / Deutsch"): nur den Teil nach dem letzten '/' behalten."""
    if not title:
        return "Unbekannt"
    title = str(title)
    if "/" in title:
        title = title.split("/")[-1]
    return title.strip() or "Unbekannt"


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class Entry:
    """Eine zu schreibende .strm-Datei."""

    def __init__(self, kind, path, url):
        self.kind = kind  # "movies" oder "episodes"
        self.path = path
        self.url = url


class Plan:
    """Alle Dateien eines kino.pub-Titels plus der Ordner, der zu ihm gehoert."""

    def __init__(self, kind, root, entries):
        self.kind = kind  # "movie", "tvshow", "multi" oder None
        self.root = root
        self.entries = entries


def item_kind(item):
    mediatype = getattr(item, "mediatype", "")
    if mediatype == "tvshow" or hasattr(item, "seasons"):
        return "tvshow"
    if hasattr(item, "videos") and mediatype != "movie":
        return "multi"  # Mehrteiler / Miniserie
    if mediatype == "movie":
        return "movie"
    return None


def _episode(join, root, show, season, number, title, url):
    name = "%s - S%02dE%02d - %s.strm" % (show, season, number, title)
    return Entry("episodes", join(root, "Season %02d" % season, name), url)


def plan_item(item, out_dir, join):
    """Welche .strm-Dateien gehoeren zu diesem (vollstaendig geladenen) kino.pub-Item?"""
    kind = item_kind(item)
    title = clean_name(get_clean_title(getattr(item, "title", "")))

    if kind == "tvshow":
        root = join(out_dir, "Shows", title)
        entries = []
        for season in item.seasons:
            season_num = _int(getattr(season, "index", None))
            for episode in season.episodes:
                number = _int(getattr(episode, "index", None))
                ep_title = clean_name(get_clean_title(getattr(episode, "title", None) or "Episode %d" % number))
                url = getattr(episode, "url", None)
                if url:
                    entries.append(_episode(join, root, title, season_num, number, ep_title, url))
        return Plan(kind, root, entries)

    if kind == "multi":
        root = join(out_dir, "Shows", title)
        entries = []
        for video in item.videos:
            number = _int(getattr(video, "index", None))
            ep_title = clean_name(get_clean_title(getattr(video, "title", None) or "Teil %d" % number))
            url = getattr(video, "url", None)
            if url:
                entries.append(_episode(join, root, title, 1, number, ep_title, url))
        return Plan(kind, root, entries)

    if kind == "movie":
        info = getattr(item, "video_info", None)
        year = _int(info.get("year") if isinstance(info, dict) else None)
        base = "%s (%d)" % (title, year) if year > 0 else title
        root = join(out_dir, "Movies", base)
        url = getattr(item, "url", None)
        entries = [Entry("movies", join(root, base + ".strm"), url)] if url else []
        return Plan(kind, root, entries)

    return Plan(None, join(out_dir, "Other"), [])


class Exporter:
    """
    pages(folder_id) -> Generator von (items, seite, seiten_gesamt); wirft bei Fehlern
    load(item_id)    -> vollstaendiges kino.pub-Item; wirft bei Fehlern
    fs               -> Objekt mit join(base, *parts), exists(path), write(path, text)
    progress(msg, percent) -> False zum Abbrechen
    """

    def __init__(self, pages, load, fs, out_dir, overwrite=False, progress=None, log=None, collection_pages=None):
        self.pages = pages
        self.collection_pages = collection_pages
        self.load = load
        self.fs = fs
        self.out_dir = out_dir
        self.overwrite = overwrite
        self.progress = progress or (lambda msg, percent: True)
        self.log = log or (lambda msg: None)
        self.cancelled = False
        self.errors = 0       # Seiten/Titel, die nicht geladen werden konnten
        self.found = {}       # Zielpfad -> URL aller gefundenen Eintraege
        self.written = set()  # Zielpfade, die in diesem Lauf neu geschrieben wurden
        self.stats = {"movies": 0, "episodes": 0, "existing": 0, "skipped": 0}
        self.last_item = None

    @property
    def complete(self):
        """True, wenn der Durchlauf alles gesehen hat (Voraussetzung fuer den Spiegel-Modus)."""
        return not (self.cancelled or self.errors)

    # ------------------------------------------------------------------ public
    def _run_paged(self, page_iter, source_desc, label=""):
        try:
            for items, page, pages in page_iter:
                count = max(len(items), 1)
                pages = max(pages, 1)
                for index, simple in enumerate(items):
                    title = clean_text(get_clean_title(getattr(simple, "title", ""))) or label
                    percent = int(((page - 1) + index / float(count)) * 100 / pages)
                    if not self.progress(title, min(percent, 99)):
                        self.cancelled = True
                        return self.stats
                    try:
                        item = self.load(simple.item_id)
                    except Exception as exc:  # noqa: BLE001 - weiter mit dem naechsten Titel
                        self.errors += 1
                        self.log("Titel %s konnte nicht geladen werden: %r" % (getattr(simple, "item_id", "?"), exc))
                        continue
                    self.add_item(item)
        except Exception as exc:  # noqa: BLE001 - Seite konnte nicht geladen werden
            self.errors += 1
            self.log("%s: Abruf fehlgeschlagen: %r" % (source_desc, exc))
        return self.stats

    def run_folder(self, folder_id, label=""):
        """Alle Titel eines Lesezeichen-Ordners exportieren."""
        return self._run_paged(self.pages(folder_id), "Ordner %s" % folder_id, label)

    def run_collection(self, collection_id, label=""):
        """Alle Titel einer Collection exportieren."""
        if not self.collection_pages:
            self.errors += 1
            self.log("Collection %s: Kein Collection-Loader konfiguriert" % collection_id)
            return self.stats
        return self._run_paged(self.collection_pages(collection_id), "Collection %s" % collection_id, label)

    def run_item(self, item_id, label=""):
        """Einzelnen abonnierten Titel (Serie oder Film) exportieren/aktualisieren."""
        title_hint = clean_text(label) or str(item_id)
        if not self.progress(title_hint, 10):
            self.cancelled = True
            return self.stats
        try:
            item = self.load(item_id)
        except Exception as exc:  # noqa: BLE001
            self.errors += 1
            self.log("Titel %s konnte nicht geladen werden: %r" % (item_id, exc))
            return self.stats
        self.last_item = item
        title = clean_text(get_clean_title(getattr(item, "title", ""))) or title_hint
        if not self.progress(title, 60):
            self.cancelled = True
            return self.stats
        self.add_item(item)
        self.progress(title, 100)
        return self.stats

    def add_item(self, item):
        """Dateien eines einzelnen, vollstaendig geladenen Titels schreiben."""
        self.last_item = item
        plan = plan_item(item, self.out_dir, self.fs.join)
        if not plan.entries:
            self.stats["skipped"] += 1
            return plan
        for entry in plan.entries:
            if entry.path in self.found:
                self.stats["skipped"] += 1  # Duplikat (Titel in mehreren Ordnern)
                continue
            self.found[entry.path] = entry.url
            if self.fs.exists(entry.path) and not self.overwrite:
                self.stats["existing"] += 1
                continue
            self.fs.write(entry.path, entry.url + "\n")
            self.written.add(entry.path)
            self.stats[entry.kind] += 1
        return plan
