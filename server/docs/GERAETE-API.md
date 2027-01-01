# Geräte-API: Server ↔ ESP32 (Version 1)

Der ESP32 fragt von sich aus nach Aufträgen (Polling über HTTP). Er muss im WLAN also nicht erreichbar sein, und am Router ist nichts einzurichten. Ein lauffähiges Beispiel ist [`tools/sim_geraet.py`](../tools/sim_geraet.py).

Basis: `{Server}/api/device/v1`. Alle Anfragen brauchen `Authorization: Bearer <Geräteschlüssel>`, Anfragen mit Body zusätzlich `Content-Type: application/json` und `Content-Length` (kein `chunked`).

**Im Captive Portal nötig:** Serveradresse und Geräteschlüssel. Der Schlüssel hat 25 Zeichen (`XXXXX-XXXXX-XXXXX-XXXXX-XXXXX`). Groß- und Kleinschreibung, Bindestriche und Verwechslungen wie O/0 oder I/1 gleicht der Server aus. Die Firmware schickt ihn so, wie er eingegeben wurde.

## Ablauf

```
POST /poll  ──► job: null  ──► poll_after Sekunden warten, wieder von vorn
            └─► job        ──► GET  /jobs/{id}/image    (ganz oder in Stücken)
                               BLE-Übertragung
                               POST /jobs/{id}/status   {"state": "printing"}   alle ~10 s
                               POST /jobs/{id}/status   {"state": "printed"}
```

## `POST /poll`

Zugleich Lebenszeichen und Frage nach Arbeit.

```json
{
  "state": "ready",
  "problem": null,
  "firmware": "0.1.0",
  "rssi": -61,
  "printer": {"name": "Kodak Instant-1234", "temperature": 31, "battery": 80, "jobs_done": 18, "jobs_failed": 3, "status_raw": "00ff…"}
}
```

| Feld | Bedeutung |
| --- | --- |
| `state` (Pflicht) | `ready`: Drucker per BLE erreichbar, nicht beschäftigt, kühl genug. **Nur dann gibt es Aufträge.** `busy`: arbeitet noch. `not_ready`: Drucker fehlt oder hat ein Problem. |
| `problem` | Einer der Codes unten oder `null`. Jede Meldung ersetzt die vorige. |
| `printer.battery` | Akku in Prozent, 0 bis 100 (Statusbyte `[5]`, sehr wahrscheinlich, in 20er-Stufen). |
| `printer.jobs_done`, `jobs_failed` | Zähler des Druckers für fertige und gescheiterte Aufträge, 16 Bit little endian ab Byte 4 und 16 von `9877e0cf`. Roh melden, den Stand seit dem Kartuschenwechsel rechnet der Server. Am besten nach jedem Druck neu lesen. |
| `printer.status_raw` | Alle Statusbytes als Hex. Die Länge ist frei (1 bis 64 Byte), gemessen wurden 17 statt 16. |

Alle Felder außer `state` sind freiwillig. Fehlt in `printer` ein Wert, bleibt der zuletzt gemeldete stehen. Seriennummer und MAC aus `9877e0ce` nicht senden.

Antwort:

```json
{"job": {"id": "d124634c79363e70", "size": 97190, "sha256": "…", "copies": 1}, "hold": false, "poll_after": 10}
```

- `job` ist `null`, wenn nichts ansteht.
- `hold: true`: Die Warteschlange pausiert wegen eines Druckerproblems (siehe Problem-Codes). Einfach weiter pollen.
- **`ready` heißt auch: kein Auftrag läuft.** Meldet das Gerät während eines Auftrags `ready`, nimmt der Server an, dass es neu gestartet ist. War die Übertragung noch nicht fertig (`sending`), kommt der Auftrag noch einmal. War der Druck schon gemeldet (`printing`), fragt die App den Besitzer, ob das Foto da ist, damit nichts doppelt gedruckt wird.

## `GET /jobs/{id}/image`

Das fertige JPEG (640×1024, baseline), schon mit Nullen aufgefüllt. Unverändert an den Drucker senden.

- Größe zwischen **33.792 und 250.000 Byte**, gleich `size` und damit gleich `len` im Startpaket.
- **In Stücken laden**, wenn der RAM nicht für das ganze Bild reicht (klassischer ESP32 ohne PSRAM): `Range: bytes=0-3999` liefert `206` mit `Content-Range: bytes 0-3999/97190`. Beliebig viele Abrufe sind erlaubt. Ein Anfang hinter dem Ende liefert `416`.
- `sha256` gilt für das ganze Bild und lässt sich beim Lesen stückweise mitrechnen.
- Nur solange der Auftrag `sending` ist, sonst `409`.

Empfehlung für Boards ohne PSRAM: Stücke, die Vielfache von 200 Byte sind (Datenpaket `n = 200`), und ein Stück im Voraus laden, damit beim 20-ms-Takt keine Lücke entsteht. Wie lange Pausen der Drucker verzeiht, ist noch nicht gemessen. Falls er sie nicht verzeiht, kann das Bild erst vollständig in eine Flash-Partition und von dort zum Drucker gehen. Sie sollte nach dem Druck überschrieben werden, damit auch im ESP32 kein Foto bleibt.

## `POST /jobs/{id}/status`

