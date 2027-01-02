// Prüft, was im Einrichtungsportal eingegeben wird. Ohne Arduino, damit es am PC testbar ist.
#pragma once
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <string>

namespace eingaben {

inline std::string getrimmt(const std::string& s) {
  const size_t a = s.find_first_not_of(" \t\r\n");
  return a == std::string::npos ? "" : s.substr(a, s.find_last_not_of(" \t\r\n") - a + 1);
}

// Liegt der Rechner im Heimnetz? Nur dorthin darf der Schlüssel unverschlüsselt gehen.
inline bool imHeimnetz(const std::string& host) {
  int a, b, c, d;
  char rest;
  if (sscanf(host.c_str(), "%d.%d.%d.%d%c", &a, &b, &c, &d, &rest) == 4) {
    return a == 10 || (a == 192 && b == 168) || (a == 172 && b >= 16 && b <= 31);
  }
  auto endet = [&](const char* e) {
    const size_t n = strlen(e);
    return host.size() > n && host.compare(host.size() - n, n, e) == 0;
  };
  return host.find('.') == std::string::npos || endet(".local") || endet(".fritz.box") || endet(".lan") || endet(".home.arpa");
}

// Bringt die Serveradresse in die Form "http(s)://host[:port][/pfad]" ohne Schrägstrich am Ende.
// Gibt einen leeren Text zurück, wenn alles passt, sonst die Fehlermeldung.
inline std::string serveradresse(const std::string& eingabe, std::string& aus) {
  std::string s = getrimmt(eingabe), schema;
  const size_t p = s.find("://");
  if (p != std::string::npos) {
    for (size_t i = 0; i < p; i++) schema += tolower((unsigned char)s[i]);
    s = s.substr(p + 3);
    if (schema != "http" && schema != "https") return "Die Serveradresse muss mit http:// oder https:// beginnen.";
  }
  while (!s.empty() && s.back() == '/') s.pop_back();
  const size_t pfad = s.find('/');
  std::string host = s.substr(0, pfad);
  const std::string rest = pfad == std::string::npos ? "" : s.substr(pfad);
  const size_t dp = host.find(':');
  const std::string port = dp == std::string::npos ? "" : host.substr(dp + 1);
  if (dp != std::string::npos) {
    if (port.empty() || port.size() > 5 || port.find_first_not_of("0123456789") != std::string::npos || atoi(port.c_str()) < 1 ||
        atoi(port.c_str()) > 65535)
      return "Der Port in der Serveradresse stimmt nicht.";
    host = host.substr(0, dp);
  }
  for (char& c : host) {
    c = tolower((unsigned char)c);
    if (!isalnum((unsigned char)c) && c != '.' && c != '-') return "Die Serveradresse enthält ein unerlaubtes Zeichen.";
  }
  for (unsigned char c : rest) {
    if (c <= ' ' || c >= 127 || strchr("\"<>\\?#", c)) return "Die Serveradresse enthält ein unerlaubtes Zeichen.";
  }
  if (host.empty() || s.size() > 180) return "Die Serveradresse ist leer oder zu lang.";
  const bool heim = imHeimnetz(host);
  if (schema.empty()) schema = heim ? "http" : "https";
  if (schema == "http" && !heim) return "Im Internet geht nur https://, sonst ließe sich der Geräteschlüssel abfangen.";
  aus = schema + "://" + host + (port.empty() ? "" : ":" + port) + rest;
  return "";
}

// 25 Zeichen ohne I, L, O, U. Verwechslungen gleicht der Server aus.
inline bool schluesselOk(const std::string& s) {
  int n = 0;
  for (unsigned char c : s) {
    if (c == '-' || c == ' ') continue;
    if (c >= 128 || !isalnum(c) || toupper(c) == 'U') return false;
    n++;
  }
  return n == 25;
}

// WPA verlangt 8 bis 63 Zeichen, offene Netze haben kein Passwort.
inline bool wlanPasswortOk(const std::string& s) { return s.empty() || (s.size() >= 8 && s.size() <= 63); }

inline std::string json(const std::string& s) {
  std::string r = "\"";
  for (unsigned char c : s) {
    if (c == '"' || c == '\\') { r += '\\'; r += c; }
    else if (c < 32) { char b[8]; snprintf(b, sizeof(b), "\\u%04x", c); r += b; }
    else r += c;
  }
  return r + "\"";
}

}  // namespace eingaben
