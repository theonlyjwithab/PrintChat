# Druckertest: KODAK Mini 2 Retro (P210R)

Schritt 1 von PrintChat. Hier wird das Referenzskript unverändert ausprobiert, und der Status des Druckers wird mitgeschrieben. Der Testhelfer liest nur. An den Drucker sendet allein das Referenzskript, und nur bei Menüpunkt 2.

## Start

1. Drucker einschalten und mit einem Netzteil laden lassen. Den USB-C-Anschluss nicht mit dem Laptop verbinden.
2. Bluetooth am Handy ausschalten, damit kein Handy mit dem Drucker verbunden ist. Den Drucker in Windows nicht koppeln.
3. **Windows:** `STARTEN.bat` doppelklicken. Nötig ist Python 3.10 oder neuer. **Raspberry Pi, Linux, Mac:** `./starten.sh` im Terminal.

Beim ersten Start werden zwei Python-Pakete (bleak, Pillow) in den Unterordner `.venv` installiert. Danach erscheint ein Menü. Alle Ergebnisse landen im Ordner `protokolle`.

## Test A: Verbindung und Druck (5 Minuten, 1 Blatt)

1. Menüpunkt **1**. Es sollte „Gefunden: Kodak Instant-…“ und eine Statuszeile erscheinen.
2. Menüpunkt **2**, dann Enter. Der Druck dauert gut eine Minute. Am Ende sollte „Ergebnis: gedruckt“ stehen. Das Bild wird ohne Farbkorrektur gedruckt und darf leicht rosa sein.

## Test B: Steckendes Foto (5 Minuten, kein weiteres Blatt)

Das Foto aus Test A noch stecken lassen.

1. Menüpunkt **3**, Lage `foto-steckt`.
2. Foto herausnehmen, Menüpunkt **3**, Lage `normal`.
3. Foto wieder so einlegen, wie es steckte, und noch einmal `foto-steckt` messen. Geht das nicht, beim nächsten Druck nachholen.
4. Foto herausnehmen und noch einmal `normal` messen.
5. Menüpunkt **4** vergleicht die Messungen.

Zeigt der Vergleich keinen Unterschied, merkt der Drucker das Foto im Ruhezustand nicht. Dann lohnt sich ein Druckversuch mit steckendem Foto (Menüpunkt 2): Vielleicht meldet er dabei einen Fehler. Danach `nach-fehldruck` messen.

## Test C: Papier und Kartusche (3 Minuten)

1. Im Ruhezustand ist eine fehlende Kartusche nicht zu erkennen (siehe unten). Deshalb mit herausgenommener Kartusche Menüpunkt **2** versuchen und danach `nach-fehldruck` messen. Das kann bis zu drei Minuten dauern.
2. Sobald eine Kartusche wirklich leer ist: `kartusche-leer` messen, einen Druck versuchen und `nach-fehldruck` messen.
3. Menüpunkt **4**.

## Test D: Abschaltung (läuft nebenbei)

Für jeden Lauf den Drucker frisch einschalten, am Strom lassen und nichts daran drücken. Den Laptop offen lassen. Abbruch mit Strg+C, spätestens nach 8 Stunden endet der Test selbst.

1. Menüpunkt **5** stellt fest, wann der Drucker von selbst ausgeht.
2. Menüpunkt **6** prüft, ob er an bleibt, wenn jede Minute der Status gelesen wird. Das muss deutlich länger laufen als Lauf 1, am besten doppelt so lang.
3. Menüpunkt **7** nur, wenn Lauf 6 nicht reicht oder die Dauerverbindung abbricht.

Am Ende jeweils nachsehen, ob die Lampe wirklich aus ist. Der Drucker könnte auch nur aufhören, sich per Bluetooth zu melden.

## Statusbytes

Aus dem Referenzskript bekannt:

| Byte | Bedeutung |
| --- | --- |
| 1 | beschäftigt |
| 2 | Druckphase (`ff`, 0 bis 3, 7 = fertig) |
| 3 | Zustand (0 = in Ordnung, 1 = Kartusche leer oder fehlt, 6 = Abbruch, Akku zu leer, 9 = Foto steckt noch, 14 = heizt auf). 1, 9 und 14 stammen aus eigenen Messungen. Bleibt bis zum nächsten Auftrag stehen |
| 6, 7 | Temperatur, ab 55 wird gewartet |
| 10, 11 | gedruckt, gesamt |
| 14 | Kartuschentyp |

### Am echten Drucker gemessen (1. Januar 2027, drei Drucke, drei Fehlversuche)

- Der Status hat 17 statt 16 Byte. Die Bytes 1, 2, 6, 7, 10 und 11 verhalten sich wie im Referenzprojekt beschrieben.
- Ablauf: Phase 5 (Vorbereitung), `ff`, 0, 1, 2, 3, 7. Die Phasen 0 bis 2 dauern je knapp 13 Sekunden, der ganze Auftrag 69 Sekunden ab Sendebeginn.
- Byte 3 steht beim Aufheizen auf 14 (`0e`) und geht dann auf 0. Solange Byte 1 auf 1 steht, ist ein Wert ungleich 0 also kein Fehler.
- Phase 7 und `1/1` bleiben nach dem Druck stehen. Fertig ist ein Auftrag erst, wenn Byte 1 wieder 0 ist.
- Byte 5 fiel mit dem Druckende von 100 auf 80. Nach dem zweiten Druck stand es kurz auf 60 und eine halbe Minute später wieder auf 80. Das passt zu einem Akkustand in 20er-Stufen, der nach Belastung etwas nachgibt.
- Byte 14 war durchgehend 0.
- Es gibt zwei weitere lesbare Merkmale. `9877e0ce` enthält Gerätedaten (Seriennummer, Firmwarestand, Name, Bluetooth-Adresse), also nicht veröffentlichen. `9877e0cf` enthält Zähler (16 Bit, niederwertiges Byte zuerst) und eine Liste der letzten zehn Aufträge. Byte 2/3 zählt alle Aufträge, Byte 4/5 die fertigen, Byte 16/17 die gescheiterten. Ein Fehlversuch und ein Druck änderten sie von 21/18/3 auf 23/19/4.
- **Kartusche herausgenommen:** Im Ruhezustand ändert sich in allen drei Merkmalen kein einziges Byte (je zwei Messungen mit und ohne Kartusche). Erst der Druckversuch scheitert nach 33 Sekunden mit Byte 3 = 1 und `0/1` gedruckt. Der nächste Auftrag mit Kartusche lief ohne Neustart durch. Eine wirklich leere Kartusche meldet dasselbe, nach 32 Sekunden.
- **Steckendes Foto:** Im Ruhezustand ist es in keinem der drei Merkmale zu erkennen. Der Druckversuch bricht aber schon nach 9 Sekunden mit Byte 3 = 9 und `0/1` ab, ohne zu drucken.


## Wenn etwas klemmt

- **Drucker nicht gefunden:** Ist er an? Ist die Kodak-App auf allen Handys zu? Aus- und wieder einschalten.
- **Es bleibt bei `printed=0/1`:** Es gingen Daten verloren. Drucker aus- und einschalten, dann noch einmal drucken.
- **Papier klemmt:** Nicht mit Gewalt ziehen. Laut Kodak-Anleitung aus- und einschalten, dann wird das Blatt ausgeworfen.

## Herkunft

`kodak_ble.py` und `test.jpg` stammen unverändert aus [kodak-p210r-print](https://github.com/matthew-petty/kodak-p210r-print), Stand `a0994030`, MIT-Lizenz (siehe `LICENSE-kodak_ble.txt`).
