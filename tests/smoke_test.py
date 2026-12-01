#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Röktest för Atlas Server: modellen, Word, Excel, kommandoraden och webben med exempelfilerna.

    python tests/smoke_test.py
"""
import io
import json
import os
import re
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.dom import minidom

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
DATA = ROOT / "tests" / "data"
TMP = Path(tempfile.mkdtemp(prefix="atlas-server-test-"))
os.environ["ATLAS_SERVER_DATA"] = str(TMP / "data")
os.environ.pop("APP_PASSWORD", None)

import server_docx  # noqa: E402
import server_model as m  # noqa: E402
import server_xlsx  # noqa: E402

FILES = sorted(DATA.glob("*.json"))
fails = []


def check(cond, what):
    print(("ok   " if cond else "FEL  ") + what)
    if not cond:
        fails.append(what)


def docx_ok(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for n in z.namelist():
            if n.endswith(".xml") or n.endswith(".rels"):
                minidom.parseString(z.read(n))
        return z.read("word/document.xml").decode("utf-8")


# --- Modellen ------------------------------------------------------------------
check(len(FILES) == 3, "tre exempelfiler finns")
servers = {s["name"]: s for s in (m.build_server(m.load_raw(f), "sv") for f in FILES)}
dc, fs, app = servers["DC01"], servers["FS01"], servers["APP01"]
check(dc["is_dc"] and dc["release"] == "2025" and dc["install_type"] == "Server Core", "DC01 tolkas som DC, 2025, Core")
check(dc["roles_added"] == ["Active Directory Domain Services", "DNS Server"], "tillagda roller på DC01")
check("File Server" in fs["roles_added"], "rolltjänst under standardroll räknas som tillagd")
check(app["ipv4"] == ["10.10.10.31/24", "10.10.20.31/24"], "IP-adresser med prefix")
classes = {x["name"]: x["class"] for x in app["services"]}
check(classes["MSSQLSERVER"] == "microsoft" and classes["ExempelAffar"] == "thirdparty", "klassning av tillagda tjänster")
check(classes["W3SVC"] == "windows" and classes["edgeupdate"] == "windows" and classes["WinDefend"] == "windows",
      "Windows, Edge och Defender räknas som standard")
check(classes["CDPUserSvc_4a1b2"] == "windows", "användartjänster räknas som standard")
hid = m.build_server(m.load_raw(DATA / "atlasserver_FS01_20261126-101400.json"), "sv", hidden=["VMTools"])
check("VMTools" not in [x["name"] for x in hid["services_extra"]], "dolda tjänster tas bort ur tilläggen")
obs = m.observations(fs, "sv")
check(any("SMB 1.0" in o["text"] for o in obs), "SMB 1.0 ger en iakttagelse")
try:
    m.load_raw(b'{"_meta": {"tool": "Annat"}}')
    check(False, "fel verktyg avvisas")
except m.FormatError:
    check(True, "fel verktyg avvisas")
bom = b"\xef\xbb\xbf" + FILES[0].read_bytes()
check(m.server_name(m.load_raw(bom)) == "APP01", "UTF-8 med BOM läses")
check(m.server_name(m.load_raw(FILES[0].read_text(encoding="utf-8").encode("utf-16"))) == "APP01", "UTF-16 läses")

# --- Word och Excel ------------------------------------------------------------
for lang in m.LANGS:
    ss = [m.build_server(m.load_raw(f), lang) for f in FILES]
    info = server_docx.default_info(lang, customer="Exempel AB", system="Produktion")
    xml = docx_ok(server_docx.to_docx(server_docx.build_doc(ss, lang, info)))
    check("DC01" in xml and "Exempel Affärssystem" in xml, f"Word ({lang}) är giltig XML och har innehållet")
    check(("Tjänster utöver Windows standard" if lang == "sv" else "Services beyond the Windows defaults") in xml,
          f"Word ({lang}) har rätt språk")
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(server_xlsx.to_xlsx(ss, lang)))
    check(len(wb.sheetnames) == 10 and wb.worksheets[0].max_row == 4, f"Excel ({lang}) har tio flikar och tre servrar")

# --- Kommandoraden -------------------------------------------------------------
import atlas_server_cli  # noqa: E402
cwd = os.getcwd()
os.chdir(TMP)
atlas_server_cli.main(["build", str(DATA), "--customer", "Exempel AB", "--out", "cli", "--keepass", "--markdown"])
os.chdir(cwd)
check(all((TMP / f).is_file() for f in ("cli.docx", "cli.xlsx", "cli_keepass.xml", "cli_markdown.zip")),
      "kommandoraden skriver Word, Excel, KeePass och Markdown")

# --- Webben --------------------------------------------------------------------
import app as web  # noqa: E402

c = web.app.test_client()
H = {"X-Atlas-Server": "1", "X-Lang": "sv"}
check(c.get("/api/envs").status_code == 401, "API kräver inloggning")
check(c.post("/api/envs", json={"name": "x"}).status_code == 403, "POST utan huvudet nekas")
r = c.post("/api/login", json={"user": "admin", "password": "admin"}, headers=H)
check(r.status_code == 200 and r.get_json()["must_change"], "inloggning med standardlösenordet kräver byte")
check(c.get("/api/envs").status_code == 403, "inget fungerar före byte av lösenord")
r = c.post("/api/password", json={"current": "admin", "new": "Hemligt-123", "confirm": "Hemligt-123"}, headers=H)
check(r.status_code == 200, "lösenordet byts")
r = c.post("/api/envs", json={"name": "Produktion", "customer": "Exempel AB"}, headers=H)
eid = r.get_json()["id"]
check(r.status_code == 201 and eid == "exempel-ab-produktion", "miljön skapas")

buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    for f in FILES[1:]:
        z.write(f, f"output/{f.name}")
r = c.post(f"/api/envs/{eid}/import", headers=H, content_type="multipart/form-data", data={"files": [
    (io.BytesIO(FILES[0].read_bytes()), FILES[0].name), (io.BytesIO(buf.getvalue()), "output.zip"),
    (io.BytesIO(b"inte json"), "trasig.json")]})
res = r.get_json()
check(res["imported"] == 3 and res["failed"] == 1, "import av JSON, zip och en trasig fil")
old = json.loads(FILES[0].read_text(encoding="utf-8"))
old["_meta"]["collected_utc"] = "2020-01-01T00:00:00Z"
r = c.post(f"/api/envs/{eid}/import", headers=H, content_type="multipart/form-data",
           data={"files": [(io.BytesIO(json.dumps(old).encode()), "gammal.json")]})
check(r.get_json()["failed"] == 1, "äldre insamling ersätter inte en nyare")

env = c.get(f"/api/envs/{eid}").get_json()
check([s["name"] for s in env["servers"]] == ["APP01", "DC01", "FS01"], "miljön visar tre servrar")
r = c.put(f"/api/envs/{eid}/servers/dc01/note", json={"description": "Domänkontrollant", "owner": "IT"}, headers=H)
check(r.status_code == 200, "beskrivning sparas")
s = c.get(f"/api/envs/{eid}/servers/DC01").get_json()
check(s["description"] == "Domänkontrollant" and s["owner"] == "IT", "beskrivningen följer med servern")
check(c.get(f"/api/envs/{eid}/servers/..%2Fenv").status_code == 404, "ogiltigt servernamn ger 404")
r = c.put(f"/api/envs/{eid}", json={"version": "1.1", "hide_services": "VMTools\nSentinelAgent",
                                    "classification": "confidential"}, headers=H)
check(r.status_code == 200, "miljöns inställningar sparas")
png = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")
r = c.put(f"/api/envs/{eid}/logo", headers=H, content_type="multipart/form-data",
          data={"file": (io.BytesIO(png), "logo.png")})
check(r.status_code == 200, "kundens logotyp sparas")
c.put("/api/settings", json={"partner": {"company": "Partner AB", "consultant": "Anna"}}, headers=H)

r = c.get(f"/api/envs/{eid}/export/docx?lang=sv")
check(r.status_code == 200 and "serverdokumentation.docx" in r.headers["Content-Disposition"], "Word laddas ner")
xml = docx_ok(r.data)
check("Konfidentiell" in xml and "Partner AB" in xml and "Domänkontrollant" in xml and "VMTools" not in xml,
      "Word har klassning, partner, beskrivning och respekterar dolda tjänster")
with zipfile.ZipFile(io.BytesIO(r.data)) as z:
    check("word/media/customer.png" in z.namelist(), "logotypen finns i Word")
r = c.get(f"/api/envs/{eid}/export/xlsx?lang=en")
check(r.status_code == 200 and r.data[:2] == b"PK", "Excel laddas ner")
r = c.get(f"/api/envs/{eid}/export/keepass?lang=sv")
check(r.status_code == 200 and "_keepass.xml" in r.headers["Content-Disposition"], "KeePass XML laddas ner")
kp = minidom.parseString(r.data)
entries = kp.getElementsByTagName("Entry")
vals = {}
for e in entries:
    d = {x.getElementsByTagName("Key")[0].firstChild.data: (x.getElementsByTagName("Value")[0].firstChild or
         type("n", (), {"data": ""})).data for x in e.getElementsByTagName("String")}
    d["icon"] = e.getElementsByTagName("IconID")[0].firstChild.data
    vals[d["Title"].split(":")[0]] = d
check(len(entries) == 3 and kp.getElementsByTagName("Group")[0].getElementsByTagName("Name")[0].firstChild.data
      == "Exempel AB, Produktion", "KeePass har en grupp per miljö och en post per server")
check(vals["DC01"]["Title"] == "DC01: dc01.exempel.local Domänkontrollant" and vals["DC01"]["URL"] == "10.10.10.10"
      and vals["DC01"]["icon"] == "3", "KeePass titel, URL och ikon")
check("Active Directory Domain Services" in vals["DC01"]["Notes"] and "Sentinel" not in vals["DC01"]["Notes"],
      "KeePass anteckningar har roller och respekterar dolda tjänster")
check("Web Server (IIS)" in vals["APP01"]["Title"], "utan beskrivning blir rollerna titel")
r2 = c.get(f"/api/envs/{eid}/export/keepass?lang=sv")
check(minidom.parseString(r2.data).getElementsByTagName("UUID")[1].firstChild.data
      == kp.getElementsByTagName("UUID")[1].firstChild.data, "samma UUID vid ny export, så KeePass uppdaterar posten")
r = c.get(f"/api/envs/{eid}/export/markdown?lang=sv")
check(r.status_code == 200 and "_markdown.zip" in r.headers["Content-Disposition"], "Markdown laddas ner")
with zipfile.ZipFile(io.BytesIO(r.data)) as z:
    names = sorted(z.namelist())
    check(names == ["Exempel-AB_serverdokumentation.md", "artiklar/00_Oversikt.md", "artiklar/APP01.md",
                    "artiklar/DC01.md", "artiklar/FS01.md"], "Markdown har hela dokumentet, översikt och en artikel per server")
    dc_md = z.read("artiklar/DC01.md").decode("utf-8")
    full = z.read("Exempel-AB_serverdokumentation.md").decode("utf-8")
    ov = z.read("artiklar/00_Oversikt.md").decode("utf-8")
check(dc_md.startswith("# DC01\n") and "## Nätverk och DNS" in dc_md and "| 10.10.10.10/24" in dc_md
      and "Active Directory Domain Services" in dc_md and "SentinelAgent" not in dc_md,
      "serverartikeln har rubrik, nätverk, roller och respekterar dolda tjänster")
check(full.count("\n# ") == 0 and full.startswith("# Serverdokumentation: Exempel AB") and "## Bilaga" in full,
      "hela dokumentet har en enda rubrik på nivå 1")
check(ov.startswith("# Serveröversikt: Exempel AB, Produktion") and "## Översikt" in ov and "\n## Servrar\n" not in ov
      and "\n### Servrar\n" in ov, "översiktsartikeln slutar före serveravsnitten")
lines = [ln for ln in dc_md.splitlines() if ln.startswith("|")]
check(all(ln.count("|") - ln.count("\\|") == lines[0].count("|") for ln in lines[:2]), "tabellerna är hela")
# --- HaloPSA mot simulatorn ---------------------------------------------------
from mock_halo import MockHalo, CLIENT_ID, SECRET  # noqa: E402
mh = MockHalo().start()
r = c.get(f"/api/envs/{eid}/halo")
check(r.status_code == 200 and not r.get_json()["settings"]["configured"], "HaloPSA är inte inställt från början")
check(c.get("/api/halo/clients?search=ex").status_code in (400, 502), "kundsök utan inställningar ger fel")
r = c.put("/api/halo/settings", json={"url": mh.url, "client_id": CLIENT_ID, "client_secret": "fel", "test": True},
          headers=H)
check("test_error" in r.get_json() and "fel" not in json.dumps(r.get_json()).replace("test_error", ""),
      "fel hemlighet ger ett tydligt fel utan att hemligheten visas")
r = c.put("/api/halo/settings", json={"client_secret": SECRET, "template_id": "900", "test": True}, headers=H)
pub = r.get_json()
check(pub.get("test_ok") and pub["has_secret"] and "client_secret" not in pub and SECRET not in json.dumps(pub),
      "rätt hemlighet fungerar och skickas aldrig till webbläsaren")
check(pub["template"]["name"] == "Mall för Atlas Server" and pub["template"]["has_client_access"], "mallartikeln läses in")
check(oct((TMP / "data" / "halo.json").stat().st_mode)[-3:] == "600", "halo.json är bara läsbar för appen")
r = c.get("/api/halo/clients?search=exempel")
check([x["name"] for x in r.get_json()["clients"]] == ["Exempel AB", "Exempel Bygg AB"], "kundsök i HaloPSA")
st = c.get(f"/api/envs/{eid}/halo").get_json()
check([g["key"] for g in st["groups"]] == ["g1"] and st["groups"][0]["title"] == "Servrar: Exempel AB, Produktion"
      and {x["group"] for x in st["servers"]} == {"g1"}, "från början en artikel med alla servrar")
CL = {"id": 12, "name": "Exempel AB"}
r = c.post(f"/api/envs/{eid}/halo/publish?lang=sv", headers=H, json={
    "client": CL, "groups": st["groups"], "assign": {x["name"]: "g1" for x in st["servers"]}, "publish": ["g1"]})
res = r.get_json()["results"]
check(r.status_code == 200 and len(res) == 1 and res[0]["ok"] and res[0]["servers"] == ["APP01", "DC01", "FS01"],
      "en sammanslagen artikel med alla tre servrar")
post = mh.posts[-1]
html_ = post["description"]
check(post["name"] == "Servrar: Exempel AB, Produktion" and html_.startswith("<h1>Översikt</h1>")
      and html_ == post["description_html"] and "description_markdown" not in post
      and all(f"<h1>{n}</h1>" in html_ for n in ("APP01", "DC01", "FS01")) and "<h2>Nätverk och DNS</h2>" in html_
      and 'border="1"' in html_ and "<script" not in html_
      and all("color:#1f2933" in x for x in re.findall(r'<t[dh] style="[^"]*background[^"]*"', html_)), "rich-artikel i HTML med översikt och ett avsnitt per server")
check(post["editor_type"] == 2 and post["teams"] == [{"id": 3, "name": "Servicedesk"}]
      and post["faqlists"] == [{"id": 7, "name": "Servrar"}], "editor, team och FAQ-lista kopieras från mallen")
check(post["kbentryclientaccess"] == [{"area_id": 12, "area_name": "Exempel AB"}] and post["showforall"] is False,
      "kundåtkomsten byts till vald kund")
check("Atlas Server" in post["tag_string"] and post["next_review_date"] > "2027", "taggar och granskningsdatum")
first_id = res[0]["id"]
r = c.get("/api/halo/faqlists")
check([f["label"] for f in r.get_json()["faqlists"]] == ["Exempel AB", "Exempel AB / Användare", "Exempel AB / Intern",
                                                          "Servrar"], "mapparna i kunskapsbasen listas med sökväg")
groups = [{"key": "g1", "title": "Domänkontrollanter", "faqlist": {"id": 21, "name": "Intern"}},
          {"key": "g2", "title": "Applikationsservrar"}]
assign = {"DC01": "g1", "APP01": "g2", "FS01": ""}
r = c.put(f"/api/envs/{eid}/halo", headers=H, json={"client": CL, "groups": groups, "assign": assign})
st = r.get_json()
check(r.status_code == 200 and {x["name"]: x["group"] for x in st["servers"]} == assign
      and st["groups"][0].get("article_id") == first_id, "grupperingen sparas och behåller artikelns id")
r = c.post(f"/api/envs/{eid}/halo/publish?lang=sv", headers=H,
           json={"client": CL, "groups": groups, "assign": assign, "publish": ["g1", "g2"]})
res2 = {x["key"]: x for x in r.get_json()["results"]}
check(res2["g1"]["updated"] and res2["g1"]["id"] == first_id and res2["g1"]["servers"] == ["DC01"]
      and not res2["g2"]["updated"] and res2["g2"]["servers"] == ["APP01"], "första artikeln uppdateras, den andra skapas")
check("FS01" not in json.dumps([p["description_html"] for p in mh.posts[-2:]]), "server som inte publiceras kommer inte med")
by_name = {p["name"]: p for p in mh.posts[-2:]}
check(by_name["Domänkontrollanter"]["faqlists"] == [{"id": 21, "name": "Intern"}]
      and by_name["Applikationsservrar"]["faqlists"] == [{"id": 7, "name": "Servrar"}],
      "vald mapp används, annars mallens")
check(c.get(f"/api/envs/{eid}/halo").get_json()["groups"][0]["faqlist"] == {"id": 21, "name": "Intern"},
      "vald mapp sparas med artikeln")
r = c.get("/api/halo/articles?search=mall")
check([a["id"] for a in r.get_json()["articles"]] == [900, 901], "mallartiklar kan sökas fram")
r = c.post(f"/api/envs/{eid}/halo/publish?lang=sv", headers=H, json={
    "client": CL, "template": {"id": 901, "name": "Mall rich text"}, "groups": groups, "assign": assign,
    "publish": ["g2"]})
check(r.get_json()["results"][0]["ok"] and mh.posts[-1]["editor_type"] == 0
      and mh.posts[-1]["faqlists"] == [{"id": 22, "name": "Användare"}], "mall vald i miljön används vid publicering")
check(c.get(f"/api/envs/{eid}/halo").get_json()["template"] == {"id": 901, "name": "Mall rich text"},
      "vald mall sparas per miljö")
c.put(f"/api/envs/{eid}/halo", headers=H, json={"template": None, "groups": groups, "assign": assign})
r = c.put("/api/halo/settings", json={"format": "markdown"}, headers=H)
check(r.get_json()["format"] == "markdown", "formatet kan bytas till Markdown")
c.post(f"/api/envs/{eid}/halo/publish?lang=sv", headers=H,
       json={"client": CL, "groups": groups, "assign": assign, "publish": ["g1"]})
md = mh.posts[-1]["description_markdown"]
check(md.startswith("# Översikt") and "\n# DC01\n" in md and "\n## Nätverk och DNS\n" in md
      and mh.posts[-1]["description"] == md, "Markdown-artikel när formatet är Markdown")
c.put("/api/halo/settings", json={"format": "rich"}, headers=H)
del mh.articles[first_id]
r = c.post(f"/api/envs/{eid}/halo/publish?lang=sv", headers=H,
           json={"client": CL, "groups": groups, "assign": assign, "publish": ["g1"]})
x = r.get_json()["results"][0]
check(x["ok"] and x["id"] != first_id and "skapades på nytt" in x["note"],
      "borttagen artikel i HaloPSA (Record not found) skapas på nytt")
bad = [dict(groups[0], faqlist={"id": 999, "name": "Borttagen mapp"}), groups[1]]
r = c.post(f"/api/envs/{eid}/halo/publish?lang=sv", headers=H,
           json={"client": CL, "groups": bad, "assign": assign, "publish": ["g1"]})
x = r.get_json()["results"][0]
check(x["ok"] and "Borttagen mapp" in x["note"] and "Record not found" in x["note"]
      and mh.posts[-1]["faqlists"] == [{"id": 7, "name": "Servrar"}], "mapp som inte godtas ger mallens mapp och en förklaring")
r = c.put(f"/api/envs/{eid}/halo", headers=H, json={"client": CL, "groups": [], "assign": {}})
check(r.status_code == 400, "minst en artikel krävs")
r = c.post(f"/api/envs/{eid}/halo/publish", headers=H,
           json={"client": CL, "groups": groups, "assign": {"DC01": "", "APP01": "", "FS01": ""}, "publish": ["g1"]})
check(r.status_code == 400, "artikel utan servrar publiceras inte")
check(mh.token_calls == 2, "token återanvänds i stället för att hämtas vid varje anrop")
mh.stop()

r = c.get(f"/api/envs/{eid}/export/zip")
with zipfile.ZipFile(io.BytesIO(r.data)) as z:
    check(len(z.namelist()) == 3, "zip med insamlade filer")
r = c.get("/api/collector")
with zipfile.ZipFile(io.BytesIO(r.data)) as z:
    names = z.namelist()
    check(any(n.endswith("Collect-AtlasServer.ps1") for n in names) and any(n.endswith(".cmd") for n in names),
          "insamlaren kan hämtas från webben")
check(c.delete(f"/api/envs/{eid}/servers/FS01", headers=H).status_code == 200, "server tas bort")
check(len(c.get(f"/api/envs/{eid}").get_json()["servers"]) == 2, "två servrar kvar")
check(c.delete(f"/api/envs/{eid}", headers=H).status_code == 200, "miljön tas bort")

# --- Insamlaren ----------------------------------------------------------------
ps1 = (ROOT / "collector" / "Collect-AtlasServer.ps1").read_bytes()
check(ps1[:3] == b"\xef\xbb\xbf", "PowerShell-skriptet har BOM, så att å, ä och ö visas rätt i Windows PowerShell 5.1")
text = ps1.decode("utf-8-sig")
check("Win32_Product" not in text.replace("inte Win32_Product", "").replace("anropar inte Win32_Product", ""),
      "insamlaren anropar inte Win32_Product")
for bad in ("Set-", "Remove-", "Install-", "Enable-", "Disable-", "Stop-Service", "Start-Service", "Restart-"):
    lines = [ln for ln in text.splitlines() if bad in ln and not ln.strip().startswith("#")
             and "Enable-PSRemoting" not in ln and "Set-StrictMode" not in ln
             and "Remove-TypeData" not in ln]
    check(not lines, f"insamlaren innehåller inte {bad}")

print()
if fails:
    print(f"{len(fails)} fel.")
    sys.exit(1)
print("Alla test gick igenom.")
