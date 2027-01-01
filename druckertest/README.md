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

1. Kartusche herausnehmen, Menüpunkt **3**, Lage `kartusche-draussen`. Wieder einsetzen und `normal` messen. Beides einmal wiederholen.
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
| 3 | Zustand (0 = in Ordnung, 6 = Abbruch, Akku zu leer). Bleibt bis zum nächsten Auftrag stehen |
| 6, 7 | Temperatur, ab 55 wird gewartet |
| 10, 11 | gedruckt, gesamt |
| 14 | Kartuschentyp |

Der erste getestete Drucker liefert 17 statt der dort genannten 16 Byte. Ob die Bedeutungen oben dafür unverändert gelten, zeigt erst ein Druck. Im Leerlauf kam: `02 00 00 00 80 64 00 0e 1a 2a 00 00 00 00 00 00 00`.

Unbekannt sind 0, 4, 5, 8, 9, 12, 13, 15 und 16. Byte 5 (`64` = 100) könnte der Akkustand in Prozent sein, das ist nur eine Vermutung. Den Fehlercode für eine leere Kartusche kennt auch das Referenzprojekt noch nicht.

## Wenn etwas klemmt

- **Drucker nicht gefunden:** Ist er an? Ist die Kodak-App auf allen Handys zu? Aus- und wieder einschalten.
- **Es bleibt bei `printed=0/1`:** Es gingen Daten verloren. Drucker aus- und einschalten, dann noch einmal drucken.
- **Papier klemmt:** Nicht mit Gewalt ziehen. Laut Kodak-Anleitung aus- und einschalten, dann wird das Blatt ausgeworfen.

## Herkunft

`kodak_ble.py` und `test.jpg` stammen unverändert aus [kodak-p210r-print](https://github.com/matthew-petty/kodak-p210r-print), Stand `a0994030`, MIT-Lizenz (siehe `LICENSE-kodak_ble.txt`).
