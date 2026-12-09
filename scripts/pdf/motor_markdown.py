#!/usr/bin/env python3
"""Motor compartido de Markdown, Mermaid y PDF. No selecciona contenidos."""
import argparse
from contextlib import contextmanager
import functools
import html
import http.server
import re
import subprocess
import tempfile
import threading
from pathlib import Path

import fitz

from .estilo import AUTOR
from .estilo.cuadricula import Cuadricula, comprobar_cuadricula
from .estilo.pies import FIRMA, comprobar_firma, escribir_firma
from .estilo.portadas import comprobar_portada, decorar_portada
from .estilo.ribetes import bloque_de_titulo, comprobar_ribete, pintar_ribete
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
MM = 72 / 25.4

CSS = """
@page { size: A4 portrait; margin: 20mm 15mm 20mm 25mm;
  @top-left { content: none; } @bottom-center { content: none; }
}
html, body { margin: 0; padding: 0; }
body.tai-tema { max-width: none; }
.tai-tema figure, .tai-tema .figura-impresa {
  display: block; break-inside: avoid-page; page-break-inside: avoid;
  margin: 8pt 0; max-width: 100%; text-align: center;
}
.tai-tema .figura-impresa > p { margin: 0 0 6pt; }
.tai-tema .figura-impresa > p > strong { color: #174A9C; }
.tai-tema figure img, .tai-tema .figura-impresa img {
  display: block; margin: auto; max-width: 170mm; max-height: 215mm;
  width: auto; height: auto; object-fit: contain;
}
.tai-tema .figura-impresa svg { display: block; margin: auto; max-width: 100%; }
.tai-tema pre { white-space: pre-wrap; overflow-wrap: anywhere; overflow: visible; }
.tai-tema pre code { white-space: inherit; overflow-wrap: anywhere; }
.tai-tema .portada { text-align: center; padding-top: 65mm; }
.tai-tema .portada h1 { font-size: 32pt; line-height: 1.2; }
.tai-tema .portada h2 { font-size: 23pt; margin-top: 12pt; }
.tai-tema .portada p { margin-top: 22pt; }
.tai-tema .indice h1 { font-size: 22pt; }
.tai-tema .entrada { display: flex; align-items: baseline; gap: 8pt;
  break-inside: avoid-page; page-break-inside: avoid; margin: 0 0 7pt; }
.tai-tema .entrada .texto { flex: 1; }
.tai-tema .entrada .pagina { min-width: 36pt; text-align: right; font-weight: 600; }
.tai-tema .entrada .pagina { flex-shrink: 0; }
.tai-tema .entrada-seccion { margin-top: 12pt; break-after: avoid-page; page-break-after: avoid; }
.tai-tema .entrada-seccion h2 { flex: 1; margin: 0; }
.tai-tema .entrada-seccion .pagina { color: #174A9C; }
.tai-tema .entrada-solucion { padding-left: 4mm; }
.tai-tema .entrada-test .pagina { min-width: 76pt; white-space: nowrap; }
.tai-tema .indice h3 { margin-top: 10pt; }
.tai-tema .tai-pregunta {
  break-inside: avoid-page; page-break-inside: avoid;
  margin: 0 0 10pt;
}
.tai-tema .tai-pregunta > p { margin: 0 0 4pt; }
.tai-tema .tai-pregunta > ul { list-style: none; padding-inline-start: 4mm; margin: 0; }
.tai-tema .tai-enunciado-practico {
  display: flow-root;
  break-after: page;
  font-size: 10.5pt;
  line-height: 1.22;
}
.tai-tema .tai-enunciado-practico h1 { line-height: 1.16; margin: 0 0 6pt; }
.tai-tema .tai-enunciado-practico h2 { line-height: 1.2; margin: 8pt 0 5pt; }
.tai-tema .tai-enunciado-practico h3 { line-height: 1.2; margin: 6pt 0 3pt; }
.tai-tema .tai-enunciado-practico p { margin: 0 0 4pt; }
.tai-tema .tai-enunciado-practico code { line-height: inherit; }
.tai-tema .tai-enunciado-practico figure { margin: 4pt 0; }
.tai-tema .tai-enunciado-practico.tai-enunciado-compacto { font-size: 10.25pt; line-height: 1.17; }
.tai-tema .tai-enunciado-practico.tai-enunciado-compacto p { margin-bottom: 3pt; }
.tai-tema .tai-inicio-cuestionario { margin-top: 0; }
.tai-tema .tai-solucionario table { font-size: 10.5pt; }
.tai-tema .tai-solucionario table :is(th, td) { padding: 1mm; text-align: center; }
"""

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    # Se fija el tipo MIME de los módulos de Mermaid para evitar valores
    # incorrectos procedentes de la configuración del sistema.
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                       ".mjs": "text/javascript"}

    def log_message(self, *args):
        pass

