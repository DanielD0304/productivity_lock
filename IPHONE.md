# Productivity Lock auf iPhone und iPad

Die Checkliste läuft als App auf dem Home-Bildschirm, mit Lesepfad, Forschungslog, Terminen und AI News. Timer, Notizen
und Joker gehen dort auch. Dazu kommen SafeSearch für das ganze Gerät und die App-Sperre über Kurzbefehle.

Das Gerät erreicht den PC über [Tailscale](https://tailscale.com/), zu Hause und unterwegs. Der PC muss dafür an sein.

## Einrichten (pro Gerät einmal)

1. **Tailscale** aus dem App Store installieren und mit demselben Konto wie am PC anmelden.
2. Am PC den Link zeigen lassen. Er enthält dein Token, also nicht weitergeben:

   ```powershell
   python -m app.phone
   ```

3. Den QR-Code mit der Kamera scannen, der Link öffnet sich in **Safari**. Die Seite führt durch die drei Schritte:
   - **App:** Teilen → Zum Home-Bildschirm → Hinzufügen.
   - **SafeSearch:** Profil laden, dann Einstellungen → Profil geladen → Installieren.
   - **Apps sperren:** die Kurzbefehle-Automation, mit Adresse zum Kopieren.

## SafeSearch

Das Profil schickt die DNS-Anfragen verschlüsselt über den Familienfilter von CleanBrowsing, im WLAN und mobil. Google,
Bing und DuckDuckGo zeigen dann nur SafeSearch-Ergebnisse, YouTube läuft im eingeschränkten Modus, Seiten für Erwachsene
sind gesperrt.

- **iCloud Privat-Relay ausschalten** (Einstellungen → dein Name → iCloud). Sonst umgeht Safari den Filter.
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

Die Adresse liefert nur den Stand, etwa `{"unlocked": false, "state": "gesperrt", "finished": 4, "required": 6}`. Ändern
lässt sich damit nichts. Den **Bildschirmzeit-Code** am besten von jemand anderem setzen lassen.

Hast du schon eine Automation mit einer alten Adresse (`192.168.…`), ersetze die URL. Die alte antwortet nicht mehr.

## Grenzen

- Ist der PC aus oder Tailscale getrennt, bricht der Kurzbefehl ab und die App bleibt offen.
- Automation und DNS-Profil lassen sich auf dem Gerät wieder abschalten. Ohne betreute Geräteverwaltung kann iOS das nicht
  verhindern.
- Eine Sperre, die auch ohne PC hält, braucht eine native App mit Apples Family Controls. Dafür sind ein Mac (oder
  Cloud-Build) und ein bezahltes Apple-Entwicklerkonto nötig.
- Neues Token: `data/phone_token.txt` löschen, den Dienst neu starten und die Geräte neu koppeln.
