#!/bin/bash
set -u
cd /mnt/d/Axioms/Syrth/syrth-web || exit 1
rm -rf /tmp/syrth-web-image
python3 -m venv /tmp/syrth-web-image
P=/tmp/syrth-web-image/bin
$P/pip install --disable-pip-version-check -q --require-hashes -r requirements-syrth.lock && echo "runtime lock ok"
$P/pip install --disable-pip-version-check -q --require-hashes -r requirements-web.lock && echo "web lock ok"
$P/pip install --disable-pip-version-check -q --no-deps syrth-1.3.1-py3-none-any.whl && echo "wheel ok"
cd /mnt/d/Axioms/Syrth/syrth-web
SYRTH_WEB_DATA=/tmp/syrth-web-image-data $P/python - <<'PY'
import threading, time, urllib.request, subprocess, sys, os
from syrth_web.server import Application, make_server
app = Application("/tmp/syrth-web-image-data", workers=1)
httpd = make_server("127.0.0.1", 0, app)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{httpd.server_address[1]}"
print("health", urllib.request.urlopen(base + "/healthz", timeout=5).status)
print("meta", urllib.request.urlopen(base + "/v1/meta", timeout=5).read().decode()[:80])
httpd.shutdown()
PY
