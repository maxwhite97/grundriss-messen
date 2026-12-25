# Grundriss-Messen

Windows-Programm, mit dem du in Grundrissen Strecken und Flächen misst. Plan laden, Maßstab festlegen, losmessen.

## Funktionen

- Öffnet PDF, JPG, PNG, BMP und TIFF, auch mehrseitige PDFs
- Maßstab über eine bekannte Strecke kalibrieren oder als 1:x eingeben
- Strecken mit Teil- und Gesamtlänge, Flächen mit Umfang
- Einrasten auf vorhandene Punkte, mit Shift waagerecht oder senkrecht
- Knotenpunkte nachträglich verschieben, Messungen einfärben
- Projekte speichern und öffnen (`.gmp`), Export als CSV für Excel
- Warnung, wenn sich die Linien einer Fläche überkreuzen

## Herunterladen

Die fertige `Grundriss-Messen.exe` für Windows findest du unter [Releases](https://github.com/maxwhite97/grundriss-messen/releases/latest). Du brauchst dafür kein Python und musst nichts installieren.

Die Datei ist nicht signiert, deshalb kann Windows beim ersten Start warnen.

## Mit Python starten oder selbst bauen

Du brauchst Windows und Python 3.10 oder neuer von [python.org](https://www.python.org/downloads/). Hake beim Installieren „Add Python to PATH“ an. Lade das Projekt über **Code → Download ZIP** herunter und entpacke es.

- **Direkt starten:** `start_ohne_exe.bat` doppelklicken. Fehlende Pakete werden installiert.
- **Eigene .exe bauen:** `build_exe.bat` doppelklicken. Danach liegt `Grundriss-Messen.exe` im Ordner `dist` und läuft auch ohne Python.

## Bedienung

| Aktion | So geht's |
| --- | --- |
| Punkt setzen | Linksklick |
| Messung beenden | Doppelklick, Enter oder Rechtsklick |
| Fläche schließen | Ersten Punkt anklicken |
| Letzten Punkt zurücknehmen | Backspace |
| Abbrechen | Esc |
| Ausgewählte Messung löschen | Entf |
| Zoomen | Mausrad |
| Ansicht schieben | Mittlere Maustaste oder Werkzeug „Verschieben“ |
| Knotenpunkt verschieben | Werkzeug „Verschieben“, Punkt ziehen |
| Plan / Projekt öffnen | Strg+O / Strg+Umschalt+O |
| Projekt speichern | Strg+S |

## Hinweise zur Genauigkeit

- Ein Maßstab wie 1:100 stimmt nur, wenn das PDF im Originalpapierformat vorliegt. Bei Bildern und Scans bitte kalibrieren, am besten an einer möglichst langen Strecke.
- Hineingezoomt setzt du Punkte genauer.
- Die Projektdatei enthält nur die Messdaten und einen Verweis auf den Plan (auch dessen Speicherort), nicht den Plan selbst.

## Verwendete Bibliotheken

[PyMuPDF](https://github.com/pymupdf/PyMuPDF) (AGPL-3.0) und [Pillow](https://github.com/python-pillow/Pillow)

## Lizenz

[GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0). Du darfst das Programm nutzen, ändern und weitergeben. Gibst du es weiter, auch verändert, muss der Quellcode unter derselben Lizenz verfügbar sein.
