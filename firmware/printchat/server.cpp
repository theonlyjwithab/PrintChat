#include "server.h"

#include <HTTPClient.h>
#include <NetworkClientSecure.h>
#include "version.h"

namespace server {

Probe probiere(const String& adresse, const String& schluessel) {
  NetworkClient offen;
  NetworkClientSecure sicher;
  sicher.useBuiltinCACertBundle();
  HTTPClient http;
  http.setConnectTimeout(8000);
  http.setTimeout(8000);
  const bool tls = adresse.startsWith("https://");
  if (!http.begin(tls ? sicher : offen, adresse + "/api/device/v1/poll")) return Probe::NICHT_ERREICHBAR;
  http.addHeader("Authorization", "Bearer " + schluessel);
  http.addHeader("Content-Type", "application/json");
  // "not_ready": nur anmelden, keinen Auftrag abholen.
  const int code = http.POST(String("{\"state\":\"not_ready\",\"firmware\":\"") + VERSION + "\",\"firmware_build\":" + build() + "}");
  const String antwort = code == 200 ? http.getString() : String();
  http.end();
  Serial.printf("Server antwortet mit Code %d\n", code);
  if (code == 401) return Probe::SCHLUESSEL_FALSCH;
  if (code == 200) return antwort.indexOf("\"poll_after\"") >= 0 ? Probe::OK : Probe::KEIN_PRINTCHAT;
  return code < 0 || code >= 500 ? Probe::NICHT_ERREICHBAR : Probe::KEIN_PRINTCHAT;
}

}  // namespace server
