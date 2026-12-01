#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HaloPSA: publicera serverdokumentationen som artiklar i kunskapsbasen.

Anrop (Halo API, OAuth 2.0 Client Credentials):
    GET  /api/authinfo                 var token hämtas (auth_url, tenant_id), om instansen har den
    POST <auth_url>/token              token med grant_type=client_credentials
    GET  /api/Client?search=           kundsök
    GET  /api/FAQLists                 mapparna (FAQ-listorna) i kunskapsbasen
    GET  /api/KBArticle?search=        sök mallartikel
    GET  /api/KBArticle/{id}           mallartikeln och kontroll efter publicering
    POST /api/KBArticle                skapa eller uppdatera artiklar (med id uppdateras artikeln)

Fält som inte är dokumenterade av Halo gissas inte. I stället läses en mallartikel som Johan
skapar i HaloPSA (editor Markdown, team, FAQ-lista och en tillåten kund), och dess värden kopieras:
editor_type, type, teams, faqlists och strukturen i kbentryclientaccess. Kundens id byts sedan
mot den valda kunden.

Klienthemligheten sparas i datakatalogen (halo.json, bara läsbar för appen) eller i
miljövariabeln HALO_CLIENT_SECRET. Den skickas aldrig till webbläsaren och skrivs aldrig i loggar.
Token hålls bara i minnet.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TIMEOUT = 20
ENV = {"url": "HALO_URL", "tenant": "HALO_TENANT", "client_id": "HALO_CLIENT_ID",
       "client_secret": "HALO_CLIENT_SECRET", "template_id": "HALO_TEMPLATE_ID"}
FIELDS = ("url", "tenant", "client_id", "client_secret", "scope", "template_id", "format")
FORMATS = ("rich", "markdown")
TEMPLATE_KEYS = ("editor_type", "type", "teams", "faqlists", "showforall", "owners", "pdftemplate_id")


class HaloError(Exception):
    def __init__(self, sv, en, status=None):
        super().__init__(sv)
        self.sv, self.en, self.status = sv, en, status
        self.message = ""

    def not_found(self):
        return self.status == 404 or "not found" in (self.message or "").lower()

    def text(self, lang):
        return self.en if lang == "en" else self.sv


# =============================================================================
# Inställningar
# =============================================================================

