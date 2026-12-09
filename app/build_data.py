"""Genera app/data/preguntas.json a partir de los tests existentes en apuntes/tests/*.md.

No modifica ni mueve los archivos fuente: solo los lee y produce un JSON de solo lectura
para la app web de autoevaluación.

Uso:
    python app/build_data.py
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = REPO_ROOT / "apuntes" / "tests"
APUNTES_DIR = REPO_ROOT / "apuntes"
RESUMENES_DIR = APUNTES_DIR / "resumenes"
PRACTICO_DIR = APUNTES_DIR / "practico"
DATA_DIR = Path(__file__).resolve().parent / "data"
ASSETS_DIR = DATA_DIR / "assets"
OUTPUT_PATH = DATA_DIR / "preguntas.json"
APUNTES_OUTPUT_PATH = DATA_DIR / "apuntes.json"
RESUMENES_OUTPUT_PATH = DATA_DIR / "resumenes.json"
SUPUESTOS_OUTPUT_PATH = DATA_DIR / "supuestos.json"

# "apuntes/bloque-01-organizacion-del-estado-y-administracion-electronica"
BLOQUE_DIR_RE = re.compile(r"^bloque-(\d+)-")
# "# Tema 1. Título..."
TEMA_TITLE_RE = re.compile(r"^#\s*Tema\s+(\d+)\.\s*(.+?)\s*$", re.MULTILINE)
# Markdown image reference: ![alt](ruta)
IMAGE_REF_RE = re.compile(r"(!\[[^\]]*\]\()([^)\s]+)(\))")

# "# Test I.1. Título del tema..."
TITLE_RE = re.compile(r"^#\s*Test\s+([IVX]+)\.(\d+)\.\s*(.+?)\s*$", re.MULTILINE)
# "**Bloque I. Organización del Estado y Administración electrónica**"
BLOQUE_RE = re.compile(r"^\*\*Bloque\s+([IVX]+)\.\s*(.+?)\*\*\s*$", re.MULTILINE)
# Question block: "**N.** enunciado" followed by option lines until the next question or section.
QUESTION_RE = re.compile(
    r"\*\*(?P<num>\d+)\.\*\*\s*(?P<enunciado>.+?)\n(?P<opciones>(?:- [a-d]\).+?\n)+)",
    re.DOTALL,
)
OPTION_RE = re.compile(r"-\s*([a-d])\)\s*(.+?)\s*$", re.MULTILINE)
# Solucionario rows: "| 1 | C | 26 | A | 51 | D | 76 | C |"
SOLUCION_CELL_RE = re.compile(r"\|\s*(\d+)\s*\|\s*([A-Da-d])\s*(?=\|)")

ROMAN_TO_INT = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}


@dataclass
class Pregunta:
    numero: int
    enunciado: str
    opciones: dict
    correcta: str


@dataclass
class Tema:
    archivo: str
    bloque_num: int
    bloque_nombre: str
    tema_num: int
    titulo: str
    preguntas: list


def parse_test_file(path: Path) -> Tema:
    text = path.read_text(encoding="utf-8")

    title_match = TITLE_RE.search(text)
    if not title_match:
        raise ValueError(f"No se encontró la cabecera '# Test X.Y. ...' en {path.name}")
    bloque_roman, tema_num_str, titulo = title_match.groups()

    bloque_match = BLOQUE_RE.search(text)
    if not bloque_match:
        raise ValueError(f"No se encontró la línea '**Bloque X. ...**' en {path.name}")
    _, bloque_nombre = bloque_match.groups()

    # Split cuestionario vs solucionario sections.
    cuestionario_match = re.search(r"^## 1\. Cuestionario\s*$", text, re.MULTILINE)
    solucionario_match = re.search(r"^## 2\. Solucionario\s*$", text, re.MULTILINE)
    if not cuestionario_match or not solucionario_match:
        raise ValueError(f"No se encontraron las secciones de cuestionario/solucionario en {path.name}")

    cuestionario_text = text[cuestionario_match.end():solucionario_match.start()]
    solucionario_text = text[solucionario_match.end():]

    respuestas: dict = {}
    for num_str, letra in SOLUCION_CELL_RE.findall(solucionario_text):
        respuestas[int(num_str)] = letra.lower()

    preguntas: list = []
    for q_match in QUESTION_RE.finditer(cuestionario_text):
        numero = int(q_match.group("num"))
        enunciado = re.sub(r"\s+", " ", q_match.group("enunciado")).strip()
        opciones_block = q_match.group("opciones")
        opciones = {
            letra: re.sub(r"\s+", " ", contenido).strip()
            for letra, contenido in OPTION_RE.findall(opciones_block)
        }
        if numero not in respuestas:
            raise ValueError(f"Pregunta {numero} sin respuesta en el solucionario de {path.name}")
        preguntas.append(
            Pregunta(
                numero=numero,
                enunciado=enunciado,
                opciones=opciones,
                correcta=respuestas[numero],
            )
        )

    preguntas.sort(key=lambda p: p.numero)

    return Tema(
        archivo=path.name,
        bloque_num=ROMAN_TO_INT.get(bloque_roman, 0),
        bloque_nombre=bloque_nombre.strip(),
        tema_num=int(tema_num_str),
        titulo=titulo.strip(),
        preguntas=preguntas,
    )


def build() -> list:
    temas = []
    for path in sorted(TESTS_DIR.glob("bloque-*-tema-*.md")):
        tema = parse_test_file(path)
        temas.append(tema)
    temas.sort(key=lambda t: (t.bloque_num, t.tema_num))
    return temas


def rewrite_images_and_copy(markdown: str, source_file: Path) -> str:
    """Rewrite relative image paths to point at app/data/assets/ and copy the
    referenced image there, preserving its path relative to the repo root."""

    def _replace(match: re.Match) -> str:
        prefix, ref, suffix = match.groups()
        if re.match(r"^(https?:)?//", ref):
            return match.group(0)
        resolved = (source_file.parent / ref).resolve()
        try:
            rel_to_repo = resolved.relative_to(REPO_ROOT)
        except ValueError:
            return match.group(0)
        dest = ASSETS_DIR / rel_to_repo
        if resolved.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(resolved.read_bytes())
        new_ref = "data/assets/" + rel_to_repo.as_posix()
        return f"{prefix}{new_ref}{suffix}"

    return IMAGE_REF_RE.sub(_replace, markdown)


def build_apuntes() -> list:
    """Lee apuntes/bloque-*/tema-NN.md (solo lectura) y genera las entradas
    para la sección de Apuntes de la app, reescribiendo las rutas de imágenes."""
    temas = []
    for bloque_dir in sorted(APUNTES_DIR.glob("bloque-*")):
        if not bloque_dir.is_dir():
            continue
        dir_match = BLOQUE_DIR_RE.match(bloque_dir.name)
        if not dir_match:
            continue
        bloque_num = int(dir_match.group(1))
        for path in sorted(bloque_dir.glob("tema-*.md")):
            text = path.read_text(encoding="utf-8")
            title_match = TEMA_TITLE_RE.search(text)
            if not title_match:
                raise ValueError(f"No se encontró la cabecera '# Tema N. ...' en {path}")
            tema_num, titulo = title_match.groups()
            bloque_match = BLOQUE_RE.search(text)
            bloque_nombre = bloque_match.group(2).strip() if bloque_match else ""
            markdown = rewrite_images_and_copy(text, path)
            temas.append(
                {
                    "bloque_num": bloque_num,
                    "bloque_nombre": bloque_nombre,
                    "tema_num": int(tema_num),
                    "titulo": titulo.strip(),
                    "markdown": markdown,
                }
            )
    temas.sort(key=lambda t: (t["bloque_num"], t["tema_num"]))
    return temas


def build_resumenes() -> list:
    """Lee apuntes/resumenes/bloque-NN/tema-NN.json (solo lectura) tal cual,
    añadiendo bloque_num/tema_num derivados de la ruta."""
    resumenes = []
    for bloque_dir in sorted(RESUMENES_DIR.glob("bloque-*")):
        if not bloque_dir.is_dir():
            continue
        bloque_num = int(bloque_dir.name.split("-")[1])
        for path in sorted(bloque_dir.glob("tema-*.json")):
            tema_num = int(path.stem.split("-")[1])
            data = json.loads(path.read_text(encoding="utf-8"))
            resumenes.append(
                {
                    "bloque_num": bloque_num,
                    "tema_num": tema_num,
                    **data,
                }
            )
    resumenes.sort(key=lambda r: (r["bloque_num"], r["tema_num"]))
    return resumenes


SUPUESTO_TITLE_RE = re.compile(r"^#\s*Supuesto\s+(\d+)\.\s*(.+?)\s*$", re.MULTILINE)


def build_supuestos() -> list:
    """Lee apuntes/practico/supuesto-NN-enunciado.md y su solución (solo lectura)
    y genera las entradas para la sección de Supuestos prácticos de la app."""
    supuestos = []
    for enunciado_path in sorted(PRACTICO_DIR.glob("supuesto-*-enunciado.md")):
        numero_str = enunciado_path.stem.split("-")[1]
        solucion_path = PRACTICO_DIR / f"supuesto-{numero_str}-solucion.md"
        if not solucion_path.exists():
            raise ValueError(f"No se encontró la solución de {enunciado_path.name}")

        enunciado_text = enunciado_path.read_text(encoding="utf-8")
        title_match = SUPUESTO_TITLE_RE.search(enunciado_text)
        if not title_match:
            raise ValueError(f"No se encontró la cabecera '# Supuesto N. ...' en {enunciado_path.name}")
        _, titulo = title_match.groups()

        enunciado_md = rewrite_images_and_copy(enunciado_text, enunciado_path)
        solucion_md = rewrite_images_and_copy(
            solucion_path.read_text(encoding="utf-8"), solucion_path
        )

        supuestos.append(
            {
                "numero": int(numero_str),
                "titulo": titulo.strip(),
                "enunciado_markdown": enunciado_md,
                "solucion_markdown": solucion_md,
            }
        )
    supuestos.sort(key=lambda s: s["numero"])
    return supuestos


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    temas = build()

    total_preguntas = 0
    for tema in temas:
        if len(tema.preguntas) != 100:
            raise ValueError(
                f"{tema.archivo}: se esperaban 100 preguntas, se encontraron {len(tema.preguntas)}"
            )
        total_preguntas += len(tema.preguntas)

    _write_json(OUTPUT_PATH, [asdict(t) for t in temas])
    print(f"Generados {len(temas)} temas con {total_preguntas} preguntas en total.")
    print(f"Escrito: {OUTPUT_PATH.relative_to(REPO_ROOT)}")

    apuntes = build_apuntes()
    _write_json(APUNTES_OUTPUT_PATH, apuntes)
    print(f"Generados {len(apuntes)} temas de apuntes.")
    print(f"Escrito: {APUNTES_OUTPUT_PATH.relative_to(REPO_ROOT)}")

    resumenes = build_resumenes()
    _write_json(RESUMENES_OUTPUT_PATH, resumenes)
    print(f"Generados {len(resumenes)} resúmenes.")
    print(f"Escrito: {RESUMENES_OUTPUT_PATH.relative_to(REPO_ROOT)}")

    supuestos = build_supuestos()
    _write_json(SUPUESTOS_OUTPUT_PATH, supuestos)
    print(f"Generados {len(supuestos)} supuestos prácticos.")
    print(f"Escrito: {SUPUESTOS_OUTPUT_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
