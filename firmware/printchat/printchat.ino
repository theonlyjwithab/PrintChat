// PrintChat-Druckerbrücke, Schritt 2: fertiges Testbild per Bluetooth drucken.
// Befehle über USB (115200 Baud, je eine Zeile):
//   info     Version und Speicher
//   status   mit dem Drucker verbinden und Status lesen, druckt nicht
//   drucken  Testbild drucken, verbraucht ein Blatt
// Jeder Befehl endet mit einer Zeile "ENDE ok" oder "ENDE fehler".
// Beim Einschalten druckt das Board nie von selbst.
#include "drucker.h"
#include "testbild.h"

static const char VERSION[] = "0.1.1";

static void ende(bool ok) { Serial.println(ok ? "ENDE ok" : "ENDE fehler"); }

static void info() {
  Serial.printf("PrintChat-Brücke %s, %s, Flash %u MB, PSRAM %u KB, freier RAM %u KB\n", VERSION, ESP.getChipModel(),
                (unsigned)(ESP.getFlashChipSize() >> 20), (unsigned)(ESP.getPsramSize() >> 10),
                (unsigned)(ESP.getFreeHeap() >> 10));
}

static void befehl(const String& b) {
  if (b == "info") {
    info();
    ende(true);
  } else if (b == "status") {
    protokoll::Status s;
    const auto e = drucker::pruefe(s);
    const bool ok = e == drucker::Ergebnis::GEDRUCKT;
    Serial.printf("Ergebnis: %s\n", ok ? "Verbindung klappt" : drucker::text(e));
    ende(ok);
  } else if (b == "drucken") {
    const auto e = drucker::drucke(
        [](size_t ab, uint8_t* ziel, size_t n) {
          memcpy(ziel, TESTBILD + ab, n);
          return true;
        },
        sizeof(TESTBILD));
    Serial.printf("Ergebnis: %s\n", drucker::text(e));
    ende(e == drucker::Ergebnis::GEDRUCKT);
  } else if (b.length()) {
    Serial.println("Befehle: info, status, drucken");
    ende(false);
  }
}

void setup() {
  Serial.begin(115200);
  drucker::starte();
  Serial.println();
  info();
  Serial.println("BEREIT");
}

void loop() {
  static String zeile;
  while (Serial.available()) {
    const char c = Serial.read();
    if (c == '\n' || c == '\r') {
      zeile.trim();
      const String b = zeile;
      zeile = "";
      befehl(b);
    } else if (zeile.length() < 40) {
      zeile += c;
    }
  }
  delay(10);
}
