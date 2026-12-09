"use strict";

/**
 * App de autoevaluación TAI.
 * Carga los datos generados por app/build_data.py (a partir de apuntes/*) y ofrece
 * cuatro secciones: Test (examen o repaso resuelto), Resúmenes, Supuestos prácticos
 * y Apuntes, todas filtrables por bloque/tema.
 */

const PENALTY = 1 / 3;
const ROMAN = { 1: "I", 2: "II", 3: "III", 4: "IV", 5: "V" };

const state = {
  temas: [], // preguntas.json
  apuntes: [], // apuntes.json
  resumenes: [], // resumenes.json
  supuestos: [], // supuestos.json
  preguntas: [],
  respuestas: {},
  currentIndex: 0,
};

const el = {
  navButtons: document.querySelectorAll(".nav-btn"),
  views: document.querySelectorAll(".view"),

  bloqueSelect: document.getElementById("bloque-select"),
  temaList: document.getElementById("tema-list"),
  selectAllTemas: document.getElementById("select-all-temas"),
  selectNoneTemas: document.getElementById("select-none-temas"),
  numPreguntas: document.getElementById("num-preguntas"),
  setupInfo: document.getElementById("setup-info"),
  setupError: document.getElementById("setup-error"),
  startBtn: document.getElementById("start-btn"),
  setupScreen: document.getElementById("setup-screen"),
  quizScreen: document.getElementById("quiz-screen"),
  resultScreen: document.getElementById("result-screen"),
  resueltoScreen: document.getElementById("resuelto-screen"),
  resueltoList: document.getElementById("resuelto-list"),
  resueltoBackBtn: document.getElementById("resuelto-back-btn"),
  quizProgress: document.getElementById("quiz-progress"),
  questionContainer: document.getElementById("question-container"),
  prevBtn: document.getElementById("prev-btn"),
  nextBtn: document.getElementById("next-btn"),
  finishEarlyBtn: document.getElementById("finish-early-btn"),
  resultSummary: document.getElementById("result-summary"),
  reviewList: document.getElementById("review-list"),
  restartBtn: document.getElementById("restart-btn"),

  resumenesBloqueSelect: document.getElementById("resumenes-bloque-select"),
  resumenesTemaSelect: document.getElementById("resumenes-tema-select"),
  resumenesContent: document.getElementById("resumenes-content"),

  supuestosSelect: document.getElementById("supuestos-select"),
  supuestosContent: document.getElementById("supuestos-content"),

  apuntesBloqueSelect: document.getElementById("apuntes-bloque-select"),
  apuntesTemaSelect: document.getElementById("apuntes-tema-select"),
  apuntesContent: document.getElementById("apuntes-content"),
};

function temaKey(tema) {
  return `${tema.bloque_num}-${tema.tema_num}`;
}

function temaLabel(tema) {
  return `${ROMAN[tema.bloque_num] || tema.bloque_num}.${tema.tema_num}. ${tema.titulo}`;
}

async function fetchJson(path) {
  const res = await fetch(path);
  if (!res.ok) {
    throw new Error(`No se pudo cargar ${path} (${res.status})`);
  }
  return res.json();
}

async function loadData() {
  [state.temas, state.apuntes, state.resumenes, state.supuestos] = await Promise.all([
    fetchJson("data/preguntas.json"),
    fetchJson("data/apuntes.json"),
    fetchJson("data/resumenes.json"),
    fetchJson("data/supuestos.json"),
  ]);
}

/* ---------- Navegación entre secciones ---------- */

function switchView(viewId) {
  for (const view of el.views) {
    view.hidden = view.id !== viewId;
  }
  for (const btn of el.navButtons) {
    btn.classList.toggle("active", btn.dataset.view === viewId);
  }
}

function goToApuntesTema(bloqueNum, temaNum) {
  switchView("view-apuntes");
  el.apuntesBloqueSelect.value = String(bloqueNum);
  renderApuntesTemaOptions();
  el.apuntesTemaSelect.value = `${bloqueNum}-${temaNum}`;
  renderApuntesContent();
}

/* ---------- Sección Test: configuración ---------- */

