// WLAN-Verbindung und Einrichtungsportal.
#pragma once
#include <Arduino.h>

namespace einrichtung {

struct Daten {
  String ssid, wlanPasswort, server, schluessel;
};

void starte();
void schleife();        // oft aufrufen
void oeffne();          // Portal von Hand öffnen
void vergiss();         // alle Einstellungen löschen und neu starten
void zeigeStatus();     // ohne Passwort und Schlüssel
void zeigeZugang();     // Name und Passwort des Einrichtungs-WLANs
const Daten& daten();

}  // namespace einrichtung
