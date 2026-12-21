# Productivity Lock

Sperrt YouTube, Netflix, Instagram, LinkedIn, chess.com, WOW und League of Legends, bis die Aufgaben für heute erledigt
sind, und erzwingt SafeSearch. Die Checkliste liegt unter <http://127.0.0.1:47615/> und läuft auch auf iPhone und iPad,
siehe [IPHONE.md](IPHONE.md).

## Diese Version

Diese Version kombiniert die Checkliste mit Lernwerkzeugen. Die weiteren Beispiele verwenden teilweise andere Einstellungen.
Persönliches gehört in `config.local.json`. Gibt es die Datei, gilt sie statt `config.json`. Sie steht wie `papers.json`
und `termine.json` in `.gitignore`. Eine Leseliste zum Ausprobieren liegt in `papers.example.json`.

In `config.json` steht:

- Acht Aufgaben: Anki, LeetCode, Lesen, Prüfungssimulation, 10-Finger-Schreiben, Paper lesen, Paper wiederholen,
  Forschungslog. Mit `"skippable": 2` reichen sechs davon.
- Der Tag beginnt um 4 Uhr (`day_rollover_hour`).
- Ein **Tages-Joker** pro Woche macht den ganzen Tag frei (`"joker": {"per_week": 1, "scope": "day"}`). Mit
  `"scope": "task"` hat stattdessen jede Aufgabe ihren eigenen Joker, wie unten beschrieben.
- Wer an einem Tag mehr als nötig schafft, verdient Einzel-Joker: eine Aufgabe weniger an einem späteren Tag.
- Eigene Seiten: Lesepfad (`/papers`), Forschungslog (`/log`), Termine (`/termine`) und AI News (`/news`).

## SafeSearch

Die Erweiterung erzwingt SafeSearch bei Google, Bing, DuckDuckGo, Yahoo, Brave, Qwant und Yandex, auch wenn man den
Parameter in der Adresse von Hand ändert. Startpage und Ecosia haben keinen festen Parameter und führen deshalb zu Google.
Google-Länderseiten ohne Berechtigung in `manifest.json` sind gesperrt. YouTube läuft im eingeschränkten Modus. Die Regeln stehen in `extension/safesearch.json` und gelten immer, auch wenn der
Lock offen ist. Auf iPhone und iPad übernimmt das ein DNS-Profil, siehe [IPHONE.md](IPHONE.md).

## Einrichtung

1. Abhängigkeiten für das Tray-Symbol installieren, den Dienst starten und in den Autostart legen.
   **Ist etwas gesperrt, wird ein offener League-Client dabei sofort geschlossen.**

   ```powershell
   python -m pip install -r requirements.txt
   powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1
   ```

2. Erweiterung in Edge und Chrome laden:
   1. `edge://extensions` bzw. `chrome://extensions` öffnen.
   2. Den Entwicklermodus einschalten.
   3. „Entpackte Erweiterung laden“ wählen und den Ordner `extension` auswählen.
   4. In den Details der Erweiterung „In InPrivate zulassen“ bzw. „Im Inkognito-Modus zulassen“ einschalten.

   Die Erweiterung hat über `key` in `manifest.json` eine feste ID. Der Dienst nimmt nur Anfragen von ihr an, andere
   Erweiterungen werden abgewiesen.

   Seit Version 1.3.0 darf die Erweiterung außer den gesperrten Seiten auch `tv.nrk.no` lesen, und sie nutzt `idle`.
   Damit zählt sie die Lernzeit auf NRK (siehe „Lernzeit im Browser“). Andere Seiten sieht sie nicht. Version 1.3.1 hat
   das Recht für `*.ntnu.edu` wieder abgegeben. Nach einem Update lädst du die Erweiterung neu.

`install_autostart.ps1` richtet außerdem die geplante Aufgabe „Productivity Lock Waechter“ ein. Sie prüft alle
5 Minuten, ob die Sperre läuft, und startet sie sonst über die Autostart-Verknüpfung neu. Im `data/lock.log` steht dann
„Wächter: Lock lief nicht, neu gestartet“. Endet die Sperre normal, steht dort „Beendet“. Fehlt diese Zeile vor dem
nächsten „Gestartet“, wurde der Prozess von außen beendet. Ein Absturz unterhalb von Python landet in `data/crash.log`.

