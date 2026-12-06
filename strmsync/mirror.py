"""Spiegel-Modus: Welche .strm-Dateien duerfen geloescht werden? (reine Logik, ohne Kodi)

Grundsaetze
  - Nur Dateien, die dieses Addon fuer das Abo angelegt hat (Dateiliste pro Abo).
  - Nie bei unvollstaendigem Durchlauf (Fehler, Abbruch).
  - Nie, wenn gar nichts gefunden wurde (z. B. kino.pub nicht eingeloggt).
  - Nie, wenn unverhaeltnismaessig viele Dateien verschwinden (Prozent-Schutz).
  - Dateien, die auch einem anderen Abo gehoeren, bleiben erhalten.
"""

SAFE_PREFIX = "plugin://video.kino.pub"
MIN_TRACKED_FOR_RATIO = 5

INCOMPLETE = "incomplete"
EMPTY = "empty"
TOO_MANY = "too_many"


def adopt(found, written, tracked, read):
    """Dateiliste des Abos nach einem Lauf: bisherige + neu geschriebene + identische vorhandene.

    Vorhandene Dateien, deren Inhalt genau der gefundenen URL entspricht, werden uebernommen
    (so funktionieren auch Abos aus Version 1.1 ohne erneuten Export)."""
    result = set(tracked)
    for path, url in found.items():
        if path in result:
            continue
        if path in written:
            result.add(path)
            continue
        text = read(path)
        if text is not None and text.strip() == url:
            result.add(path)
    return result


def plan(tracked, found, owned_elsewhere, complete, max_percent, force=False):
    """
    Liefert {"removed", "delete", "forget", "blocked"}.
      removed  verfolgte Dateien, die nicht mehr gefunden wurden
      delete   davon wirklich zu loeschen
      forget   davon nur aus der Liste streichen (gehoeren auch einem anderen Abo)
      blocked  None oder Grund, warum nichts geloescht wird
    force umgeht EMPTY/TOO_MANY (bewusste Bestaetigung), niemals INCOMPLETE.
    """
    removed = sorted(p for p in tracked if p not in found)
    result = {"removed": removed, "delete": [], "forget": [], "blocked": None}
    if not removed:
        return result

    if not complete:
        result["blocked"] = INCOMPLETE
    elif not force:
        if not found:
            result["blocked"] = EMPTY
        elif len(tracked) >= MIN_TRACKED_FOR_RATIO and len(removed) * 100 > max_percent * len(tracked):
            result["blocked"] = TOO_MANY
    if result["blocked"]:
        return result

    for path in removed:
        (result["forget"] if path in owned_elsewhere else result["delete"]).append(path)
    return result


def is_ours(content):
    """Nur Dateien loeschen, die noch wie unsere aussehen (eine kino.pub-Plugin-URL)."""
    return content is not None and content.strip().startswith(SAFE_PREFIX)
