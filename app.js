let APP_DATA = {
  partidos: [],
  picks_categorizados: {
    mejor_rendimiento: [],
    tendencias_calientes: [],
    factor_entorno: [],
    alertas_trampa: [],
  },
  jugadores_fichas: [],
};

let UI_STATE = {
  sport: "ALL",
  tab: "partidos",
  pickCat: "mejor_rendimiento",
  search: "",
  teamFilter: "ALL",
};

let MODAL_STATE = {
  jugador: null,
  mercado: null,
  lineaActual: 0,
  sinCompaneroId: "ALL",
};

document.addEventListener("DOMContentLoaded", () => {
  inicializarEventos();
  cargarDatos();
});

function inicializarEventos() {
  document.getElementById("btn-theme").addEventListener("click", () => {
    const html = document.documentElement;
    const next = html.getAttribute("data-theme") === "dark" ? "light" : "dark";
    html.setAttribute("data-theme", next);
  });

  document.querySelectorAll("#sport-filters .pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#sport-filters .pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      UI_STATE.sport = btn.dataset.sport;
      UI_STATE.teamFilter = "ALL";
      poblarSelectorEquipos();
      renderizarTodo();
    });
  });

  document.querySelectorAll("#main-tabs .tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#main-tabs .tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      UI_STATE.tab = btn.dataset.tab;
      document.querySelectorAll(".view-section").forEach((v) => v.classList.remove("active"));
      document.getElementById(`view-${UI_STATE.tab}`).classList.add("active");
      renderizarTodo();
    });
  });

  document.querySelectorAll("#picks-subtabs .pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#picks-subtabs .pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      UI_STATE.pickCat = btn.dataset.pickcat;
      renderizarPicks();
    });
  });

  document.getElementById("input-buscar-jugador").addEventListener("input", (e) => {
    UI_STATE.search = e.target.value.toLowerCase().trim();
    renderizarJugadores();
  });

  document.getElementById("select-equipo-filtro").addEventListener("change", (e) => {
    UI_STATE.teamFilter = e.target.value;
    renderizarJugadores();
  });

  document.getElementById("proplab-player-modal").addEventListener("click", (e) => {
    if (e.target.id === "proplab-player-modal") {
      cerrarFichaJugador();
    }
  });
}

async function cargarDatos() {
  const ts = Date.now();
  const rutas = [`./sitio/data.json?t=${ts}`, `./data.json?t=${ts}`];
  for (const ruta of rutas) {
    try {
      const resp = await fetch(ruta, { cache: "no-store" });
      if (resp.ok) {
        const json = await resp.json();
        if (json && Array.isArray(json.partidos)) {
          APP_DATA = json;
          break;
        }
      }
    } catch (_) {}
  }

  document.getElementById("lbl-actualizado").textContent =
    `Actualizado: ${APP_DATA.actualizado_mst || "Hoy"} · ${APP_DATA.partidos?.length || 0} partidos · ${APP_DATA.jugadores_fichas?.length || 0} jugadores`;

  poblarSelectorEquipos();
  renderizarTodo();
}

function poblarSelectorEquipos() {
  const select = document.getElementById("select-equipo-filtro");
  const equipos = new Set();
  (APP_DATA.jugadores_fichas || []).forEach((j) => {
    if (UI_STATE.sport === "ALL" || j.deporte.toUpperCase() === UI_STATE.sport) {
      equipos.add(j.equipo);
    }
  });
  const sorted = Array.from(equipos).sort();
  select.innerHTML =
    `<option value="ALL">Todos los equipos (${sorted.length})</option>` +
    sorted.map((eq) => `<option value="${eq}">${eq}</option>`).join("");
}

function renderizarTodo() {
  renderizarPartidos();
  renderizarPicks();
  renderizarJugadores();
}

