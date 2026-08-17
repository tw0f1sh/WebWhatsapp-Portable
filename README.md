# WhatsApp Web Portable – Version 5.3

## Struktur

- `Setup.bat` – Ersteinrichtung.
- `Features.bat` – Start, Update, Reparatur, Theme, Mikrofon, Profilreset und EXE-Build.
- `WhatsAppWeb.pyw` – eigentliche App sowie Setup-/Wartungslogik.
- `assets\whatsapp_web_py.ico` – Icon für Python-/Setup-Betrieb und EXE-Build.

## Setup

Python 3.14.X oder höher wird benötigt.

1. ZIP in einen normalen beschreibbaren Ordner entpacken.
2. `Setup.bat` starten.
3. Danach `WhatsApp Web Portable.lnk` verwenden.

Das normale `Setup.bat` verlinkt bewusst immer den aktuellen `WhatsAppWeb.pyw`-Stand. Eine eventuell noch im Ordner liegende ältere `WhatsAppWebPortable.exe` kann dadurch die neue Version nicht mehr unbemerkt überstimmen. Erst **Features → 11** erstellt die aktuelle EXE und stellt den Shortcut anschließend auf diese EXE um.

Das Setup erzeugt/aktualisiert:

- `.venv` – lokale Python-Umgebung
- `runtime\playwright-browsers` – Chromium
- `data\profile` – WhatsApp-Profil/Login
- `data\config.json` – Einstellungen
- `data\runtime.log` – Betriebs-/Fehlerlog

Darkmode und Mikrofon für WhatsApp Web werden beim Setup aktiviert. Die Kamera wird nicht pauschal freigegeben.

## Downloads / Speichern unter

WhatsApp-Downloads werden über Playwright abgefangen und über den nativen Windows-Dialog **Speichern unter** gespeichert. Beim ersten Mal ist der Windows-Desktop Standardordner, danach der zuletzt verwendete Ordner.

## Portable EXE

`Features.bat` → **11** erzeugt `WhatsAppWebPortable.exe`.

Die One-File-EXE integriert:

- den App-Code aus `WhatsAppWeb.pyw`,
- die Setup-Logik,
- eine eingebettete Kopie von `Setup.bat`,
- das Icon als EXE-Ressource und eingebettetes Asset.

Beim ersten Start legt die EXE die veränderliche Runtime neben sich an und richtet `.venv`, Playwright/Chromium, Darkmode, Mikrofon und Shortcut ein. Playwright und Chromium bleiben absichtlich außerhalb der EXE, damit sie unabhängig von der EXE aktualisiert werden können.

Im EXE-Modus wird die eigentliche App jetzt über `python.exe` mit `CREATE_NO_WINDOW` gestartet statt über `pythonw.exe`. Es erscheint weiterhin **kein CMD-Fenster**, aber Interpreterfehler können zusätzlich in `data\python-child.log` erfasst werden.

Für das Anlegen/Aktualisieren der externen `.venv` wird weiterhin ein installiertes Python 3 (`py.exe` oder `python.exe`) benötigt.

## Diagnose

Falls ein Start weiterhin fehlschlägt, sind relevant:

- `data\runtime.log`
- bei EXE-Start zusätzlich `data\python-child.log`

Die letzten Zeilen werden bei einem fehlgeschlagenen EXE-Start automatisch im Fehlerdialog angezeigt.
