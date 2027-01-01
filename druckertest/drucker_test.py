"""Testhelfer fuer den KODAK Mini 2 Retro (P210R).

Liest nur den Status per Bluetooth LE und schreibt ihn mit. Dieses Skript
sendet selbst nie etwas an den Drucker. Gedruckt wird ausschliesslich mit dem
unveraenderten Referenzskript kodak_ble.py, das hier nur gestartet wird.

Ohne Argumente erscheint ein Menue. Direkt aufrufbar:
  info | messen NAME | vergleich | drucken [BILD] |
  wach aus | wach lesen SEKUNDEN | wach kurz SEKUNDEN
"""
import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HIER = Path(__file__).resolve().parent
LOGS = HIER / 'protokolle'
MESSUNGEN = LOGS / 'messungen.jsonl'
STATUS = '9877e0cd-a4d5-4860-a50b-ac10d83b6967'
# Zwei weitere lesbare Merkmale, die das Referenzprojekt nicht erwaehnt.
EXTRA = {'ce': '9877e0ce-a4d5-4860-a50b-ac10d83b6967', 'cf': '9877e0cf-a4d5-4860-a50b-ac10d83b6967'}
NAME = 'Kodak Instant'
# Laut Referenzskript bekannte Bytes. 6/7 (Temperatur) aendern sich immer.
BEKANNT = {1: 'beschäftigt', 2: 'Phase', 3: 'Zustand (1 = Kartusche leer oder fehlt, 6 = Akku leer, 9 = Foto steckt, 14 = heizt auf)', 5: 'Akkustand in %', 6: 'Temperatur', 7: 'Temperatur',
           10: 'gedruckt', 11: 'gesamt', 14: 'Kartuschentyp'}
LAGEN = ['normal', 'foto-steckt', 'kartusche-draussen', 'kartusche-leer', 'nach-fehldruck']
PROBEN = 10
TAKT = 60          # Sekunden zwischen zwei Blicken beim Test "aus"
FEHLVERSUCHE = 3   # so oft nicht gefunden = Drucker ist aus
MAX_STUNDEN = 8


def jetzt():
    return datetime.now().strftime('%H:%M:%S')


def zeige(s):
    return (f'{s.hex(" ")}  beschäftigt={s[1]} phase={s[2]} zustand={s[3]} '
            f'temp={s[6] << 8 | s[7]} gedruckt={s[10]}/{s[11]} kartusche={s[14]}')


def dauer(sek):
    m = int(sek) // 60
    return f'{m // 60} h {m % 60:02d} min' if m >= 60 else f'{m} min {int(sek) % 60:02d} s'


class Protokoll:
    """Schreibt jede Zeile auf den Bildschirm und sofort in eine Datei."""
    def __init__(self, name):
        LOGS.mkdir(exist_ok=True)
        self.pfad = LOGS / f'{datetime.now():%Y-%m-%d_%H-%M-%S}_{name}.txt'
        self.datei = self.pfad.open('w', encoding='utf-8')

    def __call__(self, text):
        zeile = f'{jetzt()}  {text}'
        print(zeile, flush=True)
        self.datei.write(zeile + '\n')
        self.datei.flush()


def wach_halten(an):
    """Verhindert unter Windows, dass der Laptop waehrend langer Tests einschlaeft."""
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if an else 0x80000000)


async def suche(sek=15):
    from bleak import BleakScanner
    return await BleakScanner.find_device_by_filter(
        lambda d, a: (d.name or a.local_name or '').startswith(NAME), timeout=sek)


async def finde():
    print('Suche Drucker ...', flush=True)
    d = await suche()
    if not d:
        raise SystemExit('Drucker nicht gefunden. Ist er an, und ist kein Handy mit ihm verbunden?')
    return d


def verbinde(d):
    from bleak import BleakClient
    return BleakClient(d, timeout=20)


async def lies(c):
    s = bytes(await c.read_gatt_char(STATUS))
    # Das Referenzprojekt nennt 16 Byte, Eljos Drucker liefert 17.
    if len(s) < 16:
        raise RuntimeError(f'Status zu kurz, {len(s)} Byte: {s.hex(" ")}')
    return s


async def lies_extra(c):
    """Liest ce und cf. Nicht lesbare Merkmale fehlen im Ergebnis."""
    werte = {}
    for kurz, uuid in EXTRA.items():
        try:
            werte[kurz] = bytes(await c.read_gatt_char(uuid))
        except Exception as e:
            if not c.is_connected:
                raise
            print(f'  {kurz} nicht lesbar: {type(e).__name__}: {e}', flush=True)
    return werte


def zeige_roh(w):
    text = ''.join(chr(b) if 32 <= b < 127 else '.' for b in w)
    return f'{len(w)} Byte: {w.hex(" ")}  "{text}"'


