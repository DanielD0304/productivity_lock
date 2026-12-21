# Productivity Lock auf iPhone und iPad

Das Dashboard läuft in **Chrome oder Safari**. SafeSearch und die App-Sperre sind freiwillige Extras.
Die Checkliste läuft als App auf dem Home-Bildschirm, mit Lesepfad, Forschungslog, Terminen und AI News. Timer, Notizen
und Joker gehen dort auch. Dazu kommen SafeSearch für das ganze Gerät und die App-Sperre über Kurzbefehle.

Das Gerät erreicht den PC über [Tailscale](https://tailscale.com/), zu Hause und unterwegs. Der PC muss dafür an sein.

## Einrichten (pro Gerät einmal)

1. **Tailscale** aus dem App Store installieren und mit demselben Konto wie am PC anmelden.
2. Am PC den privaten QR-Code unter `data/phone_pairing.png` öffnen. QR-Code und Seitenadresse gewähren Zugriff
   auf das Dashboard. Beides privat halten. Fehlt der Code, zeigt er auf Android oder hat sich der Zugang geändert,
   im Projektordner ausführen

   ```powershell
   .\.venv\Scripts\python.exe -m app.phone
   ```

3. Mit der Kamera scannen und in einem normalen Browser-Tab öffnen. Bei „Mit dem PC verbunden“ auf
   **Dashboard öffnen** tippen. Dazu ist keine Profilinstallation nötig.
   - Für „Lock“ auf der **Einrichtungsseite** auf **Teilen → Zum Home-Bildschirm → Hinzufügen** tippen.
     In [Chrome](https://support.google.com/chrome/answer/15085120?co=GENIE.Platform%3DiOS&hl=de)
     kann der Eintrag „Zum Startbildschirm hinzufügen“ heißen. Das Symbol einmal testen.
   - **SafeSearch** bei Bedarf separat einrichten, siehe unten.
   - Unter **Apps mit Kurzbefehlen sperren** lässt sich die private Statusadresse kopieren.

## Fehler eingrenzen

- **Seite öffnet sich gar nicht** — PC und Gerät müssen sich im selben Tailscale-Netz erreichen dürfen.
  Bei einem alten Code die aktuelle Einrichtung vom PC scannen.
- **PC erreicht, Kopplung fehlt** — Cookies für Prod Lock zulassen und den Code in einem normalen Tab erneut öffnen.
  Wenn nur das Symbol scheitert, die Einrichtungsseite aus dem funktionierenden Browser neu zum Home-Bildschirm hinzufügen.
- **PC nicht erreichbar** — PC aufwecken, Tailscale auf beiden Seiten prüfen und **Erneut prüfen** antippen.
- **Dashboard nicht verfügbar** — am PC prüfen, ob Prod Lock läuft. Nach einer Aktualisierung des Python-Servers
  wird das neue DNS-Profil erst beim nächsten Start von Prod Lock ausgeliefert.

## SafeSearch

1. **Profiladresse kopieren** antippen und die Adresse in **Safari** öffnen. Sie enthält keinen Zugang zum
   Dashboard. In Safari funktioniert auch **Profil direkt laden**.
2. Den Download zulassen. Innerhalb von [8 Minuten](https://support.apple.com/de-de/102400) unter
   **Einstellungen → Profil geladen** den Inhalt prüfen. Das lokal erstellte Profil „Productivity Lock – SafeSearch“
   ist unsigniert und enthält nur die DNS-Einstellungen für den [CleanBrowsing Family Filter](https://cleanbrowsing.org/filters).
   Nur bei passender Quelle und gewünschtem Filter installieren.
3. Fehlt der Eintrag, das Profil an einem vertrauten Ort in Safari erneut laden. Bei einer Gerätebeschränkung
   keine Schutzfunktionen abschalten. Für die Fehlersuche genügt der Wortlaut der Meldung ohne private Adressen.

Das Profil für private Geräte verwendet keine [nur für betreute Geräte vorgesehenen Optionen](https://developer.apple.com/documentation/devicemanagement/dnssettings).

Das Profil schickt die DNS-Anfragen verschlüsselt über den Familienfilter von CleanBrowsing, im WLAN und mobil. Google,
Bing und DuckDuckGo zeigen dann nur SafeSearch-Ergebnisse, YouTube läuft im eingeschränkten Modus, Seiten für Erwachsene
sind gesperrt.

- **iCloud Privat-Relay** (Einstellungen → dein Name → iCloud) kann in Safari den Filter umgehen.
- **Bildschirmzeit → Beschränkungen → Webinhalte → nicht jugendfreie Websites beschränken** als zweite Schicht.
- VPNs mit eigenem DNS können den Filter umgehen. Prüfe ihn deshalb einmal mit eingeschaltetem Tailscale: Unter
  `google.com/safesearch` muss „Filtern“ stehen und sich nicht ändern lassen.

## App-Sperre mit Kurzbefehlen

1. **Kurzbefehle** → **Automation** → **+** → **App**. YouTube, Instagram, Netflix, LinkedIn und Chess.com wählen,
   **Wird geöffnet** und **Sofort ausführen** anhaken.
2. **Neue leere Automation** mit diesen Aktionen:
   1. **Inhalte von URL abrufen**: die Adresse von der Einrichtungsseite.
   2. **Wörterbuchwert abrufen**: Wert für `state`.
   3. **Wenn** *Wörterbuchwert* **ist nicht** `frei`: **Zum Home-Bildschirm**.
3. In Safari sperrst du dieselben Seiten unter **Bildschirmzeit → Webinhalte → Nie erlauben**.

Die Adresse enthält denselben privaten Zugang wie der QR-Code. Die Automation nicht teilen.
Der Statusaufruf liefert nur den Stand, etwa `{"unlocked": false, "state": "gesperrt", "finished": 4, "required": 6}`. Der Statusaufruf ändert nichts. Den **Bildschirmzeit-Code** am besten von jemand anderem setzen lassen.

Hast du schon eine Automation mit einer alten Adresse (`192.168.…`), ersetze die URL. Die alte antwortet nicht mehr.

## Grenzen

- Ist der PC aus oder Tailscale getrennt, bricht der Kurzbefehl ab und die App bleibt offen.
- Automation und DNS-Profil lassen sich auf dem Gerät wieder abschalten. Ohne betreute Geräteverwaltung kann iOS das nicht
  verhindern.
- Eine Sperre, die auch ohne PC hält, braucht eine native App mit Apples Family Controls. Dafür sind ein Mac (oder
  Cloud-Build) und ein bezahltes Apple-Entwicklerkonto nötig.
- Neues Token: `data/phone_token.txt` löschen, den Dienst neu starten und die Geräte neu koppeln.