def pdf_bytes(page, body, base, css, render=False, questions=0, practical_statement=False):
    page.goto(base, wait_until="domcontentloaded")
    page.set_content(
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<base href="' + html.escape(base, quote=True) + '"><style>' + css +
        '</style></head><body class="tai-tema">' + body + '</body></html>',
        wait_until="load",
    )
    page.emulate_media(media="print")
    if questions:
        count = page.evaluate("""() => {
          const ps = [...document.querySelectorAll('p')].filter(p =>
            p.firstElementChild?.tagName === 'STRONG' &&
            p.firstChild === p.firstElementChild &&
            /^\d+\.$/.test(p.firstElementChild.textContent.trim()));
          const supportingTags = new Set(['P', 'PRE', 'DIV', 'FIGURE', 'TABLE', 'BLOCKQUOTE']);
          for (const [i, p] of ps.entries()) {
            const nextQuestion = ps[i + 1];
            const support = [];
            let ul = p.nextElementSibling;
            // Keep diagrams, snippets, and other prompt material with this question.
            while (ul && ul !== nextQuestion && supportingTags.has(ul.tagName)) {
              support.push(ul);
              ul = ul.nextElementSibling;
            }
            if (p.firstElementChild.textContent.trim() !== String(i+1) + '.' ||
                ul?.tagName !== 'UL' || ul.children.length !== 4)
              throw new Error('Pregunta o alternativas no reconocidas: ' + (i+1));
            const section = document.createElement('section');
            section.className = 'tai-pregunta';
            p.before(section);
            section.append(p, ...support, ul);
          }
          return ps.length;
        }""")
        if count != questions:
            raise RuntimeError(f"Preguntas maquetadas: {count}/{questions}")
    result = {"count": 0, "failures": []}
    if render:
        result = page.evaluate("""async () => {
          const m = (await import('/node_modules/mermaid/dist/mermaid.esm.min.mjs')).default;
          m.initialize({startOnLoad:false, securityLevel:'strict', htmlLabels:false,
            maxTextSize:100000, theme:'base'});
          await document.fonts.ready;
          const blocks = [...document.querySelectorAll('pre.mermaid, pre > code.language-mermaid, div.mermaid')];
          const unique = [...new Set(blocks.map(n => n.tagName === 'CODE' ? n.parentElement : n))];
          const failures = [];
          let count = 0;
          for (const block of unique) {
            try {
              const source = block.textContent;
              await m.parse(source);
              const out = await m.render('tai-diagrama-' + count, source);
              const fig = document.createElement('figure');
              fig.className = 'figura-impresa';
              fig.innerHTML = out.svg;
              const svg = fig.querySelector('svg');
              if (!svg) throw new Error('SVG ausente');
              // Mermaid puede serializar los espacios inseparables como texto
              // literal (&nbsp;) en etiquetas SVG. Normalizar solo los nodos
              // de texto, nunca el marcado, las expresiones ni el HTML del tema.
              const spaceEntity = /&(?:amp;)*(?:nbsp|#0*160|#x0*a0);/gi;
              let normalized = 0;
              for (const label of svg.querySelectorAll('text, foreignObject')) {
                const walker = document.createTreeWalker(label, NodeFilter.SHOW_TEXT);
                while (walker.nextNode()) {
                  const node = walker.currentNode;
                  node.data = node.data.replace(spaceEntity, () => {
                    normalized++;
                    return String.fromCharCode(160);
                  });
                }
              }
              for (const label of svg.querySelectorAll('text, foreignObject')) {
                if (/&(?:amp;)*(?:nbsp|#0*160|#x0*a0);/i.test(label.textContent))
                  throw new Error('Entidad de espacio inseparable visible en etiqueta SVG');
              }
              if (normalized) console.log('Espacios Mermaid normalizados: ' + normalized);
              const box = svg.viewBox.baseVal;
              if (!box.width || !box.height) throw new Error('viewBox no válido');
              const scale = Math.min(1, (170*96/25.4)/box.width, (215*96/25.4)/box.height);
              svg.setAttribute('width', String(box.width*scale));
              svg.setAttribute('height', String(box.height*scale));
              svg.style.width = box.width*scale + 'px';
              svg.style.height = box.height*scale + 'px';
              svg.style.maxWidth = '100%';
              block.replaceWith(fig);
              if (scale < 0.75) console.warn('Diagrama reducido: ' + (count+1));
            } catch(e) { failures.push({numero:count+1, mensaje:String(e)}); }
            count++;
          }
          return {count, failures};
        }""")
    if result["failures"]:
        raise RuntimeError("Mermaid: " + str(result["failures"]))
    errors = page.evaluate("""async () => {
      for (const img of document.querySelectorAll('img')) {
        if (img.closest('figure')) continue;
        const parent = img.parentElement;
        if (parent.tagName === 'P' && parent.children.length === 1 && !parent.textContent.trim()) {
          const fig = document.createElement('figure');
          fig.className = 'figura-impresa';
          parent.replaceWith(fig); fig.append(img);
        }
      }
      for (const fig of document.querySelectorAll('figure')) {
        fig.classList.add('figura-impresa');
        const prev = fig.previousElementSibling;
        if (prev && prev.tagName === 'P' && prev.children.length === 1 &&
            prev.firstElementChild.tagName === 'STRONG' &&
            prev.textContent.trim() === prev.firstElementChild.textContent.trim()) fig.prepend(prev);
      }
      await document.fonts.ready;
      const errors = [];
      // Reservar el ancho de la palabra más larga de cada cabecera.
      let headers = 0, words = 0;
      for (const table of document.querySelectorAll('table')) {
        for (const col of table.querySelectorAll(':scope > colgroup > col')) {
          col.style.removeProperty('width');
          col.removeAttribute('width');
        }
        for (const th of table.querySelectorAll('th')) {
          headers++;
          const label = th.textContent.trim();
          if (label && !/\\s/u.test(label)) th.classList.add('tai-cabecera-breve');
          const walker = document.createTreeWalker(th, NodeFilter.SHOW_TEXT);
          const nodes = [];
          while (walker.nextNode()) nodes.push(walker.currentNode);
          for (const node of nodes) {
            const frag = document.createDocumentFragment();
            for (const token of node.data.split(/(\\s+)/u)) {
              if (!token) continue;
              if (/^\\s+$/u.test(token)) frag.append(token);
              else {
                const span = document.createElement('span');
                span.className = 'tai-palabra-cabecera';
                span.textContent = token;
                frag.append(span);
                words++;
              }
            }
            node.replaceWith(frag);
          }
          const spans = [...th.querySelectorAll('.tai-palabra-cabecera')];
          const longest = Math.max(0, ...spans.map(x => x.getBoundingClientRect().width));
          th.style.minWidth = Math.ceil(longest + 1) + 'px';
        }
        const maxWidth = 170*96/25.4;
        if (table.getBoundingClientRect().width > maxWidth + 1) {
          table.classList.add('tai-tabla-compacta');
        }
        if (table.getBoundingClientRect().width > maxWidth + 2) {
          errors.push('Tabla demasiado ancha: ' + [...table.querySelectorAll('thead th')].map(th => th.textContent.trim()).join(' | '));
        }
        for (const th of table.querySelectorAll('th')) {
          const cell = th.getBoundingClientRect();
          for (const word of th.querySelectorAll('.tai-palabra-cabecera')) {
            const range = document.createRange();
            range.selectNodeContents(word);
            const rects = [...range.getClientRects()].filter(r => r.width > 0);
            const rows = new Set(rects.map(r => Math.round(r.top)));
            if (rows.size > 1 || rects.some(r => r.left < cell.left-1 || r.right > cell.right+1)) {
              errors.push('Cabecera partida o desbordada: ' + th.textContent.trim() + ' / ' + word.textContent);
            }
          }
        }
      }
      console.log('Cabeceras comprobadas: ' + headers + ' | palabras: ' + words);
      for (const img of document.images) {
        try { await img.decode(); } catch(e) { errors.push(img.getAttribute('src')); }
        if (!img.naturalWidth) errors.push(img.getAttribute('src'));
      }
      for (const fig of document.querySelectorAll('figure')) {
        if (fig.getBoundingClientRect().height > 245*96/25.4)
          errors.push('Figura demasiado alta: ' + fig.textContent.slice(0,120));
      }
      return errors;
    }""")
    if errors:
        raise RuntimeError("Imágenes o maquetación: " + str(errors))
    if practical_statement:
        metrics = page.evaluate("""() => {
          const content = [...document.body.children];
          const heading = content.find(el =>
            el.tagName === 'H2' && el.textContent.trim() === '2. Cuestionario');
          if (!heading || content[0]?.tagName !== 'H1')
            throw new Error('No se encuentra la separación entre enunciado y cuestionario');

          const section = document.createElement('section');
          section.className = 'tai-enunciado-practico';
          content[0].before(section);
          for (const el of content.slice(0, content.indexOf(heading))) section.append(el);
          heading.classList.add('tai-inicio-cuestionario');

          // El alto útil A4 excluye los dos márgenes de 20 mm. El margen
          // extra de seguridad absorbe diferencias de redondeo en Chromium.
          const mm = 96 / 25.4;
          const budget = 254 * mm;
          const graphics = [...section.querySelectorAll('figure > :is(svg, img)')].map(el => {
            const rect = el.getBoundingClientRect();
            if (!rect.width || !rect.height) throw new Error('Diagrama sin dimensiones');
            return {el, width: rect.width, height: rect.height, display: el.style.display};
          });
          const originalHeight = graphics.reduce((sum, g) => sum + g.height, 0);
          const height = () => section.getBoundingClientRect().height;
          for (const g of graphics) g.el.style.display = 'none';
          let available = budget - height();
          // Mantener 10,5 pt; compactar un poco más solo si el diagrama lo necesita.
          if (available < Math.min(originalHeight, 48 * mm) ||
              (!originalHeight && available < 0)) {
            section.classList.add('tai-enunciado-compacto');
            available = budget - height();
          }
          if (available < Math.min(originalHeight, 32 * mm) ||
              (!originalHeight && available < 0))
            throw new Error('El enunciado no cabe con tamaño legible');
          const maxWidth = section.clientWidth - 1;
          const widthScale = Math.min(...graphics.map(g => maxWidth / g.width));
          // Ampliar también SVG pequeños si el ancho y la altura disponibles lo permiten.
          const scale = originalHeight ? Math.min(1.3, widthScale, available / originalHeight) : 1;
          for (const g of graphics) {
            g.el.style.width = g.width * scale + 'px';
            g.el.style.height = g.height * scale + 'px';
            g.el.style.display = g.display;
          }
          const end = section.lastElementChild?.textContent.trim().split(/\\s+/u).slice(-8).join(' ');
          return {height: Math.round(height() / mm),
            diagram: Math.round(originalHeight * scale / mm), scale: Math.round(scale * 100), end};
        }""")
        print(f"Enunciado A4: {metrics['height']} mm | diagrama {metrics['diagram']} mm "
              f"({metrics['scale']} %)", flush=True)
    data = page.pdf(prefer_css_page_size=True, print_background=True)
    if practical_statement:
        with open_pdf(data) as doc:
            normalize = lambda value: " ".join(value.split())
            first = normalize(doc[0].get_text())
            second = normalize(doc[1].get_text()) if len(doc) > 1 else ""
            if ("2. Cuestionario" in first or not second.startswith("2. Cuestionario")
                    or "2.1. Pregunta 1" not in second):
                raise RuntimeError("El cuestionario no comienza en la segunda página")
            if metrics["end"] and re.sub(r"\s+", "", metrics["end"]) not in re.sub(r"\s+", "", first):
                raise RuntimeError("El final del enunciado no está en la primera página")
    return data, result["count"]