Abschalten: `powershell -ExecutionPolicy Bypass -File .\uninstall_autostart.ps1` und die Erweiterung entfernen.

## Was als erledigt zählt

| Aufgabe | Bedingung |
| --- | --- |
| Anki | 120 beantwortete Karten oder 20 Minuten Lernzeit, was zuerst erreicht ist |
| LeetCode | An 2 Tagen pro Woche eine akzeptierte Lösung (`leetcode.per_week`); Pflicht erst, wenn die übrigen Tage gerade noch reichen. Ohne `per_week` jeden Tag |
| Lesen | 20-Minuten-Timer abgelaufen und ein Satz dazu (mindestens 20 Zeichen) |
| Projekt | An 3 Tagen pro Woche ein Push oder ein geöffneter bzw. gemergter Pull Request auf GitHub, auch in private Repos und in `productivity_lock`. Zeigt jeden Tag eine Idee, woran du arbeiten könntest |
| Paper | An 3 Tagen pro Woche 30-Minuten-Timer und danach, welches Paper und was du mitnimmst. Der Link führt zur [Paper-Roadmap](https://claude.ai/artifact/E7zDBsCMaS1izV2aNCLcsV) |
| Selbststudium | Ab 14. 12. einmal pro Woche 2-Stunden-Timer und danach, welche Konzepte sitzen und welche offen sind |
| Wochenreview | Einmal pro Woche `/wochenreview`, Pflicht am Sonntag (siehe „Lernchat, Sprachchat und Wochenreview“) |

**Wochenaufgaben** sind an den frühen Tagen der Woche „Heute frei“ und werden erst Pflicht, wenn die übrigen Tage bis
Sonntag gerade noch für das Wochenziel reichen. Bei 2 pro Woche und noch nichts erledigt also ab Samstag. Du kannst sie
trotzdem jederzeit früher machen: Timer, Idee und Link bleiben sichtbar. Ist das Ziel erreicht, ist die Aufgabe bis
Montag 1 Uhr frei.

Es müssen alle Aufgaben erledigt sein. Für schlechte Tage hat **jede Aufgabe einen eigenen Joker pro Kalenderwoche**
(`joker.per_week`): Du setzt ihn an der Aufgabe mit einer kurzen Begründung ein, und sie gilt für heute als erledigt, bis
zum nächsten Tag um 1 Uhr. Dieselbe Aufgabe kannst du in einer Woche nur einmal erlassen, damit keine Gewohnheit
wegfällt. Die Woche beginnt montags um 1 Uhr, nicht genutzte Joker verfallen.

Bei Anki zählen nur die Decks unter `Sprachen` und `Essential Spanish Vocabulary Top 5000`. `Sampling Methods for ML`
zählt bis nach dem Erasmus-Semester nicht mit, die Prüfung ist verschoben. `Archiv`, `Master` und `Poker` zählen nicht und blockieren auch nicht. Jede Antwort zählt, auch bei derselben Karte; Antworten unter einer Sekunde zählen nicht als Karte.
Alle Werte stehen in `config.json`. Nach einer Änderung muss der Dienst neu starten. Welche Aufgaben an einem Tag gelten,
kann sich nach Datum ändern, siehe „Phasen“.

Karten, die du am Handy lernst, zählen erst, nachdem Anki am PC synchronisiert hat. Der Check liest eine Kopie der
Sammlung und braucht kein AnkiConnect.

## Eigene Aufgaben

Weitere Pflichtaufgaben trägst du in `config.json` unter `custom_tasks` ein:

```json
"custom_tasks": [
  { "id": "sport", "title": "Sport", "type": "check", "prompt": "Was hast du gemacht?" },
  { "id": "studium", "title": "Studium", "type": "timer", "minutes": 45, "min_note_chars": 20 },
  { "id": "code", "title": "GitHub", "type": "github", "username": "example-user" }
]
```

- `check`: nur eine kurze Notiz, ohne Timer.
- `timer`: Timer mit eigener Dauer und danach eine Notiz. Die Notizen stehen in `data/notes_log.jsonl`. Ein laufender
  Timer lässt sich anhalten und später fortsetzen; die Pause zählt nicht mit.
- `github`: mindestens ein Push oder ein geöffneter bzw. gemergter Pull Request seit 1 Uhr. Ist am PC die GitHub CLI angemeldet (`gh auth login`, Konto desselben
  Benutzers), liest der Dienst damit auch Pushes in **private** Repositories. Statt `gh` geht auch die
  Umgebungsvariable `GITHUB_TOKEN`. Ohne beides zählen nur öffentliche Repositories. Der Token wird nirgends
  gespeichert, der Dienst fragt `gh auth token` beim ersten Check und nach einem abgelaufenen Login erneut.
- `anki`: eine weitere Anki-Aufgabe mit eigenen Decks (`decks`) und eigenem Ziel (`cards`, `minutes` oder beides, was
  zuerst erreicht ist). Profil und `min_answer_ms` kommen aus `anki`, wenn die Aufgabe sie nicht selbst setzt.
- `browser_time`: Minuten im Browser auf bestimmten Seiten (`domains`), danach eine Notiz. Siehe unten.

Jede eigene Aufgabe kann außerdem haben:

- `per_week`: Wochenziel statt täglich (1 bis 7), wie oben bei den Wochenaufgaben beschrieben. Gemerkt werden die Tage
  in `data/state.json` unter `completed`.
- `weekdays`: nur an diesen Tagen auf der Liste, etwa `["sa", "so"]` (`mo`, `di`, `mi`, `do`, `fr`, `sa`, `so`).
- `suggestions`: Liste von Ideen. Jeden Tag steht eine andere als „Idee für heute“ an der Aufgabe.
- `link` und `link_text`: ein Link an der Aufgabe, auch bei `github`.
- nur `github`: `ignore_repos`, Repositories wie `"example-user/productivity_lock"`, deren Pushes nicht zählen.

Bei `check`, `timer` und `browser_time` gelten für die Notiz `prompt` (die Frage), `min_note_chars` und optional
`note_pattern`: ein regulärer Ausdruck, den die Notiz enthalten muss, etwa `"\\d+"` für eine Lektionsnummer. Passt sie
nicht, kommt `note_pattern_error` als Meldung, sonst „Die Notiz passt noch nicht.“ mit der Frage dahinter.

```json
{ "id": "anki_no", "title": "Anki Norwegisch", "type": "anki", "decks": ["Norwegisch"], "cards": 30, "minutes": 25 },
{ "id": "pimsleur", "title": "Pimsleur", "type": "timer", "minutes": 30, "prompt": "Welche Lektion?",
  "note_pattern": "\\d+", "note_pattern_error": "Schreib bitte die Nummer der Lektion dazu, etwa: Lektion 4." }
```

Mehrere Anki-Aufgaben lesen dieselbe Kopie der Sammlung, kopiert wird pro Prüfung nur einmal. Eine Karte zählt nur für
eine Aufgabe: Liegt ein Deck einer Aufgabe unter dem Deck einer anderen (etwa `Sprachen::Norwegisch` unter `Sprachen`),
nimmt die andere es heraus. Steht dasselbe Deck in zwei Aufgaben, startet der Dienst nicht. Dein Deck `Norwegisch` muss
in Anki ganz oben liegen, nicht unter `Sprachen`. Verschiebe die Norwegisch-Decks dorthin.

Weitere Aufgabentypen:

- `typing`: Minuten echtes Tippen auf edclub/typingclub, gezählt von der Erweiterung (`"minutes": 10`).
- `papers`: täglich ein Paper aus einer Leseliste abhaken, mit Kernaussage und Projektbezug in eigenen Worten.
- `paper_review`: gelesene Paper nach 7, 30 und 90 Tagen aus dem Kopf wiederholen.
- `log`: Forschungslog mit drei Feldern pro Tag, optional als Markdown-Datei.

```json
{ "id": "paper", "title": "Paper lesen", "type": "papers", "file": "papers.json", "project": "Masterarbeit",
  "min_summary_chars": 150, "min_takeaway_chars": 60 },
{ "id": "wiederholen", "title": "Paper wiederholen", "type": "paper_review", "intervals": [7, 30, 90], "min_recall_chars": 80 },
{ "id": "log", "title": "Forschungslog", "type": "log", "file": "C:/Pfad/FORSCHUNGSLOG.md", "project": "Masterarbeit" }
```

### Leseliste (`papers`)

`/papers` zeigt die Paper als Gehirn mit Roadmap und Netzplan. Liegt neben der Leseliste eine `gehirn.json`, kommt daraus
eine zweite Route dazu; auch ihre Paper lassen sich abhaken und zählen. Der folgende Text beschreibt die alte Ansicht,
jetzt unter `/papers-liste`.

**Vergleich mit KI** (`/vergleich`, Knopf am gelesenen Paper): Claude fasst das PDF zusammen, ohne deine Notiz zu kennen.
Der Lock behält nur Aussagen, deren Zitat wörtlich im PDF steht. Die gemeinsame Fassung schreibst du, KI-Sätze lassen
sich nicht unverändert übernehmen. Für „Paper lesen“ zählt weiterhin nur dein eigener Text. Nötig sind `pdftotext` und ein
angemeldetes Claude Code (`claude auth login`). Daten: `data/paper_merge/`. Modell und Pfad optional in der Aufgabe
„papers“: `"merge": {"model": "opus", "claude_path": "…"}`.

Die Seite <http://127.0.0.1:47615/papers> zeigt die Liste als Pfad: Zeilen in Lesereihenfolge, Spalten nach Thema,
gestrichelte Bögen für Bezüge zwischen Papern. Mehrere Pfade lassen sich durchwischen (auch mit ←/→). Die Datei hat
einen gemeinsamen Katalog und die Pfade; ein Haken gilt für ein Paper in allen Pfaden:

```json
{
  "papers": { "leandojo": { "short": "LeanDojo", "title": "…", "source": "Yang et al., 2023", "url": "https://arxiv.org/abs/2306.15626" } },
  "paths": [
    { "id": "start", "title": "Einstieg", "stages": { "1": "Stufe 1: Grundlagen" },
      "lanes": [ { "id": "retrieval", "title": "Retrieval" } ],
      "items": [ { "id": "leandojo", "stage": 1, "lane": "retrieval", "why": "Warum lesen", "related": [] } ] }
  ]
}
```

Die Datei wird bei jedem Aufruf neu gelesen, Änderungen brauchen keinen Neustart. `"path"` in der Aufgabe wählt den
Standardpfad, sonst gilt der erste. Höchstens fünf Spalten je Pfad bekommen eigene Farben.

### Forschungslog (`log`)

Die Seite <http://127.0.0.1:47615/log> fragt: gemacht, Ergebnis, als Nächstes. Der heutige Eintrag lässt sich den
ganzen Tag ändern. Mit `file` schreibt der Lock alle Einträge als Markdown, neueste oben. Er überschreibt die Datei bei
jedem Eintrag, aber nur, wenn sie von ihm stammt; eine fremde Datei mit demselben Namen bleibt unberührt.

## Termine

Mit `"termine_file": "termine.json"` in `config.json` zeigt die Checkliste oben die nächsten drei Termine mit
Countdown. <http://127.0.0.1:47615/termine> zeigt alle, mit Zeitstrahl über zwölf Wochen, und hat ein Formular zum
Hinzufügen und Löschen. Arten: `meilenstein`, `frist`, `pruefung`, `treffen`, `cluster`. Zeiträume bekommen ein `end`.
Der Countdown nutzt das echte Datum, nicht den Lock-Tag ab 4 Uhr.

## AI News

Mit `"news_dir"` in `config.json` zeigt <http://127.0.0.1:47615/news> tägliche Briefings als Markdown-Dateien
`JJJJ-MM-TT.md` aus diesem Ordner an, mit Blättern durch ältere Tage. Die Checkliste zeigt die TL;DR-Punkte des
neuesten Briefings: Zeilen mit `- ` direkt unter `**TL;DR**`. Die Briefings schreibt eine geplante Claude-Aufgabe.

## Anki-Decks ausschließen

`"decks": []` zählt alle Decks, `"exclude_decks": ["Archiv"]` nimmt einzelne aus (samt Unterdecks). Ausschluss gewinnt.

## Phasen

Unter `phases` stehen Abschnitte mit Startdatum. Es gilt die letzte Phase, deren `from` erreicht ist, ab 1 Uhr an diesem
Tag. Vorher gelten die Aufgaben ohne Phase. Der Dienst wechselt die Aufgaben beim Tageswechsel selbst, ohne Neustart.
Jede Phase steht für sich und baut auf den Aufgaben ohne Phase auf, nicht auf der Phase davor:

- `disable`: Aufgaben, die in der Phase wegfallen, etwa `["sprachchat"]`.
- `tasks`: zusätzliche Aufgaben, im selben Format wie `custom_tasks`.
- `override`: Werte einzelner Aufgaben ändern, etwa `{"reading": {"minutes": 30}}` oder `{"anki": {"cards": 100}}`.
  `id` und `type` lassen sich nicht ändern.

Eingetragen sind drei Phasen für Norwegisch:

| Ab | Phase | Zusätzlich | Weg |
| --- | --- | --- | --- |
| 7. 12. 2026 | Intensiv | Anki Norwegisch (30 Karten oder 25 Min), Pimsleur (30-Min-Timer, dann Lektionsnummer) | Sprachchat, Lernchat, Selbststudium |
| 14. 12. 2026 | Intensiv mit NRK | dazu NRK (20 Min auf tv.nrk.no, dann was geschaut) | Sprachchat |
| 5. 1. 2027 | Erhaltung | Anki Norwegisch (15 Min), Norwegisch frei (15-Min-Timer, dann was gemacht), Anki Chinesisch (HSK-Deck, 10 Min), HelloChinese (15-Min-Timer, dann Lektionsnummer). Sprachchat nur noch Norwegisch, 3 pro Woche | – |

Anki, LeetCode und Lesen laufen in allen Phasen unverändert weiter. Ab 5. 1. zählt das HSK-Deck für Anki Chinesisch und nicht mehr für Anki. Der Verlauf speichert pro Tag, wie viele
Aufgaben es gab. Alte Tage bleiben, wie sie waren, auch wenn eine Phase die Zahl ändert. Joker hängen an der ID der
Aufgabe. Behält eine Aufgabe ihre ID über Phasen hinweg (`anki_no`, `pimsleur`), bleibt auch ihr Joker der Woche
verbraucht. Ein Fehler in einer Phase (unbekannte ID, kaputtes Datum) fällt schon beim Start auf.

## Lernzeit im Browser

Eine Aufgabe vom Typ `browser_time` zählt die Minuten, in denen eine ihrer Seiten am PC im Vordergrund offen ist: Das
Browserfenster hat den Fokus, der Tab ist der aktive, und du warst in den letzten 2 Minuten am Rechner. Spielt der Tab Ton
ab, zählt er auch ohne Eingabe, sonst würde ein NRK-Video nach 2 Minuten nicht mehr zählen. Bei gesperrtem Bildschirm
zählt nichts. Ist das Ziel erreicht, schreibst du wie beim Timer einen Satz dazu.

```json
{ "id": "nrk", "title": "NRK", "type": "browser_time", "domains": ["tv.nrk.no"], "minutes": 20,
  "min_note_chars": 10, "prompt": "Was hast du geschaut?", "link": "https://tv.nrk.no/", "link_text": "NRK TV öffnen" }
```

`domains` sind Adressen mit optionalem Pfad. `beispiel.no/kurs` passt auch auf `www.beispiel.no/kurs/…`, aber nicht auf
`www.beispiel.no/news`.

Die Erweiterung meldet sich jede Minute beim Dienst (`POST /heartbeat`, nur von der Erweiterung). Pro Aufgabe zählt
höchstens eine Minute je Minute, auch wenn mehrere Tabs oder Edge und Chrome gleichzeitig offen sind. **Eine neue
Lernseite muss auch in die Erweiterung:** in `host_permissions` in `manifest.json` und in `LEARNING_TABS` in
`background.js`. Sonst sieht die Erweiterung die Seite nicht, und der Test `LearningSitesFileTest` schlägt fehl.

## Lernchat, Sprachchat und Wochenreview

Drei Aufgaben, jede ein kurzer Chat mit Claude: Lernchat zweimal pro Woche (ab 14. 12.), Sprachchat fünfmal, das Wochenreview einmal. Du startest sie mit dem Knopf an der Aufgabe auf der
Checkliste. Er öffnet in der Claude-App eine neue Code-Sitzung im Projektordner, mit `/lernchat` bzw. `/sprachchat`
schon im Eingabefeld. Die App fragt jedes Mal kurz, ob sie den Ordner nutzen darf, danach drückst du Enter. Die Skills
laufen mit Sonnet (`model: sonnet` im Skill), das schont das Nutzungslimit deines Abos.

Mit `"chat_app": "terminal"` in der `config.json` startet der Knopf stattdessen `claude.exe` in einem Konsolenfenster
(Modell aus `chat_model`, Pfad bei Bedarf in `claude_path`). Nur dort gibt es „… beenden“ und das automatische Schließen
nach dem Eintrag.

- **Lernchat** (`/lernchat`): Sampling, mit dem Lernprofil unter `~/Lernmeister/Sampling/`. Er **testet nur**,
  erarbeitet wird im Selbststudium. Die Einheit ist das **Konzept**: Der Chat führt in `konzepte.md` eine Liste aller
  prüfungsrelevanten Konzepte (eine Prüfungsfrage, die man in 1 bis 3 Minuten beantwortet, etwa 4 bis 8 je Vorlesung).
  Er fragt wackelnde und fällige Konzepte ab, dann solche, die laut Selbststudium-Notiz sitzen, gibt nach jeder Antwort
  Feedback und trägt einen Score je Konzept ein (`--concepts "K07 Box-Muller=1;K08 CVT=0.5"`). Ein Konzept sitzt, wenn
  es an zwei Tagen mindestens 0,85 erreicht, und kommt dann nach 2 Wochen wieder; einmal richtig heißt wieder nach
  3 Tagen. Am Ende nennt er die Konzepte für die nächste Selbststudium-Einheit. Sind alle Konzepte der Kernvorlesungen
  (`core_lectures`, 1 bis 6) getestet und wackelt keins, streut er 20-minütige **Prüfungssimulationen** ein.
- **Sprachchat** (`/sprachchat`): Englisch, Spanisch oder Chinesisch, du wählst am Anfang. Pro Sprache gibt es zuerst
  eine **Sprachevaluation** (Niveau nach GER, bei Chinesisch auch HSK). Danach lernt der Chat schrittweise auf diesem
  Niveau: erst die offenen Schwächen, dann neues Material, dann Anwenden. Nach drei starken Chats hebt er das Niveau an.

Jede Runde wird mit `scripts/chat.py` in `data/lernchat.jsonl` bzw. `data/sprachchat.jsonl` eingetragen, auch eine
schlechte, zusammen mit den Schwächen (`weak`) und den Punkten, die jetzt sitzen (`fixed`). Eine Schwäche bleibt offen,
bis eine spätere Runde sie als gelöst meldet, und kommt im nächsten Chat zuerst wieder dran. Den Stand zeigen
`python scripts/chat.py lernchat status` und `python scripts/chat.py sprachchat status`.

Einstellungen in `config.json` unter `lernchat` und `sprachchat`:

| Wert | Bedeutung |
| --- | --- |
| `per_week` | Chats pro Woche (Lernchat 2, Sprachchat 5) |
| `min_score` | Ab diesem Score zählt ein Chat. 0 heißt: jeder vollständig gemachte Chat zählt (eingestellt) |
| `languages` | Nur Sprachchat: Sprachcode und Name der wählbaren Sprachen |
| `core_lectures` | Nur Lernchat: die Konzepte der Vorlesungen 1 bis so viele müssen getestet sein, bevor Simulationen kommen (6) |
| `paused` | `true` schaltet den Chat ab, ohne die übrigen Werte zu verlieren |

Pausieren: `"paused": true` beim Chat eintragen und den Dienst neu starten.

Eine Phase kann Wochenziel und Sprachen ändern, etwa `"override": {"sprachchat": {"per_week": 3, "languages": {"no":
"Norwegisch"}}}`. So läuft es ab 5. 1. 2027: In Norwegen übt der Sprachchat dreimal pro Woche Norwegisch für den
Alltag. Englisch, Spanisch und Chinesisch laufen dann über Anki weiter. `scripts/chat.py` liest dieselbe Phase wie die
Checkliste.

- **Wochenreview** (`/wochenreview`): Rückblick auf die Woche und 3 bis 5 Vorhaben für die nächste. Claude liest dazu
  die Checkliste der Woche, deine Notizen, die Chats und `data/kontext.md`. In diese Datei schreibst du, was gerade
  ansteht (Uni, Projekte, Termine, Ziele). Claude legt sie beim ersten Review an und hält sie mit dir aktuell. Die
  Vorhaben werden wie Schwächen eingetragen und bleiben offen, bis ein späteres Review sie als erledigt oder
  gestrichen meldet. Stand: `python scripts/chat.py wochenreview status`.

Ein Chat zählt, sobald du ihn vollständig gemacht hast. Der Score steuert nur, was wiederholt wird, und ob eine
Vorlesung als erarbeitet (ab 0,7) oder gefestigt (ab 0,85) gilt. Unter 0,7 bietet Claude eine freiwillige zweite Runde
zu den Schwächen an.

Pro Tag zählt höchstens ein Chat je Aufgabe. Die Aufgabe sperrt erst, wenn die übrigen Tage der Woche (bis Sonntag) nur
noch für das Wochenziel reichen, bei 5 pro Woche also ab Mittwoch. An Montag und Dienstag steht sie auf „Heute frei“. Ist
das Ziel erreicht, bleibt sie bis Montag 1 Uhr frei. Die Punktzahl bewertet Claude selbst. Wer sie hochschreibt, betrügt
nur sich. Ohne `lernchat` oder `sprachchat` in der Config gibt es die jeweilige Aufgabe nicht.

## Verlauf und Tray-Symbol

Die Checkliste zeigt deine Serie, den Rekord, die Wochenbilanz und einen Kalender. Der Kalender färbt jeden Tag nach den
erledigten Aufgaben: rot für nichts, grün für alles, dazwischen Orange, Gelb und Hellgrün. Ein gestrichelter Rand
markiert Tage, an denen ein Joker benutzt wurde. Nur komplett geschaffte Tage zählen für die Serie, auch wenn eine
Aufgabe per Joker erlassen wurde. Ein Tag, an dem *alle* Aufgaben per Joker erlassen wurden, zählt nicht mit, unterbricht
die Serie aber auch nicht. Der Verlauf beginnt mit dem ersten Tag, an dem du etwas erledigt hast.

Das Symbol neben der Uhr zeigt, wie viele Aufgaben erledigt sind: rot gesperrt, grün frei. Ein
Klick öffnet die Checkliste. Zu den Zeiten in `reminders` erinnert es dich an alles, was noch offen ist. Die Zeiten
stehen im Format `HH:MM`.

## Sprachen lernen mit diesem Ziel

- **Neue Wörter nur in einer Hauptsprache.** Stell in den anderen Decks „Neue Karten pro Tag“ auf 0, dort läuft nur
  noch die Wiederholung. Bei 10 Wörtern pro Tag dauert ein 5000-Wörter-Deck etwa 16 Monate.
- **Wiederholungen vor neuen Karten.** Nach einigen Wochen sind 10 neue Wörter pro Tag etwa 60 bis 100 Wiederholungen.
  Wird es dauerhaft zu viel, senke die neuen Karten statt Wiederholungen liegen zu lassen.
- **FSRS mit 90 % Merkquote.** Das FSRS-Helper-Add-on hast du bereits. Mehr als 90 % kostet deutlich mehr
  Wiederholungen für wenig Gewinn.
- **Laut mitsprechen und Audio hören.** So übst du auch Aussprache und Hörverstehen.
- **Karten bringen Wörter, Texte bringen Sprache.** Lesen in der Zielsprache zählt auch für den Lese-Timer und
  verankert die Wörter im Zusammenhang.

## Handy-App (Android)

Die App sperrt YouTube, Instagram, Netflix, LinkedIn, Reddit und Wild Rift auf dem Handy, als App und als Webseite im
Browser, bis die Aufgaben des Tages erledigt sind, und
zeigt dieselbe Checkliste wie am PC. Lese-Timer, Notizen und Joker gehen auch am Handy. Chats startest du weiter am PC.
Lernzeit im Browser (NRK) zählt nur am PC. Am Handy siehst du den Stand, den Satz danach schreibst du am PC.
Das Handy fragt den PC über [Tailscale](https://tailscale.com/). Ist der PC aus, gilt der letzte bekannte Stand, und ab
1 Uhr ist wieder gesperrt, bis der PC etwas anderes meldet.

Das Handy fragt nicht ständig nach, das schont den Akku. Es holt den Stand nur, wenn du in der App auf
**Synchronisieren** tippst oder eine gesperrte App öffnest. Ist der Tag dann erledigt, geht die App gleich wieder auf.

Updates holt sich die App selbst: Nach `android\gradlew.bat -p android assembleRelease` am PC tippst du in der App auf
**Update**. Sie lädt die neue Version vom PC, Android fragt vor der Installation nach. Beim ersten Mal musst du
erlauben, dass Productivity Lock Apps installieren darf.

1. Tailscale auf PC und Handy installieren und mit demselben Konto anmelden.
2. Den Dienst neu starten. Er öffnet den Handy-Zugang auf Port 47616, nur auf der Tailscale-Adresse und nur mit Token.
   Fragt die Windows-Firewall nach, den Zugriff erlauben.
3. Die APK bauen (`android\gradlew.bat -p android assembleRelease`) oder die fertige nehmen:
   `android\app\build\outputs\apk\release\app-release.apk`. Aufs Handy kopieren und installieren
   („Unbekannte Apps installieren“ erlauben).
4. Am PC koppeln und den QR-Code mit der Handy-Kamera scannen. Die App zeigt die Adresse und verbindet erst nach
   deiner Bestätigung. Klappt das nicht, Adresse und Token von Hand eintragen.

   ```powershell
   python -m app.phone
   ```

5. Die Sperre einschalten: Einstellungen → Bedienungshilfen → Productivity Lock. Ist der Schalter ausgegraut
   (Android 13 und neuer), zuerst unter Einstellungen → Apps → Productivity Lock oben rechts im Menü
   „Eingeschränkte Einstellungen zulassen“ wählen.

Welche Apps gesperrt sind, steht in `config.json` unter `phone.blocked_apps` (Paketnamen), welche Webseiten unter
`phone.blocked_sites`. Webseiten erkennt die App an der Adresszeile von Chrome, Firefox, Edge, Brave, Samsung Internet,
Opera, DuckDuckGo, Vivaldi und Kiwi. In anderen Browsern und in Apps, die Seiten selbst anzeigen, greift das nicht. Der
Handy-Zugang lässt sich mit `"phone": {"enabled": false}` abschalten. Das Token liegt in `data/phone_token.txt`.
Löschst du es, entsteht beim nächsten Start ein neues, und das Handy muss neu koppeln. Wer die Bedienungshilfe
abschaltet, hebt die Sperre auf.

## Firefox

Die Erweiterung läuft auch in Firefox ab Version 140. Dauerhaft installieren lässt sie sich nur signiert: den Inhalt von
`extension` (ohne `_metadata`) zippen, auf addons.mozilla.org als „unlisted“ hochladen und die signierte Datei
installieren. Zum Ausprobieren reicht `about:debugging` → „Temporäres Add-on laden“. Vor dem Hochladen die gecko-ID in
`manifest.json` auf eine eigene ändern und bei jeder Änderung die Version erhöhen.

## Tests

```powershell
python -m unittest discover -s tests
```

`python main.py --dry-run` startet alles, ohne ein Programm zu schließen.

## Grenzen

Die Sperre ist eine Hürde, keine Festung. Sie lässt sich umgehen, indem du die Erweiterung entfernst, einen anderen
Browser oder das Handy nutzt oder `data/state.json` bearbeitest. Die LeetCode-Prüfung nutzt eine inoffizielle
öffentliche Schnittstelle. Fällt sie aus, bleibt die Sperre aktiv.

- **Pimsleur und „Norwegisch frei“ sind Selbstnachweise.** Pimsleur hat keine Schnittstelle. Der Dienst sieht nur, dass
  der Timer abgelaufen ist und du eine Lektionsnummer eingetragen hast, nicht ob du zugehört hast.
- **Browser-Zeit misst Anwesenheit, nicht Lernen.** Sie sieht, dass die Seite vorne war und du am Rechner warst. Ein
  Tab, der Ton abspielt, zählt auch ohne Eingabe. Am Handy, in anderen Browsern oder ohne Erweiterung zählt nichts.
- **Anki am Handy** zählt erst nach dem Synchronisieren am PC, das gilt auch für Anki Norwegisch.
