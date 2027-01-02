// Bluetooth-Verbindung zum Drucker. Blockiert, bis der Auftrag zu Ende ist.
#pragma once
#include <functional>
#include "protokoll.h"

namespace drucker {

enum class Ergebnis {
  GEDRUCKT,
  NICHT_GEFUNDEN,      // ab hier bis DRUCKER_FEHLER: sicher nichts gedruckt
  KEINE_VERBINDUNG,
  BESCHAEFTIGT,
  ZU_HEISS,
  BILD_UNGUELTIG,
  SENDEN_ABGEBROCHEN,
  AKKU_LEER,
  KARTUSCHE_LEER,      // leer oder nicht eingesetzt
  FOTO_STECKT,         // das vorige Foto steckt noch im Auswurf
  DRUCKER_FEHLER,      // Drucker meldet einen unbekannten Fehler
  UNKLAR,              // alles gesendet, Ausgang unbekannt: nicht automatisch wiederholen
};

const char* text(Ergebnis e);

// Liefert n Byte ab Stelle "ab". false bricht den Auftrag ab.
using Bildquelle = std::function<bool(size_t ab, uint8_t* ziel, size_t n)>;

void starte();

// Verbindet und liest den Status einmal. Sendet nichts an den Drucker.
Ergebnis pruefe(protokoll::Status& status);

// Druckt ein fertiges JPEG (640x1024, baseline). Mit Nullen auffüllen übernimmt diese Funktion.
Ergebnis drucke(const Bildquelle& bild, size_t laenge, uint8_t kopien = 1);

}  // namespace drucker
