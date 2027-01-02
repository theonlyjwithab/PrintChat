"""ESP32-Druckerbrücke flashen und testen.

Ohne Argumente erscheint ein Menü. Direkt: flashen | status | drucken | netz | einrichten | vergessen [--port COM5]
"""
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import serial
from serial.tools import list_ports

HIER = Path(__file__).resolve().parent
FERTIG = HIER / 'fertig'
LOGS = HIER / 'protokolle'
TEILE = [('0x1000', 'bootloader.bin'), ('0x8000', 'partitions.bin'), ('0xe000', 'boot_app0.bin'), ('0x10000', 'printchat.bin')]
# USB-Chips auf ESP32-Boards: WCH (CH340, CH9102), Silicon Labs (CP210x), FTDI.
USB_CHIPS = {0x1A86, 0x10C4, 0x0403}
# Direkter USB-Anschluss eines Espressif-Chips. Das Board hat keinen, der Drucker evtl. schon.
ESPRESSIF = 0x303A
STILLE = {'info': 5, 'status': 60, 'drucken': 240, 'netz': 30, 'einrichten': 10, 'vergessen': 10}  # so viele Sekunden ohne Ausgabe = Abbruch

_port = None


def waehle_port():
    global _port
    if _port:
        return _port
    ports = list(list_ports.comports())
    if any(p.vid == ESPRESSIF for p in ports):
        raise SystemExit('Es steckt ein Gerät mit eigenem Espressif-USB-Anschluss am Laptop. Das könnte der Drucker sein,\n'
                         'und der darf nicht beschrieben werden. Bitte abziehen und neu versuchen.')
    passend = [p for p in ports if p.vid in USB_CHIPS]
    if not passend:
        raise SystemExit('Kein ESP32 gefunden. Steckt das Board per USB-Datenkabel am Laptop (nicht nur Ladekabel)?\n'
                         'Falls ja, fehlt der USB-Treiber, siehe README.')
    if len(passend) > 1:
        for n, p in enumerate(passend, 1):
            print(f' {n}  {p.device}  {p.description}')
        w = input('Welcher Anschluss ist das Board? Nummer: ').strip()
        if not w.isdigit() or not 1 <= int(w) <= len(passend):
            raise SystemExit('Abgebrochen.')
        return passend[int(w) - 1].device
    print(f'Board an {passend[0].device} ({passend[0].description})')
    return passend[0].device


def flashen():
    print('Nur das ESP32-Board darf per USB am Laptop stecken, NICHT der Drucker.')
    if input('Ist der Drucker vom Laptop getrennt? (j/n): ').strip().lower() not in ('j', 'ja'):
        raise SystemExit('Abgebrochen, nichts geschrieben.')
    port = waehle_port()
    # --chip esp32: esptool bricht bei jedem anderen Chip ab, auch beim ESP32-S3 des Druckers.
    befehl = [sys.executable, '-m', 'esptool', '--chip', 'esp32', '--port', port, '--baud', '460800', 'write-flash']
    for stelle, datei in TEILE:
        befehl += [stelle, str(FERTIG / datei)]
    if subprocess.run(befehl).returncode:
        raise SystemExit('Flashen fehlgeschlagen. Kommt "Connecting ..." und dann ein Fehler, siehe README.')
    print('\nFertig. Das Board ist bereit.')


def oeffne(port):
    s = serial.Serial(None, 115200, timeout=0.5)
    s.port = port
    s.dtr = s.rts = False  # sonst startet das Board beim Öffnen neu
    s.open()
    return s


def frage(s, befehl, log=None):
    """Schickt einen Befehl und gibt die Ausgabe weiter, bis "ENDE ..." kommt."""
    s.reset_input_buffer()
    s.write(f'\n{befehl}\n'.encode())
    zuletzt = time.time()
    while time.time() - zuletzt < STILLE[befehl]:
        roh = s.readline()
        if not roh:
            continue
        zuletzt = time.time()
        zeile = roh.decode('utf-8', 'replace').strip()
        if zeile.startswith('ENDE'):
            return zeile == 'ENDE ok'
        if zeile and log:
            log(zeile)
    return None


def ausfuehren(befehl):
    port = waehle_port()
    LOGS.mkdir(exist_ok=True)
    pfad = LOGS / f'{datetime.now():%Y-%m-%d_%H-%M-%S}_{befehl}.txt'
    with oeffne(port) as s, pfad.open('w', encoding='utf-8') as datei:
        def log(text):
            zeile = f'{datetime.now():%H:%M:%S}  {text}'
            print(zeile, flush=True)
            datei.write(zeile + '\n')
            datei.flush()
        if not any(frage(s, 'info', log) for _ in range(2)):
            raise SystemExit('Das Board antwortet nicht. Ist die Firmware schon drauf (Menüpunkt 1)?')
        ok = frage(s, befehl, log)
        if ok is None:
            log('Das Board antwortet nicht mehr.')
    print(f'Protokoll: {pfad}')
    return ok


def einrichten():
    """Öffnet das Portal. Das Passwort erscheint nur hier, nicht im Protokoll."""
    with oeffne(waehle_port()) as s:
        if not any(frage(s, 'info') for _ in range(2)):
            raise SystemExit('Das Board antwortet nicht. Ist die Firmware schon drauf (Menüpunkt 1)?')
        print('\nVerbinde dein Handy mit diesem WLAN, dann erscheint die Einrichtungsseite von selbst:\n')
        if not frage(s, 'einrichten', print):
            raise SystemExit('Das Board kennt diesen Befehl nicht. Bitte zuerst die neue Firmware aufspielen (Menüpunkt 1).')
    print('\nFalls keine Seite erscheint: im Browser des Handys http://4.3.2.1 öffnen.')


def vergessen():
    if input('WLAN, Serveradresse und Geräteschlüssel auf dem Board wirklich löschen? (j/n): ').strip().lower() in ('j', 'ja'):
        ausfuehren('vergessen')


def menue():
    while True:
        print('''
==== ESP32-Druckerbrücke ====
 1  Firmware auf das Board spielen
 2  Verbindung zum Drucker prüfen (druckt nicht)
 3  Testbild drucken (verbraucht ein Blatt)
 4  WLAN und Server einrichten (öffnet die Seite fürs Handy)
 5  WLAN und Server prüfen
 6  Einstellungen auf dem Board löschen
 0  Ende''')
        try:
            wahl = input('Nummer: ').strip()
            if wahl == '0':
                return
            if wahl == '1':
                flashen()
            elif wahl in ('2', '3'):
                ausfuehren('status' if wahl == '2' else 'drucken')
            elif wahl == '4':
                einrichten()
            elif wahl == '5':
                ausfuehren('netz')
            elif wahl == '6':
                vergessen()
        except SystemExit as e:
            print(e)
        except KeyboardInterrupt:
            print('\nAbgebrochen.')
        except serial.SerialException as e:
            print(f'Anschluss nicht nutzbar: {e}\nIst noch ein anderes Programm mit dem Board verbunden, z. B. die Arduino IDE?')


def main():
    global _port
    a = sys.argv[1:]
    if '--port' in a:
        i = a.index('--port')
        _port = a[i + 1]
        del a[i:i + 2]
    if not a:
        menue()
    elif a == ['flashen']:
        flashen()
    elif a == ['einrichten']:
        einrichten()
    elif a == ['vergessen']:
        vergessen()
    elif a in (['status'], ['drucken'], ['netz']):
        sys.exit(0 if ausfuehren(a[0]) else 1)
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main()
