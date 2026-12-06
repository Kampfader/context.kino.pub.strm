"""Wann ist die automatische Aktualisierung faellig? (reine Logik, ohne Kodi)"""

# Werte der Einstellung "auto_update"
OFF, ON_START, EVERY_6H, EVERY_12H, DAILY, WEEKLY = range(6)
INTERVAL_HOURS = {EVERY_6H: 6, EVERY_12H: 12, DAILY: 24, WEEKLY: 168}


def is_due(mode, now, last_auto, start_pending):
    """
    mode          Wert der Einstellung (0-5)
    now           aktuelle Zeit (Sekunden)
    last_auto     Zeitpunkt der letzten Aktualisierung (Sekunden, 0 = noch nie)
    start_pending True, solange der Lauf "beim Kodi-Start" noch nicht stattgefunden hat
    """
    if mode == OFF:
        return False
    if mode == ON_START:
        return bool(start_pending)
    hours = INTERVAL_HOURS.get(mode)
    return bool(hours) and (now - last_auto) >= hours * 3600