def validate_mermaid(page, paths, origin):
    """Comprobar la sintaxis de todos los diagramas antes de maquetar el PDF."""
    diagrams = []
    for path in paths:
        source = path.read_text(encoding="utf-8")
        matches = list(re.finditer(
            r"^[ \t]*\x60{3}mermaid[ \t]*\n(.*?)^[ \t]*\x60{3}[ \t]*$",
            source, re.M | re.S))
        expected = sum(line.strip() == chr(96)*3 + "mermaid" for line in source.splitlines())
        if len(matches) != expected:
            raise RuntimeError(f"{path.relative_to(ROOT)}: bloques Mermaid sin cierre o no reconocidos.")
        for number, match in enumerate(matches, 1):
            diagrams.append(dict(
                path=path.relative_to(ROOT).as_posix(), number=number,
                line=source.count("\n", 0, match.start()) + 1,
                source=match.group(1)))
    page.goto(origin + "/", wait_until="domcontentloaded")
    failures = page.evaluate("""async (diagrams) => {
        const m = (await import('/node_modules/mermaid/dist/mermaid.esm.min.mjs')).default;
        m.initialize({startOnLoad:false, securityLevel:'strict', htmlLabels:false,
          maxTextSize:100000, theme:'base'});
        const failures = [];
        for (const {path, number, line, source} of diagrams) {
          try { await m.parse(source); }
          catch (e) { failures.push({path, number, line, message:String(e)}); }
        }
        return failures;
    }""", diagrams)
    if failures:
        details = "\n".join(
            f"{f['path']}:{f['line']} (diagrama {f['number']}): {f['message']}"
            for f in failures)
        raise RuntimeError("Validación previa de Mermaid:\n" + details)
    print(f"Mermaid: {len(diagrams)} diagramas comprobados antes de generar el PDF.", flush=True)


