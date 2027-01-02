#include "einrichtung.h"

#include <DNSServer.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include "eingaben.h"
#include "portalseite.h"
#include "server.h"

namespace einrichtung {
namespace {

// Bewusst keine Heimnetz-Adresse, damit sich das Portal nie mit dem Router überschneidet.
const IPAddress PORTAL_IP(4, 3, 2, 1);
constexpr uint32_t MINUTE = 60000;
constexpr uint32_t VERSUCHSZEIT = 25000;      // so lange darf ein Verbindungsversuch dauern
constexpr uint32_t OHNE_WLAN = 3 * MINUTE;    // danach öffnet das Portal zusätzlich
constexpr uint32_t PORTALZEIT = 10 * MINUTE;  // von Hand geöffnetes Portal
constexpr uint32_t NACHLAUF = MINUTE;         // damit die Seite das Ergebnis noch zeigen kann
constexpr int NEUSTARTS = 3;                  // so oft kurz nacheinander Reset drücken öffnet das Portal

enum class Lauf { RUHE, WLAN, SERVER, FERTIG, FEHLER };

Preferences speicher;
WebServer web(80);
DNSServer dns;
Daten aktiv, probe;
String apName, apPasswort, meldung;
Lauf lauf = Lauf::RUHE;
bool portalAn = false, vonHand = false, zaehlerOffen = true;
uint32_t versuchSeit = 0, getrenntSeit = 0, portalBis = 0;
bool versuchLaeuft = false, warVerbunden = false;
volatile uint8_t grund = 0;
volatile bool hatAdresse = false;

bool vorbei(uint32_t zeitpunkt) { return int32_t(millis() - zeitpunkt) >= 0; }
bool verbunden() { return hatAdresse && WiFi.status() == WL_CONNECTED; }

void lade() {
  aktiv.ssid = speicher.getString("ssid", "");
  aktiv.wlanPasswort = speicher.getString("wlanpw", "");
  aktiv.server = speicher.getString("server", "");
  aktiv.schluessel = speicher.getString("key", "");
  apPasswort = speicher.getString("appw", "");
  if (apPasswort.length() != 11) {
    static const char Z[] = "abcdefghjkmnpqrstuvwxyz23456789";
    apPasswort = "";
    for (int i = 0; i < 11; i++) apPasswort += i == 5 ? '-' : Z[esp_random() % (sizeof(Z) - 1)];
    speicher.putString("appw", apPasswort);
  }
}

bool sichere(const Daten& d) {
  auto schreibe = [](const char* feld, const String& wert) {
    if (speicher.getString(feld, "") == wert) return true;
    speicher.putString(feld, wert);
    return speicher.getString(feld, "") == wert;
  };
  return schreibe("ssid", d.ssid) & schreibe("wlanpw", d.wlanPasswort) & schreibe("server", d.server) & schreibe("key", d.schluessel);
}

void verbinde(const Daten& d) {
  // Erst ganz trennen, sonst zählt die alte Verbindung als Erfolg der neuen Angaben.
  WiFi.disconnect(false, false, 2000);
  hatAdresse = false;
  grund = 0;
  WiFi.begin(d.ssid, d.wlanPasswort);
  versuchSeit = millis();
  versuchLaeuft = true;
}

const char* wlanFehler() {
  switch (grund) {
    case WIFI_REASON_NO_AP_FOUND:
      return "WLAN nicht gefunden. Der ESP32 kann nur 2,4 GHz, kein reines 5-GHz-WLAN.";
    case WIFI_REASON_AUTH_EXPIRE:
    case WIFI_REASON_AUTH_FAIL:
    case WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_MIC_FAILURE:
      return "Das WLAN-Passwort stimmt vermutlich nicht.";
    default:
      return "Das WLAN antwortet nicht. Steht das Gerät nah genug am Router?";
  }
}

void antworte(int code, const String& text) {
  web.sendHeader("Cache-Control", "no-store");
  web.send(code, "application/json", text);
}

// Während das Portal offen ist, hängt der ESP32 evtl. auch im Heimnetz. Dort antwortet er nicht.
bool vomPortal() {
  if (web.client().localIP() == PORTAL_IP) return true;
  web.send(403, "text/plain", "");
  return false;
}

String feld(const String& s) { return eingaben::json(s.c_str()).c_str(); }

void seite() {
  if (!vomPortal()) return;
  web.sendHeader("Cache-Control", "no-store");
  web.send_P(200, "text/html; charset=utf-8", PORTALSEITE);
}

void stand() {
  if (!vomPortal()) return;
  static const char* NAMEN[] = {"ruhe", "wlan", "server", "fertig", "fehler"};
  antworte(200, String("{\"name\":") + feld(apName) + ",\"ssid\":" + feld(aktiv.ssid) + ",\"server\":" + feld(aktiv.server) +
                    ",\"schluessel\":" + (aktiv.schluessel.length() ? "true" : "false") + ",\"lauf\":\"" + NAMEN[int(lauf)] +
                    "\",\"meldung\":" + feld(meldung) + "}");
}

void netze() {
  if (!vomPortal()) return;
  const int n = WiFi.scanComplete();
  if (n == WIFI_SCAN_RUNNING || lauf == Lauf::WLAN) return antworte(200, "{\"sucht\":true}");
  if (n < 0 || web.hasArg("neu")) {
    // Ein laufender Verbindungsversuch blockiert die Suche.
    if (!verbunden()) { WiFi.disconnect(); versuchLaeuft = false; versuchSeit = millis(); }
    WiFi.scanDelete();
    WiFi.scanNetworks(true);
    return antworte(200, "{\"sucht\":true}");
  }
  String r = "{\"netze\":[";
  bool erstes = true;
  for (int i = 0; i < n; i++) {  // nach Signalstärke sortiert
    const String name = WiFi.SSID(i);
    bool doppelt = name.isEmpty();
    for (int k = 0; k < i && !doppelt; k++) doppelt = WiFi.SSID(k) == name;
    if (doppelt) continue;
    r += String(erstes ? "" : ",") + "{\"ssid\":" + feld(name) + ",\"rssi\":" + WiFi.RSSI(i) + ",\"offen\":" +
         (WiFi.encryptionType(i) == WIFI_AUTH_OPEN ? "true" : "false") + "}";
    erstes = false;
  }
  antworte(200, r + "]}");
}

void ablehnen(const String& text) { antworte(400, "{\"fehler\":" + feld(text) + "}"); }

void speichern() {
  if (!vomPortal()) return;
  if (lauf == Lauf::WLAN || lauf == Lauf::SERVER) return ablehnen("Die letzte Eingabe wird noch geprüft.");
  Daten neu;
  neu.ssid = web.arg("ssid");  // Leerzeichen am Rand können zum Namen gehören
  neu.wlanPasswort = web.arg("passwort");
  if (neu.ssid.isEmpty() || neu.ssid.length() > 32) return ablehnen("Bitte ein WLAN auswählen.");
  if (neu.wlanPasswort.isEmpty() && neu.ssid == aktiv.ssid) neu.wlanPasswort = aktiv.wlanPasswort;
  if (!eingaben::wlanPasswortOk(neu.wlanPasswort.c_str())) return ablehnen("Ein WLAN-Passwort hat 8 bis 63 Zeichen.");

  String adresse = web.arg("server"), schluessel = web.arg("schluessel");
  adresse.trim();
  schluessel.trim();
  if (adresse.length()) {
    std::string sauber;
    const std::string fehler = eingaben::serveradresse(adresse.c_str(), sauber);
    if (!fehler.empty()) return ablehnen(fehler.c_str());
    neu.server = sauber.c_str();
    // Der gespeicherte Schlüssel geht nur an den Server, für den er eingegeben wurde.
    if (schluessel.isEmpty() && neu.server == aktiv.server) schluessel = aktiv.schluessel;
    if (!eingaben::schluesselOk(schluessel.c_str()))
      return ablehnen(schluessel.isEmpty() ? "Bitte den Geräteschlüssel eingeben." : "Der Geräteschlüssel hat 25 Zeichen, ohne U.");
    neu.schluessel = schluessel;
  } else if (schluessel.length()) {
    return ablehnen("Zum Geräteschlüssel fehlt die Serveradresse.");
  }

  antworte(200, "{}");
  delay(300);  // Antwort hinausschicken, bevor der Kanalwechsel das Handy kurz trennt
  probe = neu;
  meldung = "";
  lauf = Lauf::WLAN;
  WiFi.scanDelete();
  verbinde(probe);
}

void umleiten() {
  if (!vomPortal()) return;
  web.sendHeader("Location", "http://4.3.2.1/");
  web.send(302, "text/plain", "");
}

void oeffnePortal() {
  if (portalAn) return;
  WiFi.mode(WIFI_AP_STA);
  WiFi.softAPConfig(PORTAL_IP, PORTAL_IP, IPAddress(255, 255, 255, 0));
  if (!WiFi.softAP(apName, apPasswort)) {
    Serial.println("Das Einrichtungs-WLAN startet nicht.");
    return;
  }
  dns.start(53, "*", PORTAL_IP);
  web.begin();
  portalAn = true;
  lauf = Lauf::RUHE;
  meldung = "";
  Serial.printf("Einrichtungs-WLAN \"%s\" ist offen\n", apName.c_str());
}

void schliessePortal() {
  web.stop();
  dns.stop();
  WiFi.scanDelete();
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_STA);
  portalAn = vonHand = false;
  lauf = Lauf::RUHE;
  Serial.println("Einrichtungs-WLAN geschlossen");
}

void pruefeEingabe() {
  if (lauf == Lauf::WLAN) {
    if (verbunden()) {
      versuchLaeuft = false;
      if (!sichere(probe)) {
        lauf = Lauf::FEHLER;
        meldung = "Speichern fehlgeschlagen. Bitte neu starten und noch einmal versuchen.";
        return;
      }
      aktiv = probe;
      Serial.println("WLAN klappt, Einstellungen gespeichert");
      lauf = Lauf::SERVER;
    } else if (millis() - versuchSeit > VERSUCHSZEIT) {
      lauf = Lauf::FEHLER;
      meldung = String(wlanFehler()) + " Es wurde nichts gespeichert.";
      WiFi.disconnect();
      versuchLaeuft = false;
      versuchSeit = millis();
    }
    return;
  }
  if (lauf != Lauf::SERVER) return;
  vonHand = true;
  portalBis = millis() + NACHLAUF;
  lauf = Lauf::FERTIG;
  if (aktiv.server.isEmpty()) {
    meldung = "Das WLAN klappt. Serveradresse und Geräteschlüssel fehlen noch.";
    return;
  }
  const server::Probe p = server::probiere(aktiv.server, aktiv.schluessel);
  portalBis = millis() + NACHLAUF;
  if (p == server::Probe::OK) {
    meldung = "Alles klappt. Das Gerät ist mit dem Server verbunden.";
    return;
  }
  lauf = Lauf::FEHLER;
  portalBis = millis() + PORTALZEIT;
  meldung = p == server::Probe::SCHLUESSEL_FALSCH ? "Das WLAN klappt, aber der Server kennt diesen Geräteschlüssel nicht."
            : p == server::Probe::KEIN_PRINTCHAT  ? "Das WLAN klappt, aber unter dieser Adresse antwortet kein PrintChat-Server."
                                                  : "Das WLAN klappt, aber der Server ist gerade nicht erreichbar. Die Angaben sind gespeichert.";
}

void haltVerbindung() {
  const bool da = verbunden();
  if (da != warVerbunden) {
    warVerbunden = da;
    getrenntSeit = millis();
    if (da) Serial.printf("WLAN verbunden, %d dBm\n", WiFi.RSSI());
    else Serial.println("WLAN getrennt");
  }
  if (da) {
    versuchLaeuft = false;
    return;
  }
  if (aktiv.ssid.isEmpty() || lauf == Lauf::WLAN) return;
  if (versuchLaeuft && millis() - versuchSeit > VERSUCHSZEIT) {
    versuchLaeuft = false;
    versuchSeit = millis();
    WiFi.disconnect();
  }
  // Ein Versuch wechselt den Funkkanal und würde ein Handy im Portal hinauswerfen.
  const bool handyDa = portalAn && WiFi.softAPgetStationNum() > 0;
  if (!versuchLaeuft && !handyDa && WiFi.scanComplete() != WIFI_SCAN_RUNNING && millis() - versuchSeit > 5000) verbinde(aktiv);
}

void haltPortal() {
  if (!portalAn) {
    if (aktiv.ssid.isEmpty() || (!verbunden() && millis() - getrenntSeit > OHNE_WLAN)) oeffnePortal();
    return;
  }
  dns.processNextRequest();
  web.handleClient();
  if (aktiv.ssid.isEmpty() || lauf == Lauf::WLAN || lauf == Lauf::SERVER) return;
  if (vonHand && !vorbei(portalBis)) return;
  const bool handyDa = WiFi.softAPgetStationNum() > 0;
  if (verbunden() && (!handyDa || lauf == Lauf::FERTIG)) schliessePortal();
}

void blinke() {
  // an: Portal wartet (langsam), verbindet (schnell), aus: alles in Ordnung
  const uint32_t takt = portalAn ? 1000 : verbunden() ? 0 : 200;
  digitalWrite(LED_BUILTIN, takt && (millis() / takt) % 2);
}

}  // namespace

