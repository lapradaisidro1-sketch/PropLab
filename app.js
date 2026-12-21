let APP_DATA = {
  partidos: [],
  tablas_props: { nba: [], nhl: [], nfl: [] },
  fichas_individuales: [],
  clasificacion_final: {
    estado_valor: "NO SE IDENTIFICARON APUESTAS CON VALOR SUFICIENTE",
    mayor_probabilidad: [],
    mayor_ev: [],
    menor_volatilidad: [],
    descartadas: [],
  },
  jugadores_fichas: [],
};

let UI_STATE = {
  sport: "ALL",
  tab: "partidos",
  clasifCat: "mayor_probabilidad",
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

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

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

  document.querySelectorAll("#clasif-subtabs .pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#clasif-subtabs .pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      UI_STATE.clasifCat = btn.dataset.clasif;
      renderizarClasificacion();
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
      cerrarModal();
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
    `Consulta: ${APP_DATA.actualizado_mst || "Hoy"} · ${APP_DATA.partidos?.length || 0} partidos · ${APP_DATA.jugadores_fichas?.length || 0} jugadores`;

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
    sorted.map((eq) => `<option value="${esc(eq)}">${esc(eq)}</option>`).join("");
}

function renderizarTodo() {
  renderizarPartidos();
  renderizarTablasProps();
  renderizarClasificacion();
  renderizarJugadores();
}

function renderizarPartidos() {
  const tbody = document.querySelector("#tabla-ganadores tbody");
  const cont = document.getElementById("lista-partidos");
  const lista = (APP_DATA.partidos || []).filter(
    (p) => UI_STATE.sport === "ALL" || p.deporte.toUpperCase() === UI_STATE.sport
  );

  if (!lista.length) {
    tbody.innerHTML = `<tr><td colspan="7">Sin partidos programados para este filtro hoy en Hermosillo.</td></tr>`;
    cont.innerHTML = `<div class="empty-box">No hay partidos programados para este filtro hoy en Hermosillo.</div>`;
    return;
  }

  tbody.innerHTML = lista
    .map((p) => {
      const tg = (p.analisis || {}).tabla_ganador || {};
      const evTxt = tg.ev !== null && tg.ev !== undefined ? `${tg.ev >= 0 ? "+" : ""}${tg.ev}%` : "N/D";
      const evCls = tg.ev !== null && tg.ev >= 2.5 ? "pl-hit" : (tg.ev !== null && tg.ev < 0 ? "pl-miss" : "");
      return `
      <tr>
        <td><span class="sport-tag">${esc(tg.deporte)}</span> <strong>${esc(tg.partido)}</strong></td>
        <td>${esc(tg.mercado)}</td>
        <td>${esc(tg.cuota)}</td>
        <td><strong>${tg.prob_estimada ?? "-"}%</strong></td>
        <td>${tg.prob_implicita !== null && tg.prob_implicita !== undefined ? `${tg.prob_implicita}%` : "N/D"}</td>
        <td class="${evCls}"><strong>${evTxt}</strong></td>
        <td>${esc(tg.confianza)} ${tg.kelly_u > 0 ? `(${tg.kelly_u}u)` : ""}</td>
      </tr>`;
    })
    .join("");

  cont.innerHTML = lista
    .map((p) => {
      const a = p.analisis || {};
      const sec = a.secciones_analisis || {};
      const vis = p.visita || {};
      const loc = p.local || {};

      const badges = [];
      if (vis.es_b2b) badges.push(`<span class="badge warn">${esc(vis.abbr)} B2B</span>`);
      if (loc.es_b2b) badges.push(`<span class="badge warn">${esc(loc.abbr)} B2B</span>`);
      if ((vis.lesionados_out || []).length) {
        badges.push(`<span class="badge out">${esc(vis.abbr)} OUT: ${esc(vis.lesionados_out.slice(0, 3).join(", "))}</span>`);
      }
      if ((loc.lesionados_out || []).length) {
        badges.push(`<span class="badge out">${esc(loc.abbr)} OUT: ${esc(loc.lesionados_out.slice(0, 3).join(", "))}</span>`);
      }

      const argsHtml = (a.argumentos_5 || []).map((x) => `<li>${esc(x)}</li>`).join("");
      const risksHtml = (a.riesgos_3 || []).map((x) => `<li>${esc(x)}</li>`).join("");

      return `
      <article class="match-card">
        <div class="match-top">
          <span class="sport-tag">${esc(p.deporte.toUpperCase())}</span>
          <span class="match-time">${esc(p.hora_mst)} · ${esc(p.estado)}</span>
        </div>

        <div class="match-scoreline">
          <div class="team-col">
            <strong>${esc(vis.abbr)}</strong>
            <small>${esc(vis.record)} · L5: ${esc(vis.racha_l5)}</small>
            <span class="proj-num">${a.proy_visita ?? "-"}</span>
          </div>
          <div class="vs-col">
            <span class="proj-label">PROYECCIÓN 10K SIMS</span>
            <div class="prob-bar">
              <div style="width:${a.prob_visita || 50}%"></div>
            </div>
            <small>${a.prob_visita || 50}% — ${a.prob_local || 50}%</small>
            <span class="pick-pill-mini">IC 80% Total: ${esc(a.intervalo_total)}</span>
          </div>
          <div class="team-col">
            <strong>${esc(loc.abbr)}</strong>
            <small>${esc(loc.record)} · L5: ${esc(loc.racha_l5)}</small>
            <span class="proj-num">${a.proy_local ?? "-"}</span>
          </div>
        </div>

        <div class="odds-strip">
          <div><span>Spread Mercado</span><strong>${esc(p.spread_mercado || "No verificado")}</strong></div>
          <div><span>ML ${esc(vis.abbr)} / ${esc(loc.abbr)}</span><strong>${esc(vis.moneyline || "-")} / ${esc(loc.moneyline || "-")}</strong></div>
          <div><span>Total O/U</span><strong>${p.linea_total ? `O/U ${p.linea_total}` : "No verificado"}</strong></div>
        </div>

        ${badges.length ? `<div class="badges-row">${badges.join("")}</div>` : ""}

        <div class="analysis-essay">
          <div class="essay-block">
            <h4>📍 1. Información General, Calendario y Descanso</h4>
            <p>${esc(sec.general)}</p>
          </div>
          <div class="essay-block">
            <h4>📈 2. Estadísticas Avanzadas y Modelo Probabilístico</h4>
            <p>${esc(sec.estadisticas)}</p>
          </div>
          <div class="essay-block">
            <h4>🏥 3. Lesiones, Rotación y Fatiga</h4>
            <p>${esc(sec.lesiones_fatiga)}</p>
          </div>
          <div class="essay-block">
            <h4>✅ 5 Argumentos Basados en Datos</h4>
            <ul class="mini-list">${argsHtml}</ul>
          </div>
          <div class="essay-block">
            <h4>⚠️ 3 Riesgos Concretos</h4>
            <ul class="mini-list warn-list">${risksHtml}</ul>
          </div>
        </div>

        <div class="verdict-box">${esc(a.veredicto_sincero)}</div>

        <div class="match-actions">
          <button class="btn-outline" data-eq1="${esc(vis.abbr)}" data-eq2="${esc(loc.abbr)}" onclick="filtrarJugadoresPorPartido(this.dataset.eq1, this.dataset.eq2)">
            Ver plantilla y props de ${esc(vis.abbr)} vs ${esc(loc.abbr)} →
          </button>
        </div>
      </article>`;
    })
    .join("");
}

function renderizarTablasProps() {
  const banner = document.getElementById("banner-estado-valor");
  const cont = document.getElementById("contenedor-tablas-props");
  const estado = (APP_DATA.clasificacion_final || {}).estado_valor || "NO SE IDENTIFICARON APUESTAS CON VALOR SUFICIENTE";

  if (estado === "OK") {
    banner.className = "status-banner ok";
    banner.innerHTML = `✅ <strong>Estado del Escáner +EV:</strong> Se identificaron oportunidades con cuota verificada y valor esperado positivo. Toca cualquier fila para abrir su <strong>Ficha Individual Completa (5 argumentos + 3 riesgos)</strong>.`;
  } else {
    banner.className = "status-banner warn";
    banner.innerHTML = `⚠️ <strong>${esc(estado)}.</strong> Se muestran las proyecciones estadísticas del modelo; configura <code>ODDS_API_KEY</code> en GitHub Secrets para validar cuotas en vivo de casas de apuestas.`;
  }

  const bloques = [
    { key: "nba", titulo: "🏀 Tabla 2. Props NBA (Over & Under Evaluados)" },
    { key: "nhl", titulo: "🏒 Tabla 3. Props NHL (Over & Under Evaluados)" },
    { key: "nfl", titulo: "🏈 Tabla 4. Props NFL (Over & Under Evaluados)" },
  ].filter((b) => UI_STATE.sport === "ALL" || b.key.toUpperCase() === UI_STATE.sport);

  cont.innerHTML = bloques
    .map((b) => {
      const filas = (APP_DATA.tablas_props || {})[b.key] || [];
      if (!filas.length) {
        return `
        <div class="table-card" style="margin-bottom:16px;">
          <h3 class="sec-title">${b.titulo}</h3>
          <p class="muted-txt">No hay partidos o suficientes datos verificados de ${b.key.toUpperCase()} en esta fecha.</p>
        </div>`;
      }

      const rowsHtml = filas
        .map((r, idx) => {
          const evTxt = r.ev !== null && r.ev !== undefined ? `${r.ev >= 0 ? "+" : ""}${r.ev}%` : "Sin cuota";
          const evCls = r.ev !== null && r.ev >= 2.5 ? "pl-hit" : (r.ev !== null && r.ev < 0 ? "pl-miss" : "");
          const cuotaTxt = r.cuota_decimal ? `${r.cuota_decimal.toFixed(2)} (${r.cuota_americana})` : "No verif.";
          return `
          <tr class="clickable-row" onclick="abrirFichaProp('${b.key}', ${idx})">
            <td><strong>${esc(r.jugador)}</strong><br><small>${esc(r.equipo)} vs ${esc(r.rival)}</small></td>
            <td><strong>${esc(r.lado)} ${r.linea}</strong><br><small>${esc(r.mercado)}</small></td>
            <td>${r.linea}</td>
            <td><strong>${r.proyeccion}</strong></td>
            <td class="${r.over_pct >= 58 ? "pl-hit" : ""}">${r.over_pct}%</td>
            <td class="${r.under_pct >= 58 ? "pl-hit" : ""}">${r.under_pct}%</td>
            <td>${esc(cuotaTxt)}</td>
            <td class="${evCls}"><strong>${evTxt}</strong></td>
          </tr>`;
        })
        .join("");

      return `
      <div class="table-card" style="margin-bottom:16px;">
        <h3 class="sec-title">${b.titulo}</h3>
        <div class="table-scroll">
          <table class="pro-table">
            <thead>
              <tr>
                <th>Jugador</th>
                <th>Prop</th>
                <th>Línea</th>
                <th>Proy.</th>
                <th>Over %</th>
                <th>Under %</th>
                <th>Cuota</th>
                <th>EV</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      </div>`;
    })
    .join("");
}

function abrirFichaProp(ligaKey, idx) {
  const item = ((APP_DATA.tablas_props || {})[ligaKey] || [])[idx];
  if (!item) return;

  const argsHtml = (item.argumentos_5 || []).map((x) => `<li>${esc(x)}</li>`).join("");
  const risksHtml = (item.riesgos_3 || []).map((x) => `<li>${esc(x)}</li>`).join("");

  document.getElementById("proplab-modal-body").innerHTML = `
    <div class="pl-modal-header">
      <div>
        <h3>${esc(item.jugador)} <span class="sport-tag">${esc(item.deporte)} · ${esc(item.equipo)} vs ${esc(item.rival)}</span></h3>
        <small>${esc(item.partido)} · ${esc(item.hora_mst)}</small>
      </div>
      <button class="pl-close" onclick="cerrarModal()">✕</button>
    </div>

    <div class="ficha-grid">
      <div><span>MERCADO</span><strong>${esc(item.lado)} ${item.linea} ${esc(item.mercado)}</strong></div>
      <div><span>CUOTA</span><strong>${item.cuota_decimal ? `${item.cuota_decimal.toFixed(2)} (${item.cuota_americana})` : "No verificada"}</strong></div>
      <div><span>PROYECCIÓN</span><strong>${item.proyeccion} (IC 80%: ${esc(item.rango_80)})</strong></div>
      <div><span>PROB. ESTIMADA</span><strong>${item.prob_estimada}% (Over ${item.over_pct}% / Under ${item.under_pct}%)</strong></div>
      <div><span>PROB. IMPLÍCITA</span><strong>${item.prob_implicita !== null ? `${item.prob_implicita}%` : "N/D"}</strong></div>
      <div><span>VALOR ESPERADO</span><strong class="${item.ev && item.ev > 0 ? "pl-hit" : "pl-miss"}">${item.ev !== null ? `${item.ev >= 0 ? "+" : ""}${item.ev}%` : "N/D"}</strong></div>
      <div><span>CUOTA MÍN. ACEPTABLE</span><strong>${item.cuota_min_aceptable.toFixed(2)}</strong></div>
      <div><span>KELLY (BANCA 100u)</span><strong>${item.kelly_u > 0 ? `${item.kelly_u} unidades` : "0u (No apostar)"}</strong></div>
    </div>

    <div class="essay-block" style="margin-top:12px;">
      <h4>✅ ¿Por qué podría cumplirse? (5 Argumentos Basados en Datos)</h4>
      <ul class="mini-list">${argsHtml}</ul>
    </div>

    <div class="essay-block" style="margin-top:10px;">
      <h4>⚠️ ¿Por qué podría fallar? (Riesgos Concretos)</h4>
      <ul class="mini-list warn-list">${risksHtml}</ul>
    </div>

    <div class="essay-block" style="margin-top:10px;">
      <h4>📊 Estadísticas que Respaldan la Proyección</h4>
      <p>${esc(item.estadisticas_respaldo)}</p>
    </div>

    <div class="essay-block" style="margin-top:10px;">
      <h4>🟢 Escenario Favorable</h4>
      <p>${esc(item.escenario_favorable)}</p>
    </div>

    <div class="essay-block" style="margin-top:10px;">
      <h4>🔴 Escenario Desfavorable</h4>
      <p>${esc(item.escenario_desfavorable)}</p>
    </div>

    <div class="verdict-box" style="margin-top:12px;">${esc(item.conclusion)}</div>
  `;

  document.getElementById("proplab-player-modal").classList.add("activo");
}

function renderizarClasificacion() {
  const cont = document.getElementById("lista-clasificacion");
  const cf = APP_DATA.clasificacion_final || {};
  const raw = cf[UI_STATE.clasifCat] || [];
  const lista = raw.filter(
    (x) => UI_STATE.sport === "ALL" || x.deporte.toUpperCase() === UI_STATE.sport
  );

  const horas = (Date.now() / 1000 - (APP_DATA.momios_ts || 0)) / 3600;
  const viejas = !(horas < 3);
  const aviso = viejas
    ? `<div class="aviso">⚠️ <strong>No apuestes con estas cuotas:</strong> ${APP_DATA.momios_ts ? "tienen más de 3 horas" : "no se puede comprobar de cuándo son"}. Confírmalas en tu casa de apuestas.</div>`
    : "";
  const resto = UI_STATE.clasifCat === "descartadas" ? "" : tendenciasSinCuota(lista);

  if (!lista.length) {
    cont.innerHTML = aviso + resto || `<div class="empty-box">No hay registros en esta categoría para el filtro actual (se requieren cuotas verificadas y EV positivo para clasificar como apuesta activa).</div>`;
    return;
  }

  const esDescarte = UI_STATE.clasifCat === "descartadas";

  cont.innerHTML = aviso + [...lista]
    .sort((a, b) => [a.equipo, a.rival].sort().join().localeCompare([b.equipo, b.rival].sort().join()))
    .map((pk) => `
    <article class="pick-card ${esDescarte ? "trap-card" : ""}">
      <div class="pick-header">
        <div>
          <span class="sport-tag">${esc(pk.deporte)}</span>
          <strong>${esc(pk.jugador)}</strong>
          <small>(${esc(pk.equipo)} vs ${esc(pk.rival)})</small>
        </div>
        <span class="pick-badge ${esDescarte ? "bad" : "good"}">${esc(pk.lado)} ${pk.linea} ${esc(pk.mercado)}</span>
      </div>

      <div class="pick-metrics">
        <div><span>Prob. Est.</span><strong>${pk.prob_estimada}%</strong></div>
        <div><span>Cuota Dec.</span><strong>${pk.cuota_decimal ? pk.cuota_decimal.toFixed(2) : "No verif."}</strong></div>
        <div><span>EV %</span><strong>${pk.ev !== null ? `${pk.ev >= 0 ? "+" : ""}${pk.ev}%` : "N/D"}</strong></div>
        <div><span>Stake 100u</span><strong>${viejas ? "—" : pk.kelly_u + "u"}</strong></div>
      </div>

      <p class="pick-reason">${viejas ? "Cuota sin vigencia comprobada: no usar para apostar." : esc(pk.conclusion)}</p>
    </article>`)
    .join("") + resto;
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
      <div class="player-row-card" data-id="${esc(j.id)}" onclick="abrirJugadorPorId(this.dataset.id)">
        <div class="pr-left">
          <strong>${esc(j.nombre)}</strong>
          <small>${esc(j.deporte.toUpperCase())} · ${esc(j.equipo)} vs ${esc(j.rival)} · Min L10: ${j.min_l10}</small>
          ${tieneBaja ? `<span class="split-chip">⚡ Compañero OUT hoy — Ver split SIN</span>` : ""}
        </div>
        <div class="pr-right">
          <span>${esc(m0.etiqueta || "Stat")} (Línea ${m0.linea ?? "-"})</span>
          <strong>Proy: ${m0.proyeccion ?? "-"} <small>· Temp: ${m0.prom_temporada ?? "-"}</small></strong>
          <small class="${(m0.over_pct || 0) >= 60 ? "pl-hit" : ""}">Over ${m0.over_pct ?? 0}% · Under ${m0.under_pct ?? 0}%</small>
        </div>
      </div>`;
    })
    .join("");
}

function abrirJugadorPorId(id) {
  const jug = (APP_DATA.jugadores_fichas || []).find((x) => x.id === String(id));
  if (!jug) return;
  const mercados = Object.keys(jug.mercados || {});
  if (!mercados.length) return;
  const primero = mercados[0];
  MODAL_STATE = {
    jugador: jug,
    mercado: primero,
    lineaActual: jug.mercados[primero].linea,
    sinCompaneroId: "ALL",
  };
  renderizarModalJugador();
  document.getElementById("proplab-player-modal").classList.add("activo");
}

function cerrarModal() {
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
  const hitsOver = valores.filter((v) => v > lineaActual).length;
  const hitsUnder = valores.filter((v) => v < lineaActual).length;
  const hrOver = valores.length ? Math.round((hitsOver / valores.length) * 100) : 0;
  const hrUnder = valores.length ? Math.round((hitsUnder / valores.length) * 100) : 0;

  const tabsHtml = Object.entries(jugador.mercados)
    .map(
      ([slug, info]) => `
      <button class="pl-pill ${slug === mercado ? "active" : ""}" data-slug="${esc(slug)}" onclick="cambiarMercadoModal(this.dataset.slug)">
        ${esc(info.etiqueta)}
      </button>`
    )
    .join("");

  const opcionesSin = [
    `<option value="ALL" ${sinCompaneroId === "ALL" ? "selected" : ""}>Todos sus partidos (Normal)</option>`,
    ...splits.map(
      (s) => `
      <option value="${esc(s.companero_id)}" ${sinCompaneroId === s.companero_id ? "selected" : ""}>
        SIN ${esc(s.companero_nombre)} (${s.juegos_sin} juegos) ${s.out_hoy ? "🚨 OUT HOY" : ""}
      </option>`
    ),
  ].join("");

  const bajaHoy = splits.find((s) => s.out_hoy);
  const alertaBaja =
    bajaHoy && sinCompaneroId === "ALL"
      ? `<div class="pl-alert-split" data-comp="${esc(bajaHoy.companero_id)}" onclick="cambiarFiltroSinCompanero(this.dataset.comp)">
          ⚡ <strong>${esc(bajaHoy.companero_nombre)} está OUT hoy.</strong> Toca aquí para filtrar cómo rinde ${esc(jugador.nombre)} sin él (${mdata.prom_temporada} → ${bajaHoy.promedio_sin}).
        </div>`
      : "";

  const filasHtml = juegos
    .map((g) => {
      const val = Number(g.stats[mercado] ?? 0);
      const ok = val > lineaActual;
      return `
      <tr>
        <td>${esc(g.fecha)}</td>
        <td>${g.local ? "vs" : "@"} ${esc(g.rival)}</td>
        <td>${g.min}m</td>
        <td class="${ok ? "pl-hit" : "pl-miss"}"><strong>${val}</strong></td>
      </tr>`;
    })
    .join("");

  document.getElementById("proplab-modal-body").innerHTML = `
    <div class="pl-modal-header">
      <div>
        <h3>${esc(jugador.nombre)} <span class="sport-tag">${esc(jugador.equipo)} · ${esc(jugador.posicion)}</span></h3>
        <small>Minutos: ${jugador.min_l5} L5 · ${jugador.min_l10} L10 · ${jugador.min_l20} L20 · ${jugador.min_temporada} Temp.</small>
      </div>
      <button class="pl-close" onclick="cerrarModal()">✕</button>
    </div>

    <div class="pl-tabs">${tabsHtml}</div>

    ${alertaBaja}

    <div class="pl-split-box">
      <label for="sel-sin-comp">🔍 Simular rendimiento SIN un compañero:</label>
      <select id="sel-sin-comp" onchange="cambiarFiltroSinCompanero(this.value)">
        ${opcionesSin}
      </select>
    </div>

    <div class="pl-line-stepper">
      <span>Línea (${esc(mdata.fuente_cuota)}):</span>
      <div class="pl-stepper-controls">
        <button onclick="ajustarLineaModal(-0.5)">-0.5</button>
        <strong>${lineaActual}</strong>
        <button onclick="ajustarLineaModal(0.5)">+0.5</button>
      </div>
    </div>

    <div class="pl-kpi-grid" style="grid-template-columns: repeat(4, 1fr);">
      <div class="pl-kpi">
        <span>${splitActivo ? `SIN ${esc(splitActivo.companero_nombre)}` : "Temp."}</span>
        <strong>${promFiltro}</strong>
        <small>${splitActivo ? `${splitActivo.diferencial >= 0 ? "+" : ""}${splitActivo.diferencial}` : `${juegos.length}j`}</small>
      </div>
      <div class="pl-kpi">
        <span>L20 / L10</span>
        <strong>${mdata.prom_l20} / ${mdata.prom_l10}</strong>
        <small>L5: ${mdata.prom_l5}</small>
      </div>
      <div class="pl-kpi">
        <span>Over (&gt;${lineaActual})</span>
        <strong class="${hrOver >= 60 ? "pl-hit" : ""}">${hrOver}%</strong>
        <small>${esc(mdata.momio_over_txt)}</small>
      </div>
      <div class="pl-kpi">
        <span>Under (&lt;${lineaActual})</span>
        <strong class="${hrUnder >= 60 ? "pl-hit" : ""}">${hrUnder}%</strong>
        <small>${esc(mdata.momio_under_txt)}</small>
      </div>
    </div>

    <div class="pl-logs-wrapper">
      <table class="pl-logs-table">
        <thead>
          <tr><th>Fecha</th><th>Rival</th><th>Min</th><th>${esc(mdata.etiqueta)}</th></tr>
        </thead>
        <tbody>${filasHtml || '<tr><td colspan="4">Sin juegos en este filtro</td></tr>'}</tbody>
      </table>
    </div>
  `;
}

// Partidos sin cuota: muestra rendimiento reciente para que no desaparezcan
function tendenciasSinCuota(conCuota) {
  const clave = (d, a, b) => `${d.toUpperCase()} · ${[a, b].sort().join(" vs ")}`;
  const listos = new Set(conCuota.map((p) => clave(p.deporte, p.equipo, p.rival)));
  const juegos = {};
  (APP_DATA.jugadores_fichas || []).forEach((j) => {
    const k = clave(j.deporte, j.equipo, j.rival);
    if (listos.has(k) || (UI_STATE.sport !== "ALL" && j.deporte.toUpperCase() !== UI_STATE.sport)) return;
    // solo el mercado principal de los jugadores con más minutos
    const m = Object.values(j.mercados || {})[0];
    if (m) (juegos[k] = juegos[k] || []).push({ j, m });
  });
  return Object.entries(juegos).map(([k, filas]) => `
    <article class="pick-card">
      <div class="pick-header"><strong>${esc(k)}</strong><span class="pick-badge">Sin cuota</span></div>
      <table class="tend"><tr><th>Jugador</th><th>Mercado</th><th>Prom. L5</th><th>Prom. L10</th></tr>
      ${filas.sort((a, b) => b.j.min_l10 - a.j.min_l10).slice(0, 6).map(({ j, m }) =>
        `<tr><td>${esc(j.nombre)} (${esc(j.equipo)})</td><td>${esc(m.etiqueta)}</td><td>${m.prom_l5}</td><td>${m.prom_l10}</td></tr>`).join("")}
      </table>
    </article>`).join("");
}

