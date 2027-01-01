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

## Umzug ins Internet

In `.env` die Internet-Variante aus `.env.example` eintragen (`DOMAIN` muss auf den Server zeigen, Ports 80 und 443 offen), dann:

```sh
docker compose --profile internet up -d --build
```

Caddy holt das HTTPS-Zertifikat automatisch. Im Heimnetz ohne HTTPS funktioniert die App im Browser vollständig, lässt sich aber nicht überall richtig installieren und hat keinen Offline-Start.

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
- Wer wem wann etwas geschickt hat, bleibt 14 Tage für die Statusanzeige, ohne Bild und Text.

## Entwicklung

```sh
pip install -r requirements.txt pytest httpx
python -m pytest
uvicorn app.main:app --reload --port 8080
```

Schnittstelle für den ESP32: [docs/GERAETE-API.md](docs/GERAETE-API.md). Die Schriften in `app/static/fonts` stehen unter der SIL Open Font License.
