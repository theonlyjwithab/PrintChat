# Fernupdate der ESP32 (Plan)

Noch nicht gebaut. Reihenfolge: WLAN-Einrichtung (Schritt 3), Serveranbindung (Schritt 5), dann Fernupdate. Es muss fertig und an einem echten Board getestet sein, bevor Geräte verschickt werden.

## Ablauf

1. Der ESP32 meldet beim Abfragen wie bisher seine Version. Hat der Admin für dieses Gerät eine neuere freigegeben, nennt der Server sie in der Antwort. Das Update kommt vor wartenden Fotos, damit auch ein Gerät repariert wird, das gerade nicht druckt. Die Fotos bleiben in der Warteschlange.
2. Der ESP32 prüft zuerst die Signatur, dann lädt er die Datei in den freien App-Platz. Die laufende Version bleibt unberührt.
3. Stimmen Größe und SHA-256, startet er die neue Version auf Probe.
4. Erst nach einer angemeldeten, erfolgreichen Abfrage beim Server gilt sie als gut. Stürzt sie vorher ab oder erreicht sie den Server 10 Minuten lang nicht, startet wieder die alte.
5. Nach 3 Fehlversuchen meldet das Gerät die Version als gescheitert, und der Server bietet sie nicht mehr an. Gibt der Admin sie erneut frei, beginnt das Zählen von vorn. Der WLAN-Ausfall zu Hause kostet so höchstens einen Versuch.

## Signatur

- Signiert wird ein kurzer Text aus Kennung, Versionsnummer, Größe und SHA-256 (ECDSA P-256). Die Nummer ist ganzzahlig und muss größer sein als die laufende, damit niemand eine alte, unsichere Version unterschieben kann.
- Der öffentliche Schlüssel steckt in der Firmware.
- Der private Schlüssel entsteht auf Eljos Laptop, mit Passwort, und bleibt dort. Er kommt weder ins Repository noch auf den Server. **Geht er verloren, sind keine Fernupdates mehr möglich**, deshalb gehört eine Kopie an einen zweiten Ort.
- Signiert und hochgeladen wird vom Laptop aus. Die Versionsnummer steht genau einmal als `PRINTCHAT-BUILD:12;` in der Firmware, das Signierwerkzeug liest sie dort aus.

## Was der Rückfall kann und was nicht

Am Quelltext des verwendeten Arduino-Core 3.3.13 geprüft, noch nicht am Board:

- Der mitgelieferte Bootloader ist mit Rückfall gebaut (`CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`).
- **Der Core bestätigt neue Firmware normalerweise sofort beim Start, damit wäre der Rückfall wirkungslos.** Unsere Firmware muss `verifyRollbackLater()` mit `true` überschreiben und nach Punkt 4 selbst `esp_ota_mark_app_valid_cancel_rollback()` aufrufen.
- Nach der Bestätigung gibt es keinen Rückfall mehr. Fehler, die erst beim Drucken auffallen, fängt er nicht ab. Deshalb jede Version zuerst auf Eljos eigenem Gerät drucken lassen.

Nicht aus der Ferne änderbar sind Bootloader und Flash-Aufteilung. Sie müssen vor dem Verschicken endgültig sein.

## Was das jetzt schon festlegt

- **Flash-Aufteilung:** reicht. Zwei App-Plätze zu je 1.856 KB, die Firmware belegt derzeit 623 KB.
- **Gespeicherte Einstellungen (NVS):** Felder nur hinzufügen, nie umdeuten. Nach einem Rückfall muss die alte Version sie noch lesen können.
- **WLAN-Portal:** Bei WLAN-Ausfall startet es zusätzlich, die gespeicherten Daten bleiben, und der ESP32 versucht weiter, sich zu verbinden. Die Serveradresse ist änderbar.

## Abnahme vor dem Verschicken

Gutes Update, falsche Signatur, ältere Version, Strom weg beim Laden, Firmware mit Absturz beim Start, Firmware ohne Serververbindung. Nach jedem Fall muss das Gerät wieder drucken.
