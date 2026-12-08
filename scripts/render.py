#!/usr/bin/env python3
"""iaahoy render engine (v5).

Reproduces the canonical site structure (masthead / paper / aside / colophon —
the class scheme templates/style.css was written for) from an edition JSON,
inlining the CSS so every page is a self-contained file. Features:
  * a podcast block at the top ("IA·A·Hoy Hablada: un resumen pensado para oírse")
  * a Creative-Commons BY-SA 4.0 license line at the bottom
  * the fineprint carries the generating model name (read from the JSON colophon)
  * a section menu in the masthead (anchor links to each section of the day)

CLI (used by publish.py):
  render.py --json <edition.json> --css <style.css> --out <page.html> \
            [--podcast <relative-url-to-podcast.mp3>]
  render.py --editions <editions/index.json> --css <style.css> --out <editions/index.html>
            [--podcast <relative-url-to-podcast.mp3>]

The podcast URL is relative: "podcast.mp3" on the root page, "../podcast.mp3"
on edition permalinks / the archive (a GitHub project site cannot use root-absolute paths).
"""
import argparse
import html
import json
import os
import re
from pathlib import Path

import unicodedata

CC_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
DATE_JSON_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")
CC_NAME = "Creative Commons Atribución-CompartirIgual Internacional 4.0"


