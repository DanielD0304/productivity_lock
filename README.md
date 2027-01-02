# Productivity Lock

Sperrt YouTube, Netflix, Instagram, LinkedIn, Reddit, League of Legends und World of Warcraft, bis für heute Anki, Lesen und die fälligen Wochenaufgaben (LeetCode, Projekt, Paper, Wochenreview) erledigt sind.
Der Tag beginnt um 1 Uhr (`day_rollover_hour`). Erledigtes bleibt bis dahin erledigt. Die Checkliste liegt unter
<http://127.0.0.1:47615/>.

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
   das Recht für `*.ntnu.edu` wieder abgegeben. Seit Version 1.5.0 kennt sie Stufen, Nachtruhe und freie Tage (siehe
   unten). Nach einem Update lädst du die Erweiterung neu.

`install_autostart.ps1` richtet außerdem die geplante Aufgabe „Productivity Lock Waechter“ ein. Sie prüft alle
5 Minuten, ob die Sperre läuft, und startet sie sonst über die Autostart-Verknüpfung neu. Im `data/lock.log` steht dann
„Wächter: Lock lief nicht, neu gestartet“. Endet die Sperre normal, steht dort „Beendet“. Fehlt diese Zeile vor dem
nächsten „Gestartet“, wurde der Prozess von außen beendet. Ein Absturz unterhalb von Python landet in `data/crash.log`.

Abschalten: `powershell -ExecutionPolicy Bypass -File .\uninstall_autostart.ps1` und die Erweiterung entfernen.

## Was als erledigt zählt