def open_pdf(data):
    return fitz.open(stream=data, filetype="pdf")



def index_body(items, index_pages):
    """Cada volumen arranca con una portada y con su propio índice."""
    p = 2 + index_pages
    parts = ['<main class="indice"><h1>Índice</h1>']
    block = None
    test_group = None
    for item in items:
        item["start"] = p
        if item["block"] != block:
            block = item["block"]
            if not item.get("test_group"):
                parts.append("<h2>" + html.escape(block) + "</h2>")
        if item.get("test_group") and item["test_group"] != test_group:
            test_group = item["test_group"]
            parts.append("<h2>" + html.escape(test_group) + "</h2>")
        extra = " entrada-solucion" if item.get("solution") else ""
        page_label = str(p)
        if item.get("test_group"):
            extra += " entrada-test"
            if item["pages"] > 1:
                page_label += "–" + str(p + item["pages"] - 1)
        parts.append('<div class="entrada' + extra + '"><span class="texto">' +
            html.escape(item["title"]) + '</span><span class="pagina">' +
            page_label + "</span></div>")
        p += item["pages"]
    return "".join(parts) + "</main>"


def export_volume(page, title, path, items, origin, css, author, expected_entries, nota_portada=True,
                  con_ribete=True, comprobar_entradas=None):
    if not items or len(items) != expected_entries:
        raise RuntimeError(f"{title}: se esperaban {expected_entries} entradas.")
    firma = FIRMA if author is None else author
    metadato_autor = AUTOR if author is None else author
    cover, _ = pdf_bytes(page,
        '<main class="portada"><h1>' + html.escape(title) + '</h1></main>', origin + "/", css)
    with open_pdf(cover) as d:
        if len(d) != 1 or d[0].get_text().strip() != title:
            raise RuntimeError(f"{title}: la portada debe contener solo su título.")
    index_pages = 1
    for _ in range(8):
        index, _ = pdf_bytes(page, index_body(items, index_pages), origin + "/", css)
        with open_pdf(index) as d:
            actual = len(d)
        if actual == index_pages:
            break
        index_pages = actual
    else:
        raise RuntimeError(f"{title}: el índice no converge.")

    bookmarks = [[1, "Portada", 1], [1, "Índice", 2]]
    headers = [""] + ["Índice"] * index_pages
    ribetes = [None] * (1 + index_pages)
    group = None
    with fitz.open() as out, Cuadricula() as cuadricula:
        for data in (cover, index):
            with open_pdf(data) as d:
                out.insert_pdf(d)
        for item in items:
            start = len(out) + 1
            if start != item["start"]:
                raise RuntimeError(f"{title}: el índice no coincide con la página real.")
            item_group = item.get("test_group") or item["block"]
            if item_group != group:
                group = item_group
                bookmarks.append([1, group, start])
            level = 3 if item.get("test_group") and item.get("solution") else 2
            bookmarks.append([level, item["title"], start])
            with open_pdf(item["data"]) as d:
                out.insert_pdf(d)
                headers.extend([group + " | " + item["header"]] * len(d))
                bloque = bloque_de_titulo(item_group) if con_ribete else None
                ribetes.extend([bloque] * len(d))
        for n, pdf_page in enumerate(out, 1):
            cuadricula.aplicar(pdf_page)
            width, height = pdf_page.rect.width, pdf_page.rect.height
            if abs(width - 210 * MM) > 1 or abs(height - 297 * MM) > 1:
                raise RuntimeError(f"{title}: la página {n} no es A4.")
            escribir_firma(pdf_page, firma)
            if n == 1:  # La portada lleva firma, pero no número visible.
                decorar_portada(pdf_page, title, nota_portada)
                continue
            if ribetes[n - 1] is not None:
                pintar_ribete(pdf_page, ribetes[n - 1])
            if headers[n - 1]:
                pdf_page.insert_textbox(fitz.Rect(25*MM, 8*MM, width-15*MM, 16*MM),
                    headers[n-1], fontsize=8, fontname="helv")
            pdf_page.insert_textbox(fitz.Rect(width-45*MM, height-13*MM, width-15*MM, height-6*MM),
                str(n), fontsize=9, fontname="helv", align=2)
        out.set_toc(bookmarks)
        out.set_metadata({"title": title, "author": metadato_autor, "subject": "TAI · Convocatoria 2026"})
        out.save(str(path), garbage=4, deflate=True)

    with fitz.open(path) as doc:
        if (len(doc) != 1 + index_pages + sum(item["pages"] for item in items)
                or doc.get_toc() != bookmarks or "Índice" not in doc[1].get_text()):
            raise RuntimeError(f"{title}: número de páginas, índice o marcadores incorrectos.")
        if doc.metadata["author"] != metadato_autor:
            raise RuntimeError(f"{title}: autor incorrecto en los metadatos.")
        comprobar_portada(doc[0], title, nota_portada)
        for n, pdf_page in enumerate(doc, 1):
            comprobar_firma(pdf_page, firma)
            if n in (1, 2, 2 + index_pages, len(doc)):
                comprobar_cuadricula(pdf_page)
            if con_ribete:
                comprobar_ribete(pdf_page, ribetes[n - 1])
            if n > 1:
                w, h = pdf_page.rect.width, pdf_page.rect.height
                footer = fitz.Rect(w-40*MM, h-14*MM, w-14*MM, h-5*MM)
                if pdf_page.get_text(clip=footer).strip() != str(n):
                    raise RuntimeError(f"{title}: numeración incorrecta en la página {n}.")
        if comprobar_entradas is not None:
            comprobar_entradas(doc, items)
        print(f"PDF verificado: {path.name} | {len(doc)} páginas | {index_pages} de índice | "
              f"{len(items)} entradas | {sum(i['diagrams'] for i in items)} diagramas", flush=True)

