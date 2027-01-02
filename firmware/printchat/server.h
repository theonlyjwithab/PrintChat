// Verbindung zum PrintChat-Server. Bisher nur die Anmeldeprobe, Aufträge folgen in Schritt 5.
#pragma once
#include <Arduino.h>

namespace server {

enum class Probe { OK, SCHLUESSEL_FALSCH, NICHT_ERREICHBAR, KEIN_PRINTCHAT };

Probe probiere(const String& adresse, const String& schluessel);

}  // namespace server