async def info():
    log = Protokoll('info')
    d = await finde()
    async with verbinde(d) as c:
        log(f'Gefunden: {d.name}')
        log('Status: ' + zeige(await lies(c)))
        for kurz, w in (await lies_extra(c)).items():
            log(f'Merkmal {kurz}: {zeige_roh(w)}')
        for dienst in c.services:
            log(f'Dienst {dienst.uuid}')
            for m in dienst.characteristics:
                log(f'  Merkmal {m.uuid}  {",".join(m.properties)}')


async def messen(lage):
    d = await finde()
    async with verbinde(d) as c:
        proben, extra = [], {}
        for _ in range(PROBEN):
            s = await lies(c)
            proben.append(s.hex())
            print(f'{jetzt()}  {zeige(s)}', flush=True)
            for kurz, w in (await lies_extra(c)).items():
                if w.hex() not in extra.setdefault(kurz, []):
                    print(f'          {kurz}: {zeige_roh(w)}', flush=True)
                extra[kurz].append(w.hex())
            await asyncio.sleep(1)
    LOGS.mkdir(exist_ok=True)
    with MESSUNGEN.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'zeit': datetime.now().isoformat(timespec='seconds'), 'lage': lage, 'proben': proben, 'extra': extra}) + '\n')
    print(f'Gespeichert als "{lage}".')


def vergleich():
    if not MESSUNGEN.exists():
        raise SystemExit('Es gibt noch keine Messungen.')
    reihen = {}   # Lage -> Liste von Messungen, je Messung: Merkmal -> Proben
    for z in MESSUNGEN.read_text(encoding='utf-8').splitlines():
        if z.strip():
            m = json.loads(z)
            merkmale = {'Status': m['proben'], **m.get('extra', {})}
            reihen.setdefault(m['lage'], []).append({k: [bytes.fromhex(p) for p in v] for k, v in merkmale.items()})
    log = Protokoll('vergleich')
    for lage, r in reihen.items():
        log(f'{lage}: {len(r)} Messung(en)')
    if 'normal' not in reihen or len(reihen) < 2:
        raise SystemExit('Für den Vergleich braucht es "normal" und mindestens eine andere Lage.')
    for lage in reihen:
        if lage != 'normal':
            log('')
            log(f'normal gegen {lage}:')
            for merkmal in ('Status', *EXTRA):
                vergleiche_merkmal(log, merkmal, lage, reihen['normal'], reihen[lage])


def vergleiche_merkmal(log, merkmal, lage, alle_a, alle_b):
    # Aeltere Messungen kennen ce und cf noch nicht, sie zaehlen dort nicht mit.
    ma, mb = ([m[merkmal] for m in alle if m.get(merkmal)] for alle in (alle_a, alle_b))
    if not ma or not mb:
        log(f'  {merkmal}: nicht in beiden Lagen gemessen')
        return
    treffer = False
    for i in range(max(len(s) for m in ma + mb for s in m)):
        a, b = ({s[i] if i < len(s) else None for m in mm for s in m} for mm in (ma, mb))
        if a == b or (merkmal == 'Status' and i in (6, 7)):
            continue
        hexa = lambda w: ' '.join(sorted('fehlt' if x is None else f'{x:02x}' for x in w))
        if a & b:
            urteil = 'überschneidet sich, nicht verlässlich'
        elif len(ma) < 2 or len(mb) < 2:
            urteil = 'UNTERSCHIED, aber erst nach je zwei Messungen belastbar'
        else:
            urteil = 'UNTERSCHIED in allen Messungen'
        treffer = treffer or not a & b
        name = BEKANNT.get(i, 'unbekannt') if merkmal == 'Status' else 'unbekannt'
        log(f'  {merkmal} Byte {i:2d} ({name}): normal={hexa(a)}  {lage}={hexa(b)}  {urteil}')
    if not treffer:
        log(f'  {merkmal}: kein Byte unterscheidet die beiden Lagen verlässlich'
            + (' (Temperatur ausgenommen)' if merkmal == 'Status' else ''))


