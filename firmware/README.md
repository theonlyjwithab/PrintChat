# ESP32-Druckerbrücke

Der ESP32 steht neben dem KODAK Mini 2 Retro (P210R) und verbindet ihn mit dem PrintChat-Server. Bisher kann er ein eingebautes Testbild per Bluetooth drucken und wird per Handy mit WLAN, Serveradresse und Geräteschlüssel eingerichtet. Das Abholen der Fotos kommt als Nächstes.

Board: AZDelivery ESP32 D1 Mini (ESP32-WROOM-32, 4 MB Flash).

## Testen unter Windows

1. **Den Drucker nicht per USB mit dem Laptop verbinden**, er hängt nur am Netzteil. Am Laptop steckt nur das ESP32-Board, mit einem USB-Datenkabel.
2. Drucker einschalten. Bluetooth am Handy ausschalten und den Druckertest am Laptop schließen, denn der Drucker nimmt nur eine Verbindung an.
3. `STARTEN.bat` doppelklicken. Beim ersten Mal werden esptool und pyserial in den Unterordner `.venv` installiert.
4. Menüpunkt **1** spielt die Firmware auf. Das ist nach jedem neuen Stand nötig.
5. Menüpunkt **2** verbindet das Board mit dem Drucker und liest den Status. Es wird nichts gedruckt.
6. Menüpunkt **3** druckt das Testbild. Das dauert gut eine Minute, am Ende sollte „Ergebnis: gedruckt“ stehen. Das Bild ist ohne Farbkorrektur und darf leicht rosa sein.

Menüpunkt 2, 3 und 5 werden im Ordner `protokolle` mitgeschrieben, ohne Passwörter und Schlüssel.

## WLAN und Server einrichten

1. Menüpunkt **4** zeigt Name und Passwort des Einrichtungs-WLANs (`PrintChat-XXXX`). Beides bleibt pro Board gleich und passt auf einen Aufkleber.
2. Handy mit diesem WLAN verbinden. Die Einrichtungsseite erscheint meist von selbst, sonst im Browser `http://4.3.2.1` öffnen.
3. WLAN auswählen und Passwort eingeben. Serveradresse und Geräteschlüssel dürfen zum Testen zusammen leer bleiben.
4. **Speichern und prüfen**. Das Board testet die Angaben und speichert das WLAN nur, wenn die Verbindung klappt. Das Handy kann dabei kurz die Verbindung zum Board verlieren.
5. Menüpunkt **5** zeigt danach, ob WLAN und Server erreichbar sind.

Die blaue Lampe auf dem Board: **blinkt langsam** = Einrichtungs-WLAN ist offen, **blinkt schnell** = verbindet sich, **aus** = mit dem WLAN verbunden.

Das Einrichtungs-WLAN öffnet sich von selbst, wenn noch nichts eingerichtet ist oder das WLAN 3 Minuten fehlt. Das Board versucht es währenddessen weiter und schließt es wieder, sobald das WLAN zurück ist. **Von Hand ohne Laptop:** dreimal kurz nacheinander Reset drücken, mit etwa 2 Sekunden Abstand.

Zum Server im Internet geht es nur über `https://`. Unverschlüsselt ist nur im Heimnetz erlaubt. Ändert sich die Serveradresse, muss der Geräteschlüssel neu eingegeben werden, damit er nicht an einen fremden Server geht.

## Wenn etwas klemmt

- **Kein ESP32 gefunden:** Zuerst ein anderes Kabel probieren, viele können nur laden. Steht das Board im Geräte-Manager unter „Andere Geräte“, fehlt der Treiber. Heißt es dort CP210x, gibt es ihn bei [Silicon Labs](https://www.silabs.com/developer-tools/usb-to-uart-bridge-vcp-drivers), bei CH340 oder CH9102 bei [WCH](https://www.wch-ic.com/).
- **Flashen scheitert bei „Connecting …“:** Board ab- und wieder anstecken und noch einmal versuchen.
- **Drucker nicht gefunden:** Ist er an? Ist noch ein Handy oder der Laptop mit ihm verbunden?
- **Foto steckt noch:** Foto herausnehmen und noch einmal drucken.
- **Kartusche leer oder fehlt:** Kartusche wechseln bzw. einsetzen und noch einmal drucken.
- **Übertragung abgebrochen oder Ausgang unklar:** Drucker aus- und einschalten, dann noch einmal.

## Aufbau

| Datei | Inhalt |
| --- | --- |
| `printchat/protokoll.h` | Pakete und Statusbytes, ohne Bluetooth |
| `printchat/drucker.*` | Suchen, verbinden, senden, Druck verfolgen |
| `printchat/einrichtung.*`, `portalseite.h` | WLAN-Verbindung, Einrichtungsportal und seine Seite |
| `printchat/eingaben.h` | Prüft Serveradresse, Schlüssel und Passwort |
| `printchat/server.*` | Anmeldeprobe beim Server |
| `printchat/version.h` | Version, der Build steht in `printchat.ino` und steigt mit jeder Auslieferung |
| `printchat/printchat.ino` | Befehle über USB, `info` bis `vergessen` |
| `printchat/partitions.csv` | Zwei App-Plätze für Updates übers WLAN und 256 KB Bildpuffer |
| `fertig/` | Gebaute Firmware, die `STARTEN.bat` aufspielt |
| `docs/FERNUPDATE.md` | Plan für Updates aus der Ferne |
| `tests/testen.sh` | Drucker- und Eingabelogik am PC prüfen, braucht nur g++ |

`drucker::drucke()` holt das Bild stückweise über eine Funktion. Das Testbild kommt aus dem Programmspeicher, später kommt es aus dem Bildpuffer. Ergebnis `UNKLAR` darf nie automatisch wiederholt werden, sonst wird doppelt gedruckt.

## Selbst bauen

Nötig sind [arduino-cli](https://github.com/arduino/arduino-cli), das Paket `esp32:esp32` 3.3.13 und die Bibliothek NimBLE-Arduino 2.6.1.

```
arduino-cli compile -b esp32:esp32:d1_mini32 --build-property upload.maximum_size=1900544 --output-dir aus printchat
```

Danach `printchat.ino.bin`, `printchat.ino.bootloader.bin` und `printchat.ino.partitions.bin` aus `aus/` als `printchat.bin`, `bootloader.bin` und `partitions.bin` nach `fertig/` kopieren. `boot_app0.bin` kommt unverändert aus dem ESP32-Paket.

## Herkunft

Protokoll und Testbild stammen aus [kodak-p210r-print](https://github.com/matthew-petty/kodak-p210r-print), MIT-Lizenz (siehe `LICENSE-kodak_ble.txt`).
