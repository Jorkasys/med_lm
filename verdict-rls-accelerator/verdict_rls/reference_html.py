
"""Render the published document without running markup from the upstream site."""
from html import escape
from html.parser import HTMLParser
import re

BLOCKED = {"script", "style", "iframe", "object", "embed", "svg", "math", "template", "noscript"}
ALLOWED = {
    "p", "div", "br", "span", "b", "i", "u", "strong", "em", "sup", "sub", "ul", "ol",
    "li", "table", "thead", "tbody", "tfoot", "tr", "td", "th", "caption",
    "h1", "h2", "h3", "h4", "h5", "h6", "hr", "figure", "figcaption", "blockquote", "pre",
}


class DocumentMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = []

    def handle_starttag(self, tag, attributes):
        if tag in BLOCKED:
            if tag != "embed":
                self.hidden.append(tag)
            return
        if self.hidden:
            return
        attrs = dict(attributes)
        if tag == "img":
            source = attrs.get("src") or ""
            if re.fullmatch(r"data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=\r\n]+", source):
                self.parts.append(f'<img src="{escape(source, quote=True)}" alt="{escape(attrs.get("alt") or "", quote=True)}" loading="lazy">')
        elif tag in ALLOWED:
            retained = "".join(
                f' {key}="{value}"' for key in ("colspan", "rowspan")
                if tag in {"td", "th"} and (value := attrs.get(key)) and re.fullmatch(r"[1-9]\d{0,2}", value)
            )
            self.parts.append("<" + tag + retained + ">")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag in ALLOWED - {"br", "hr"}:
            self.parts.append(f"</{tag}>")

    def handle_startendtag(self, tag, attributes):
        self.handle_starttag(tag, attributes)
        self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(escape(data))


def clean(value):
    parser = DocumentMarkup()
    parser.feed(value)
    parser.close()
    return "".join(parser.parts)


def render_document(revision, title, sections, status, has_pdf):
    rendered = []
    for section in sections:
        if not section.get("content") and not section.get("data"):
            continue
        heading = escape(str(section.get("title") or "Раздел"))
        content = clean(section.get("content") or "")
        fields = section.get("data")
        if isinstance(fields, list):
            for field in fields:
                if isinstance(field, dict) and isinstance(field.get("content"), str) and field["content"]:
                    label = escape(str(field.get("title") or ""))
                    content += "<p><strong>" + label + "</strong> " + clean(field["content"]) + "</p>"
        if section.get("id") == "doc_whole":
            rendered.append(f'<details id="original"><summary>{heading}</summary>{content}</details>')
        else:
            index = len(rendered)
            rendered.append(f'<section id="section-{index}"><h2>{heading}</h2>{content}</section>')
    archive_notice = " · Архивная редакция" if status == 4 else ""
    pdf = f'<a href="/api/v1/reference/guidelines/{revision}/pdf">Открыть оригинал PDF</a>' if has_pdf else ""
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} | ВЕРДИКТ</title><link rel="stylesheet" href="/static/style.css">
<link rel="stylesheet" href="/static/reference.css"></head>
<body><main class="reference-reader">
<nav class="reference-links" aria-label="Документ">
<a href="/guidelines">Все рекомендации</a>
{pdf}
<a href="https://cr.minzdrav.gov.ru/view-cr/{revision}">Открыть в Рубрикаторе Минздрава</a>
<a href="/api/v1/reference/guidelines/{revision}/document">Скачать исходный JSON</a>
</nav>
<header class="intro"><div><h1>{escape(title)}</h1><p>Редакция {revision}{archive_notice}</p></div></header>
<article class="panel reference-document">{''.join(rendered)}</article>
</main></body></html>"""
