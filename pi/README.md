# AI News auf dem Raspberry Pi

Der Pi schreibt das tägliche Briefing, damit der PC dafür aus bleiben darf. PC und Handy-App holen es sich über Tailscale.

- `ki-news.timer` startet um 7:05 Uhr `news_job.py`. Claude sucht im Netz und hat nur Websuche und Webabruf, keine Dateien
  und keine Befehle. Die Datei schreibt das Skript. Scheitert ein Lauf, etwa am Claude-Limit, kommt der nächste Versuch um
  8:05, 9:30, 11:00, 12:30 oder 15:00 Uhr. Steht das Briefing, tun die übrigen nichts.
- `ki-news-server.service` stellt die Dateien auf Port 47620 bereit, nur lesend und nur auf dem Pi selbst. Tailscale leitet
  den Port an die eigenen Geräte weiter. Ein Token gibt es nicht: Wer im Tailscale-Netz ist, kann die News lesen.
- Der Benutzer `ki-news` hat kein sudo und höchstens 900 MB Arbeitsspeicher.

| Ort auf dem Pi | Inhalt |
| --- | --- |
| `/var/lib/ki-news/news` | Briefings als `JJJJ-MM-TT.md` |
| `/etc/ki-news/auftrag.md` | Auftrag an Claude. Steht nicht im Repo, weil er Persönliches enthalten kann |
| `/etc/ki-news/zugang.env` | Claude-Zugang, nur für root lesbar |

## Einrichten

1. Programme ablegen, aus einer Kopie des Repos auf dem Pi: `sudo bash pi/einrichten.sh /pfad/zu/claude`
2. Auftrag als `/etc/ki-news/auftrag.md` ablegen und die letzten drei Briefings nach `/var/lib/ki-news/news` kopieren.
3. Claude-Zugang: `claude setup-token` zeigt ein Token. Es kommt mit `sudo nano /etc/ki-news/zugang.env` als Zeile
   `CLAUDE_CODE_OAUTH_TOKEN=…` in die Datei und nirgendwo sonst hin. Optional dazu: `KI_NEWS_ARGS=--model sonnet`.
4. Ein Probelauf, der das heutige Briefing schreibt: `sudo systemctl start ki-news.service`, danach
   `systemctl status ki-news.service`.
5. Für die eigenen Geräte freigeben: `sudo tailscale serve --bg --tcp 47620 tcp://localhost:47620`
6. Erst wenn das Briefing gut ist: `sudo systemctl enable --now ki-news.timer`

`tailscale serve reset` hebt alle Freigaben des Pi auf, auch diese. Dann Schritt 5 wiederholen.

## Abschalten

`sudo systemctl disable --now ki-news.timer ki-news-server.service` beendet beides, die Briefings bleiben liegen.