function renderBloqueOptions() {
  const bloques = [...new Set(state.temas.map((t) => t.bloque_num))].sort((a, b) => a - b);
  for (const b of bloques) {
    const nombre = state.temas.find((t) => t.bloque_num === b).bloque_nombre;
    const opt = document.createElement("option");
    opt.value = String(b);
    opt.textContent = `Bloque ${ROMAN[b] || b}. ${nombre}`;
    el.bloqueSelect.appendChild(opt);
  }
}

function renderTemaList() {
  const selectedBloque = el.bloqueSelect.value;
  el.temaList.innerHTML = "";
  const temas = state.temas
    .filter((t) => !selectedBloque || String(t.bloque_num) === selectedBloque)
    .sort((a, b) => a.bloque_num - b.bloque_num || a.tema_num - b.tema_num);

  for (const tema of temas) {
    const id = `tema-${temaKey(tema)}`;
    const wrapper = document.createElement("div");
    wrapper.className = "tema-item";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.id = id;
    checkbox.value = temaKey(tema);
    checkbox.checked = true;
    checkbox.addEventListener("change", updateSetupInfo);

    const label = document.createElement("label");
    label.setAttribute("for", id);
    label.textContent = temaLabel(tema);

    wrapper.appendChild(checkbox);
    wrapper.appendChild(label);
    el.temaList.appendChild(wrapper);
  }
  updateSetupInfo();
}

function getSelectedTemas() {
  const checked = [...el.temaList.querySelectorAll("input[type=checkbox]:checked")].map(
    (c) => c.value
  );
  return state.temas.filter((t) => checked.includes(temaKey(t)));
}

function updateSetupInfo() {
  const temas = getSelectedTemas();
  const total = temas.reduce((sum, t) => sum + t.preguntas.length, 0);
  if (temas.length === 0) {
    el.setupInfo.textContent = "Selecciona al menos un tema.";
  } else {
    el.setupInfo.textContent = `${temas.length} tema(s) seleccionados · ${total} preguntas disponibles.`;
  }
}

