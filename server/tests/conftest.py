import base64
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import config, main


def jpeg(size=(1200, 1600), color=(200, 30, 30)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


class World:
    """Admin, Jana und Tom. Jana hat einen Drucker."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.admin = self.client()
        self.admin.post("/api/invite/accept", json={"token": self.token(main.admin_invite()), "name": "Kim", "password": "geheim-123"})
        self.ids, self.users = {}, {}
        for name in ("Jana", "Tom"):
            r = self.admin.post("/api/admin/users", json={"name": name}).json()
            self.ids[name] = r["id"]
            c = self.users[name] = self.client()
            assert c.post("/api/invite/accept", json={"token": self.token(r["invite"]), "name": name, "password": "geheim-123"}).status_code == 200
        self.key = self.admin.post(f"/api/admin/users/{self.ids['Jana']}/device").json()["key"]

    def client(self):
        return TestClient(main.app, headers={"X-PrintChat": "1"})

    @staticmethod
    def token(link):
        return link.split("=", 1)[1]

    def send(self, who="Tom", to=("Jana",), ref="ref-00001", photo=None, **kw):
        body = {"ref": ref, "recipients": [self.ids[t] for t in to], "photo": base64.b64encode(photo or jpeg()).decode(),
                "orientation": "portrait", "crop": {"left": 0, "top": 0, "right": 1, "bottom": 1}} | kw
        return self.users[who].post("/api/jobs", json=body)

    def dev(self, method, path, key=None, **kw):
        return self.admin.request(method, "/api/device/v1" + path, headers={"Authorization": "Bearer " + (key or self.key)}, **kw)

    def poll(self, state="ready", **kw):
        r = self.dev("POST", "/poll", json={"state": state} | kw)
        assert r.status_code == 200, r.text
        return r.json()

    def report(self, job, state, **kw):
        return self.dev("POST", f"/jobs/{job['id']}/status", json={"state": state} | kw)

    def sent(self, who="Tom"):
        return self.users[who].get("/api/overview").json()["sent"]

    def sql(self, q, *a):
        from app import db
        with db.tx() as con:
            return [tuple(r) for r in con.execute(q, a).fetchall()]


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    main.failures.clear()
    with TestClient(main.app):
        yield World(tmp_path)
