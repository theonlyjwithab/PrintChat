# PrintChat-Server

Web-App, Nutzerverwaltung, Bildaufbereitung und Druck-Warteschlange in einem Docker-Container.

## Start auf dem Raspberry Pi

Voraussetzung: 64-Bit-Raspberry-Pi-OS und [Docker](https://docs.docker.com/engine/install/debian/).

```sh
cd server
cp .env.example .env        # PUBLIC_URL auf die Adresse des Pi setzen
docker compose up -d --build
docker compose logs app     # zeigt beim ersten Start den Link für den Admin
```

Den Link öffnen, Namen und Passwort setzen, fertig. Danach unter **Freunde** Leute einladen und mit **Drucker verbinden** den Geräteschlüssel für ihren ESP32 erzeugen.

Admin-Passwort vergessen: `docker compose exec app python -m app.cli`

## Ohne Drucker ausprobieren

```sh
python3 tools/sim_geraet.py http://raspberrypi.local:8080 GERÄTESCHLÜSSEL --speichern ausdrucke
```

Das Skript verhält sich wie ein ESP32 und legt die „Ausdrucke“ als JPEG im Ordner ab.

## HTTPS auf dem Raspberry Pi, für Benachrichtigungen

Push-Nachrichten, das Installieren als App und der Offline-Start brauchen HTTPS. Am einfachsten geht das mit [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel): eine feste `https://`-Adresse ohne eigene Domain und ohne Freigabe am Router. Freunde und ihre ESP32 brauchen dafür selbst kein Tailscale.

1. Auf dem Pi [Tailscale installieren](https://tailscale.com/docs/install/linux), dann `sudo tailscale up`.
2. `sudo tailscale funnel --bg 8080`. Beim ersten Mal zeigt der Befehl einen Link, unter dem man HTTPS und Funnel freischaltet. Danach steht dort die Adresse, etwa `https://raspberrypi.beispiel.ts.net`.
3. In `.env` eintragen: `PUBLIC_URL=https://raspberrypi.beispiel.ts.net` und `APP_BIND=127.0.0.1`, dann `docker compose up -d`.

Die App ist damit öffentlich erreichbar, hinein kommt man nur mit Konto. Wieder abschalten: `sudo tailscale funnel reset`.

Läuft auf dem Pi schon ein Reverse Proxy mit Zertifikat (etwa Caddy mit DuckDNS), reicht dort ein weiterer Eintrag auf `127.0.0.1:8080`. Die App ist dann nur dort erreichbar, wo dieser Proxy es ist.

## Benachrichtigungen

Jeder schaltet sie auf seinem Handy unter **Status** oder **Drucker** ein und wählt aus, was er wissen will: eigenes Foto gedruckt, Foto für mich gedruckt, Drucker braucht Hilfe. Auf dem iPhone (ab iOS 16.4) geht das nur, wenn PrintChat über „Teilen“ und „Zum Home-Bildschirm“ installiert ist. Abmelden beendet die Nachrichten auf diesem Gerät.

Der Schlüssel dafür entsteht beim ersten Start in `/data/vapid.pem`. Geht er verloren, muss jeder die App einmal neu öffnen. Ändert sich die Adresse des Servers, müssen alle die Benachrichtigungen dort neu einschalten.

## Firmware der ESP32 aus der Ferne aktualisieren

Der Server verteilt Updates, signiert werden sie auf dem Laptop. So kann niemand fremde Software einspielen, auch nicht über einen gehackten Server.

1. Einmalig auf dem Laptop: `pip install cryptography`, dann `python tools/firmware_paket.py schluessel`. **Die Schlüsseldatei und ihr Passwort an einem zweiten Ort sichern.** Gehen sie verloren, sind keine Fernupdates mehr möglich. Der angezeigte öffentliche Schlüssel kommt in die Firmware.
2. Pro Version: `python tools/firmware_paket.py paket printchat.bin 0.3.0`.
3. Die `.pcfw`-Datei in der App unter **Freunde**, **Firmware der Druckerbrücken** hochladen.
4. Bei jeder Person unter **Verwalten** freigeben, zuerst beim eigenen Gerät. Erst wenn das wieder druckt, die anderen.

Wartezeiten wie der Abfrage-Abstand brauchen kein Update. Sie stehen in `.env`, die Liste ist in der [Geräte-API](docs/GERAETE-API.md#wartezeiten-vom-server).

## Umzug ins Internet

In `.env` die Internet-Variante aus `.env.example` eintragen (`DOMAIN` muss auf den Server zeigen, Ports 80 und 443 offen), dann:

```sh
docker compose --profile internet up -d --build
```

Caddy holt das HTTPS-Zertifikat automatisch. Ohne HTTPS läuft die App im Browser, aber ohne Benachrichtigungen und ohne Offline-Start.

## Farbkorrektur

Ohne Korrektur druckt der P210R leicht rosa. `tools/farbtabelle.py` liest die Farbtabelle aus der Kodak-App (Anleitung im Skript). Danach:

```sh
docker compose cp color.cube app:/data/color.cube
```

Sie gilt ab dem nächsten Foto. Zum Abschalten die Datei löschen.

## Datenschutz

- Das Handy verkleinert das Foto vor dem Hochladen, Standort und andere Metadaten fallen dabei weg.
- Das hochgeladene Foto wird nur im Arbeitsspeicher verarbeitet. Gespeichert wird allein das fertige Druckbild, und zwar verschlüsselt. Öffnen kann es der Server nur, während der ESP32 des Empfängers sich mit seinem Schlüssel meldet. Eine gestohlene Datenbank enthält also keine lesbaren Bilder. Wer den laufenden Server übernimmt, könnte neue Bilder dagegen mitlesen.
- Meldet der ESP32 „gedruckt“, wird das Bild sofort gelöscht, ebenso beim Zurückziehen oder Leeren der Warteschlange.
- Benachrichtigungen enthalten nur kurzen Text mit Namen, nie ein Bild. Sie gehen verschlüsselt über den Push-Dienst des Browsers (Google, Apple, Mozilla oder Microsoft). Der sieht, wann etwas kommt, aber nicht was.
- Wer wem wann etwas geschickt hat, bleibt 14 Tage für die Statusanzeige, ohne Bild und Text.

## Entwicklung

```sh
pip install -r requirements.txt pytest httpx
python -m pytest
uvicorn app.main:app --reload --port 8080
```

Schnittstelle für den ESP32: [docs/GERAETE-API.md](docs/GERAETE-API.md). Die Schriften in `app/static/fonts` stehen unter der SIL Open Font License.