def opciones(descripcion):
    parser = argparse.ArgumentParser(description=descripcion)
    parser.add_argument("--directorio-salida", "--salida", dest="salida", type=Path,
                        default=ROOT / "dist", help="Directorio del PDF (por defecto, dist).")
    parser.add_argument("--autor", help="Autor de los metadatos y firma de pie personalizados.")
    parser.add_argument("--sin-nota-portada", action="store_true",
                        help="Omitir el subtítulo de la portada.")
    parser.add_argument("--chromium", help="Ruta opcional al ejecutable de Chromium")
    args = parser.parse_args()
    if args.salida.suffix.lower() == ".pdf":
        parser.error("--directorio-salida requiere un directorio")
    return args


@contextmanager
def navegador(chromium, paths):
    if not (ROOT / "node_modules/mermaid/dist/mermaid.esm.min.mjs").is_file():
        raise RuntimeError("Instale Mermaid: npm install --no-save --package-lock=false mermaid@11.12.0")
    css = (ROOT / "recursos/estilo.css").read_text(encoding="utf-8") + CSS
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = "http://127.0.0.1:" + str(server.server_port)
    try:
        with sync_playwright() as pw:
            opts = {"headless": True}
            if chromium:
                opts["executable_path"] = chromium
            browser = pw.chromium.launch(**opts)
            try:
                page = browser.new_page(viewport={"width": 642, "height": 970})
                page.on("console", lambda msg: print(msg.text, flush=True)
                        if msg.type == "warning" or msg.text.startswith(
                            ("Cabeceras comprobadas:", "Espacios Mermaid normalizados:")) else None)
                page.set_default_timeout(120000)
                validate_mermaid(page, paths, origin)
                yield page, origin, css
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


