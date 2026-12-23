"""A real end-to-end run of syrth-web over HTTP: the public SYRTH repository."""

import http.client
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

DATA = Path("/tmp/syrth-web-real")
if DATA.exists():
    import shutil
    shutil.rmtree(DATA)

server = subprocess.Popen(
    [sys.executable, "-m", "syrth_web.server", "--port", "8802", "--data", str(DATA)],
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
)
try:
    time.sleep(1.5)
    body = urllib.parse.urlencode({
        "repo_url": "https://github.com/Division-36/Syrth",
        "ref": "", "token": "", "ack": "",
    }).encode()
    connection = http.client.HTTPConnection("127.0.0.1", 8802, timeout=15)
    connection.request("POST", "/analyze", body=body,
                       headers={"Content-Type": "application/x-www-form-urlencoded"})
    response = connection.getresponse()
    location = response.getheader("Location")
    cookie = response.getheader("Set-Cookie")
    print("submit:", response.status, location)
    response.read()
    connection.close()
    job_id = location.rsplit("/", 1)[-1]

    deadline = time.time() + 900
    row = None
    while time.time() < deadline:
        with urllib.request.urlopen(f"http://127.0.0.1:8802/v1/analyses/{job_id}", timeout=15) as r:
            row = json.loads(r.read())
        if row["status"] in ("done", "failed"):
            break
        time.sleep(3)
    print("final:", row["status"], row.get("error_code"), "findings:", row.get("findings_count"),
          "commit:", row.get("commit"))

    if row["status"] == "done":
        with urllib.request.urlopen(f"http://127.0.0.1:8802/v1/analyses/{job_id}/report", timeout=15) as r:
            envelope = json.loads(r.read())
        print("report keys:", sorted(envelope)[:8], "page findings:", len(envelope["findings"]))
        print("suppression applied:", envelope["suppression"]["applied"])
        with urllib.request.urlopen(f"http://127.0.0.1:8802/v1/analyses/{job_id}/artifacts/json", timeout=15) as r:
            print("json artifact bytes:", len(r.read()))
        with urllib.request.urlopen(f"http://127.0.0.1:8802/v1/analyses/{job_id}/artifacts/sarif", timeout=15) as r:
            sarif = r.read()
        print("sarif bytes:", len(sarif), "is json:", bool(json.loads(sarif)))

        token = cookie.split("syrth_owner=", 1)[1].split(";", 1)[0]
        request = urllib.request.Request(
            f"http://127.0.0.1:8802/v1/analyses/{job_id}", method="DELETE",
            headers={"Authorization": f"Bearer {token}"},
        )
        with urllib.request.urlopen(request, timeout=15) as r:
            print("delete:", r.status, r.read())
        try:
            urllib.request.urlopen(f"http://127.0.0.1:8802/v1/analyses/{job_id}", timeout=15)
        except urllib.error.HTTPError as exc:
            print("after delete:", exc.code)
        print("data dir left:", sorted(p.name for p in (DATA / 'jobs').iterdir()))
finally:
    server.terminate()
    out = server.communicate(timeout=10)[0] or ""
    print("---- server log tail ----")
    print("\n".join(out.splitlines()[-4:]))