function shuffle(array) {
  const copy = [...array];
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

function buildPool() {
  const temas = getSelectedTemas();
  const pool = [];
  for (const tema of temas) {
    for (const pregunta of tema.preguntas) {
      pool.push({
        ...pregunta,
        temaTitulo: tema.titulo,
        bloqueNum: tema.bloque_num,
        temaNum: tema.tema_num,
      });
    }
  }
  return pool;
}

function getModo() {
  return document.querySelector('input[name="modo-test"]:checked').value;
}

function start() {
  const pool = buildPool();
  el.setupError.hidden = true;

  if (pool.length === 0) {
    el.setupError.textContent = "Selecciona al menos un tema con preguntas disponibles.";
    el.setupError.hidden = false;
    return;
  }

  const numValue = el.numPreguntas.value;
  const n = numValue === "all" ? pool.length : Math.min(parseInt(numValue, 10), pool.length);
  state.preguntas = shuffle(pool).slice(0, n);

  if (getModo() === "resuelto") {
    startResuelto();
  } else {
    startQuiz();
  }
}

/* ---------- Modo examen (preguntas en blanco) ---------- */

function startQuiz() {
  state.respuestas = {};
  state.currentIndex = 0;

  el.setupScreen.hidden = true;
  el.resultScreen.hidden = true;
  el.quizScreen.hidden = false;

  renderQuestion();
}

function renderQuestion() {
  const pregunta = state.preguntas[state.currentIndex];
  const total = state.preguntas.length;
  el.quizProgress.textContent = `Pregunta ${state.currentIndex + 1} de ${total}`;

  const letras = ["a", "b", "c", "d"];
  const seleccionada = state.respuestas[answerKey(state.currentIndex)];

  const container = document.createElement("div");
  container.className = "question-block";

  const meta = document.createElement("div");
  meta.className = "meta";
  meta.textContent = `Bloque ${ROMAN[pregunta.bloqueNum] || pregunta.bloqueNum}, Tema ${pregunta.temaNum} · ${pregunta.temaTitulo}`;
  container.appendChild(meta);

  const enunciado = document.createElement("div");
  enunciado.className = "enunciado";
  enunciado.textContent = pregunta.enunciado;
  container.appendChild(enunciado);

  for (const letra of letras) {
    if (!(letra in pregunta.opciones)) continue;
    const opt = document.createElement("div");
    opt.className = "option" + (seleccionada === letra ? " selected" : "");
    opt.textContent = `${letra}) ${pregunta.opciones[letra]}`;
    opt.addEventListener("click", () => selectAnswer(letra));
    container.appendChild(opt);
  }

  el.questionContainer.innerHTML = "";
  el.questionContainer.appendChild(container);

  el.prevBtn.disabled = state.currentIndex === 0;
  el.nextBtn.textContent = state.currentIndex === total - 1 ? "Finalizar" : "Siguiente";
}

function answerKey(index) {
  return state.preguntas[index].numero + "-" + index;
}

function selectAnswer(letra) {
  state.respuestas[answerKey(state.currentIndex)] = letra;
  renderQuestion();
}

function goNext() {
  if (state.currentIndex < state.preguntas.length - 1) {
    state.currentIndex++;
    renderQuestion();
  } else {
    finishQuiz();
  }
}

function goPrev() {
  if (state.currentIndex > 0) {
    state.currentIndex--;
    renderQuestion();
  }
}

function finishQuiz() {
  let correctas = 0;
  let incorrectas = 0;
  let blancas = 0;
  const fallos = [];

  state.preguntas.forEach((pregunta, index) => {
    const respuesta = state.respuestas[answerKey(index)];
    if (!respuesta) {
      blancas++;
      fallos.push({ pregunta, respuesta: null });
    } else if (respuesta === pregunta.correcta) {
      correctas++;
    } else {
      incorrectas++;
      fallos.push({ pregunta, respuesta });
    }
  });

  const puntuacion = correctas - incorrectas * PENALTY;

  el.quizScreen.hidden = true;
  el.resultScreen.hidden = false;

  el.resultSummary.innerHTML = "";
  const stats = [
    { label: "Puntuación", value: puntuacion.toFixed(2), cls: "score" },
    { label: "Aciertos", value: correctas, cls: "correct" },
    { label: "Errores", value: incorrectas, cls: "incorrect" },
    { label: "En blanco", value: blancas, cls: "blank" },
  ];
  for (const stat of stats) {
    const div = document.createElement("div");
    div.className = `result-stat ${stat.cls}`;
    div.innerHTML = `<span class="value">${stat.value}</span><span>${stat.label}</span>`;
    el.resultSummary.appendChild(div);
  }

  el.reviewList.innerHTML = "";
  if (fallos.length === 0) {
    const p = document.createElement("p");
    p.textContent = "¡Enhorabuena! No has fallado ninguna pregunta.";
    el.reviewList.appendChild(p);
  } else {
    for (const { pregunta, respuesta } of fallos) {
      el.reviewList.appendChild(buildAnswerReviewItem(pregunta, respuesta));
    }
  }
}

function restart() {
  el.resultScreen.hidden = true;
  el.setupScreen.hidden = false;
}

/* ---------- Modo repaso resuelto ---------- */

function startResuelto() {
  el.setupScreen.hidden = true;
  el.resueltoScreen.hidden = false;
  el.resueltoList.innerHTML = "";
  for (const pregunta of state.preguntas) {
    el.resueltoList.appendChild(buildResueltoItem(pregunta));
  }
}

function buildResueltoItem(pregunta) {
  const div = document.createElement("div");
  div.className = "review-item";

  const meta = document.createElement("div");
  meta.className = "meta";
  meta.textContent = `Bloque ${ROMAN[pregunta.bloqueNum] || pregunta.bloqueNum}, Tema ${pregunta.temaNum} · ${pregunta.temaTitulo}`;
  div.appendChild(meta);

  const enunciado = document.createElement("div");
  enunciado.className = "enunciado";
  enunciado.textContent = pregunta.enunciado;
  div.appendChild(enunciado);

  for (const letra of ["a", "b", "c", "d"]) {
    if (!(letra in pregunta.opciones)) continue;
    const opt = document.createElement("div");
    opt.className = "option" + (letra === pregunta.correcta ? " option-correct" : "");
    opt.textContent = `${letra}) ${pregunta.opciones[letra]}`;
    div.appendChild(opt);
  }

  div.appendChild(buildExplicacion(pregunta));
  return div;
}

function buildAnswerReviewItem(pregunta, respuesta) {
  const div = document.createElement("div");
  div.className = "review-item";

  const enunciado = document.createElement("div");
  enunciado.className = "enunciado";
  enunciado.textContent = pregunta.enunciado;
  div.appendChild(enunciado);

  const tuRespuesta = document.createElement("div");
  tuRespuesta.className = "answer-line " + (respuesta ? "incorrect-mark" : "blank-mark");
  tuRespuesta.textContent = respuesta
    ? `Tu respuesta: ${respuesta}) ${pregunta.opciones[respuesta]}`
    : "Tu respuesta: en blanco";
  div.appendChild(tuRespuesta);

  const correcta = document.createElement("div");
  correcta.className = "answer-line correct-mark";
  correcta.textContent = `Respuesta correcta: ${pregunta.correcta}) ${pregunta.opciones[pregunta.correcta]}`;
  div.appendChild(correcta);

  div.appendChild(buildExplicacion(pregunta));
  return div;
}

/**
 * La explicación se basa en la respuesta correcta del solucionario (no se
 * inventa texto adicional) y enlaza al tema completo de Apuntes para ampliar.
 */
function buildExplicacion(pregunta) {
  const p = document.createElement("div");
  p.className = "explicacion";

  const texto = document.createElement("span");
  texto.textContent = `Explicación: la respuesta correcta según el solucionario es ${pregunta.correcta}) ${pregunta.opciones[pregunta.correcta]}. `;
  p.appendChild(texto);

  const link = document.createElement("a");
  link.href = "#";
  link.textContent = `Ver el tema ${pregunta.temaNum} completo en Apuntes`;
  link.addEventListener("click", (ev) => {
    ev.preventDefault();
    goToApuntesTema(pregunta.bloqueNum, pregunta.temaNum);
  });
  p.appendChild(link);

  return p;
}

function backToSetupFromResuelto() {
  el.resueltoScreen.hidden = true;
  el.setupScreen.hidden = false;
}

/* ---------- Sección Resúmenes ---------- */

function renderResumenesBloqueOptions() {
  const bloques = [...new Set(state.resumenes.map((r) => r.bloque_num))].sort((a, b) => a - b);
  for (const b of bloques) {
    const opt = document.createElement("option");
    opt.value = String(b);
    opt.textContent = `Bloque ${ROMAN[b] || b}`;
    el.resumenesBloqueSelect.appendChild(opt);
  }
}

function renderResumenesTemaOptions() {
  const selectedBloque = el.resumenesBloqueSelect.value;
  el.resumenesTemaSelect.innerHTML = "";
  const items = state.resumenes
    .filter((r) => !selectedBloque || String(r.bloque_num) === selectedBloque)
    .sort((a, b) => a.bloque_num - b.bloque_num || a.tema_num - b.tema_num);
  for (const item of items) {
    const opt = document.createElement("option");
    opt.value = `${item.bloque_num}-${item.tema_num}`;
    opt.textContent = `${item.id}. ${item.title}`;
    el.resumenesTemaSelect.appendChild(opt);
  }
  renderResumenesContent();
}

function renderResumenesContent() {
  const key = el.resumenesTemaSelect.value;
  const item = state.resumenes.find((r) => `${r.bloque_num}-${r.tema_num}` === key);
  el.resumenesContent.innerHTML = "";
  if (!item) return;

  const title = document.createElement("h2");
  title.textContent = `${item.id}. ${item.title}`;
  el.resumenesContent.appendChild(title);

  for (const page of item.pages) {
    const pageSection = document.createElement("section");
    pageSection.className = "resumen-page";

    const subtitle = document.createElement("h3");
    subtitle.textContent = page.subtitle;
    pageSection.appendChild(subtitle);

    const grid = document.createElement("div");
    grid.className = "resumen-cards";
    for (const card of page.cards) {
      const cardDiv = document.createElement("div");
      cardDiv.className = "resumen-card";
      const cardTitle = document.createElement("h4");
      cardTitle.textContent = card.title;
      cardDiv.appendChild(cardTitle);
      for (const line of card.lines) {
        const p = document.createElement("p");
        p.innerHTML = window.marked.parseInline(line);
        cardDiv.appendChild(p);
      }
      grid.appendChild(cardDiv);
    }
    pageSection.appendChild(grid);
    el.resumenesContent.appendChild(pageSection);
  }
}

/* ---------- Sección Supuestos prácticos ---------- */

function renderSupuestosOptions() {
  el.supuestosSelect.innerHTML = "";
  for (const s of state.supuestos) {
    const opt = document.createElement("option");
    opt.value = String(s.numero);
    opt.textContent = `Supuesto ${s.numero}. ${s.titulo}`;
    el.supuestosSelect.appendChild(opt);
  }
  renderSupuestosContent();
}

function renderSupuestosContent() {
  const numero = parseInt(el.supuestosSelect.value, 10);
  const supuesto = state.supuestos.find((s) => s.numero === numero);
  el.supuestosContent.innerHTML = "";
  if (!supuesto) return;

  const enunciadoDiv = document.createElement("div");
  enunciadoDiv.className = "markdown-body";
  enunciadoDiv.innerHTML = window.marked.parse(supuesto.enunciado_markdown);
  el.supuestosContent.appendChild(enunciadoDiv);

  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = "Ver solucionario";
  details.appendChild(summary);
  const solucionDiv = document.createElement("div");
  solucionDiv.className = "markdown-body";
  solucionDiv.innerHTML = window.marked.parse(supuesto.solucion_markdown);
  details.appendChild(solucionDiv);
  el.supuestosContent.appendChild(details);
}

/* ---------- Sección Apuntes ---------- */

function renderApuntesBloqueOptions() {
  const bloques = [...new Set(state.apuntes.map((a) => a.bloque_num))].sort((a, b) => a - b);
  for (const b of bloques) {
    const opt = document.createElement("option");
    opt.value = String(b);
    opt.textContent = `Bloque ${ROMAN[b] || b}`;
    el.apuntesBloqueSelect.appendChild(opt);
  }
}

function renderApuntesTemaOptions() {
  const selectedBloque = el.apuntesBloqueSelect.value;
  el.apuntesTemaSelect.innerHTML = "";
  const items = state.apuntes
    .filter((a) => !selectedBloque || String(a.bloque_num) === selectedBloque)
    .sort((a, b) => a.bloque_num - b.bloque_num || a.tema_num - b.tema_num);
  for (const item of items) {
    const opt = document.createElement("option");
    opt.value = `${item.bloque_num}-${item.tema_num}`;
    opt.textContent = temaLabel(item);
    el.apuntesTemaSelect.appendChild(opt);
  }
  renderApuntesContent();
}

function renderApuntesContent() {
  const key = el.apuntesTemaSelect.value;
  const item = state.apuntes.find((a) => `${a.bloque_num}-${a.tema_num}` === key);
  el.apuntesContent.innerHTML = "";
  if (!item) return;
  const div = document.createElement("div");
  div.className = "markdown-body";
  div.innerHTML = window.marked.parse(item.markdown);
  el.apuntesContent.appendChild(div);
}

/* ---------- Inicialización ---------- */

function init() {
  loadData()
    .then(() => {
      renderBloqueOptions();
      renderTemaList();
      renderResumenesBloqueOptions();
      renderResumenesTemaOptions();
      renderSupuestosOptions();
      renderApuntesBloqueOptions();
      renderApuntesTemaOptions();
    })
    .catch((err) => {
      el.setupError.textContent = err.message;
      el.setupError.hidden = false;
    });

  for (const btn of el.navButtons) {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  }

  el.bloqueSelect.addEventListener("change", renderTemaList);
  el.selectAllTemas.addEventListener("click", () => {
    el.temaList.querySelectorAll("input[type=checkbox]").forEach((c) => (c.checked = true));
    updateSetupInfo();
  });
  el.selectNoneTemas.addEventListener("click", () => {
    el.temaList.querySelectorAll("input[type=checkbox]").forEach((c) => (c.checked = false));
    updateSetupInfo();
  });
  el.startBtn.addEventListener("click", start);
  el.prevBtn.addEventListener("click", goPrev);
  el.nextBtn.addEventListener("click", goNext);
  el.finishEarlyBtn.addEventListener("click", finishQuiz);
  el.restartBtn.addEventListener("click", restart);
  el.resueltoBackBtn.addEventListener("click", backToSetupFromResuelto);

  el.resumenesBloqueSelect.addEventListener("change", renderResumenesTemaOptions);
  el.resumenesTemaSelect.addEventListener("change", renderResumenesContent);

  el.supuestosSelect.addEventListener("change", renderSupuestosContent);

  el.apuntesBloqueSelect.addEventListener("change", renderApuntesTemaOptions);
  el.apuntesTemaSelect.addEventListener("change", renderApuntesContent);
}

init();