class Settings:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()

    def load(self):
        try:
            s = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            s = {}
        out = {k: str(s.get(k) or "").strip() for k in FIELDS}
        out["template"] = s.get("template") if isinstance(s.get("template"), dict) else {}
        out["locked"] = []
        for k, env in ENV.items():
            if os.environ.get(env):
                out[k] = os.environ[env].strip()
                out["locked"].append(k)
        out["scope"] = out["scope"] or "all"
        out["format"] = out["format"] if out["format"] in FORMATS else "rich"
        out["url"] = out["url"].rstrip("/")
        return out

    def public(self):
        """Det som får visas i webbläsaren: aldrig hemligheten, bara om den finns."""
        s = self.load()
        tpl = s["template"]
        return {
            "url": s["url"], "tenant": s["tenant"], "client_id": s["client_id"], "scope": s["scope"],
            "template_id": s["template_id"], "format": s["format"], "has_secret": bool(s["client_secret"]), "locked": s["locked"],
            "configured": configured(s),
            "template": {"name": tpl.get("name", ""), "editor_type": tpl.get("editor_type"),
                         "has_client_access": bool(tpl.get("kbentryclientaccess")), "checked": tpl.get("checked", ""),
                         "faqlists": [str(f.get("name") or f.get("id")) for f in tpl.get("faqlists") or []
                                      if isinstance(f, dict)]},
        }

    def save(self, data, template=None):
        with self.lock:
            try:
                old = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                old = {}
            new = dict(old)
            for k in ("url", "tenant", "client_id", "scope", "template_id"):
                if k in data:
                    new[k] = str(data.get(k) or "").strip()[:300]
            if data.get("format") in FORMATS:
                new["format"] = data["format"]
            if data.get("client_secret"):
                new["client_secret"] = str(data["client_secret"]).strip()[:500]
            if data.get("clear_secret"):
                new.pop("client_secret", None)
            if template is not None:
                new["template"] = template
            if str(new.get("template_id") or "") != str(old.get("template_id") or "") and template is None:
                new.pop("template", None)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(new, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass


def configured(s):
    return bool(s.get("url") and s.get("client_id") and s.get("client_secret"))


# =============================================================================
# Klienten
# =============================================================================

_TOKENS = {}
_TOKEN_LOCK = threading.Lock()


class Halo:
    def __init__(self, s):
        if not configured(s):
            raise HaloError("HaloPSA är inte inställt. Ange adress, Client ID och Client Secret under Inställningar.",
                            "HaloPSA is not set up. Enter the address, Client ID and Client Secret under Settings.")
        url = s["url"]
        if not url.startswith("https://") and not url.startswith("http://localhost") \
                and not url.startswith("http://127.0.0.1"):
            raise HaloError("Adressen till HaloPSA ska börja med https://.", "The HaloPSA address must start with https://.")
        self.url = url.rstrip("/")
        self.tenant = s.get("tenant") or ""
        self.client_id = s["client_id"]
        self.secret = s["client_secret"]
        self.scope = s.get("scope") or "all"
        self.ctx = ssl.create_default_context()

    # --- HTTP --------------------------------------------------------------
    def _request(self, method, url, data=None, headers=None, form=False):
        headers = dict(headers or {})
        body = None
        if data is not None:
            if form:
                body = urllib.parse.urlencode(data).encode()
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                body = json.dumps(data).encode()
                headers["Content-Type"] = "application/json"
        headers.setdefault("Accept", "application/json")
        headers["User-Agent"] = "Atlas-Server"
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT, context=self.ctx) as r:
                raw = r.read()
                return json.loads(raw) if raw.strip() else None
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read(400).decode("utf-8", "replace")
            except Exception:
                pass
            detail = detail.replace(self.secret, "***") if self.secret else detail
            if e.code in (401, 403):
                raise HaloError(
                    f"HaloPSA nekade anropet ({e.code}). Kontrollera Client ID och Client Secret, och att "
                    f"API-applikationen och dess agent har rätt till kunder och kunskapsbasen.",
                    f"HaloPSA refused the call ({e.code}). Check the Client ID and Client Secret, and that the API "
                    f"application and its agent have access to customers and the knowledge base.", e.code)
            if e.code == 404:
                raise HaloError(f"Hittades inte i HaloPSA (404): {urllib.parse.urlsplit(url).path}",
                                f"Not found in HaloPSA (404): {urllib.parse.urlsplit(url).path}", 404)
            msg = detail[:200]
            try:  # Halo skickar ofta ett .NET-undantag som JSON: visa bara meddelandet
                j = json.loads(detail)
                msg = str(j.get("Message") or j.get("message") or j.get("error") or msg)[:300]
            except ValueError:
                pass
            err = HaloError(f"HaloPSA svarade med fel {e.code}: {msg}", f"HaloPSA responded with error {e.code}: {msg}",
                            e.code)
            err.message = msg
            raise err
        except urllib.error.URLError as e:
            raise HaloError(f"Kan inte nå HaloPSA på {self.url} ({e.reason}). Kontrollera adressen och att "
                            f"containern når den.",
                            f"Cannot reach HaloPSA at {self.url} ({e.reason}). Check the address and that the "
                            f"container can reach it.")
        except (TimeoutError, OSError) as e:
            raise HaloError(f"HaloPSA svarade inte i tid ({e}).", f"HaloPSA did not respond in time ({e}).")
        except ValueError:
            raise HaloError("HaloPSA svarade inte med JSON. Kontrollera att adressen är rätt.",
                            "HaloPSA did not respond with JSON. Check that the address is correct.")

    def token_url(self):
        auth = f"{self.url}/auth"
        tenant = self.tenant
        try:
            info = self._request("GET", f"{self.url}/api/authinfo")
            if isinstance(info, dict) and info.get("auth_url"):
                auth = str(info["auth_url"]).rstrip("/")
                tenant = tenant or str(info.get("tenant_id") or "")
        except HaloError:
            pass
        url = f"{auth}/token"
        return f"{url}?tenant={urllib.parse.quote(tenant)}" if tenant else url

    def token(self):
        key = (self.url, self.client_id, self.tenant)
        with _TOKEN_LOCK:
            t = _TOKENS.get(key)
            if t and t[1] > time.time() + 60:
                return t[0]
        r = self._request("POST", self.token_url(), {
            "grant_type": "client_credentials", "client_id": self.client_id, "client_secret": self.secret,
            "scope": self.scope}, form=True)
        if not isinstance(r, dict) or not r.get("access_token"):
            raise HaloError("HaloPSA gav ingen token.", "HaloPSA returned no token.")
        life = min(int(r.get("expires_in") or 3600), 3600)
        with _TOKEN_LOCK:
            _TOKENS[key] = (r["access_token"], time.time() + life)
        return r["access_token"]

    def api(self, method, path, data=None, query=None):
        url = f"{self.url}/api/{path.lstrip('/')}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        return self._request(method, url, data, headers={"Authorization": f"Bearer {self.token()}"})

    # --- Anrop ---------------------------------------------------------------
    def clients(self, search="", count=25):
        r = self.api("GET", "Client", query={"search": search, "count": count, "pageinate": "true",
                                             "page_size": count, "page_no": 1, "includeinactive": "false"})
        rows = r.get("clients") if isinstance(r, dict) else r
        out = []
        for c in rows or []:
            if isinstance(c, dict) and c.get("id") is not None:
                out.append({"id": c["id"], "name": c.get("name") or str(c["id"])})
        return out

    def faqlists(self):
        r = self.api("GET", "FAQLists")
        if isinstance(r, dict):  # svaret kan vara en lista eller ett objekt med listan i
            r = next((v for v in r.values() if isinstance(v, list)), [])
        out = []
        for f in r or []:
            if not isinstance(f, dict) or f.get("id") is None:
                continue
            path = [f.get(k) for k in ("greatgrandparent_name", "grandparent_name", "group_name")]
            label = f.get("full_name") or " / ".join([str(x) for x in path if x] + [str(f.get("name") or f["id"])])
            out.append({"id": f["id"], "name": f.get("name") or str(f["id"]), "label": label})
        out.sort(key=lambda x: x["label"].lower())
        return out

    def article(self, aid):
        return self.api("GET", f"KBArticle/{int(aid)}", query={"includedetails": "true"})

    def search_articles(self, search="", count=30):
        r = self.api("GET", "KBArticle", query={"search": search, "count": count, "pageinate": "true",
                                                "page_size": count, "page_no": 1})
        if isinstance(r, dict):
            r = r.get("articles") if isinstance(r.get("articles"), list) else \
                next((v for v in r.values() if isinstance(v, list)), [])
        return [{"id": a["id"], "name": a.get("name") or str(a["id"])}
                for a in r or [] if isinstance(a, dict) and a.get("id") is not None]

    def exists(self, aid):
        """Finns artikeln kvar? Halo svarar 404 eller 400 med Record not found när den saknas."""
        try:
            a = self.article(aid)
            return isinstance(a, dict) and bool(a.get("id"))
        except HaloError as e:
            if e.not_found():
                return False
            raise

    def save_articles(self, articles):
        r = self.api("POST", "KBArticle", articles)
        if isinstance(r, list):
            return r
        return [r] if isinstance(r, dict) else []