def drucken(bild):
    bild = Path(bild)
    if not bild.exists():
        raise SystemExit(f'Bild nicht gefunden: {bild}')
    log = Protokoll('druck')
    log(f'Druck von {bild.name} mit dem Referenzskript')
    p = subprocess.Popen([sys.executable, '-u', str(HIER / 'kodak_ble.py'), str(bild), '--color', 'raw'],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                         env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
    for zeile in p.stdout:
        if zeile.strip():
            log(zeile.strip())
    log({0: 'Ergebnis: gedruckt', 1: 'Ergebnis: nicht gestartet', 2: 'Ergebnis: Drucker meldet Fehler',
         3: 'Ergebnis: Zeit abgelaufen'}.get(p.wait(), f'Ergebnis: Code {p.returncode}'))


async def wach(art, takt):
    """aus: nur lauschen. lesen: verbunden bleiben und lesen. kurz: verbinden, lesen, trennen."""
    log = Protokoll(f'wach-{art}' + ('' if art == 'aus' else f'-{takt}s'))
    await finde()
    log(f'Start, Art "{art}", alle {takt} s. Abbruch mit Strg+C. Spätestens nach {MAX_STUNDEN} h ist Schluss.')
    start = zuletzt = time.time()
    fehl, client, letzter = 0, None, None
    wach_halten(True)
    try:
        while time.time() - start < MAX_STUNDEN * 3600:
            runde = time.time()
            grund = ''
            try:
                if art == 'aus':
                    ok = await suche() is not None
                    text = 'Drucker sendet noch'
                else:
                    if client is None or not client.is_connected:
                        if client is not None:
                            log('Verbindung war weg, verbinde neu')
                        client = None
                        d = await suche()
                        if d:
                            neu = verbinde(d)
                            await neu.connect()
                            client = neu
                    ok = client is not None
                    if ok:
                        s = await lies(client)
                        text = zeige(s) if s != letzter else 'Status unverändert'
                        letzter = s
                    if ok and art == 'kurz':
                        await client.disconnect()
                        client = None
            except Exception as e:  # Bluetooth-Fehler zaehlen als "nicht erreicht"
                ok, grund = False, f' ({type(e).__name__}: {e})'
                if client is not None:
                    try:
                        await client.disconnect()
                    except Exception:
                        pass
                    client = None
            if ok:
                fehl, zuletzt = 0, time.time()
                log(f'nach {dauer(zuletzt - start)}: {text}')
            else:
                fehl += 1
                log(f'nicht erreicht, {fehl} von {FEHLVERSUCHE}{grund}')
                if fehl >= FEHLVERSUCHE:
                    log(f'ERGEBNIS: zuletzt erreicht nach {dauer(zuletzt - start)}. '
                        'Bitte nachsehen: Ist die Lampe am Drucker wirklich aus?')
                    return
            pause = 5 if not ok else max(0, takt - (time.time() - runde))
            vorher = time.time()
            await asyncio.sleep(pause)
            if time.time() - vorher > pause + 30:
                log('ACHTUNG: Der Laptop hat wohl geschlafen. Dieser Test zählt nicht.')
        log(f'ERGEBNIS: nach {MAX_STUNDEN} h immer noch erreichbar.')
    except (KeyboardInterrupt, asyncio.CancelledError):
        log(f'Abgebrochen. Zuletzt erreicht nach {dauer(zuletzt - start)}.')
        raise
    finally:
        wach_halten(False)
        if client is not None:
            await client.disconnect()


def menue():
    while True:
        print('''
==== Kodak-Drucker testen ====
 1  Verbindung prüfen (druckt nicht)
 2  Testbild drucken (verbraucht ein Blatt)
 3  Status messen (druckt nicht)
 4  Messungen vergleichen
 5  Abschaltung: Wann geht der Drucker von selbst aus?
 6  Abschaltung: Hält Statuslesen ihn wach (verbunden bleiben)?
 7  Abschaltung: Hält kurzes Verbinden ihn wach?
 0  Ende''')
        wahl = input('Nummer: ').strip()
        try:
            if wahl == '0':
                return
            elif wahl == '1':
                asyncio.run(info())
            elif wahl == '2':
                drucken(input('Bild (Enter = mitgeliefertes Testbild): ').strip().strip('"') or HIER / 'test.jpg')
            elif wahl == '3':
                for n, lage in enumerate(LAGEN, 1):
                    print(f' {n}  {lage}')
                w = input('Welche Lage? Nummer oder eigener Name: ').strip()
                if w:
                    asyncio.run(messen(LAGEN[int(w) - 1] if w.isdigit() and 1 <= int(w) <= len(LAGEN) else w))
            elif wahl == '4':
                vergleich()
            elif wahl == '5':
                asyncio.run(wach('aus', TAKT))
            elif wahl in ('6', '7'):
                t = input('Alle wie viele Sekunden? (Enter = 60): ').strip()
                asyncio.run(wach('lesen' if wahl == '6' else 'kurz', max(5, int(t or 60))))
        except SystemExit as e:
            print(e)
        except KeyboardInterrupt:
            print('\nAbgebrochen.')
        except Exception as e:
            print(f'Fehler: {type(e).__name__}: {e}')


def main():
    a = sys.argv[1:]
    if not a:
        menue()
    elif a[0] == 'info':
        asyncio.run(info())
    elif a[0] == 'messen' and len(a) == 2:
        asyncio.run(messen(a[1]))
    elif a[0] == 'vergleich':
        vergleich()
    elif a[0] == 'drucken':
        drucken(a[1] if len(a) > 1 else HIER / 'test.jpg')
    elif a[0] == 'wach' and len(a) > 1 and a[1] in ('aus', 'lesen', 'kurz'):
        asyncio.run(wach(a[1], int(a[2]) if len(a) > 2 else TAKT))
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main()
