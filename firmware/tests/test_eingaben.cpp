// Prüft die Eingaben des Einrichtungsportals.
#include "../printchat/eingaben.h"

static void pruefe(bool ok, const std::string& was) {
  printf("%s  %s\n", ok ? "ok  " : "FEHL", was.c_str());
  if (!ok) exit(1);
}
static void gut(const char* ein, const char* soll) {
  std::string aus;
  const auto f = eingaben::serveradresse(ein, aus);
  pruefe(f.empty() && aus == soll, std::string(ein) + " -> " + aus + f);
}
static void schlecht(const char* ein) {
  std::string aus;
  pruefe(!eingaben::serveradresse(ein, aus).empty() && aus.empty(), std::string("abgelehnt: ") + ein);
}

int main() {
  gut("192.168.178.20:8080", "http://192.168.178.20:8080");
  gut(" http://raspberrypi:8000/ ", "http://raspberrypi:8000");
  gut("raspberrypi.fritz.box", "http://raspberrypi.fritz.box");
  gut("Foto.Example.de", "https://foto.example.de");
  gut("HTTPS://foto.example.de/printchat/", "https://foto.example.de/printchat");
  gut("https://192.168.0.5", "https://192.168.0.5");
  for (auto s : {"http://foto.example.de", "http://8.8.8.8", "http://172.32.0.1", "http://192.168.1.1.evil.de", "ftp://x.de", "https://",
                 "https://a b.de", "https://x@y.de", "https://x.de:0", "https://x.de:99999", "https://x.de:", "https://x.de/?a=1", ""})
    schlecht(s);
  pruefe(eingaben::schluesselOk("ABCDE-FGH1K-23456-789MN-PQRST"), "Schlüssel richtig");
  pruefe(eingaben::schluesselOk("abcdefgh1k23456789mnpqrst"), "Schlüssel klein ohne Striche");
  pruefe(!eingaben::schluesselOk("ABCDE-FGH1K-23456-789MN-PQRS"), "Schlüssel zu kurz");
  pruefe(!eingaben::schluesselOk("ABCDE-FGH1K-23456-789MN-PQRS\""), "Schlüssel mit Sonderzeichen");
  pruefe(eingaben::wlanPasswortOk("") && eingaben::wlanPasswortOk("12345678") && !eingaben::wlanPasswortOk("1234567"), "WLAN-Passwort");
  pruefe(eingaben::json("a\"b\\\n") == "\"a\\\"b\\\\\\u000a\"", "JSON");
}