```json
{"state": "printing", "problem": null, "printer": {"temperature": 38}}
```

| `state` | Wann | Wirkung |
| --- | --- | --- |
| `sending` | optional während der BLE-Übertragung | hält den Auftrag am Leben |
| `printing` | sobald alle Daten beim Drucker sind, dann etwa alle 10 s | ab jetzt kein automatischer Neuversuch mehr |
| `printed` | busy ging von 1 auf 0 **und** Statusbyte `[10] >= [11]` | **Bild wird endgültig gelöscht** |
| `failed` | sicher nichts gedruckt (z. B. BLE abgebrochen, Druckerzustand 6) | Bild bleibt erhalten. Je nach `problem` wartet der Server auf den Besitzer (siehe unten), sonst neuer Versuch nach 60 s, nach 5 Versuchen entscheidet der Besitzer |
| `unclear` | Ausgang unbekannt | der Besitzer entscheidet in der App |

Ohne Meldung gilt ein Auftrag nach **5 Minuten** als abgebrochen. `printed` darf wiederholt werden und zählt auch verspätet. Kommt auf `printed` keine Antwort, also wiederholen, bis eine da ist.

### Statusbytes richtig deuten

Gemessen an einem P210R, Firmware von 2026-03-19:

- **Alte Werte bleiben stehen.** Gedruckt/gesamt, Phase 7 und der Fehlercode gehören bis zum nächsten Auftrag noch zum vorigen. Erst auswerten, nachdem busy in diesem Auftrag einmal 1 war.
- **Phase 7 allein heißt nicht gedruckt.** Auch ein Fehlversuch endet mit Phase 7.

| Byte `[3]` | Bedeutung | Melden |
| --- | --- | --- |
| `14` | heizt auf, busy ist 1 | kein Fehler, weiter `printing` |
| `1` | Kartusche leer oder nicht eingelegt, Abbruch nach etwa 33 s ab Sendebeginn | `failed` mit `cartridge_missing` |
| `9` | das vorige Foto steckt noch, Abbruch nach etwa 9 s ab Sendebeginn, nichts gedruckt | `failed` mit `photo_stuck` |
| `6` | Akku leer (laut Referenzskript) | `failed` mit `battery_low` |
| anderer Wert, busy 0, nicht gedruckt | unbekannt | `unclear` mit `printer_error` |

Die Fehlercodes 1 und 9 erscheinen schon, während busy noch 1 ist. Erst melden, wenn busy auf 0 fällt. Danach druckt der Drucker ohne Neustart weiter, sobald das Problem behoben ist. Das Gerät meldet also gleich wieder `ready`, und den Zeitpunkt des nächsten Versuchs bestimmt der Server.

## Problem-Codes

`cartridge_missing`, `cartridge_empty`, `paper_empty`, `photo_stuck`, `battery_low`, `too_hot`, `printer_unreachable`, `printer_error`

Im Ruhezustand erkennt der Drucker weder eine leere oder fehlende Kartusche noch ein steckendes Foto. Kommt einer der ersten vier Codes mit `failed`, merkt sich der Server die Warnung deshalb bis zum nächsten gelungenen Druck. Auftrag und Bild bleiben erhalten, der Fehlversuch zählt nicht, und die ganze Warteschlange pausiert:

| Code | Anzeige beim Besitzer | Nächster Versuch |
| --- | --- | --- |
| `photo_stuck` | „Bitte Foto entnehmen“ | von selbst nach 3 Minuten, beliebig oft. Der Besitzer kann ihn vorziehen. |
| `cartridge_missing`, `cartridge_empty`, `paper_empty` | „Kartusche leer oder nicht eingelegt“ bzw. passend zum Code | sobald der Besitzer die Kartusche in der App bestätigt |

Der ESP32 braucht dafür keine eigene Wiederholung: Er pollt weiter mit `ready` und bekommt den Auftrag wieder, wenn es so weit ist.

## Fehlercodes

| Code | Bedeutung | Reaktion |
| --- | --- | --- |
| `401` | Schlüssel falsch oder ersetzt | nicht weiter pollen, Einrichtung anbieten (z. B. LED) |
| `409` | Auftrag passt nicht zum Zustand | Auftrag verwerfen, weiter pollen |
| `410` | Auftrag gelöscht oder zurückgezogen | Auftrag verwerfen, weiter pollen. Läuft der Druck schon, zu Ende drucken lassen. |
| `413`, `422` | Anfrage fehlerhaft | Firmwarefehler |
| `5xx`, keine Verbindung | Server weg | mit wachsendem Abstand bis 60 s erneut versuchen |

## TLS und Bildverschlüsselung

Im Heimnetztest läuft alles über `http://`. Im Internet nur `https://`, mit Zertifikatsprüfung (ESP32-Zertifikatsbündel, nicht `setInsecure()`), sonst lässt sich der Geräteschlüssel abgreifen. Die Verbindung offen zu halten spart Handshakes. Der Server schließt sie nach 30 s Ruhe.

Wartende Bilder verschlüsselt der Server so, dass er sie nur mit dem Geräteschlüssel öffnen kann. Er kennt ihn nur während einer Anfrage des Geräts. Die Firmware muss dafür nichts tun und bekommt das Bild im Klartext (innerhalb von TLS).
