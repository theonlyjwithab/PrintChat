#include "drucker.h"

#include <Arduino.h>
#include <NimBLEDevice.h>

using protokoll::Status;

namespace drucker {
namespace {

constexpr uint32_t SUCHZEIT = 15000;
constexpr uint32_t PAKETPAUSE = 20;
constexpr uint32_t DRUCKZEIT = 180000;
constexpr uint32_t ABKUEHLZEIT = 20 * 60000;
constexpr int SENDEVERSUCHE = 100;

NimBLEClient* client = nullptr;
NimBLERemoteCharacteristic* senden = nullptr;
NimBLERemoteCharacteristic* lesen = nullptr;

class Suche : public NimBLEScanCallbacks {
 public:
  bool gefunden = false;
  NimBLEAddress adresse;
  void onResult(const NimBLEAdvertisedDevice* g) override {
    if (gefunden || g->getName().compare(0, strlen(protokoll::NAME), protokoll::NAME) != 0) return;
    adresse = g->getAddress();
    gefunden = true;
    Serial.printf("Gefunden: %s (%d dBm)\n", g->getName().c_str(), g->getRSSI());
    NimBLEDevice::getScan()->stop();
  }
};
Suche suche;

void zeige(const Status& s) {
  for (size_t i = 0; i < s.laenge; i++) Serial.printf("%02x ", s.roh[i]);
  Serial.printf(" busy=%d phase=%d zustand=%d temp=%d gedruckt=%d/%d\n", s.beschaeftigt(), s.phase(), s.zustand(),
                s.temperatur(), s.gedruckt(), s.gesamt());
}

void trenne() {
  senden = lesen = nullptr;
  if (!client) return;
  if (client->isConnected()) {
    client->disconnect();
    for (int i = 0; i < 40 && client->isConnected(); i++) delay(50);
  }
  NimBLEDevice::deleteClient(client);
  client = nullptr;
}

Ergebnis verbinde() {
  trenne();
  suche.gefunden = false;
  Serial.println("Suche Drucker ...");
  NimBLEScan* scan = NimBLEDevice::getScan();
  scan->setScanCallbacks(&suche);
  scan->setActiveScan(true);  // der Name steht evtl. erst in der Scan-Antwort
  scan->getResults(SUCHZEIT, false);
  scan->clearResults();
  if (!suche.gefunden) return Ergebnis::NICHT_GEFUNDEN;

  client = NimBLEDevice::createClient();
  if (!client) return Ergebnis::KEINE_VERBINDUNG;
  client->setConnectionParams(12, 24, 0, 400);  // 15 bis 30 ms Takt, 4 s bis zum Abbruch
  client->setConnectTimeout(20000);
  if (!client->connect(suche.adresse)) {
    Serial.printf("Verbinden fehlgeschlagen, Code %d\n", client->getLastError());
    trenne();
    return Ergebnis::KEINE_VERBINDUNG;
  }
  NimBLERemoteService* dienst = client->getService(protokoll::DIENST);
  if (dienst) {
    senden = dienst->getCharacteristic(protokoll::SENDEN);
    lesen = dienst->getCharacteristic(protokoll::STATUS);
  }
  if (!senden || !lesen) {
    Serial.println("Der Druckdienst fehlt auf diesem Gerät.");
    trenne();
    return Ergebnis::KEINE_VERBINDUNG;
  }
  Serial.printf("Verbunden, MTU %u\n", client->getMTU());
  return Ergebnis::GEDRUCKT;  // hier nur: alles in Ordnung
}

bool lies(Status& s) {
  if (!client || !client->isConnected() || !lesen) return false;
  NimBLEAttValue w = lesen->readValue();
  return s.setze(w.data(), w.size());
}

bool sende(const uint8_t* daten, size_t n) {
  // Schlägt nur fehl, wenn der Sendepuffer voll oder die Verbindung weg ist.
  // In beiden Fällen ging das Paket nicht hinaus und darf wiederholt werden.
  for (int i = 0; i < SENDEVERSUCHE && client->isConnected(); i++) {
    if (senden->writeValue(daten, n, false)) return true;
    delay(PAKETPAUSE);
  }
  return false;
}

Ergebnis warteBisBereit() {
  const uint32_t start = millis();
  uint32_t gemeldet = 0;
  Status s;
  while (true) {
    if (!lies(s)) return Ergebnis::KEINE_VERBINDUNG;
    if (!gemeldet || millis() - gemeldet > 30000) {
      zeige(s);
      gemeldet = millis() | 1;
    }
    if (s.beschaeftigt()) return Ergebnis::BESCHAEFTIGT;
    if (s.temperatur() < protokoll::ZU_HEISS) return Ergebnis::GEDRUCKT;
    if (millis() - start > ABKUEHLZEIT) return Ergebnis::ZU_HEISS;
    delay(1000);
  }
}

Ergebnis uebertrage(const Bildquelle& bild, size_t laenge, uint8_t kopien) {
  const size_t gesamt = protokoll::aufgefuellt(laenge);
  uint8_t paket[protokoll::KOPF + protokoll::STUECK];
  protokoll::startpaket(paket, gesamt, kopien);
  if (!sende(paket, protokoll::START_LAENGE)) return Ergebnis::SENDEN_ABGEBROCHEN;
  delay(200);
  const uint32_t start = millis();
  for (size_t ab = 0; ab < gesamt; ab += protokoll::STUECK) {
    const size_t n = min(protokoll::STUECK, gesamt - ab);
    const size_t echt = ab < laenge ? min(n, laenge - ab) : 0;
    protokoll::datenkopf(paket, ab, n);
    memset(paket + protokoll::KOPF, 0, n);
    if (echt && !bild(ab, paket + protokoll::KOPF, echt)) return Ergebnis::SENDEN_ABGEBROCHEN;
    if (!sende(paket, protokoll::KOPF + n)) return Ergebnis::SENDEN_ABGEBROCHEN;
    delay(PAKETPAUSE);
    if (ab % (protokoll::STUECK * 50) == 0) Serial.printf("gesendet %u/%u\n", (unsigned)(ab + n), (unsigned)gesamt);
  }
  Serial.printf("gesendet %u/%u in %.1f s\n", (unsigned)gesamt, (unsigned)gesamt, (millis() - start) / 1000.0);
  return Ergebnis::GEDRUCKT;
}

// 1 und 9 sind an Eljos Drucker gemessen, 6 steht im Referenzprojekt.
Ergebnis fehler(uint8_t zustand) {
  switch (zustand) {
    case 1: return Ergebnis::KARTUSCHE_LEER;
    case 6: return Ergebnis::AKKU_LEER;
    case 9: return Ergebnis::FOTO_STECKT;
    default: return Ergebnis::DRUCKER_FEHLER;
  }
}

Ergebnis verfolge() {
  protokoll::Verlauf verlauf;
  Status s, letzter;
  const uint32_t start = millis();
  while (millis() - start < DRUCKZEIT) {
    if (!lies(s)) {
      // Der Druck läuft ohne uns weiter. Nur neu verbinden und weiter zusehen.
      if (!client || !client->isConnected()) {
        Serial.println("Verbindung verloren, verbinde neu");
        verbinde();
      }
      delay(600);
      continue;
    }
    if (!(s == letzter)) {
      Serial.printf("%5.1f s  ", (millis() - start) / 1000.0);
      zeige(s);
      letzter = s;
    }
    switch (verlauf.neu(s)) {
      case protokoll::Verlauf::FERTIG: return Ergebnis::GEDRUCKT;
      case protokoll::Verlauf::FEHLER: return fehler(s.zustand());
      case protokoll::Verlauf::LAEUFT: break;
    }
    delay(600);
  }
  return Ergebnis::UNKLAR;
}

Ergebnis auftrag(const Bildquelle& bild, size_t laenge, uint8_t kopien) {
  Ergebnis e = verbinde();
  if (e != Ergebnis::GEDRUCKT) return e;
  // Kleinere Pakete verschickt NimBLE als "long write", das kennt der Drucker laut Protokoll nicht.
  if (client->getMTU() < protokoll::MIN_MTU) {
    Serial.println("Der Drucker erlaubt nur kleinere Pakete, es wurde nichts gesendet.");
    return Ergebnis::KEINE_VERBINDUNG;
  }
  e = warteBisBereit();
  if (e != Ergebnis::GEDRUCKT) return e;
  e = uebertrage(bild, laenge, kopien);
  if (e != Ergebnis::GEDRUCKT) return e;
  return verfolge();
}

}  // namespace

const char* text(Ergebnis e) {
  switch (e) {
    case Ergebnis::GEDRUCKT: return "gedruckt";
    case Ergebnis::NICHT_GEFUNDEN: return "Drucker nicht gefunden. Ist er an, und ist kein Handy oder Laptop verbunden?";
    case Ergebnis::KEINE_VERBINDUNG: return "Keine brauchbare Verbindung zum Drucker";
    case Ergebnis::BESCHAEFTIGT: return "Drucker ist beschäftigt, nichts gesendet";
    case Ergebnis::ZU_HEISS: return "Drucker ist zu heiß, nichts gesendet";
    case Ergebnis::BILD_UNGUELTIG: return "Bild ist leer oder zu groß";
    case Ergebnis::SENDEN_ABGEBROCHEN: return "Übertragung abgebrochen";
    case Ergebnis::AKKU_LEER: return "Abbruch, Akku des Druckers zu leer";
    case Ergebnis::KARTUSCHE_LEER: return "Nicht gedruckt, Kartusche ist leer oder fehlt";
    case Ergebnis::FOTO_STECKT: return "Nicht gedruckt, das vorige Foto steckt noch im Drucker";
    case Ergebnis::DRUCKER_FEHLER: return "Drucker meldet einen Fehler";
    case Ergebnis::UNKLAR: return "Zeit abgelaufen, Ausgang unklar";
  }
  return "?";
}

void starte() {
  NimBLEDevice::init("");
  NimBLEDevice::setMTU(517);
  NimBLEDevice::setPower(9);
}

Ergebnis pruefe(Status& status) {
  Ergebnis e = verbinde();
  if (e == Ergebnis::GEDRUCKT) {
    if (lies(status)) zeige(status);
    else e = Ergebnis::KEINE_VERBINDUNG;
  }
  trenne();
  return e;
}

Ergebnis drucke(const Bildquelle& bild, size_t laenge, uint8_t kopien) {
  if (!laenge || laenge > protokoll::MAX_LAENGE || !kopien) return Ergebnis::BILD_UNGUELTIG;
  const Ergebnis e = auftrag(bild, laenge, kopien);
  trenne();
  return e;
}

}  // namespace drucker
