// PrintChat-Druckerbrücke. Stand: Testbild drucken und WLAN-Einrichtung (Schritte 2 und 3).
// Befehle über USB (115200 Baud, je eine Zeile):
//   info     Version und Speicher
//   status   mit dem Drucker verbinden und Status lesen, druckt nicht
//   drucken  Testbild drucken, verbraucht ein Blatt
//   netz     WLAN und Server anzeigen und Server prüfen
//   einrichten  Einrichtungs-WLAN öffnen und Zugangsdaten anzeigen
//   vergessen   WLAN, Server und Schlüssel löschen
// Jeder Befehl endet mit einer Zeile "ENDE ok" oder "ENDE fehler".
// Beim Einschalten druckt das Board nie von selbst.
#include <WiFi.h>
#include "drucker.h"
#include "einrichtung.h"
#include "server.h"
#include "testbild.h"
#include "version.h"

const char BUILD_KENNUNG[] = "PRINTCHAT-BUILD:2;";

static void ende(bool ok) { Serial.println(ok ? "ENDE ok" : "ENDE fehler"); }

static void info() {
  Serial.printf("PrintChat-Brücke %s (Build %d), %s, Flash %u MB, PSRAM %u KB, freier RAM %u KB\n", VERSION, build(), ESP.getChipModel(),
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
  } else if (b == "netz") {
    einrichtung::zeigeStatus();
    const auto& d = einrichtung::daten();
    bool ok = WiFi.status() == WL_CONNECTED;
    if (ok && d.server.length()) {
      static const char* TEXTE[] = {"Anmeldung klappt", "Geräteschlüssel falsch", "Server nicht erreichbar", "Dort antwortet kein PrintChat-Server"};
      const auto p = server::probiere(d.server, d.schluessel);
      Serial.printf("Ergebnis: %s\n", TEXTE[int(p)]);
      ok = p == server::Probe::OK;
    }
    ende(ok);
  } else if (b == "einrichten") {
    einrichtung::oeffne();
    einrichtung::zeigeZugang();
    ende(true);
  } else if (b == "vergessen") {
    einrichtung::vergiss();
    ende(true);
    Serial.flush();
    ESP.restart();
  } else if (b.length()) {
    Serial.println("Befehle: info, status, drucken, netz, einrichten, vergessen");
    ende(false);
  }
}

void setup() {
  Serial.begin(115200);
  drucker::starte();
  einrichtung::starte();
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
  einrichtung::schleife();
  delay(10);
}
