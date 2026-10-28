"""Markdown mínimo y SEGURO (11.P2): todo se escapa y solo se emiten etiquetas propias.

Soporta títulos (#..###), párrafos, listas (- y 1.), negrita, `código` y bloques de código
con triple backtick (con botón "copiar"). Enlaces, HTML e imágenes quedan como texto.
"""

from __future__ import annotations

import re

from django.utils.html import escape
from django.utils.safestring import mark_safe

_HEADING = re.compile(r"^(#{1,3})\s+(.*)$")
_UL = re.compile(r"^\s*[-*]\s+(.*)$")
_OL = re.compile(r"^\s*\d+[.)]\s+(.*)$")
_TOKEN = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*")


def _inline(text: str) -> str:
    out, pos = [], 0
    for m in _TOKEN.finditer(text):
        out.append(escape(text[pos : m.start()]))
        if m.group(1) is not None:
            out.append(f"<code>{escape(m.group(1))}</code>")
        else:
            out.append(f"<strong>{escape(m.group(2))}</strong>")
        pos = m.end()
    out.append(escape(text[pos:]))
    return "".join(out)


def _codeblock(lang: str, lines: list[str]) -> str:
    code = escape("\n".join(lines))
    label = escape(lang.strip()) or "código"
    return (
        '<div class="codeblock"><div class="codeblock__bar"><span>'
        f'{label}</span><button type="button" class="btn btn--ghost btn--sm" data-copy>Copiar</button>'
        f"</div><pre><code>{code}</code></pre></div>"
    )


def render(text: str) -> str:
    """Devuelve HTML seguro (`SafeString`) a partir de Markdown no confiable."""
    html: list[str] = []
    para: list[str] = []
    lst: list = []  # [tag, items] o vacío

    def flush_para():
        if para:
            html.append(f"<p>{_inline(' '.join(para))}</p>")
            para.clear()

    def flush_list():
        if lst:
            tag, items = lst
            html.append(f"<{tag}>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + f"</{tag}>")
            lst.clear()

    lines = (text or "").replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            flush_para()
            flush_list()
            lang = line.strip()[3:]
            body = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                body.append(lines[i])
                i += 1
            html.append(_codeblock(lang, body))
            i += 1
            continue
        ul, ol, head = _UL.match(line), _OL.match(line), _HEADING.match(line)
        if not line.strip():
            flush_para()
            flush_list()
        elif head:
            flush_para()
            flush_list()
            n = len(head.group(1))
            html.append(f"<h{n}>{_inline(head.group(2))}</h{n}>")
        elif ul or ol:
            flush_para()
            tag = "ul" if ul else "ol"
            if lst and lst[0] != tag:
                flush_list()
            if not lst:
                lst.extend([tag, []])
            lst[1].append((ul or ol).group(1))
        else:
            flush_list()
            para.append(line.strip())
        i += 1
    flush_para()
    flush_list()
    return mark_safe("".join(html))
