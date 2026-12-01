#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
En liten simulator av HaloPSA för röktestet: token, kundsök och kunskapsbasen.

Fälten följer Halos API-schema (KBEntry: name, description_markdown, description_html, editor_type,
kbentryclientaccess och så vidare). Strukturen i kbentryclientaccess är påhittad och ska ersättas
med den från en riktig mallartikel när den finns.
"""
import logging
import threading

from flask import Flask, jsonify, request
from werkzeug.serving import make_server

logging.getLogger("werkzeug").setLevel(logging.ERROR)

CLIENT_ID = "atlas-test"
SECRET = "hemlig-test-123"
CLIENTS = [{"id": 12, "name": "Exempel AB"}, {"id": 13, "name": "Exempel Bygg AB"}, {"id": 14, "name": "Annan Kund AB"}]
TEMPLATE = {"id": 900, "name": "Mall för Atlas Server", "editor_type": 2, "type": 1, "showforall": False,
            "teams": [{"id": 3, "name": "Servicedesk"}], "faqlists": [{"id": 7, "name": "Servrar"}],
            "kbentryclientaccess": [{"id": 5, "kb_id": 900, "area_id": 99, "area_name": "Mallkund"}]}


class MockHalo:
    def __init__(self):
        self.app = Flask("mock_halo")
        self.articles = {900: dict(TEMPLATE),
                         901: dict(TEMPLATE, id=901, name="Mall rich text", editor_type=0,
                                   faqlists=[{"id": 22, "name": "Användare"}])}
        self.posts = []
        self.token_calls = 0
        self.next_id = 1000
        a = self.app

        def authed():
            return request.headers.get("Authorization") == "Bearer tok-1"

        @a.get("/api/authinfo")
        def authinfo():
            return jsonify(auth_url=self.url + "/auth", tenant_id="")

        @a.post("/auth/token")
        def token():
            self.token_calls += 1
            f = request.form
            if f.get("grant_type") != "client_credentials" or f.get("client_id") != CLIENT_ID \
                    or f.get("client_secret") != SECRET:
                return jsonify(error="invalid_client"), 401
            return jsonify(access_token="tok-1", token_type="Bearer", expires_in=3600)

        @a.get("/api/Client")
        def clients():
            if not authed():
                return "", 401
            q = (request.args.get("search") or "").lower()
            rows = [c for c in CLIENTS if q in c["name"].lower()]
            return jsonify(record_count=len(rows), clients=rows)

        @a.get("/api/FAQLists")
        def faqlists():
            if not authed():
                return "", 401
            return jsonify([{"id": 7, "name": "Servrar", "level": 0},
                            {"id": 20, "name": "Exempel AB", "level": 0},
                            {"id": 21, "name": "Intern", "group_name": "Exempel AB", "level": 1},
                            {"id": 22, "name": "Användare", "group_name": "Exempel AB", "level": 1}])

        @a.get("/api/KBArticle")
        def list_articles():
            if not authed():
                return "", 401
            q = (request.args.get("search") or "").lower()
            rows = [{"id": k, "name": v.get("name")} for k, v in self.articles.items() if q in (v.get("name") or "").lower()]
            return jsonify(record_count=len(rows), articles=rows)

        @a.get("/api/KBArticle/<int:aid>")
        def get_article(aid):
            if not authed():
                return "", 401
            if aid not in self.articles:
                return jsonify(ClassName="System.Exception", Message="Record not found"), 400  # så svarar Halo, inte 404
            return jsonify(self.articles[aid])

        @a.post("/api/KBArticle")
        def post_article():
            if not authed():
                return "", 401
            out = []
            for art in request.get_json():
                self.posts.append(art)
                aid = art.get("id")
                if aid and aid not in self.articles:
                    return jsonify(ClassName="System.Exception", Message="Record not found"), 400
                if any(f.get("id") not in (7, 20, 21, 22) for f in art.get("faqlists") or []):
                    return jsonify(ClassName="System.Exception", Message="Record not found"), 400
                if not aid:
                    aid = self.next_id
                    self.next_id += 1
                self.articles[aid] = dict(art, id=aid)
                out.append(self.articles[aid])
            return jsonify(out[0] if len(out) == 1 else out)

    def start(self):
        self.server = make_server("127.0.0.1", 0, self.app, threaded=True)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self.server.shutdown()
