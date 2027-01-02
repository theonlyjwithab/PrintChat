#!/bin/sh
# Prüft die Drucker- und Eingabelogik am PC, ohne Board und ohne Drucker. Braucht g++.
set -e
cd "$(dirname "$0")"
aus=$(mktemp -d)
trap 'rm -rf "$aus"' EXIT
g++ -std=c++17 -Wall -fsanitize=address,undefined -Iattrappe test_drucker.cpp ../printchat/drucker.cpp -o "$aus/test"
"$aus/test" "$@"
g++ -std=c++17 -Wall -fsanitize=address,undefined test_eingaben.cpp -o "$aus/eingaben"
"$aus/eingaben"
