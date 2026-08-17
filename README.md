# WhatsApp Web Portable v5.5

Schlanke portable Windows-Version auf Basis von Python, Playwright und Chromium.

## Dateien

- `WhatsAppWeb.pyw` – App, Setup-/Runtime-/Taskleistenlogik und EXE-Build.
- `Setup.bat` – Erstinstallation: lokale `.venv`, Playwright/Chromium, Darkmode, Mikrofon und Shortcut.
- `Features.bat` – Wartung, Theme, Mikrofon, Reparatur, Shortcut und EXE-Build.
- `assets\whatsapp_web_py.ico` – WhatsApp-Icon.
- `WhatsApp Web Portable.lnk` – wird durch Setup bzw. die EXE erzeugt.

## EXE Self-Heal

Die über `Features.bat` → **11** erzeugte `WhatsAppWebPortable.exe` enthält:

- `WhatsAppWeb.pyw`
- `Setup.bat`
- `Features.bat`
- `assets\whatsapp_web_py.ico`
- die komplette Setup-/Self-Heal-Logik

Beim EXE-Start werden fehlende Dateien selbst repariert:

- `runtime\app\WhatsAppWeb.pyw` wird aus der EXE immer auf den EXE-Stand gebracht;
- fehlende `WhatsAppWeb.pyw`, `Setup.bat` und `Features.bat` im Hauptordner werden wiederhergestellt;
- ein fehlendes Icon wird wiederhergestellt;
- eine fehlende oder wegen EXE-Version/Ordnerpfad veraltete `WhatsApp Web Portable.lnk` wird automatisch neu erzeugt;
- eine fehlende `.venv` wird neu angelegt; Playwright/Chromium können weiterhin extern aktualisiert/repariert werden.

Vorhandene Quell-BAT/PYW-Dateien im Hauptordner werden von einer älteren EXE **nicht überschrieben**. Damit kann eine alte EXE keinen neueren manuellen Quellstand zurückstufen.

## Setup

`Setup.bat` ausführen. Es richtet Darkmode und Mikrofon direkt ein und erstellt die Verknüpfung im selben Ordner.

## Features

`Features.bat` enthält:

1. WhatsApp starten
2. Playwright + Chromium aktualisieren
3. hängende eigene Prozesse / Profil-Lock reparieren
4. Shortcut neu erstellen / Taskleisten-ID setzen
5.–7. Dark / Light / System
8.–9. Mikrofon an / aus
10. Profil/Login löschen
11. Portable EXE bauen

## Download / Voice / Anrufe

Downloads werden über Playwright abgefangen und über einen nativen Windows-Speichern-Dialog gespeichert; Standard ist beim ersten Mal der Desktop. Mikrofon wird nur für `https://web.whatsapp.com` freigegeben. Die Kamera wird nicht pauschal freigegeben.

## Diagnose

- `data\runtime.log` – App-/Setup-/Self-Heal-Protokoll
- `data\python-child.log` – frühe Fehler beim EXE-Kindprozess