def _slug(s):
    """URL anchor slug from a (Spanish) section title:
    'Agentes libres' -> 'agentes-libres', 'Papers e investigación' -> 'papers-e-investigacion'."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s


def esc(s):
    return html.escape(str(s), quote=True)


# Two-pass Spanish convention: pass 1 writes pure Spanish (everything
# reasonably translated), pass 2 marks only the terms that STAY in English
# with *asterisks*. On the web those markers render as <em>term</em> (italic,
# styled as a foreign term) instead of literal asterisks. The podcast script
# keeps the raw asterisks — they are the TTS cue to read a term in English.
_EM_RE = re.compile(r"(\*[^*\n]+\*)")


def esc_em(s):
    """HTML-escape a string, converting *term* markers to <em>term</em>.

    Used for note/lead titles, summaries, body paragraphs and the human-readable
    aside text (trending desc/meta, papers titles, community src/title/note),
    which carry the two-pass English-term markers. An unpaired lone '*' never
    matches, so plain text with a single asterisk passes through escaped and
    untouched.
    """
    out = []
    for p in _EM_RE.split(str(s)):
        if len(p) >= 2 and p.startswith("*") and p.endswith("*"):
            out.append("<em>%s</em>" % html.escape(p[1:-1], quote=True))
        else:
            out.append(html.escape(p, quote=True))
    return "".join(out)


def render_chips(links, tags, source):
    out = []
    for lk in links or []:
        out.append('<a class="chip link" href="%s" rel="noopener">%s</a>' % (esc(lk["url"]), esc(lk["label"])))
    for t in tags or []:
        out.append('<span class="chip">%s</span>' % esc(t))
    if source:
        out.append('<span class="chip src">vía %s</span>' % esc(source))
    if not out:
        return ""
    return '<div class="chips">' + "".join(out) + "</div>"


def render_lead(lead, base):
    if not lead:
        return ""
    title = esc_em(lead.get("title", ""))
    url = esc((lead.get("links") or [{}])[0].get("url", "#"))
    body = "".join("<p%s>%s</p>" % (' class="dropcap"' if i == 0 else "", esc_em(p)) for i, p in enumerate(lead.get("body", [])))
    h = '<div class="featured">'
    h += '<p class="kicker">%s</p>' % esc(lead.get("kicker", "Portada"))
    h += '<h2><a href="%s" style="color:inherit;text-decoration:none" rel="noopener">%s</a></h2>' % (url, title)
    h += '<p class="lead">%s</p>' % esc_em(lead.get("summary", ""))
    ill = lead.get("illustration") or {}
    if ill.get("file"):
        # Lead illustration (v2.23.0, user rule 2026-10-26): a photorealistic
        # image (moss-image-news-illustration skill) BETWEEN the summary
        # (entradilla) and the first body paragraph. Relative path depends on
        # the page location: site root -> assets/<file>, permlink ->
        # ../assets/<file>.
        pfx = "../assets/" if base == "editions" else "assets/"
        h += '<figure class="lead-illo"><img src="%s" alt="%s" loading="lazy"%s></figure>' % (
            esc(pfx + ill["file"]),
            esc(ill.get("alt") or ill.get("title", "")),
            ('><figcaption>%s</figcaption>' % esc(ill["caption"])) if ill.get("caption") else "")
    h += '<div class="fbody">%s</div>' % body
    h += render_chips(lead.get("links"), lead.get("tags"), lead.get("source"))
    h += "</div>"
    return h


def render_note(note):
    links = note.get("links") or []
    url = links[0]["url"] if links else "#"
    spec = '<p class="spec">%s</p>' % esc(note.get("spec", "")) if note.get("spec") else ""
    # Two-pass layout: a single-paragraph `summary` (the recap) renders first,
    # then the `body` list of flowing paragraphs. When there is no `body` the
    # summary stands alone as the note body (backward-compatible). The
    # *asterisks* marking English terms become <em> via esc_em.
    summary = note.get("summary")
    body_paras = note.get("body")
    if body_paras:
        resumen = '<p class="resumen">%s</p>' % esc_em(summary) if summary else ""
        body = "".join("<p>%s</p>" % esc_em(p) for p in body_paras)
    else:
        resumen = ""
        body = '<p>%s</p>' % esc_em(summary) if summary else ""
    h = '<article class="note">'
    h += '<h4><a href="%s" rel="noopener">%s</a></h4>' % (esc(url), esc_em(note.get("title", "")))
    h += spec + resumen + body
    h += render_chips(links, note.get("tags"), note.get("source"))
    h += "</article>"
    return h


def render_section(sec):
    notes = "".join(render_note(n) for n in sec.get("notes", []))
    blurb = '<p class="sec-blurb">%s</p>' % esc(sec.get("blurb", "")) if sec.get("blurb") else ""
    h = '<section class="block" id="%s">' % esc(sec.get("id") or _slug(sec.get("title", "")))
    h += '<div class="sec-head"><span class="icon">%s</span><h3>%s</h3><span class="rule"></span></div>' % (esc(sec.get("icon", "")), esc(sec.get("title", "")))
    h += blurb + notes + "</section>"
    return h


def render_trending(trending):
    if not trending:
        return ""
    items = "".join(
        '<div class="repo">'
        '<a class="name" href="%s" rel="noopener">%s</a>'
        '<span class="stars">%s</span>'
        '<div class="desc">%s</div>'
        '<div class="meta">%s</div>'
        "</div>" % (
            esc(r.get("url", "#")),
            esc(r.get("name", "")),
            esc(r.get("stars", "")),
            esc_em(r.get("desc", "")),
            esc_em(r.get("meta", "")),
        )
        for r in trending
    )
    return '<div class="aside-block"><h5>Repos en tendencia<span class="rule"></span></h5>' + items + "</div>"


def render_papers(papers):
    if not papers:
        return ""
    items = "".join(
        '<li><a href="%s" rel="noopener">%s</a><span class="au">%s</span></li>'
        % (esc(p.get("url", "#")), esc_em(p.get("title", "")), esc(p.get("authors", "")))
        for p in papers
    )
    return '<div class="aside-block"><h5>Papers del día · Hugging Face<span class="rule"></span></h5><ul class="papers">%s</ul></div>' % items


def render_community(community):
    if not community:
        return ""
    items = "".join(
        '<li>'
        '<div class="src">%s</div>'
        '<a href="%s" rel="noopener">%s</a>'
        '<div class="note-txt">%s</div>'
        "</li>" % (esc_em(c.get("src", "")), esc(c.get("url", "#")), esc_em(c.get("title", "")), esc_em(c.get("note", "")))
        for c in community
    )
    return '<div class="aside-block"><h5>Comunidad en ebullición<span class="rule"></span></h5><ul class="community">%s</ul></div>' % items


def render_podcast_cta(url):
    """The daily podcast block: a one-line label above the player.

    The label is the show name itself ("IA·A·Hoy Hablada: un resumen pensado
    para oírse") — user rule 2026-10-25, replaces the old "Si prefieres
    escuchar…" line and the "…en corto — solo está disponible la edición de
    hoy" note. Caller must place the block INSIDE a .wrap container so the
    player aligns with the page columns (build_page does)."""
    if not url:
        return ""
    h = '<div class="podcast-cta">'
    h += '<p class="podcast-label">🎧 <b>IA·A·Hoy Hablada</b>: un resumen pensado para oírse.</p>'
    h += '<audio controls preload="none" src="%s"></audio>' % esc(url)
    h += "</div>"
    return h


def render_cc_license():
    """One line: "Licencia: <name link> (CC-BY-SA)". The short form lives at
    the END in parentheses (user rule 2026-10-25) — no CC/BY/SA badge up front."""
    name = '<a class="cc-name" href="%s" target="_blank" rel="license noopener">%s</a>' % (CC_URL, CC_NAME)
    return '<div class="license">Licencia: %s (CC-BY-SA)</div>' % name


def _linkify_repo(s):
    """Turn a github.com/<user>/<repo> URL inside a string into a link.

    Matches the first GitHub repo URL and links it; the match stops at a
    closing paren, whitespace or end-of-string so it works in both the
    "el skill x (https://github.com/u/r) — desc" and bare-URL forms."""
    m = re.search(r"https?://github\.com/[\w.-]+/[\w.-]+?(?=[\s)\]]|$)", s)
    if not m:
        return esc(s)
    url = m.group(0).rstrip(")]")
    return (esc(s[:m.start()])
            + '<a href="%s" rel="noopener">%s</a>' % (esc(url), esc(url))
            + esc(s[m.end():]))


def render_made_with(col):
    """'Hecho con Hermes' note: credits Hermes + the skills that built this."""
    items = col.get("made_with") or []
    if not items:
        return ""
    lis = "".join("<li>%s</li>" % _linkify_repo(x) for x in items)
    return ('<p class="made-with"><b>Hecho con Hermes</b> — este diario se genera '
            "automáticamente gracias a estos skills:<ul class=\"made-list\">%s</ul></p>" % lis)


def render_colophon(col, base):
    about = esc(col.get("about", ""))
    srcs = " · ".join(esc(s) for s in col.get("sources", []))
    fine = esc(col.get("fineprint", ""))
    h = '<footer class="colophon"><div class="wrap"><div class="cols"><div>'
    h += about
    h += '</div><div><b>Fuentes de esta edición</b><br>%s</div></div>' % srcs
    h += render_made_with(col)
    h += '<p class="fineprint">%s</p>' % fine
    h += render_cc_license()
    h += "</div></footer>"
    return h


def render_masthead(ed, base):
    prev_nav = ""
    if ed.get("prev"):
        prev_nav += '<a href="%s">← Anterior</a>' % esc(ed["prev"])
    if ed.get("next"):
        prev_nav += '<a href="%s">Siguiente →</a>' % esc(ed["next"])
    if base == "editions":
        archive = "../editions/index.html"
    else:
        archive = "editions/index.html"
    # Section menu: one anchor link per section of the day, next to Archivo
    # (user request 2026-10-25). The archive page has no sections -> plain nav.
    menu = ""
    for s in ed.get("sections") or []:
        t = s.get("title", "")
        if t:
            menu += '<a href="#%s">%s</a>' % (_slug(t), esc(t))
    if menu:
        nav = prev_nav + menu + '<span class="sep">|</span>' + '<a href="%s">Archivo</a>' % archive
    else:
        nav = prev_nav + '<a href="%s">Archivo</a>' % archive
    bits = []
    if ed.get("edition"):
        bits.append('<span class="ed">%s</span>' % esc(ed["edition"]))
    dl = " ".join(x for x in (ed.get("weekday_long", ""), ed.get("date", "")) if x)
    if dl:
        bits.append(esc(dl))
    if ed.get("place"):
        bits.append(esc(ed["place"]))
    # Daily-digest join CTA (user request 2026-12-08): on the dateline line,
    # right after the "Edición nº … · fecha" text. Join link is the room's
    # matrix.to ALIAS (user-specified 2026-12-08; the room ID
    # !hK-XB2QsjCPjdN2O3ICgw-Vt7KN3DxZ-gIVifoHKmoc is in the skill reference).
    bits.append('<a class="matrix-cta" href="https://matrix.to/#/#iaahoy:matrix.org" '
                'rel="noopener">Recibe un resumen diario en Matrix (Element)</a>')
    dateline = " &nbsp;·&nbsp; ".join(bits) if bits else ""
    h = '<header class="masthead"><div class="wrap">'
    h += '<div class="topline"><span>La IA abierta resumida por una IA abierta</span><span>Edición en línea</span></div>'
    h += '<h1>IA<span class="amp">·</span>A<span class="amp">·</span>Hoy</h1>'
    h += '<p class="tagline">IA Abierta Hoy — pesos abiertos, software libre para IA y mucho más: resumen para quienes estamos obsesionados con estos temas.</p>'
    h += '<div class="dateline">%s<nav>%s</nav></div></div></header>' % (dateline, nav)
    return h


def build_page(ed, css, podcast_url, base):
    aside = ed.get("aside", {})
    sections = "".join(render_section(s) for s in ed.get("sections", []))
    aside_html = (
        '<div class="aside">'
        + render_trending(aside.get("trending"))
        + render_papers(aside.get("papers"))
        + render_community(aside.get("community"))
        + "</div>"
    )
    parts = [
        "<!doctype html>",
        '<html lang="es"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        "<title>IA·A·Hoy — %s</title>" % esc(ed.get("date", "")),
        '<meta name="description" content="Edición diaria de IA Abierta Hoy: pesos abiertos, software libre para IA y mucho más. %s">' % esc(ed.get("edition", "")),
        '<link rel="alternate" type="application/json" href="%seditions/%s">' % ("../" if base == "editions" else "", esc(ed.get("_file", ""))),
        "<style>" + css + "</style></head><body>",
        render_masthead(ed, base),
        # The podcast block lives INSIDE .wrap (it used to sit between the
        # masthead and the main container, which is what made the player
        # bleed to the left edge of the page — user report 2026-10-25).
        '<main class="wrap">',
        render_podcast_cta(podcast_url),
        render_lead(ed.get("lead"), base),
        '<div class="paper"><div class="main">' + sections + "</div>" + aside_html + "</div>",
        "</main>",
        render_colophon(ed.get("colophon", {}), base),
        "</body></html>",
    ]
    return "\n".join(parts)


def build_editions_index(editions, css, podcast_url):
    """editions: list of dicts {file, edition, weekday_long, date, lead_title}"""
    # User rule 2026-10-25: the clickable text is "Edición nº N · <date>" (the
    # filename never shows); the portada headline follows as plain context.
    # The daily podcast block is NOT on this page (only on the day's edition).
    items = []
    for e in editions:
        when = " ".join(x for x in (e.get("weekday_long", ""), e.get("date", "")) if x)
        label = "%s · %s" % (e.get("edition", "Edición"), when)
        lead = esc(e.get("lead_title", ""))
        li = '<li><a href="%s">%s</a>' % (esc(e["file"]), esc(label))
        if lead:
            li += '<span class="lead-ctx">%s</span>' % lead
        li += "</li>"
        items.append(li)
    h = '<!doctype html><html lang="es"><head><meta charset="utf-8">'
    h += '<meta name="viewport" content="width=device-width,initial-scale=1">'
    h += "<title>IA·A·Hoy — Archivo</title>"
    h += "<style>" + css + "</style></head><body>"
    h += render_masthead({"edition": "Archivo", "date": "todas las ediciones"}, "editions")
    h += '<main class="wrap"><div class="paper"><div class="main">'
    h += '<section class="block"><div class="sec-head"><span class="icon">🗂️</span><h3>Archivo de ediciones</h3><span class="rule"></span></div>'
    h += '<p class="sec-blurb">Cada día a las 08:30 (CEST) sale una nueva. Las antiguas quedan como enlace permanente.</p>'
    h += '<ul class="editions-list">' + "".join(items) + "</ul>"
    h += "</section></div></div></main>"
    h += render_colophon({
        "about": "IA Abierta Hoy: archivo de ediciones diarias de IA abierta.",
        "sources": [],
        "made_with": [
            "el skill iaahoy-daily-edition (https://github.com/jgbarahbot/iaahoy-daily-edition) — recolección, curado y publicación",
            "el skill espanish-podcast (https://github.com/jgbarahbot/espanish-podcast) — el podcast en audio",
        ],
        "fineprint": "Contenido generado automáticamente a partir de fuentes públicas por Hermes.",
    }, "editions")
    h += "</body></html>"
    return h


def editions_from_dir(dirpath):
    """Scan a directory for YYYY-MM-DD.json edition files; return archive
    entries (newest first) in the shape build_editions_index expects."""
    out = []
    for fn in os.listdir(dirpath):
        if not DATE_JSON_RE.match(fn):
            continue
        jf = os.path.join(dirpath, fn)
        try:
            e = json.loads(Path(jf).read_text(encoding="utf-8"))
        except Exception:
            continue
        lead = (e.get("lead") or {}).get("title", "")
        out.append({
            "file": fn[:-5] + ".html",
            "edition": e.get("edition", "Edición"),
            "weekday_long": e.get("weekday_long", ""),
            "date": e.get("date", fn[:-5]),
            "lead_title": lead,
        })
    out.sort(key=lambda x: x["file"], reverse=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--css", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--podcast", default=None, help="relative URL to podcast.mp3 from this page")
    ap.add_argument("--list-editions", default=None, help="directory of YYYY-MM-DD.json -> build the archive page")
    ap.add_argument("--editions", default=None, help="editions/index.json -> build the archive page")
    ap.add_argument("--base", default="root", choices=["root", "editions"], help="page location (for link paths)")
    args = ap.parse_args()
    css = Path(args.css).read_text(encoding="utf-8")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    if args.list_editions:
        html_out = build_editions_index(editions_from_dir(args.list_editions), css, args.podcast)
    elif args.editions:
        editions = json.loads(Path(args.editions).read_text(encoding="utf-8"))
        html_out = build_editions_index(editions, css, args.podcast)
    else:
        if not args.json:
            raise SystemExit("need --json, --list-editions or --editions")
        ed = json.loads(Path(args.json).read_text(encoding="utf-8"))
        ed["_file"] = Path(args.json).name
        html_out = build_page(ed, css, args.podcast, args.base)
    out.write_text(html_out, encoding="utf-8")
    print("wrote %s (%d chars)" % (out, len(html_out)))


if __name__ == "__main__":
    main()