def pandoc(*, path=None, source=None):
    cmd = ["pandoc", "--from=gfm+raw_html", "--to=html5", "--no-highlight"]
    if path is not None:
        cmd.append(str(path))
    return subprocess.run(cmd, input=source, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout


def entrada_markdown(page, origin, css, path, titulo, bloque, cabecera,
                     respuesta=False, enunciado=False, comprobar=None):
    source = path.read_text(encoding="utf-8")
    body = pandoc(path=path)
    base = origin + "/" + path.parent.relative_to(ROOT).as_posix() + "/"
    try:
        data, count = pdf_bytes(page, body, base, css, render=True, practical_statement=enunciado)
    except Exception as exc:
        raise RuntimeError(str(path.relative_to(ROOT)) + ": " + str(exc)) from exc
    expected = sum(line.strip() == chr(96)*3 + "mermaid" for line in source.splitlines())
    if count != expected:
        raise RuntimeError(f"{path}: {count}/{expected} Mermaid renderizados")
    with open_pdf(data) as doc:
        pages = len(doc)
        if comprobar is not None:
            comprobar(doc)
    print(f"{path.relative_to(ROOT)}: {pages} páginas, {count} diagramas", flush=True)
    return dict(title=titulo, block=bloque, data=data, pages=pages, diagrams=count,
                solution=respuesta, header=cabecera)


def guardar(page, origin, css, args, titulo, nombre, items, esperadas, **opciones_pdf):
    args.salida.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.salida) as temp:
        path = Path(temp) / nombre
        export_volume(page, titulo, path, items, origin, css, args.autor, esperadas,
                      nota_portada=not args.sin_nota_portada, **opciones_pdf)
        path.replace(args.salida / nombre)
