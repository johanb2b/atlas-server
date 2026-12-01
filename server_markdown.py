#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Markdown från Atlas Server, till exempel för kunskapsbasen i HaloPSA.

Samma innehåll som Word-dokumentet, byggt från samma block (server_docx.build_doc och
server_section). Exporten är en zip med:

    <kund>_serverdokumentation.md   hela dokumentet i en fil
    artiklar/00_Oversikt.md          inledning, översikt och iakttagelser, en egen artikel
    artiklar/<SERVER>.md             en artikel per server, med servernamnet som rubrik

Varje artikel börjar med en rubrik på nivå 1, vilket de flesta kunskapsbaser använder som
artikelns titel. Tabeller skrivs som GitHub-tabeller (pipe tables).
"""
from __future__ import annotations

import io
import re
import zipfile

import server_docx as D
import server_model as m


def cell(v):
    s = "" if v is None else str(v)
    s = s.replace("\u00a0\u00a0\u00a0", "\u00a0\u00a0")  # indrag för rolltjänster
    s = s.replace("|", "\\|").replace("\r", "").replace("\n", "<br>")
    return s.strip() or " "


def text(v):
    # Rader som börjar med # eller - tolkas annars som rubrik eller lista.
    return re.sub(r"^([#>-])", r"\\\1", str(v or ""), flags=re.M)


def md_table(cols, rows):
    out = ["| " + " | ".join(cell(c) for c in cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    out += ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def render(blocks, lang, shift=0):
    """Block från Doc till Markdown. shift höjer rubriknivån, så att en artikel kan börja på nivå 1."""
    t = lambda sv, en: m.tr(lang, sv, en)  # noqa: E731
    out = []
    for b in blocks:
        k = b["t"]
        if k in ("h1", "h2", "h3"):
            level = max(1, int(k[1]) + shift)
            out.append("#" * level + " " + b["text"])
        elif k == "p":
            out.append(f"*{text(b['text'])}*" if b.get("cls") == "note" else text(b["text"]))
        elif k == "kv":
            if b["pairs"]:
                out.append(md_table([t("Uppgift", "Item"), t("Värde", "Value")], b["pairs"]))
        elif k == "table":
            out.append(md_table(b["cols"], b["rows"]) if b["rows"] else f"*{b['empty']}*")
        # toc och pagebreak har ingen motsvarighet i Markdown
    return "\n\n".join(out) + "\n"


def header(info, lang):
    t = lambda sv, en: m.tr(lang, sv, en)  # noqa: E731
    rows = [(k, v) for k, v in D.control_rows(D.Doc(lang, info))]
    return md_table([t("Uppgift", "Item"), t("Värde", "Value")], rows)


def full_document(servers, lang, info, **kw):
    d = D.build_doc(servers, lang, info, **kw)
    title = f"# {info['title']}" + (f": {info['customer']}" if info.get("customer") else "")
    return f"{title}\n\n{header(info, lang)}\n\n" + render(d.blocks, lang, shift=1)


def overview_article(servers, lang, info, **kw):
    """Allt före avsnittet Servrar: inledning, översikt och iakttagelser."""
    d = D.build_doc(servers, lang, info, **kw)
    blocks = []
    for b in d.blocks:
        if b["t"] == "pagebreak":
            break
        blocks.append(b)
    name = ", ".join(x for x in (info.get("customer"), info.get("system")) if x)
    title = m.tr(lang, "Serveröversikt", "Server overview") + (f": {name}" if name else "")
    return f"# {title}\n\n" + render(blocks, lang, shift=1)


def server_article(s, lang, info, show_software=True, show_all_features=True):
    d = D.Doc(lang, info)
    D.server_section(d, s, show_software, show_all_features, top=1)
    t = d.t
    where = ", ".join(x for x in (info.get("customer"), info.get("system")) if x)
    foot = t(f"Insamlat {s['meta']['collected']} med {D.PRODUCT}", f"Collected {s['meta']['collected']} with {D.PRODUCT}")
    foot += f". {t('Miljö', 'Environment')}: {where}." if where else "."
    return render(d.blocks, lang) + f"\n*{foot}*\n"


def safe(name):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "server"


def to_markdown_zip(servers, lang="sv", info=None, show_software=True, show_all_features=True):
    info = info or D.default_info(lang)
    kw = {"show_software": show_software, "show_all_features": show_all_features}
    servers = m.sort_servers(servers)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(D.file_name(info.get("customer") or info.get("system"), "md", lang),
                   full_document(servers, lang, info, **kw))
        z.writestr(f"{m.tr(lang, 'artiklar', 'articles')}/00_{m.tr(lang, 'Oversikt', 'Overview')}.md",
                   overview_article(servers, lang, info, **kw))
        for s in servers:
            z.writestr(f"{m.tr(lang, 'artiklar', 'articles')}/{safe(s['name'])}.md",
                       server_article(s, lang, info, **kw))
    return buf.getvalue()


# =============================================================================
# HTML, för HaloPSA (skickas tillsammans med Markdown, så att artikeln ser rätt ut
# oavsett vilken editor artikeln har)
# =============================================================================

def _h(v):
    from html import escape
    return escape("" if v is None else str(v)).replace("\n", "<br>")


TD = "border:1px solid #d0d7de;padding:4px 8px;vertical-align:top;text-align:left"


def html_table(cols, rows, head=True, kv=False):
    out = ['<table border="1" cellpadding="4" cellspacing="0" style="border-collapse:collapse;margin:0 0 12px 0">']
    if head:
        out.append("<thead><tr>" + "".join(f'<th style="{TD};background:#eef2f5;color:#1f2933">{_h(c)}</th>' for c in cols)
                   + "</tr></thead>")
    out.append("<tbody>")
    for r in rows:
        cells = []
        for i, v in enumerate(r):
            if kv and i == 0:
                cells.append(f'<td style="{TD};background:#f6f8fa;color:#1f2933;font-weight:bold;white-space:nowrap">{_h(v)}</td>')
            else:
                cells.append(f'<td style="{TD}">{_h(v)}</td>')
        out.append("<tr>" + "".join(cells) + "</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def render_html(blocks, lang, shift=0):
    out = []
    for b in blocks:
        k = b["t"]
        if k in ("h1", "h2", "h3"):
            level = min(6, max(1, int(k[1]) + shift))
            out.append(f"<h{level}>{_h(b['text'])}</h{level}>")
        elif k == "p":
            out.append(f"<p><em>{_h(b['text'])}</em></p>" if b.get("cls") == "note" else f"<p>{_h(b['text'])}</p>")
        elif k == "kv":
            if b["pairs"]:
                out.append(html_table(["", ""], b["pairs"], head=False, kv=True))
        elif k == "table":
            out.append(html_table(b["cols"], b["rows"]) if b["rows"] else f"<p><em>{_h(b['empty'])}</em></p>")
    return "\n".join(out)


def server_article_blocks(s, lang, info, show_software=True, show_all_features=True):
    """Blocken för en serverartikel utan rubriken med servernamnet, eftersom HaloPSA har titeln i ett eget fält."""
    d = D.Doc(lang, info)
    D.server_section(d, s, show_software, show_all_features, top=1)
    blocks = [b for b in d.blocks if not (b["t"] == "h1" and b["text"] == s["name"])]
    t = d.t
    where = ", ".join(x for x in (info.get("customer"), info.get("system")) if x)
    foot = t(f"Insamlat {s['meta']['collected']} med {D.PRODUCT}", f"Collected {s['meta']['collected']} with {D.PRODUCT}")
    foot += f". {t('Miljö', 'Environment')}: {where}." if where else "."
    blocks.append({"t": "p", "text": foot, "cls": "note"})
    return blocks


def overview_article_blocks(servers, lang, info, **kw):
    d = D.build_doc(servers, lang, info, **kw)
    blocks = []
    for b in d.blocks:
        if b["t"] == "pagebreak":
            break
        if b["t"] != "toc":
            blocks.append(b)
    return blocks


def group_article_blocks(servers, lang, info, show_software=True, show_all_features=True):
    """En artikel för en grupp servrar: översikt med serverlista och iakttagelser, sedan varje server."""
    d = D.Doc(lang, info)
    t = d.t
    servers = m.sort_servers(servers)
    d.h1(t("Översikt", "Overview"))
    d.table([t("Server", "Server"), t("IP-adress", "IP address"), "Windows", t("Roller", "Roles"),
             t("Beskrivning", "Description")],
            [[s["name"], D.join(i.split("/")[0] for i in s["ipv4"]),
              f"{s['windows']} ({s['build']})" if s["build"] else s["windows"],
              D.join(s["roles_added"]) or t("Inga tillagda", "None added"), s["description"] or s["os_description"]]
             for s in servers])
    obs = [o for s in servers for o in m.observations(s, lang)]
    if obs:
        order = {"crit": 0, "warn": 1, "info": 2}
        obs.sort(key=lambda o: (order[o["level"]], o["server"]))
        d.h2(t("Iakttagelser", "Observations"))
        d.table([t("Server", "Server"), t("Nivå", "Level"), t("Iakttagelse", "Observation")],
                [[o["server"], t(*D.LEVELS[o["level"]][:2]), o["text"]] for o in obs])
    for s in servers:
        D.server_section(d, s, show_software, show_all_features, top=1)
    collected = sorted(s["meta"]["collected"][:10] for s in servers if s["meta"]["collected"])
    where = ", ".join(x for x in (info.get("customer"), info.get("system")) if x)
    period = ""
    if collected:
        period = collected[0] if collected[0] == collected[-1] else f"{collected[0]} {t('till', 'to')} {collected[-1]}"
    foot = t(f"Insamlat {period} med {D.PRODUCT}", f"Collected {period} with {D.PRODUCT}")
    foot += f". {t('Miljö', 'Environment')}: {where}." if where else "."
    d.p(foot, cls="note")
    return d.blocks
