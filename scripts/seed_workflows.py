import pathlib

import httpx

BASE = "http://127.0.0.1:8000/api"
for path in sorted(pathlib.Path("workflows").glob("*.yaml")):
    r = httpx.post(f"{BASE}/workflows", json={"yaml": path.read_text(encoding="utf-8")})
    body = r.json()
    print(f"{path.name:<26} {r.status_code}", body.get("name") or body.get("detail")) 