// Prüft drucker.cpp gegen einen nachgebauten Drucker. Aufruf: firmware/tests/testen.sh
#include <cstdlib>
#include "../printchat/drucker.h"
#include "../printchat/testbild.h"
#include "attrappe/NimBLEDevice.h"

uint32_t uhr = 1;
Seriell Serial;
Drucker geraet;
using E = drucker::Ergebnis;

static void pruefe(bool ok, const char* was) {
  printf("%s  %s\n", ok ? "ok  " : "FEHL", was);
  if (!ok) exit(1);
}

static Bytes st(int busy, int phase, int zustand, int temp, int gedruckt, int gesamt) {
  Bytes b(17);
  b[0] = 2; b[1] = busy; b[2] = phase; b[3] = zustand; b[7] = temp; b[10] = gedruckt; b[11] = gesamt;
  return b;
}

// Verlauf wie an Eljos Drucker gemessen, Schritte nach jedem Lesen ab Sendeende.
static size_t schritt;
static std::vector<Bytes> ablauf;
static Bytes spiele() {
  if (geraet.pakete.empty()) return st(0, 0, 0, 20, 1, 1);  // Zähler steht noch vom letzten Druck
  const Bytes b = ablauf[min(schritt, ablauf.size() - 1)];
  schritt++;
  return b;
}
static const std::vector<Bytes> NORMAL = {st(0, 0, 0, 20, 1, 1), st(1, 5, 14, 20, 0, 1), st(1, 0xff, 14, 25, 0, 1),
  st(1, 0, 0, 30, 0, 1), st(1, 1, 0, 33, 0, 1), st(1, 2, 0, 35, 0, 1), st(1, 3, 0, 38, 0, 1),
  st(1, 7, 0, 39, 1, 1), st(0, 7, 0, 39, 1, 1)};

static void neu(std::vector<Bytes> a = NORMAL) {
  geraet = Drucker();
  geraet.status = spiele;
  ablauf = a;
  schritt = 0;
}
static E drucke() {
  return drucker::drucke([](size_t ab, uint8_t* z, size_t n) {
    if (ab + n > sizeof(TESTBILD)) abort();
    memcpy(z, TESTBILD + ab, n);
    return true;
  }, sizeof(TESTBILD));
}

int main(int argc, char** argv) {
  neu();
  pruefe(drucke() == E::GEDRUCKT, "normaler Druck");
  pruefe(schritt == NORMAL.size(), "fertig erst bei busy=0, nicht schon bei 1/1");
  pruefe(!geraet.verbunden, "danach getrennt");
  const auto gut = geraet.pakete;
  if (argc > 1) {  // Pakete für den Vergleich mit dem Referenzskript
    FILE* f = fopen(argv[1], "w");
    for (auto& p : gut) { for (uint8_t b : p) fprintf(f, "%02x", b); fputc('\n', f); }
    fclose(f);
  }

  neu(); geraet.vollePuffer = 7;
  pruefe(drucke() == E::GEDRUCKT && geraet.pakete == gut, "voller Sendepuffer: kein Paket fehlt oder ist doppelt");

  neu(); geraet.da = false;
  pruefe(drucke() == E::NICHT_GEFUNDEN, "Drucker aus");

  neu(); geraet.mtu = 185;
  pruefe(drucke() == E::KEINE_VERBINDUNG && geraet.pakete.empty(), "MTU zu klein: nichts gesendet");

  neu(); geraet.status = [] { return st(1, 1, 0, 20, 0, 1); };
  pruefe(drucke() == E::BESCHAEFTIGT && geraet.pakete.empty(), "beschäftigt: nichts gesendet");

  neu(); geraet.status = [] { return geraet.pakete.empty() && uhr < 200000000 ? st(0, 0, 0, 60, 0, 0) : Bytes{}; };
  pruefe(drucke() == E::ZU_HEISS && geraet.pakete.empty(), "zu heiß: nichts gesendet");

  neu(); geraet.trennenNachPaket = 50;
  pruefe(drucke() == E::SENDEN_ABGEBROCHEN && geraet.pakete.size() == 50, "Abbruch beim Senden");

  neu(); geraet.status = [] { if (schritt == 4) { schritt++; geraet.verbunden = false; return Bytes{}; } return spiele(); };
  pruefe(drucke() == E::GEDRUCKT && geraet.pakete == gut, "Abbruch beim Drucken: neu verbunden, nicht neu gesendet");

  neu({st(1, 5, 14, 20, 0, 1), st(0, 0, 6, 20, 0, 1)});
  pruefe(drucke() == E::AKKU_LEER, "Akku leer");

  neu({st(1, 5, 14, 20, 0, 1), st(1, 7, 1, 20, 0, 1), st(0, 7, 1, 20, 0, 1)});
  pruefe(drucke() == E::KARTUSCHE_LEER, "Kartusche leer: Phase 7 gilt nicht als gedruckt");

  neu({st(0, 7, 1, 20, 0, 1), st(1, 5, 14, 20, 0, 1), st(0, 7, 9, 20, 0, 1)});
  pruefe(drucke() == E::FOTO_STECKT, "Foto steckt, alter Fehlerwert davor stört nicht");

  neu({st(1, 5, 14, 20, 0, 1), st(0, 0, 5, 20, 0, 1)});
  pruefe(drucke() == E::DRUCKER_FEHLER, "unbekannter Fehler");

  neu({st(0, 0, 0, 20, 1, 1)});
  pruefe(drucke() == E::UNKLAR, "alter Zähler 1/1 gilt nicht als gedruckt");

  neu();
  protokoll::Status s;
  pruefe(drucker::pruefe(s) == E::GEDRUCKT && geraet.pakete.empty() && s.laenge == 17, "Status lesen sendet nichts");

  uint8_t p[10];
  protokoll::startpaket(p, 250000, 2);
  const uint8_t soll[10] = {3, 0xd0, 0x90, 0, 0, 0, 2, 0, 0, 0};
  pruefe(!memcmp(p, soll, 10), "Startpaket mit großer Länge");
}
