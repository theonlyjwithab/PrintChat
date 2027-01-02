#pragma once
#include <stdlib.h>

// Die Kennung muss genau einmal in der Firmware stehen, das Signierwerkzeug liest sie aus.
// Bei jeder ausgelieferten Version um eins erhöhen.
extern const char BUILD_KENNUNG[];
constexpr char VERSION[] = "0.2.0";
inline int build() { return atoi(BUILD_KENNUNG + 16); }
