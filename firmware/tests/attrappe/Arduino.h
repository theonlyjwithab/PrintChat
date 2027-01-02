// Nur für den Test am PC: Uhr und serielle Ausgabe.
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
using std::min;
extern uint32_t uhr;
inline uint32_t millis() { return uhr; }
inline void delay(uint32_t ms) { uhr += ms; }
struct Seriell {
  template <class... A> void printf(const char* f, A... a) { if (laut) ::printf(f, a...); }
  void println(const char* t = "") { if (laut) ::puts(t); }
  bool laut = false;
};
extern Seriell Serial;
