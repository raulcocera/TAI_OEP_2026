# App de autoevaluación TAI

App web estática (HTML + CSS + JS vanilla, sin frameworks ni paso de build) para
practicar los tests de la oposición y consultar el resto del material de estudio:
`apuntes/tests/*.md`, `apuntes/resumenes/*.json`, `apuntes/practico/*.md` y
`apuntes/bloque-*/tema-*.md`.

No modifica ni mueve los archivos fuente de `apuntes/`; solo los lee para generar
los datos de la app.

## Secciones

- **Test**: configura un test filtrando por bloque/tema y número de preguntas,
  en dos modos:
  - *Examen*: preguntas en blanco, navegación libre y corrección final con el
    criterio oficial (acierto +1, error -1/3, en blanco 0), más repaso de
    fallos y preguntas en blanco con la respuesta correcta.
  - *Repaso resuelto*: muestra directamente las preguntas de la selección con
    la opción correcta ya marcada y una explicación. La explicación se limita
    a la respuesta correcta del solucionario (los archivos fuente no incluyen
    explicaciones en texto, así que no se inventa ninguna) y añade un enlace
    directo al tema completo en la sección Apuntes para ampliar.
- **Resúmenes**: ficha de dos páginas por tema (`apuntes/resumenes/*.json`),
  filtrable por bloque/tema.
- **Supuestos prácticos**: enunciado de cada supuesto (`apuntes/practico/*-enunciado.md`)
  con el solucionario plegable (`apuntes/practico/*-solucion.md`).
- **Apuntes**: contenido completo de cada tema (`apuntes/bloque-*/tema-*.md`),
  filtrable por bloque/tema, con tablas e imágenes.

## Estructura

- `build_data.py`: lee `apuntes/` (solo lectura) y genera en `data/` los cuatro
  JSON que consume la app:
  - `preguntas.json`: preguntas, opciones y respuesta correcta de cada test.
  - `apuntes.json`: markdown de cada tema, con las rutas de imagen reescritas.
  - `resumenes.json`: fichas-resumen de cada tema.
  - `supuestos.json`: enunciado y solución de cada supuesto práctico.
  - `assets/`: copia de las imágenes referenciadas por apuntes/supuestos,
    reescritas a rutas relativas a `app/` (no modifica `recursos/` original).
- `data/*.json` y `data/assets/`: datos generados (versionados para no requerir
  Python en tiempo de uso de la app).
- `vendor/marked.min.js`: parser de Markdown a HTML (marked.js), vendorizado
  localmente para renderizar Apuntes/Supuestos/Resúmenes sin depender de un CDN.
- `index.html`, `app.js`, `styles.css`: interfaz de usuario (navegación por
  pestañas entre las cuatro secciones).

## Regenerar los datos

Si editas algún test, resumen, supuesto práctico o tema de apuntes, regenera
los JSON con:

```powershell
py app/build_data.py
```

(en Linux/macOS: `python3 app/build_data.py`). El script valida que cada tema
de test tenga exactamente 100 preguntas y que todas tengan respuesta en el
solucionario.

## Uso local

Es una app estática: sirve la carpeta `app/` con cualquier servidor HTTP simple,
por ejemplo:

```powershell
cd app
py -m http.server 8000
```

y abre `http://localhost:8000/` en el navegador. No puede abrirse con `file://`
directamente porque usa `fetch` para cargar los JSON de `data/`.
