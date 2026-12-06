# STRM Sync Kino.watch

<details>
<summary>🇬🇧 <b>English</b></summary>

A Kodi add-on that exports movies, TV shows, bookmark folders, and collections from the kino.pub add-on (`video.kino.pub`) as `.strm` files and keeps them synced with your local Kodi library.

### Features
- **Context Menu (`Sync as STRM`):** One-time export or persistent subscription directly from bookmark folders, collections, TV shows, or movies in `video.kino.pub`.
- **Kodi Library Layout:** Organizes files into `Movies/` and `Shows/Season XX/` (cleaning bilingual titles) for automatic TMDB scraping.
- **Auto-Sync & Mirror Mode:** Scheduled background updates (startup, 6/12/24h, weekly) with optional removal of vanished titles (protected by a safety threshold).
- **Management Menu:** Browse bookmark folders, trigger manual syncs, toggle mirror mode, or unsubscribe (with optional `.strm` file cleanup).

### Requirements
- **Kodi 20 (Nexus) or Kodi 21 (Omega)** (Python 3)
- Installed & logged-in **kino.pub add-on (`video.kino.pub` v3.6.2+)**

### Quick Setup
1. Download the add-on ZIP via **[Download ZIP](https://github.com/Kampfader/context.kino.pub.strm/archive/refs/heads/main.zip)** (or click **Code → Download ZIP** at the top of this page) and install it in Kodi via **Add-ons → Install from zip file**.
2. Open the add-on settings and choose your output folder under **General → Change output folder...** (default: `special://profile/KinoWatch-Library`).
3. Add the generated **`Movies`** and **`Shows`** folders as video sources in Kodi (**Media → Library → Videos → Add videos...**) with the matching scrapers.

### Folder Structure
~~~text
KinoWatch-Library/
├── Movies/Movie Title (Year)/Movie Title (Year).strm
└── Shows/Show Title/Season 01/Show Title - S01E01 - Episode Title.strm
~~~

### Disclaimer & License
Unofficial community add-on, not affiliated with kino.pub. Creates `.strm` shortcuts only; no video files are downloaded or hosted. Licensed under the [MIT License](LICENSE).

</details>

<details>
<summary>🇩🇪 <b>Deutsch</b></summary>

Ein Kodi-Add-on, das Filme, Serien, Lesezeichen-Ordner und Collections aus dem kino.pub-Add-on (`video.kino.pub`) als `.strm`-Dateien exportiert und automatisch mit deiner Kodi-Bibliothek synchronisiert.

### Funktionen
- **Kontextmenü (`Als STRM synchronisieren`):** Einmaliger Export oder dauerhaftes Abo direkt auf Lesezeichen-Ordnern, Collections, Serien oder Filmen in `video.kino.pub`.
- **Kodi-Bibliotheksstruktur:** Sortiert Dateien automatisch in `Movies/` und `Shows/Season XX/` (bereinigt zweisprachige Titel) für zuverlässiges Scraping.
- **Auto-Sync & Spiegel-Modus:** Geplante Hintergrund-Updates (Kodi-Start, 6/12/24 Std., wöchentlich) und optionales Entfernen verschwundener Titel inklusive Sicherheitsgrenze.
- **Abo-Verwaltung:** Lesezeichen-Ordner durchsuchen, Abos manuell aktualisieren, Spiegel-Modus umschalten oder Abos inkl. `.strm`-Dateien löschen.

### Voraussetzungen
- **Kodi 20 (Nexus) oder Kodi 21 (Omega)** (Python 3)
- Installiertes & eingeloggtes **kino.pub-Add-on (`video.kino.pub` ab v3.6.2)**

### Kurzanleitung
1. Lade das Add-on über **[ZIP herunterladen](https://github.com/Kampfader/context.kino.pub.strm/archive/refs/heads/main.zip)** (oder oben über **Code → Download ZIP**) herunter und installiere es in Kodi über **Add-ons → Aus ZIP-Datei installieren**.
2. Lege in den Add-on-Einstellungen unter **Allgemein → Zielordner ändern ...** den Speicherort fest (Standard: `special://profile/KinoWatch-Library`).
3. Füge die erzeugten Unterordner **`Movies`** und **`Shows`** unter **Medien → Bibliothek → Videos → Videos hinzufügen...** mit dem jeweiligen Scraper als Videoquellen hinzu.

### Ordnerstruktur
~~~text
KinoWatch-Library/
├── Movies/Filmname (Jahr)/Filmname (Jahr).strm
└── Shows/Serienname/Season 01/Serienname - S01E01 - Episodentitel.strm
~~~

### Hinweis & Lizenz
Inoffizielles Community-Add-on ohne Verbindung zu kino.pub. Es werden keine Videodateien heruntergeladen oder gehostet, sondern nur `.strm`-Verknüpfungen erstellt. Veröffentlicht unter der [MIT-Lizenz](LICENSE).

</details>