function renderizarPartidos() {
  const cont = document.getElementById("lista-partidos");
  const lista = (APP_DATA.partidos || []).filter(
    (p) => UI_STATE.sport === "ALL" || p.deporte.toUpperCase() === UI_STATE.sport
  );

  if (!lista.length) {
    cont.innerHTML = `<div class="empty-box">No hay partidos programados para este filtro hoy en Hermosillo.</div>`;
    return;
  }

  cont.innerHTML = lista
    .map((p) => {
      const a = p.analisis || {};
      const sec = a.secciones_analisis || {};
      const vis = p.visita || {};
      const loc = p.local || {};

      const badges = [];
      if (vis.es_b2b) badges.push(`<span class="badge warn">${vis.abbr} B2B</span>`);
      if (loc.es_b2b) badges.push(`<span class="badge warn">${loc.abbr} B2B</span>`);
      if ((vis.lesionados_out || []).length) {
        badges.push(`<span class="badge out">${vis.abbr} OUT: ${vis.lesionados_out.slice(0, 3).join(", ")}</span>`);
      }
      if ((loc.lesionados_out || []).length) {
        badges.push(`<span class="badge out">${loc.abbr} OUT: ${loc.lesionados_out.slice(0, 3).join(", ")}</span>`);
      }

      const tieneMomios = p.spread_mercado || p.linea_total || vis.moneyline || loc.moneyline;
      const momiosHtml = tieneMomios
        ? `<div class="odds-strip">
            <div><span>Spread</span><strong>${p.spread_mercado || "N/D"}</strong></div>
            <div><span>ML ${vis.abbr} / ${loc.abbr}</span><strong>${vis.moneyline || "-"} / ${loc.moneyline || "-"}</strong></div>
            <div><span>Total O/U</span><strong>${p.linea_total ? `O/U ${p.linea_total}` : "N/D"}</strong></div>
          </div>`
        : "";

      return `
      <article class="match-card">
        <div class="match-top">
          <span class="sport-tag">${p.deporte.toUpperCase()}</span>
          <span class="match-time">${p.hora_mst} · ${p.estado || ""}</span>
        </div>

        <div class="match-scoreline">
          <div class="team-col">
            <strong>${vis.abbr}</strong>
            <small>${vis.record || ""} (L5: ${vis.racha_l5 || "-"})</small>
            <span class="proj-num">${a.proy_visita ?? "-"}</span>
          </div>
          <div class="vs-col">
            <span class="proj-label">MARCADOR PROY.</span>
            <div class="prob-bar">
              <div style="width:${a.prob_visita || 50}%"></div>
            </div>
            <small>${a.prob_visita || 50}% — ${a.prob_local || 50}%</small>
            ${a.pick_partido ? `<span class="pick-pill-mini">🎯 ${a.pick_partido}</span>` : ""}
          </div>
          <div class="team-col">
            <strong>${loc.abbr}</strong>
            <small>${loc.record || ""} (L5: ${loc.racha_l5 || "-"})</small>
            <span class="proj-num">${a.proy_local ?? "-"}</span>
          </div>
        </div>

        ${momiosHtml}

        ${badges.length ? `<div class="badges-row">${badges.join("")}</div>` : ""}

        <div class="analysis-essay">
          <div class="essay-block">
            <h4>📰 Panorama y Momento Actual</h4>
            <p>${sec.contexto || ""}</p>
          </div>
          <div class="essay-block">
            <h4>🏥 Bajas, Rotación y Desgaste</h4>
            <p>${sec.rotacion || ""}</p>
          </div>
          <div class="essay-block">
            <h4>⚙️ Clave Táctica y Mercado</h4>
            <p>${sec.tactico || ""}</p>
          </div>
        </div>

        <div class="verdict-box">${a.veredicto_sincero || ""}</div>

        <div class="match-actions">
          <button class="btn-outline" data-eq1="${vis.abbr}" data-eq2="${loc.abbr}" onclick="filtrarJugadoresPorPartido(this.dataset.eq1, this.dataset.eq2)">
            Ver jugadores y props de ${vis.abbr} vs ${loc.abbr} →
          </button>
        </div>
      </article>`;
    })
    .join("");
}

