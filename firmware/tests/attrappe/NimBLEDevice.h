// Nur für den Test am PC: ein nachgebauter Drucker hinter der NimBLE-Schnittstelle.
#pragma once
#include <Arduino.h>
#include <functional>
#include <vector>
using Bytes = std::vector<uint8_t>;

struct Drucker {
  bool da = true, verbunden = false;
  uint16_t mtu = 517;
  int vollePuffer = 0;             // so viele Schreibversuche schlagen zuerst fehl
  int trennenNachPaket = -1;
  std::vector<Bytes> pakete;
  std::function<Bytes()> status;   // leer = Lesefehler
};
extern Drucker geraet;

struct NimBLEAddress {};
struct NimBLEAdvertisedDevice {
  std::string name;
  std::string getName() const { return name; }
  NimBLEAddress getAddress() const { return {}; }
  int getRSSI() const { return -50; }
};
struct NimBLEScanResults {};
struct NimBLEScanCallbacks { virtual void onResult(const NimBLEAdvertisedDevice*) {} };
struct NimBLEScan {
  NimBLEScanCallbacks* cb = nullptr;
  void setScanCallbacks(NimBLEScanCallbacks* c) { cb = c; }
  void setActiveScan(bool) {}
  void stop() {}
  void clearResults() {}
  NimBLEScanResults getResults(uint32_t ms, bool) {
    NimBLEAdvertisedDevice fremd{"Kopfhörer"}, d{"Kodak Instant-1234"};
    cb->onResult(&fremd);
    if (geraet.da) cb->onResult(&d); else uhr += ms;
    return {};
  }
};
struct NimBLEAttValue {
  Bytes b;
  const uint8_t* data() const { return b.data(); }
  size_t size() const { return b.size(); }
};
struct NimBLERemoteCharacteristic {
  bool writeValue(const uint8_t* d, size_t n, bool antwort) {
    if (!geraet.verbunden || antwort || n > size_t(geraet.mtu - 3)) return false;
    if (geraet.vollePuffer > 0) { geraet.vollePuffer--; return false; }
    geraet.pakete.emplace_back(d, d + n);
    if (int(geraet.pakete.size()) == geraet.trennenNachPaket) geraet.verbunden = false;
    return true;
  }
  NimBLEAttValue readValue() { return {geraet.verbunden ? geraet.status() : Bytes{}}; }
};
struct NimBLERemoteService {
  NimBLERemoteCharacteristic c;
  NimBLERemoteCharacteristic* getCharacteristic(const char*) { return &c; }
};
struct NimBLEClient {
  NimBLERemoteService s;
  bool isConnected() { return geraet.verbunden; }
  bool disconnect() { geraet.verbunden = false; return true; }
  void setConnectionParams(int, int, int, int) {}
  void setConnectTimeout(uint32_t) {}
  bool connect(NimBLEAddress) { return geraet.verbunden = geraet.da; }
  int getLastError() { return 0; }
  uint16_t getMTU() { return geraet.mtu; }
  NimBLERemoteService* getService(const char*) { return &s; }
};
struct NimBLEDevice {
  static void init(const char*) {}
  static void setMTU(int) {}
  static void setPower(int) {}
  static NimBLEScan* getScan() { static NimBLEScan s; return &s; }
  static NimBLEClient* createClient() { return new NimBLEClient; }
  static void deleteClient(NimBLEClient* c) { delete c; }
};
