#!/bin/sh
# Raspberry Pi / Linux / Mac
cd "$(dirname "$0")" || exit 1
if [ ! -f .venv/bereit.txt ]; then
  python3 -m venv .venv && .venv/bin/pip install "bleak==3.1.0" pillow && echo ok > .venv/bereit.txt || exit 1
fi
exec .venv/bin/python drucker_test.py
