#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*)
    PY="./python/python3/virtualenv/Scripts/python.exe"
    if [ ! -x "$PY" ]; then
      echo "Error: bundled Python interpreter not found at $PY" >&2
      exit 1
    fi
    ;;
  *)
    PY="./.venv/bin/python"
    if [ ! -x "$PY" ]; then
      VENV_PYTHON=""
      for candidate in python3.12 python3.11 python3.13 python3; do
        if command -v "$candidate" >/dev/null 2>&1; then
          VENV_PYTHON="$candidate"
          break
        fi
      done
      if [ -z "$VENV_PYTHON" ]; then
        echo "Error: python3 not found on PATH" >&2
        exit 1
      fi
      echo "Creating .venv with $VENV_PYTHON and installing requirements..."
      "$VENV_PYTHON" -m venv .venv
      ./.venv/bin/python -m pip install -q -r requirements.txt
    fi
    ;;
esac

exec "$PY" -m unittest discover -s tests -p "test_hallelujah*.py" -v "$@"