function filtrarJugadoresPorPartido(eq1, eq2) {
  UI_STATE.tab = "jugadores";
  UI_STATE.search = "";
  document.getElementById("input-buscar-jugador").value = "";
  document.querySelectorAll("#main-tabs .tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === "jugadores");
  });
  document.querySelectorAll(".view-section").forEach((v) => v.classList.remove("active"));
  document.getElementById("view-jugadores").classList.add("active");

  const cont = document.getElementById("lista-jugadores");
  const filtrados = (APP_DATA.jugadores_fichas || []).filter(
    (j) => j.equipo === eq1 || j.equipo === eq2
  );
  pintarTarjetasJugadores(cont, filtrados);
}

function renderizarPicks() {
  const cont = document.getElementById("lista-picks");
  const cat = UI_STATE.pickCat;
  const raw = (APP_DATA.picks_categorizados || {})[cat] || [];
  const lista = raw.filter(
    (pk) => UI_STATE.sport === "ALL" || pk.deporte.toUpperCase() === UI_STATE.sport
  );

  if (!lista.length) {
    cont.innerHTML = `<div class="empty-box">No hay picks destacados en esta categoría para el filtro actual.</div>`;
    return;
  }

  const esTrampa = cat === "alertas_trampa";

  cont.innerHTML = lista
    .map((pk) => {
      const safeName = (pk.jugador || "").replace(/"/g, "&quot;");
      return `
      <article class="pick-card ${esTrampa ? "trap-card" : ""}" data-jugador="${safeName}" onclick="abrirJugadorPorNombre(this.dataset.jugador)">
        <div class="pick-header">
          <div>
            <span class="sport-tag">${pk.deporte}</span>
            <strong>${pk.jugador}</strong>
            <small>(${pk.equipo} vs ${pk.rival})</small>
          </div>
          <span class="pick-badge ${esTrampa ? "bad" : "good"}">${pk.pick} ${pk.mercado} (${pk.momio || "-110"})</span>
        </div>

        <div class="pick-metrics">
          <div><span>Proyección</span><strong>${pk.proyeccion}</strong></div>
          <div><span>Prom. L10</span><strong>${pk.prom_l10}</strong></div>
          <div><span>Hit Rate</span><strong>${pk.hit_rate_l10}%</strong></div>
          <div><span>Edge</span><strong>${pk.edge >= 0 ? "+" : ""}${pk.edge}%</strong></div>
        </div>

        <p class="pick-reason">${pk.razon}</p>
      </article>`;
    })
    .join("");
}

function renderizarJugadores() {
  const cont = document.getElementById("lista-jugadores");
  const lista = (APP_DATA.jugadores_fichas || []).filter((j) => {
    if (UI_STATE.sport !== "ALL" && j.deporte.toUpperCase() !== UI_STATE.sport) return false;
    if (UI_STATE.teamFilter !== "ALL" && j.equipo !== UI_STATE.teamFilter) return false;
    if (UI_STATE.search) {
      const txt = `${j.nombre} ${j.equipo} ${j.rival} ${j.posicion}`.toLowerCase();
      if (!txt.includes(UI_STATE.search)) return false;
    }
    return true;
  });

  pintarTarjetasJugadores(cont, lista);
}

function pintarTarjetasJugadores(cont, lista) {
  if (!lista.length) {
    cont.innerHTML = `<div class="empty-box">No se encontraron jugadores con ese filtro.</div>`;
    return;
  }

  cont.innerHTML = lista
    .map((j) => {
      const mKeys = Object.keys(j.mercados || {});
      const m0 = j.mercados[mKeys[0]] || {};
      const tieneBaja = (j.bajas_equipo_hoy || []).length > 0;
      return `
      <div class="player-row-card" data-id="${j.id}" onclick="abrirJugadorPorId(this.dataset.id)">
        <div class="pr-left">
          <strong>${j.nombre}</strong>
          <small>${j.deporte.toUpperCase()} · ${j.equipo} vs ${j.rival} · ${j.min_l10} min L10</small>
          ${tieneBaja ? `<span class="split-chip">⚡ Compañero OUT hoy — Ver split</span>` : ""}
        </div>
        <div class="pr-right">
          <span>${m0.etiqueta || "Stat"} (${m0.momio_over_txt || "-110"})</span>
          <strong>${m0.prom_temporada ?? "-"} <small>/ Línea ${m0.linea ?? "-"}</small></strong>
          <small class="${(m0.hit_rate_l10 || 0) >= 65 ? "pl-hit" : ""}">HR L10: ${m0.hit_rate_l10 ?? 0}%</small>
        </div>
      </div>`;
    })
    .join("");
}

function abrirJugadorPorId(id) {
  const jug = (APP_DATA.jugadores_fichas || []).find((x) => x.id === String(id));
  if (jug) abrirFichaJugador(jug);
}

function abrirJugadorPorNombre(nombre) {
  const jug = (APP_DATA.jugadores_fichas || []).find(
    (x) => x.nombre.toLowerCase() === (nombre || "").toLowerCase()
  );
  if (jug) abrirFichaJugador(jug);
}

function abrirFichaJugador(jugador) {
  const mercados = Object.keys(jugador.mercados || {});
  if (!mercados.length) return;
  const primero = mercados[0];
  MODAL_STATE = {
    jugador,
    mercado: primero,
    lineaActual: jugador.mercados[primero].linea,
    sinCompaneroId: "ALL",
  };
  renderizarModalJugador();
  document.getElementById("proplab-player-modal").classList.add("activo");
}

function cerrarFichaJugador() {
  document.getElementById("proplab-player-modal").classList.remove("activo");
}

function cambiarMercadoModal(nuevoMercado) {
  const mdata = MODAL_STATE.jugador.mercados[nuevoMercado];
  MODAL_STATE.mercado = nuevoMercado;
  MODAL_STATE.lineaActual = mdata.linea;
  renderizarModalJugador();
}

function ajustarLineaModal(delta) {
  MODAL_STATE.lineaActual = Math.max(0.5, +(MODAL_STATE.lineaActual + delta).toFixed(1));
  renderizarModalJugador();
}

function cambiarFiltroSinCompanero(compId) {
  MODAL_STATE.sinCompaneroId = compId;
  renderizarModalJugador();
}

function renderizarModalJugador() {
  const { jugador, mercado, lineaActual, sinCompaneroId } = MODAL_STATE;
  const mdata = jugador.mercados[mercado];
  const splits = mdata.sin_companeros || [];

  let juegos = jugador.historial || [];
  let splitActivo = null;

  if (sinCompaneroId !== "ALL") {
    splitActivo = splits.find((s) => s.companero_id === sinCompaneroId);
    if (splitActivo) {
      const setIds = new Set(splitActivo.event_ids_sin);
      juegos = juegos.filter((g) => setIds.has(g.event_id));
    }
  }

  const valores = juegos.map((g) => Number(g.stats[mercado] ?? 0));
  const promFiltro = valores.length
    ? (valores.reduce((a, b) => a + b, 0) / valores.length).toFixed(1)
    : "0.0";
  const hits = valores.filter((v) => v > lineaActual).length;
  const hitRate = valores.length ? Math.round((hits / valores.length) * 100) : 0;

  const l10 = (jugador.historial || []).slice(0, 10);
  const promL10 = l10.length
    ? (l10.reduce((a, g) => a + Number(g.stats[mercado] ?? 0), 0) / l10.length).toFixed(1)
    : "0.0";

  const tabsHtml = Object.entries(jugador.mercados)
    .map(
      ([slug, info]) => `
      <button class="pl-pill ${slug === mercado ? "active" : ""}" data-slug="${slug}" onclick="cambiarMercadoModal(this.dataset.slug)">
        ${info.etiqueta}
      </button>`
    )
    .join("");

  const opcionesSin = [
    `<option value="ALL" ${sinCompaneroId === "ALL" ? "selected" : ""}>Todos sus partidos (Normal)</option>`,
    ...splits.map(
      (s) => `
      <option value="${s.companero_id}" ${sinCompaneroId === s.companero_id ? "selected" : ""}>
        SIN ${s.companero_nombre} (${s.juegos_sin} juegos) ${s.out_hoy ? "🚨 OUT HOY" : ""}
      </option>`
    ),
  ].join("");

  const bajaHoy = splits.find((s) => s.out_hoy);
  const alertaBaja =
    bajaHoy && sinCompaneroId === "ALL"
      ? `<div class="pl-alert-split" data-comp="${bajaHoy.companero_id}" onclick="cambiarFiltroSinCompanero(this.dataset.comp)">
          ⚡ <strong>${bajaHoy.companero_nombre} está OUT hoy.</strong> Toca aquí para filtrar cómo rinde ${jugador.nombre} sin él (${mdata.prom_temporada} → ${bajaHoy.promedio_sin}).
        </div>`
      : "";

  const filasHtml = juegos
    .map((g) => {
      const val = Number(g.stats[mercado] ?? 0);
      const ok = val > lineaActual;
      return `
      <tr>
        <td>${g.fecha}</td>
        <td>${g.local ? "vs" : "@"} ${g.rival}</td>
        <td>${g.min}m</td>
        <td class="${ok ? "pl-hit" : "pl-miss"}"><strong>${val}</strong></td>
      </tr>`;
    })
    .join("");

  document.getElementById("proplab-modal-body").innerHTML = `
    <div class="pl-modal-header">
      <div>
        <h3>${jugador.nombre} <span class="sport-tag">${jugador.equipo} · ${jugador.posicion}</span></h3>
        <small>Minutos: ${jugador.min_l10} L10 · ${jugador.min_temporada} Temporada · Over ${mdata.momio_over_txt || "-110"} / Under ${mdata.momio_under_txt || "-110"}</small>
      </div>
      <button class="pl-close" onclick="cerrarFichaJugador()">✕</button>
    </div>

    <div class="pl-tabs">${tabsHtml}</div>

    ${alertaBaja}

    <div class="pl-split-box">
      <label for="sel-sin-comp">🔍 Ver estadísticas SIN un compañero:</label>
      <select id="sel-sin-comp" onchange="cambiarFiltroSinCompanero(this.value)">
        ${opcionesSin}
      </select>
    </div>

    <div class="pl-line-stepper">
      <span>Línea (${mdata.es_linea_real ? "Momio Mercado" : "Línea PropLab"}):</span>
      <div class="pl-stepper-controls">
        <button onclick="ajustarLineaModal(-0.5)">-0.5</button>
        <strong>${lineaActual}</strong>
        <button onclick="ajustarLineaModal(0.5)">+0.5</button>
      </div>
    </div>

    <div class="pl-kpi-grid">
      <div class="pl-kpi">
        <span>${splitActivo ? `SIN ${splitActivo.companero_nombre}` : "Promedio Temp."}</span>
        <strong>${promFiltro}</strong>
        <small>${splitActivo ? `${splitActivo.diferencial >= 0 ? "+" : ""}${splitActivo.diferencial} vs normal` : `${juegos.length} juegos`}</small>
      </div>
      <div class="pl-kpi">
        <span>Últimos 10 (L10)</span>
        <strong>${promL10}</strong>
        <small>Base reciente</small>
      </div>
      <div class="pl-kpi">
        <span>Hit Rate (&gt; ${lineaActual})</span>
        <strong class="${hitRate >= 65 ? "pl-hit" : ""}">${hitRate}%</strong>
        <small>${hits}/${valores.length} cumplidos</small>
      </div>
    </div>

    <div class="pl-logs-wrapper">
      <table class="pl-logs-table">
        <thead>
          <tr><th>Fecha</th><th>Rival</th><th>Min</th><th>${mdata.etiqueta}</th></tr>
        </thead>
        <tbody>${filasHtml || '<tr><td colspan="4">Sin juegos en este filtro</td></tr>'}</tbody>
      </table>
    </div>
  `;
}