| Aufgabe | Bedingung |
| --- | --- |
| Anki | 15 Minuten Lernzeit im HSK-Deck (Chinesisch) |
| LeetCode | Freitags und sonntags eine akzeptierte Lösung (`leetcode.weekdays`). Ohne `per_week` jeden Tag |
| Lesen | 20-Minuten-Timer, dann Buch, Seite und ein Satz dazu (mindestens 20 Zeichen). Die Seite muss höher sein als beim letzten Mal in diesem Buch, und Claude prüft die Notiz (siehe „Nachweise“) |
| Projekt | Freitags und samstags ein Push oder ein geöffneter bzw. gemergter Pull Request auf GitHub, nur in den Repos unter `repos`, etwa `pokerschule`. Zeigt jeden Tag eine Idee, woran du arbeiten könntest |
| Paper | Dienstags und samstags 30-Minuten-Timer und danach, welches Paper und was du mitnimmst. Claude prüft die Notiz. Der Link führt zur [Paper-Roadmap](https://claude.ai/artifact/E7zDBsCMaS1izV2aNCLcsV) |
| Selbststudium | Ab 14. 12. montags bis freitags (nicht an Feiertagen) 2-Stunden-Timer und danach, welche Konzepte sitzen und welche offen sind, mit ihrer Nummer (`K07`) oder der Vorlesung (`VL04`). Danach fragt der Lernchat, und Claude prüft die Notiz. Vom 29. 12. bis 17. 1. 2027 nicht, ab 18. 1. montags und dienstags (siehe „Phasen“ und „Wochenplan“) |
| Wochenreview | `/wochenreview` am Sonntag (`wochenreview.weekday`). Verpasst, bleibt es Pflicht, bis du es nachholst. Sonst steht es nicht auf der Liste |

**Wochenaufgaben** sind an ihren festen Tagen Pflicht und sonst „Heute frei“, siehe „Wochenplan“. Eine Wochenaufgabe ohne
feste Tage wird erst Pflicht, wenn die übrigen Tage bis Sonntag gerade noch für das Wochenziel reichen. Eine freie
Aufgabe bekommt keinen Haken (der Kreis ist gestrichelt), sperrt aber auch nicht und zählt nicht in „x von n“ mit. Du
kannst sie trotzdem jederzeit machen, auch öfter als das Wochenziel: Timer, Idee und Link bleiben sichtbar, und jeder
Tag zählt mit, etwa 4/3. Erst dann ist sie für heute abgehakt. Ist das Ziel erreicht, steht sie bis Montag 1 Uhr auf
„Wochenziel geschafft“. Einen Joker braucht eine freie Aufgabe nicht.

Es müssen alle Aufgaben erledigt sein, damit alles frei ist. YouTube geht schon früher auf, siehe „Stufen“. Für schlechte
Tage gibt es Joker, für echte Ausnahmen „Krank oder auf Reise“.

Bei Anki zählt nur das HSK-Deck, bei Anki Norwegisch die norwegischen Decks. Alle anderen Decks zählen nicht und blockieren
auch nicht. Gezählt wird die Lernzeit in Anki. Hat ein Ziel Karten (`cards`), zählt jede Antwort, auch bei derselben Karte;
Antworten unter einer Sekunde zählen nicht als Karte.
Alle Werte stehen in `config.json`. Nach einer Änderung muss der Dienst neu starten. Welche Aufgaben an einem Tag gelten,
kann sich nach Datum ändern, siehe „Phasen“.

Karten, die du am Handy lernst, zählen erst, nachdem Anki am PC synchronisiert hat. Der Check liest eine Kopie der
Sammlung und braucht kein AnkiConnect.

## Joker

Du hast **3 Joker pro Kalenderwoche für alle Aufgaben zusammen** (`joker.per_week`). Du setzt einen an der Aufgabe mit
einer kurzen Begründung ein. Er wirkt **erst nach 15 Minuten** (`joker.delay_minutes`), dann gilt die Aufgabe für heute als
erledigt, bis zum nächsten Tag um 1 Uhr. Bis dahin kannst du ihn zurücknehmen; machst du die Aufgabe in der Zeit doch noch,
bekommst du ihn auch zurück. Wäre er erst nach dem Tageswechsel wirksam, kostet er nichts. Die Woche beginnt montags um
1 Uhr, nicht genutzte Joker verfallen. Die Begründungen liest du im Wochenreview wieder.

## Krank oder auf Reise

Unter den Aufgaben steht „Krank oder auf Reise?“. An diesen Tagen ist keine Aufgabe Pflicht, es kostet keinen Joker, die
Serie bleibt stehen, und das Wochenziel der Wochenaufgaben schrumpft mit. YouTube, Netflix, Instagram, LinkedIn und Reddit
sind offen, die Spiele nicht, außer du machst trotzdem alles. Wie ein Joker wirkt der Eintrag erst nach 15 Minuten.
„Wieder da“ beendet ihn.

Damit daraus kein Freifahrtschein wird, gibt es Grenzen (`away` in `config.json`):

| | auf einmal (`max_days`) | Seiten offen (`open_days`) |
| --- | --- | --- |
| Krank | 3 Tage, danach neu eintragen | solange es in 30 Tagen nicht mehr als 5 Krankheitstage sind |
| Reise | 14 Tage | solange es in 30 Tagen nicht mehr als 21 Reisetage sind |

Danach sind die Aufgaben weiter keine Pflicht, aber die Seiten gehen erst auf, wenn alles erledigt ist. Eine Reise trägst
du auch im Voraus ein, bis zu ein Jahr, dann gilt sie gleich ab dem ersten Tag. Das Handy weiß davon, sobald es einmal
synchronisiert hat, auch wenn der PC unterwegs aus ist. Warst du krank und der PC war aus, kannst du bis zu 7 Tage
nachtragen; sie zählen dann nur für den Verlauf. Ohne `away` in der Config gibt es das nicht.

## Stufen

`stages` öffnet einzelne Seiten früher als den Rest:

```json
"stages": [
  { "name": "YouTube", "after": ["anki", "reading"],
    "sites": ["youtube.com", "youtu.be", "youtube-nocookie.com"], "apps": ["com.google.android.youtube"] }
]
```

Sind alle Aufgaben unter `after` erledigt, gehen die Seiten (`sites`) am PC und die Apps (`apps`) am Handy auf. Ein Joker
zählt dabei wie erledigt. Netflix, Instagram, LinkedIn, Reddit, League und WoW brauchen weiter alle Aufgaben. Eine Seite
muss schon gesperrt sein, um in einer Stufe zu stehen: am PC in `extension/rules.json`, am Handy in `phone`.

## Nachtruhe

Ausgeschaltet: Ab 1 Uhr beginnt der neue Tag, dann ist ohnehin alles zu, bis die Aufgaben wieder erledigt sind. Willst du
abends früher Schluss machen, trägst du in `config.json` ein:

```json
"night": { "from": "23:30", "until": "06:00", "skip": ["fr", "sa", "2026-12-31"] }
```

In dieser Zeit ist alles gesperrt, auch wenn der Tag erledigt ist. Aufgaben kannst du nachts weiter abhaken, sie zählen.
10 Minuten vorher meldet sich das Symbol neben der Uhr, falls gerade etwas offen ist. `skip` nennt Abende ohne Nachtruhe,
als Datum oder Wochentag. Eine Nacht gehört zu dem Abend, an dem sie beginnt. **WoW und der League-Client werden zu
Beginn geschlossen, auch wenn du gerade spielst.** Nur ein laufendes League-Match darfst du zu Ende spielen.

## Nachweise

- **Zahlen, die steigen müssen** (`progress`): Beim Lesen trägst du Buch und Seite ein. Die Seite muss höher sein als
  zuletzt in diesem Buch. Beim E-Book ohne Seiten gehen auch Prozent oder Position. Bei Pimsleur darf die Lektion gleich bleiben, aber nicht sinken; ein neues Level zählst du
  weiter (Level 2, Lektion 1 ist 31). Bei einem neuen Buch, einem großen Sprung (über 150 Seiten, über 3 Lektionen) oder
  einer kleineren Zahl nach einem Tippfehler fragt die Checkliste einmal nach.
- **Claude liest die Notiz** (`check_note`): bei Lesen, Paper und Selbststudium. „nix gelesen“ oder „heute nur gearbeitet“
  wird abgelehnt, mit einem Satz, was fehlt. Im Zweifel nimmt Claude an, und ob der Inhalt stimmt, prüft es nicht. Lehnt
  Claude auch die zweite, geänderte Notiz ab, kannst du sie trotzdem eintragen; das steht dann im Wochenreview. Ist
  Claude nicht erreichbar oder dein Limit aufgebraucht, zählt die Notiz nach 10 Minuten auch ungeprüft.

Für die Prüfung startet der Dienst `claude.exe` unsichtbar mit deinem Abo, etwa 1.200 Token pro Notiz. **An Claude gehen
dabei der Name der Aufgabe, die Frage und deine Notiz**, sonst nichts. Modell und Wartezeit stehen in `config.json` unter
`note_check` (`haiku`, 30 Sekunden). Ohne `note_check` prüft niemand.

## Eigene Aufgaben

Weitere Pflichtaufgaben trägst du in `config.json` unter `custom_tasks` ein:

```json
"custom_tasks": [
  { "id": "sport", "title": "Sport", "type": "check", "prompt": "Was hast du gemacht?" },
  { "id": "studium", "title": "Studium", "type": "timer", "minutes": 45, "min_note_chars": 20 },
  { "id": "code", "title": "GitHub", "type": "github", "username": "DanielD0304" }
]
```

- `check`: nur eine kurze Notiz, ohne Timer.
- `timer`: Timer mit eigener Dauer und danach eine Notiz. Die Notizen stehen in `data/notes_log.jsonl`. Ein laufender
  Timer lässt sich pausieren, auch über einen Neustart des Dienstes hinweg; die Pause verlängert ihn um ihre Länge.
- `github`: mindestens ein Push oder ein geöffneter bzw. gemergter Pull Request seit 1 Uhr. Ist am PC die GitHub CLI angemeldet (`gh auth login`, Konto desselben
  Benutzers), liest der Dienst damit auch Pushes in **private** Repositories. Statt `gh` geht auch die
  Umgebungsvariable `GITHUB_TOKEN`. Ohne beides zählen nur öffentliche Repositories. Der Token wird nirgends
  gespeichert, der Dienst fragt `gh auth token` beim ersten Check und nach einem abgelaufenen Login erneut.
- `anki`: eine weitere Anki-Aufgabe mit eigenen Decks (`decks`) und eigenem Ziel (`cards`, `minutes` oder beides, was
  zuerst erreicht ist). Profil und `min_answer_ms` kommen aus `anki`, wenn die Aufgabe sie nicht selbst setzt.
- `browser_time`: Minuten im Browser auf bestimmten Seiten (`domains`), danach eine Notiz. Siehe unten.

Jede eigene Aufgabe kann außerdem haben:

- `per_week`: Wochenziel statt täglich (1 bis 7), wie oben bei den Wochenaufgaben beschrieben. Mit `weekdays` dazu sind es
  feste Tage, etwa `"per_week": 2, "weekdays": ["di", "sa"]`; beide Zahlen müssen passen. Das geht auch bei `leetcode` und
  den Chats. Gemerkt werden die Tage
  in `data/state.json` unter `completed`.
- `weekdays` ohne `per_week`: nur an diesen Tagen auf der Liste, etwa `["sa", "so"]` (`mo`, `di`, `mi`, `do`, `fr`, `sa`, `so`). Für eine
  einzelne Woche lassen sich andere Tage festlegen, siehe „Wochenplan“.
- `skip_holidays`: `true` nimmt die Aufgabe an den Tagen unter `holidays` von der Liste. `holidays` steht oben in
  `config.json` als Liste von Daten wie `"2026-12-25"`. Eingetragen sind die bundesweiten Feiertage in Deutschland bis
  Neujahr, danach die norwegischen, weil das Semester in Kongsberg ist.
  Dazu kommen Heiligabend und Silvester.
- `holiday_tasks` steht ebenfalls oben in `config.json` und nennt die IDs der Aufgaben, die an `holidays` sperren, hier
  `anki`, `anki_no` und `pimsleur`. Alle anderen sind dann „Heute frei“: Du kannst sie machen, und sie zählen
  fürs Wochenziel, aber sie sperren nicht. Ohne `holiday_tasks` sperren an Feiertagen alle Aufgaben ohne `skip_holidays`.
- `suggestions`: Liste von Ideen. Jeden Tag steht eine andere als „Idee für heute“ an der Aufgabe.
- `link` und `link_text`: ein Link an der Aufgabe, auch bei `github`.
- nur `github`: `repos`, die einzigen Repositories, die zählen, etwa `["DanielD0304/pokerschule"]`. Oder umgekehrt
  `ignore_repos`: Repositories, deren Pushes nicht zählen. Private Repositories stehen nicht in `config.json`, sondern in
  `data/privat.json`, das nicht in git liegt. Ihre `repos` und `suggestions` kommen beim Start zu denen der Aufgabe dazu:
  `{"projekt": {"repos": ["DanielD0304/geheim"], "suggestions": ["geheim: den nächsten Schritt angehen"]}}`
- nur `github`: `day_repos`, das geplante Repository je Wochentag, etwa `{"sa": "DanielD0304/pokerschule"}`. Es steht im
  Wochenplan und an der Aufgabe („Heute geplant: pokerschule“), und die Idee des Tages kommt aus diesem Repository. Es ist
  nur ein Plan: Ein Push in ein anderes Repository aus `repos` zählt an dem Tag auch. Geht auch in `data/privat.json`.
- nur `timer`: `"skip_timer": true` zeigt neben dem Timer den Knopf „Erledigt“, der gleich zur Notiz führt. So lässt
  sich Pimsleur eintragen, wenn du die Lektion unterwegs in der App gehört hast. Es zählt dann allein die Lektionsnummer.

Bei `check`, `timer` und `browser_time` gelten für die Notiz `prompt` (die Frage), `min_note_chars` und optional
`note_pattern`: ein regulärer Ausdruck, den die Notiz enthalten muss, etwa `"\\d+"` für eine Lektionsnummer. Passt sie
nicht, kommt `note_pattern_error` als Meldung, sonst „Die Notiz passt noch nicht.“ mit der Frage dahinter. In einer Phase
schaltet `"note_pattern": null` den Ausdruck ab.

Bei `timer` und `browser_time` (und bei `reading`) geht außerdem:

- `check_note`: `true` lässt Claude die Notiz prüfen, siehe „Nachweise“.
- `progress`: eine Zahl, die steigen muss. `label` ist ihr Name („Seite“), `rule` ist `above` (höher als zuletzt) oder
  `not_below` (nicht niedriger). Optional: `per` führt die Zahl getrennt, etwa je „Buch“, `max_step` ist der größte Sprung
  ohne Rückfrage, `hint` ein Hinweis bei einer zu kleinen Zahl. Mit `"min_note_chars": 0` reicht die Zahl allein.

```json
{ "id": "anki_no", "title": "Anki Norwegisch", "type": "anki", "decks": ["Sprachen::Norwegisch"], "cards": 30, "minutes": 25 },
{ "id": "pimsleur", "title": "Pimsleur", "type": "timer", "minutes": 30, "min_note_chars": 0, "prompt": "Welche Lektion?",
  "progress": { "label": "Lektion", "rule": "not_below", "max_step": 3 } }
```

Mehrere Anki-Aufgaben lesen dieselbe Kopie der Sammlung, kopiert wird pro Prüfung nur einmal. Eine Karte zählt nur für
eine Aufgabe: Liegt ein Deck einer Aufgabe unter dem Deck einer anderen (etwa `Sprachen::Norwegisch` unter `Sprachen`),
nimmt die andere es heraus. Steht dasselbe Deck in zwei Aufgaben, startet der Dienst nicht. Der Name in
`decks` ist der volle Pfad in Anki. Verschiebst du ein Deck, passe ihn hier an, sonst zählen seine Karten nicht mehr.

## Phasen

Unter `phases` stehen Abschnitte mit Startdatum. Es gilt die letzte Phase, deren `from` erreicht ist, ab 1 Uhr an diesem
Tag. Vorher gelten die Aufgaben ohne Phase. Der Dienst wechselt die Aufgaben beim Tageswechsel selbst, ohne Neustart.
Jede Phase steht für sich und baut auf den Aufgaben ohne Phase auf, nicht auf der Phase davor:

- `disable`: Aufgaben, die in der Phase wegfallen, etwa `["sprachchat"]`.
- `tasks`: zusätzliche Aufgaben, im selben Format wie `custom_tasks`.
- `override`: Werte einzelner Aufgaben ändern, etwa `{"reading": {"minutes": 30}}` oder `{"anki": {"cards": 100}}`.
  `id` und `type` lassen sich nicht ändern.

Eingetragen sind fünf Phasen:

| Ab | Phase | Zusätzlich oder geändert | Weg |
| --- | --- | --- | --- |
| 7. 12. 2026 | Intensiv | Anki Norwegisch (30 Karten oder 25 Min), Pimsleur (30-Min-Timer, dann Lektionsnummer) | Sprachchat, Lernchat, Selbststudium |
| 14. 12. 2026 | Intensiv mit Lernchat | wie Intensiv, dazu wieder Lernchat und Selbststudium | Sprachchat |
| 29. 12. 2026 | Packen | Anki Norwegisch (30 Min), Pimsleur mit dem Knopf „Erledigt“ | Sprachchat, Lernchat, Selbststudium |
| 5. 1. 2027 | Ankommen (Umzug und erste Intensivwoche) | Anki Norwegisch (20 Min), Pimsleur. Sprachchat nur noch Norwegisch, 2 pro Woche | Lernchat, Selbststudium |
| 18. 1. 2027 | Semester | Anki Norwegisch (20 Min), Pimsleur. Sprachchat Norwegisch 2 pro Woche. Selbststudium 2 Stunden für die Kurse in Kongsberg, montags und dienstags | Lernchat |

Anki (ab 29. 12. „Anki Chinesisch“), Lesen, LeetCode, Projekt und Paper laufen in allen Phasen weiter. Anki Norwegisch zählt
alle Decks unter `Sprachen::Norwegisch`. Der Verlauf speichert pro Tag, wie viele
Aufgaben es gab. Alte Tage bleiben, wie sie waren, auch wenn eine Phase die Zahl ändert. Die Joker der Woche gelten über
einen Phasenwechsel hinweg, und die letzte Lektion bleibt gemerkt, solange die Aufgabe ihre ID behält. Ein Fehler in einer Phase (unbekannte ID, kaputtes Datum) fällt schon beim Start auf.

## Wochenplan

Jede Wochenaufgabe hat feste Tage, die in jeder Phase gleich bleiben. Mittwoch und Donnerstag bleiben frei:

| Tag | Neben den täglichen Aufgaben |
|---|---|
| Montag | Selbststudium (ab 18. 1.) |
| Dienstag | Selbststudium (ab 18. 1.), Paper |
| Mittwoch, Donnerstag | nichts |
| Freitag | LeetCode, Projekt, Sprachchat (ab 5. 1.) |
| Samstag | Projekt, Paper |
| Sonntag | LeetCode, Sprachchat (ab 5. 1.), Wochenreview |

An ihrem Tag ist die Aufgabe Pflicht. An den anderen Tagen steht sie unter „Heute frei“ und lässt sich vorarbeiten, dann
entfällt der nächste feste Tag. Ein verpasster Tag kommt am Ende der Woche zurück, sobald die übrigen Tage gerade noch
reichen, also nie gleich am Tag danach. Fällt ein fester Tag auf einen Feiertag oder in eine Reise, entfällt er. Selbststudium
wird nicht nachgeholt. Die Checkliste zeigt den Plan für diese und die nächste Woche.

**Vorhaben mit Datum** stehen an ihrem Tag als Pflicht auf der Checkliste und bleiben dort, bis du sie abhakst, etwa „Umzug:
Rest packen bis So 3.1.“ Der Tag steht im Text, nach „am“, „bis“, „zum“ oder einem Wochentag oder ganz am Anfang. Ein Vorhaben
ohne Datum erinnert nur. Es gilt auch an Feiertagen, denn den Tag hast du selbst gewählt.

Umbauen geht im Wochenreview, wenn du es ansprichst. Claude trägt es für diese eine Woche ein:

```
python scripts/chat.py wochenreview plan --task paper --days mo,sa
python scripts/chat.py wochenreview plan --todo "Umzug: Rest packen bis So 3.1." --to 2027-01-04
```

`--days` nennt alle Tage der Aufgabe in der Woche. Sonntags gilt das für die nächste Woche, sonst für die laufende, oder für
die Woche eines Tages in `--week 2027-01-25`. Heute und vergangene Tage ändern sich nie, dafür ist der Joker da. Die
Änderungen stehen in `data/wochenplan.json`, danach gelten wieder die festen Tage. Ein Neustart ist nicht nötig. Für immer
änderst du einen Tag unter `weekdays` in `config.json`.

## Tagesplan

Die Liste „Heute“ steht in der Reihenfolge des Tages: Jede Aufgabe hat eine Uhrzeit, Termine stehen als eigene Zeilen
dazwischen, und eine Zeile darüber sagt, was jetzt dran ist und was danach kommt. Rechts daneben (am Handy darunter) steht
„Morgen“ mit den Zeiten des nächsten Tages.

**Die Zeiten binden nicht.** Gesperrt wird wie immer, bis alles erledigt ist, egal wann. Was du verpasst, rückt in den Abend
unter „Nachholen“. Wird es dort eng, fallen zuerst die Pausen weg, dann kommen die kurzen Aufgaben zuerst, und die Liste
sagt, was bis 1 Uhr nicht mehr reicht.

**Termine schieben die Aufgaben weg.** Trag sie mit „+ Termin für heute“ oder unter Termine ein, mit „Von“ und „Bis“. Mit
„Jede Woche“ gilt ein Termin jede Woche an diesem Wochentag, etwa eine Vorlesung oder ein Training. An Feiertagen fällt er
aus, an einem einzelnen Tag mit „Fällt aus“. Ohne Ende zählt ein Termin eine Stunde, eine Frist nur als Zeitpunkt. Heißt ein
Termin wie eine Aufgabe („Pimsleur“ oder „Paper: eine Session“), ist er die Uhrzeit für diese Aufgabe. Dasselbe gilt für ein
Vorhaben mit Uhrzeit im Text („am Di 29.12. um 18 Uhr“).

Die Einstellungen stehen in `config.json`, Änderungen gelten nach einem Neustart:

```json
"day_plan": {
  "start": "09:00", "start_on": { "sa": "10:00" }, "evening": "20:00", "pause_minutes": 10,
  "order": ["anki", "selbststudium", "vorhaben", "reading"],
  "minutes": { "leetcode": 45, "vorhaben": 60 },
  "breaks": [{ "title": "Mittag", "from": "12:30", "until": "13:15" }]
}
```

`start` ist der Beginn des Tages, `evening` der Abend zum Nachholen. `order` ist die Reihenfolge; passt eine Aufgabe nicht vor
den nächsten Termin, rückt eine kürzere vor. `minutes` nennt die Dauer, wo keine Minuten in der Aufgabe stehen. Ohne
`day_plan` gibt es keinen Tagesplan.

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

Drei Aufgaben, jede ein kurzer Chat mit Claude: Lernchat zweimal pro Woche (ab 14. 12., ab 5. 1. 2027 pausiert), Sprachchat fünfmal, das Wochenreview sonntags. Du startest sie mit dem Knopf an der Aufgabe auf der
Checkliste. Er öffnet in der Claude-App eine neue Code-Sitzung im Projektordner, mit `/lernchat` bzw. `/sprachchat`
schon im Eingabefeld. Die App fragt jedes Mal kurz, ob sie den Ordner nutzen darf, danach drückst du Enter. Die Skills
laufen mit Sonnet (`model: sonnet` im Skill), das schont das Nutzungslimit deines Abos.

Mit `"chat_app": "terminal"` in der `config.json` startet der Knopf stattdessen `claude.exe` in einem Konsolenfenster
(Modell aus `chat_model`, Pfad bei Bedarf in `claude_path`). Nur dort gibt es „… beenden“ und das automatische Schließen
nach dem Eintrag.

- **Lernchat** (`/lernchat`): Sampling, mit dem Lernprofil unter `~/Lernmeister/Sampling/`. Er **testet nur**,
  erarbeitet wird im Selbststudium. Die Einheit ist das **Konzept**: Der Chat führt in `konzepte.md` eine Liste aller
  prüfungsrelevanten Konzepte (eine Prüfungsfrage, die man in 1 bis 3 Minuten beantwortet, etwa 4 bis 8 je Vorlesung).
  Er fragt wackelnde und fällige Konzepte ab und in jeder Runde auch solche, die du in den Selbststudium-Notizen mit Nummer
  genannt hast, zuerst die noch nie getesteten. Wer dort `K07` schreibt, wird also danach gefragt. Nach jeder Antwort gibt er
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

Einstellungen in `config.json` unter `lernchat`, `sprachchat` und `wochenreview`:

| Wert | Bedeutung |
| --- | --- |
| `per_week` | Chats pro Woche (Lernchat 2, Sprachchat 5) |
| `weekday` | Statt `per_week`: der Chat ist an diesem Tag dran (`"so"` beim Wochenreview) und bleibt es, bis er gemacht ist |
| `min_score` | Ab diesem Score zählt ein Chat. 0 heißt: jeder vollständig gemachte Chat zählt (eingestellt) |
| `languages` | Nur Sprachchat: Sprachcode und Name der wählbaren Sprachen |
| `core_lectures` | Nur Lernchat: die Konzepte der Vorlesungen 1 bis so viele müssen getestet sein, bevor Simulationen kommen (6) |
| `paused` | `true` schaltet den Chat ab, ohne die übrigen Werte zu verlieren |

Pausieren: `"paused": true` beim Chat eintragen und den Dienst neu starten.

Eine Phase kann Wochenziel und Sprachen ändern, etwa `"override": {"sprachchat": {"per_week": 2, "languages": {"no":
"Norwegisch"}}}`. So läuft es ab 5. 1. 2027: In Norwegen übt der Sprachchat Norwegisch für den Alltag, zweimal
pro Woche. Chinesisch läuft dann über Anki weiter. `scripts/chat.py` liest dieselbe Phase wie die Checkliste.

- **Wochenreview** (`/wochenreview`): Rückblick auf die Woche und 3 bis 5 Vorhaben für die nächste, jedes mit einem Tag. Claude liest dazu
  die Checkliste der Woche mit Uhrzeiten, offenen Aufgaben und Joker-Begründungen, die Muster der letzten 4 Wochen (wann
  du was meist machst und was an welchem Wochentag liegen bleibt), deine Notizen, die Chats und `data/kontext.md`. In diese Datei schreibst du, was gerade
  ansteht (Uni, Projekte, Termine, Ziele). Claude legt sie beim ersten Review an und hält sie mit dir aktuell. Die
  Vorhaben werden wie Schwächen eingetragen und bleiben offen, bis ein späteres Review sie als erledigt oder
  gestrichen meldet. Holst du ein verpasstes Review unter der Woche nach, geht es um die Woche davor.
  Stand: `python scripts/chat.py wochenreview status`.

Ein Chat zählt, sobald du ihn vollständig gemacht hast. Der Score steuert nur, was wiederholt wird, und ob eine
Vorlesung als erarbeitet (ab 0,7) oder gefestigt (ab 0,85) gilt. Unter 0,7 bietet Claude eine freiwillige zweite Runde
zu den Schwächen an.

Pro Tag zählt höchstens ein Chat je Aufgabe. Die Aufgabe sperrt erst, wenn die übrigen Tage der Woche (bis Sonntag) nur
noch für das Wochenziel reichen, bei 5 pro Woche also ab Mittwoch. An Montag und Dienstag steht sie auf „Heute frei“:
kein Haken, aber sie sperrt nicht. Ist das Ziel erreicht, bleibt sie bis Montag 1 Uhr frei, weitere Chats zählen trotzdem. Die Punktzahl bewertet Claude selbst. Wer sie hochschreibt, betrügt
nur sich. Ohne `lernchat` oder `sprachchat` in der Config gibt es die jeweilige Aufgabe nicht.

## Seiten neben der Checkliste

Oben in der Leiste (am Handy unten) wechselt man zwischen der Checkliste und drei Seiten. Keine davon sperrt etwas.

- **Lesepfad** (<http://127.0.0.1:47615/papers>): die Paper aus `papers.json`, ein Pfad pro Themengebiet, mit ←/→ oder
  Wischen zu wechseln. Ein Paper hakt man mit der Kernaussage in eigenen Worten ab. Nach 7, 30 und 90 Tagen
  (`pages.paper_review_days`) ist es zum Wiederholen aus dem Kopf fällig; die Checkliste zeigt das unter „Vorhaben“.
  Beim Abhaken prüft Claude, ob die Kernaussage zum Paper passt, und sagt sonst, was fehlt, ohne die Lösung zu verraten.
  Lehnt es auch eine zweite, geänderte Fassung ab, kannst du sie trotzdem eintragen. Ist Claude nicht erreichbar, wird sie
  ungeprüft gespeichert und so markiert. An Claude gehen dabei Titel und Quelle des Papers und deine Kernaussage. Claude
  liest das Paper nicht nach, sondern urteilt aus seinem Wissen; unbekannte Paper prüft es nur grob. Modell und Wartezeit
  stehen unter `pages.paper_check`, ohne den Eintrag prüft niemand.
  Beim Wiederholen bewertet Claude, ob du den Inhalt noch kannst (sitzt, teilweise, vergessen), und sagt, was fehlte. Es
  vergleicht mit dem Paper, nicht mit deiner alten Notiz. Die Bewertung bestimmt den nächsten Termin: „sitzt“ rückt zum
  nächsten Abstand vor, „teilweise“ wiederholt ihn, „vergessen“ fängt von vorn an. Ist Claude nicht erreichbar, bleibt das
  Paper fällig. Ohne `pages.paper_check` vergleichst du selbst mit deiner Notiz.
  Die Datei wird bei jedem Aufruf neu gelesen. Der Lesestand liegt in `data/papers_progress.json`.
- **Termine** (<http://127.0.0.1:47615/termine>): Fristen, Prüfungen, Treffen, Reisen, Geburtstage mit Countdown und
  Zeitstrahl über zwölf Wochen, dazu Vorlesungen, Sport und anderes, das jede Woche ist (siehe „Tagesplan“). Die nächsten vier stehen auf der Checkliste, dort lässt sich auch direkt einer
  eintragen. Gespeichert in `data/termine.json`; von der Kommandozeile mit `python scripts/termin.py add|list|skip|delete`.
  Die Termine gleichen sich täglich mit Kalendern und Postfächern ab, siehe unten.
- **AI News** (<http://127.0.0.1:47615/news>): tägliche Briefings als `data/news/JJJJ-MM-TT.md` (`pages.news_dir`),
  geschrieben von einer geplanten Claude-Aufgabe. Die Checkliste zeigt die Punkte unter `**TL;DR**` des neuesten.
  Mit `pages.news_url` schreibt sie ein Raspberry Pi, damit der PC dafür aus bleiben darf (Einrichtung: `pi/README.md`). Der
  PC holt beim Start und alle 10 Minuten, was ihm aus den letzten 30 Tagen fehlt. Ein Briefing, das schon da ist, bleibt.
  Ist der Pi aus, ändert sich nichts. Ohne den Eintrag fragt niemand den Pi.

### Termine mit Kalender und Mail abgleichen

Einmal pro Tag, beim Tageswechsel um `day_rollover_hour` (1 Uhr), liest der Dienst die Kalender und die neuen Mails.
War der PC aus, holt er den Lauf beim nächsten Start nach. „Jetzt abgleichen“ auf der Termine-Seite stößt ihn von Hand
an. Die Quellen stehen in `data/termine_quellen.json`. Die Datei liegt in `data/` und damit nicht in git; ohne sie gibt es
keinen Abgleich:

```json
{
  "calendars": [
    {"name": "Google", "url": "https://calendar.google.com/calendar/ical/…/private-…/basic.ics"}
  ],
  "mail": [
    {"name": "Gmail", "host": "imap.gmail.com", "user": "ich@gmail.com", "password": "App-Passwort", "folder": "INBOX"}
  ]
}
```

- **Kalender**: die geheime iCal-Adresse (Google: Kalender-Einstellungen → „Privatadresse im iCal-Format“; Outlook:
  Kalender veröffentlichen → ICS-Link). Übernommen werden Einzeltermine der nächsten 365 Tage
  (`termine_sync.days_ahead`) mit Datum, Uhrzeit in Ortszeit, Zeitzone der Einladung und Enddatum. Serientermine wie
  wöchentliche Vorlesungen bleiben draußen.
- **Mail**: IMAP mit einem App-Passwort (Google: Konto → Sicherheit → App-Passwörter, braucht 2-Faktor). Der Ordner
  wird nur lesend geöffnet, Mails bleiben ungelesen. Gelesen werden die Mails seit dem letzten erfolgreichen Lauf, beim
  ersten Mal die letzten 14 Tage. Kalenderanhänge (Einladung, Änderung, Absage) werden übernommen. Nennt ein Betreff ein
  Datum und klingt nach Frist oder Termin, erscheint er als **Vorschlag zum Prüfen** oben in der Agenda. Dort kannst du
  ihn mit einer Art übernehmen oder verwerfen. Gespeichert werden nur Betreff und Absendername, nie der Mailtext.

Ein abgeglichener Termin trägt die UID seiner Quelle. Verschiebungen und Absagen ändern ihn deshalb an Ort und Stelle,
und dieselbe Einladung aus Kalender und Mail bleibt ein Eintrag. Was ein erreichbarer Kalender nicht mehr führt,
verschwindet; vergangene Termine bleiben. Von Hand eingetragene Termine fasst der Abgleich nie an. Steht derselbe Termin
schon von Hand drin (gleicher Tag und Titel), kommt kein zweiter dazu. Löschst du einen abgeglichenen Termin, bleibt er
gelöscht. Fällt eine Quelle aus, bleiben ihre Termine stehen. Die Termine-Seite zeigt dann den Fehler und den letzten
erfolgreichen Abgleich, die Checkliste einen Hinweis. Stand und Vorschläge liegen in `data/termine_sync.json`, Fehler
auch in `data/lock.log`, ohne Adressen oder Passwörter.

### Täglicher Mail-Check

Der Abgleich oben liest nur Betreff und Kalenderanhang. Die geplante Claude-Aufgabe „mail-check“ liest jeden Morgen auch den
Text der neuen Gmail-Mails und trägt Termine und Vorhaben ein, über `scripts/mail_check.py`. Ein Vorhaben mit Datum ist an
seinem Tag Pflicht. Was es schon gibt, was du gelöscht oder abgehakt hast, kommt nicht noch einmal. `data/mail_check.json`
merkt sich die IDs der gelesenen Mails und die Einträge, nie den Mailtext. Höchstens 5 Termine und 5 Vorhaben pro Lauf.

Die **Vorhaben** auf der Checkliste sind die offenen Vorhaben aus dem Wochenreview. An ihrem Tag stehen sie in der
Aufgabenliste, siehe „Wochenplan“. Abhaken und Ergänzen schreibt in
`data/wochenreview.jsonl` (Modus `todo`); das zählt nicht als Review, und `/wochenreview` sieht die Änderungen.

## Verlauf und Tray-Symbol

Die Checkliste zeigt deine Serie, den Rekord, die Wochenbilanz, die übrigen Joker und einen Kalender. Der Kalender färbt
jeden Tag nach den erledigten Aufgaben, je mehr, desto kräftiger das Grün. Ein gelber Ring markiert Tage mit Joker, ein
gestrichelter Tage, an denen du krank oder auf Reise warst. Nur komplett geschaffte Tage zählen für die Serie, auch wenn eine
Aufgabe per Joker erlassen wurde. Ein Tag, an dem *alle* Aufgaben per Joker erlassen wurden, zählt nicht mit, unterbricht
die Serie aber auch nicht, genauso wie Krank- und Reisetage. Der Verlauf beginnt mit dem ersten Tag, an dem du etwas
erledigt hast.

Pro Tag merkt sich der Dienst in `data/state.json` unter `history` auch, wann er jede Aufgabe zum ersten Mal als erledigt
gesehen hat (`times`) und was offen blieb (`open`). Bei Anki am Handy ist das der Moment nach dem Synchronisieren. Daraus
liest das Wochenreview seine Muster.

Das Symbol neben der Uhr zeigt, wie viele Aufgaben erledigt sind: rot gesperrt, grün frei. Ein
Klick öffnet die Checkliste. Zu den Zeiten in `reminders` erinnert es dich an alles, was noch offen ist. Die Zeiten
stehen im Format `HH:MM`. Kurz vor der Nachtruhe meldet es sich auch.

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
Das Handy fragt den PC über [Tailscale](https://tailscale.com/), also aus jedem Netz und ohne einen Server im Internet.
Ist der PC aus, geht die App trotzdem, siehe „Ohne PC“. Für die Sperre gilt dann der letzte bekannte Stand, und ab 1 Uhr ist
wieder gesperrt, bis der PC etwas anderes meldet. Stufen, Nachtruhe und freie Tage kennt die App seit Version 1.9.
Die Nachtruhe und eine eingetragene Reise rechnet das Handy selbst aus, auch ohne PC.

Das Handy fragt nicht ständig nach, das schont den Akku. Es gleicht sich etwa einmal pro Stunde ab, auch bei
geschlossener App, und sonst nur, solange die App offen ist, wenn du oben rechts unter **Einstellungen** auf **Synchronisieren** tippst und wenn du eine gesperrte App oder Seite öffnest. Ist sie dann frei, geht die App gleich wieder auf. Hat
nur ein Krank- oder Reisetag etwas geöffnet, fragt es beim Benutzen alle paar Minuten nach, damit „Wieder da“ ankommt.

### Ohne PC

Seit Version 2.0 braucht die App den PC nur noch zum Abgleichen. Sie hat eine Kopie der Seiten, den letzten Stand und die
Checklisten der nächsten 14 Tage auf dem Handy. Ein Hinweis oben zeigt, von wann der Stand ist und wie viel noch wartet.

- **Geht ohne PC:** Timer starten, pausieren und mit Notiz abschließen, Vorhaben, Termine, Paper abhaken und wiederholen, das
  neueste Briefing lesen.
- **Braucht den PC:** Joker, Krank und Reise, der Termin-Abgleich und die Chats. Anki, LeetCode und GitHub prüft auch nur er.

Was du einträgst, bleibt auf dem Handy, bis der PC es übernommen hat. Er trägt es mit der Uhrzeit ein, zu der du es gemacht
hast, auch für vergangene Tage: Verlauf, Serie und Wochenziel zählen dann nachträglich. Jeder Eintrag zählt nur einmal, und
nach 14 Tagen gar nicht mehr. **Die Sperre öffnet sich erst, wenn der PC die Einträge bestätigt hat**, denn er prüft die Notizen. Lehnt er einen ab, steht er
mit dem Grund oben auf der Checkliste. Dort änderst du ihn, schickst ihn noch einmal oder verwirfst ihn.

Seit Version 2.1 holt die App ohne PC auch die neuen AI News, direkt vom Raspberry Pi (siehe „Seiten neben der Checkliste“).
Seine Adresse erfährt sie vom PC, und sie fragt nur Adressen im Tailscale-Netz.

Alles liegt nur im privaten Speicher der App und auf deinem PC. Koppelst du einen anderen PC, löscht die App die Kopie; wartende Einträge
gehen an den neuen. Deinstallierst du die App vorher, sind sie weg.

### Einrichten

Updates holt sich die App selbst: Nach `android\gradlew.bat -p android assembleRelease` am PC tippst du in der App auf
**Einstellungen → Nach Update suchen**. Sie lädt die neue Version vom PC, Android fragt vor der Installation nach. Beim ersten Mal musst du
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
`phone.blocked_sites`. Apps in `phone.game_apps` (ohne Eintrag Wild Rift) gehen nur auf, wenn alles erledigt ist, nicht an
Krank- oder Reisetagen. Webseiten erkennt die App an der Adresszeile von Chrome, Firefox, Edge, Brave, Samsung Internet,
Opera, DuckDuckGo, Vivaldi und Kiwi. In anderen Browsern und in Apps, die Seiten selbst anzeigen, greift das nicht. Der
Handy-Zugang lässt sich mit `"phone": {"enabled": false}` abschalten. Das Token liegt in `data/phone_token.txt`.
Löschst du es, entsteht beim nächsten Start ein neues, und das Handy muss neu koppeln. Wer die Bedienungshilfe
abschaltet, hebt die Sperre auf.

## Tests

```powershell
python -m unittest discover -s tests
```

`python main.py --dry-run` startet alles, ohne ein Programm zu schließen.

## Grenzen

Die Sperre ist eine Hürde, keine Festung. Sie lässt sich umgehen, indem du die Erweiterung entfernst, einen anderen
Browser oder das Handy nutzt oder `data/state.json` bearbeitest. Die LeetCode-Prüfung nutzt eine inoffizielle
öffentliche Schnittstelle. Fällt sie aus, bleibt die Sperre aktiv.

- **Pimsleur und Lesen bleiben Selbstnachweise.** Der Dienst sieht, dass der Timer abgelaufen ist (bei Pimsleur nur, wenn du
  ihn nutzt) und die Zahl nicht zurückgeht, nicht ob du zugehört oder gelesen hast. Claude erkennt eine Notiz ohne Inhalt, aber keine
  erfundene. Beim Selbststudium fällt es im Lernchat auf.
- **Krank und Reise beruhen auf deinem Wort.** Die Wartezeit und die Grenzen verhindern nur, dass es zur Gewohnheit wird.
- **Die Zeitzone zählt.** Nachtruhe und Tageswechsel gehen am PC und am Handy nach der eigenen Uhr des Geräts.
- **Browser-Zeit misst Anwesenheit, nicht Lernen.** Sie sieht, dass die Seite vorne war und du am Rechner warst. Ein
  Tab, der Ton abspielt, zählt auch ohne Eingabe. Am Handy, in anderen Browsern oder ohne Erweiterung zählt nichts.
- **Anki am Handy** zählt erst nach dem Synchronisieren am PC, das gilt auch für Anki Norwegisch.
