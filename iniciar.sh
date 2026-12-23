#!/usr/bin/env bash
# Mac y Linux. La primera vez instala lo que falta.
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
instalar() { cmp -s "$1" ".venv/$1" || { .venv/bin/python -m pip install --disable-pip-version-check -r "$1" && cp "$1" ".venv/$1"; }; }
instalar requirements.txt || { [ -f .venv/requirements.txt ] && echo "No he podido actualizar; sigo con lo que hay."; }
exec .venv/bin/python app.py "$@"
