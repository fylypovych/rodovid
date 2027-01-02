#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ -f trees.local.json ]; then
  exec python3 app.py --trees trees.local.json
fi
exec python3 app.py --data data