# =============================================================================
# Mallartikeln och artiklarna
# =============================================================================

def read_template(h, template_id):
    """Läser mallartikeln och sparar de värden som ska kopieras till nya artiklar."""
    try:
        a = h.article(template_id)
    except HaloError as e:
        if e.status == 404:
            raise HaloError(f"Mallartikeln {template_id} finns inte i HaloPSA.",
                            f"The template article {template_id} does not exist in HaloPSA.", 404)
        raise
    if not isinstance(a, dict) or not a.get("id"):
        raise HaloError("Mallartikeln kunde inte läsas.", "The template article could not be read.")
    tpl = {k: a[k] for k in TEMPLATE_KEYS if k in a}
    access = a.get("kbentryclientaccess") or []
    if access:
        tpl["kbentryclientaccess"] = access[:1]
    tpl["name"] = a.get("name") or ""
    tpl["checked"] = dt.date.today().isoformat()
    return tpl


def client_access(tpl, client):
    """Kopierar strukturen i mallens kundåtkomst och byter kunden. Utan mall: None (fältet skickas inte)."""
    sample = (tpl.get("kbentryclientaccess") or [None])[0]
    if not isinstance(sample, dict):
        return None
    entry = copy.deepcopy(sample)
    old_ids = {v for k, v in sample.items() if k.endswith("_id") and k != "id" and isinstance(v, int)}
    for k, v in list(entry.items()):
        if k == "id" or k in ("kb_id", "kbentry_id", "entry_id"):
            entry.pop(k)
        elif k.endswith("_id") and v in old_ids and ("client" in k or "area" in k):
            entry[k] = client["id"]
        elif k.endswith("_name") and ("client" in k or "area" in k):
            entry[k] = client["name"]
    return [entry]


def article_payload(tpl, title, markdown, html, client, tags, review_days=365, aid=None, fmt="rich", faqlist=None):
    a = {k: copy.deepcopy(tpl[k]) for k in TEMPLATE_KEYS if k in tpl}
    a.update({
        "name": title[:250],
        "description": html if fmt == "rich" else markdown,
        "description_html": html,
        "tag_string": tags,
        "inactive": False,
        "next_review_date": (dt.date.today() + dt.timedelta(days=review_days)).isoformat() + "T00:00:00",
    })
    if fmt == "markdown":
        a["description_markdown"] = markdown
    if faqlist:
        # Vald mapp ersätter mallens. Listan refereras med id, som andra objekt i Halo API.
        a["faqlists"] = [{"id": int(faqlist["id"]), "name": faqlist.get("name") or ""}]
    if client:
        access = client_access(tpl, client)
        if access is not None:
            a["kbentryclientaccess"] = access
            a["showforall"] = False
    if aid:
        a["id"] = int(aid)
    return a
