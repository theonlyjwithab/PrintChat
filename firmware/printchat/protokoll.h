// Druckerprotokoll des KODAK P210R, ohne Bluetooth und ohne Arduino.
// Übertragen aus kodak_ble.py (https://github.com/matthew-petty/kodak-p210r-print, MIT-Lizenz).
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace protokoll {

constexpr char DIENST[] = "9877e0cb-a4d5-4860-a50b-ac10d83b6967";
constexpr char SENDEN[] = "9877e0cc-a4d5-4860-a50b-ac10d83b6967";
constexpr char STATUS[] = "9877e0cd-a4d5-4860-a50b-ac10d83b6967";
constexpr char NAME[] = "Kodak Instant";

constexpr size_t MIN_LAENGE = 33792;   // kürzere Bilder werden mit Nullen aufgefüllt
constexpr size_t MAX_LAENGE = 250000;  // Grenze der Geräte-API
constexpr size_t STUECK = 200;
constexpr size_t KOPF = 5;
constexpr size_t START_LAENGE = 10;
constexpr uint16_t MIN_MTU = KOPF + STUECK + 3;
constexpr int ZU_HEISS = 55;

inline size_t aufgefuellt(size_t n) { return n < MIN_LAENGE ? MIN_LAENGE : n; }

inline void startpaket(uint8_t* p, uint32_t laenge, uint8_t kopien) {
  memset(p, 0, START_LAENGE);
  p[0] = laenge >> 16;
  p[1] = laenge >> 8;
  p[2] = laenge;
  p[6] = kopien;
}

inline void datenkopf(uint8_t* p, uint32_t ab, uint16_t n) {
  p[0] = ab >> 16;
  p[1] = ab >> 8;
  p[2] = ab;
  p[3] = n >> 8;
  p[4] = n;
}

struct Status {
  uint8_t roh[32] = {};
  size_t laenge = 0;

  // Das Referenzprojekt nennt 16 Byte, Eljos Drucker liefert 17.
  bool setze(const uint8_t* d, size_t n) {
    if (n < 12) return false;
    laenge = n < sizeof(roh) ? n : sizeof(roh);
    memset(roh, 0, sizeof(roh));
    memcpy(roh, d, laenge);
    return true;
  }
  bool beschaeftigt() const { return roh[1] != 0; }
  uint8_t phase() const { return roh[2]; }
  uint8_t zustand() const { return roh[3]; }
  int temperatur() const { return roh[6] << 8 | roh[7]; }
  uint8_t gedruckt() const { return roh[10]; }
  uint8_t gesamt() const { return roh[11]; }
  bool operator==(const Status& o) const { return laenge == o.laenge && !memcmp(roh, o.roh, sizeof(roh)); }
};

// Verfolgt einen Auftrag nach dem Senden. Der Zähler "1/1" und der Zustand
// bleiben vom letzten Auftrag stehen. Sie zählen erst, wenn der Drucker
// zwischendurch beschäftigt war und es nicht mehr ist.
class Verlauf {
 public:
  enum Stand { LAEUFT, FERTIG, FEHLER };
  Stand neu(const Status& s) {
    if (s.beschaeftigt()) {
      warBeschaeftigt = true;
      return LAEUFT;
    }
    if (!warBeschaeftigt) return LAEUFT;
    if (s.gesamt() && s.gedruckt() >= s.gesamt()) return FERTIG;
    return s.zustand() ? FEHLER : LAEUFT;
  }

 private:
  bool warBeschaeftigt = false;
};

}  // namespace protokoll