const Daten& daten() { return aktiv; }

void starte() {
  pinMode(LED_BUILTIN, OUTPUT);
  speicher.begin("printchat", false);
  char name[20];
  snprintf(name, sizeof(name), "PrintChat-%04X", unsigned(ESP.getEfuseMac() >> 32) & 0xffff);
  apName = name;

  WiFi.persistent(false);  // wir speichern selbst, und erst nach einer geglückten Verbindung
  WiFi.setAutoReconnect(false);
  WiFi.setHostname(name);
  WiFi.onEvent([](WiFiEvent_t, WiFiEventInfo_t i) {
    hatAdresse = false;
    if (i.wifi_sta_disconnected.reason != WIFI_REASON_ASSOC_LEAVE) grund = i.wifi_sta_disconnected.reason;
  }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  WiFi.onEvent([](WiFiEvent_t) { hatAdresse = true; }, ARDUINO_EVENT_WIFI_STA_GOT_IP);
  WiFi.mode(WIFI_STA);
  lade();  // nach dem Funkstart, erst dann ist esp_random() wirklich zufällig

  web.on("/", HTTP_GET, seite);
  web.on("/stand", HTTP_GET, stand);
  web.on("/netze", HTTP_GET, netze);
  web.on("/speichern", HTTP_POST, speichern);
  web.onNotFound(umleiten);

  getrenntSeit = millis();
  const int starts = speicher.getUChar("starts", 0) + 1;
  speicher.putUChar("starts", starts >= NEUSTARTS ? 0 : starts);
  if (aktiv.ssid.length()) verbinde(aktiv);
  if (starts >= NEUSTARTS) oeffne();
}

void schleife() {
  if (zaehlerOffen && millis() > 8000) {
    zaehlerOffen = false;
    if (speicher.getUChar("starts", 0)) speicher.putUChar("starts", 0);
  }
  pruefeEingabe();
  haltVerbindung();
  haltPortal();
  blinke();
}

void oeffne() {
  vonHand = true;
  portalBis = millis() + PORTALZEIT;
  oeffnePortal();
}

void vergiss() {
  // Das Passwort des Einrichtungs-WLANs bleibt, es steht evtl. auf einem Aufkleber.
  for (const char* feld : {"ssid", "wlanpw", "server", "key"}) speicher.remove(feld);
  Serial.println("Einstellungen gelöscht, das Board startet neu");
}

void zeigeStatus() {
  Serial.printf("WLAN: %s\n", aktiv.ssid.isEmpty() ? "nicht eingerichtet" : aktiv.ssid.c_str());
  if (verbunden()) Serial.printf("Verbunden, %d dBm, Adresse %s\n", WiFi.RSSI(), WiFi.localIP().toString().c_str());
  else if (aktiv.ssid.length()) Serial.printf("Nicht verbunden: %s\n", wlanFehler());
  Serial.printf("Server: %s, Geräteschlüssel %s\n", aktiv.server.isEmpty() ? "nicht eingerichtet" : aktiv.server.c_str(),
                aktiv.schluessel.isEmpty() ? "fehlt" : "gespeichert");
  Serial.printf("Einrichtungs-WLAN: %s\n", portalAn ? "offen" : "geschlossen");
}

void zeigeZugang() { Serial.printf("WLAN-Name: %s\nPasswort:  %s\n", apName.c_str(), apPasswort.c_str()); }

}  // namespace einrichtung
