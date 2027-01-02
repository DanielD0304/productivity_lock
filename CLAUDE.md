# Productivity Lock

Sperrt Ablenkungen auf PC und Handy, bis die Aufgaben des Tages erledigt sind. Python-Dienst (Windows), Browser-Erweiterung
und Android-App. Verhalten und Einstellungen stehen in `README.md`, Produkt und Gestaltung in `PRODUCT.md` und `DESIGN.md`.
Lies dort nur den Abschnitt, den du brauchst.

## Nicht anfassen

Auf Daniels PC läuft die echte Sperre aus diesem Ordner, auf Port 47615 und mit den echten Daten in `data/`.

- `python main.py`, `watchdog.py`, `install_autostart.ps1` und `uninstall_autostart.ps1` nicht ausführen. `main.py` schließt
  laufende Programme.
- Auch `python main.py --dry-run` nicht neben der laufenden Sperre starten: Es schließt zwar nichts, nutzt aber denselben
  Port und ohne `--data-dir` die echten Daten.
- `data/` nicht ändern und nichts daraus ausgeben oder committen. Dort liegen Zugangsdaten und private Notizen, und das Repo
  ist öffentlich. Die Skripte in `scripts/` schreiben ebenfalls dorthin.
- Für neue Arbeit eine eigene Arbeitskopie nutzen. Ein Branchwechsel in diesem Ordner ändert die laufende Sperre.

## Prüfen

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests
android\gradlew.bat -p android testDebugUnitTest
```

- Die Python-Tests brauchen Windows, die Tests der Erweiterung zusätzlich Node. Fehlt Node, werden sie übersprungen. Ein
  einzelner Test: `python -m unittest tests.test_rules`.
- Die Tests sind gefahrlos neben der Sperre: eigene Ports, Temp-Ordner, keine echten Programme. Starte die ganze Suite aber
  nicht zweimal gleichzeitig, denn die Ports sind fest.
- Der Android-Befehl braucht JDK 17 und das Android SDK (`android/local.properties`).
- Dieselben Tests laufen bei jedem Pull Request (`.github/workflows/tests.yml`).

## Aufbau

- `app/service.py`: Zustand, Aufgaben und Regeln des Tages. `app/rules.py`, `app/checks.py`: einzelne Prüfungen.
- `app/server.py`: HTTP für Checkliste, Erweiterung und Handy. Neue Dateien der Seiten gehören in `STATIC_FILES`.
- `app/enforcer.py`: schließt Programme. `app/pages.py`: Lesepfad, Termine, News.
- `app/news.py`: Briefings lesen und vom Pi holen. `pi/`: schreibt und verteilt sie auf dem Raspberry Pi.
- `extension/`: Erweiterung und alle Seiten, auch die der Handy-App. `android/`: Handy-App.
- `config.json`: Daniels echte Einstellungen. Nur ändern, wenn die Aufgabe das verlangt.

## Arbeitsweise

- Issues nach `.claude/skills/issue/SKILL.md` abarbeiten (in Claude Code: `/issue 16`). Die Regeln hier haben Vorrang.
- Ein Issue, ein Branch, ein Pull Request. Nur Issues bearbeiten, die Daniel angelegt oder freigegeben hat. Gemergt wird von ihm.
- Zu jeder Änderung am Verhalten gehört ein Test. Fertig ist etwas erst, wenn alle Tests bestehen. Was du nicht prüfen
  konntest, steht im Pull Request.
- Texte der Oberfläche, README und Commits auf Deutsch, Code und Kommentare auf Englisch.
- Ändert sich das Verhalten, passt du die README im selben Pull Request an.
