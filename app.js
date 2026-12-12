/* PropLab PRO v3 - Motor Analítico Completo (Linemate + Momios Reales + Análisis de Partidos + Herramientas Pro) */
(() => {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const f1 = x => (Math.round((Number(x) || 0) * 10) / 10).toString();
  const f2 = x => (Math.round((Number(x) || 0) * 100) / 100).toFixed(2);
  const mean = arr => arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : 0;
  const fmtOdds = o => (o === null || o === undefined || Number.isNaN(Number(o))) ? 'Sin momio' : (Number(o) > 0 ? `+${Math.round(o)}` : `${Math.round(o)}`);
  const implProb = o => (!o || Number(o) === 0) ? null : (Number(o) > 0 ? 100 / (Number(o) + 100) : (-Number(o)) / (-Number(o) + 100));
  const amerToDec = o => (!o || Number(o) === 0) ? 1.909 : (Number(o) > 0 ? 1 + Number(o) / 100 : 1 + 100 / (-Number(o)));
  const probToAmer = p => {
    if (!p || p <= 0.01 || p >= 0.99) return 0;
    return p >= 0.5 ? -Math.round((p / (1 - p)) * 100) : Math.round(((1 - p) / p) * 100);
  };

  // Normal CDF aproximada para probabilidades de props
  function normCdf(z) {
    const t = 1 / (1 + 0.2316419 * Math.abs(z));
    const d = 0.3989423 * Math.exp(-z * z / 2);
    const p = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274))));
    return z > 0 ? 1 - p : p;
  }

  function poissonOver(mu, line) {
    const kMax = Math.floor(line);
    let term = Math.exp(-Math.max(0.05, mu));
    let cdf = term;
    for (let k = 1; k <= kMax; k++) {
      term = term * mu / k;
      cdf += term;
    }
    return Math.max(0.01, Math.min(0.99, 1 - cdf));
  }

  const MKT_NAMES = {
    pts: 'Puntos', reb: 'Rebotes', ast: 'Asistencias', tpm: 'Triples',
    pra: 'Pts+Reb+Ast', pr: 'Pts+Reb', pa: 'Pts+Ast', ra: 'Reb+Ast',
    stl: 'Robos', blk: 'Tapones',
    g: 'Goles', as: 'Asistencias', pt: 'Puntos NHL', sog: 'Tiros a Puerta', ppp: 'Pts Power Play', sv: 'Atajadas Portero',
    pass: 'Yardas Pase', comp: 'Pases Completos', pass_td: 'TDs Pase',
    rush: 'Yardas Carrera', carries: 'Acarreos', rec_yds: 'Yardas Recepción', rec: 'Recepciones',
    rush_rec: 'Yardas Totales', td: 'Touchdown Anytime'
  };

  const SPORT_MKTS = {
    NBA: ['all', 'pts', 'reb', 'ast', 'tpm', 'pra', 'pr', 'pa', 'ra', 'stl', 'blk'],
    NHL: ['all', 'sog', 'pt', 'g', 'as', 'ppp', 'sv'],
    NFL: ['all', 'pass', 'rush', 'rec_yds', 'rec', 'rush_rec', 'comp', 'pass_td', 'td']
  };

  const LS = {
    get(k, def) {
      try {
        const v = localStorage.getItem('pl3_' + k);
        return v ? JSON.parse(v) : def;
      } catch { return def; }
    },
    set(k, v) {
      try { localStorage.setItem('pl3_' + k, JSON.stringify(v)); } catch {}
    }
  };

  const state = {
    tab: 'picks',
    sport: 'NBA',
    day: 'all', // 'all', '0', '1', '2'
    mkt: 'all',
    win: '10', // '5', '10', '15', '20', 'h2h', 'season', 'venue'
    sort: 'ev',
    q: '',
    onlyReal: false,
    minHit: 0,
    picksFilter: 'all',
    theme: LS.get('theme', 'dark'),
    bankroll: LS.get('bankroll', { amount: 5000, currency: 'MXN', kelly: 0.25 }),
    slip: LS.get('slip', []),
    slipMode: 'straight', // 'straight' | 'parlay'
    history: LS.get('history', []),
    customLines: {}, // key -> { line, over, under }
    data: { NBA: [], NHL: [], NFL: [], days: [], momios_status: '', updated: '' },
    equipos: { leagues: { NBA: { teams: {}, next: [] }, NHL: { teams: {}, next: [] }, NFL: { teams: {}, next: [] } } },
    picks: { matches: [] }
  };

  function applyTheme() {
    document.documentElement.setAttribute('data-theme', state.theme);
    $('btn-theme').textContent = state.theme === 'dark' ? '☀️' : '🌙';
  }

  function updateBankrollHeader() {
    const b = state.bankroll;
    $('hdr-bankroll').textContent = `$${Number(b.amount).toLocaleString('es-MX')} ${b.currency}`;
  }

  function kellyAmount(prob, americanOdds) {
    if (!americanOdds || !prob || prob <= 0 || prob >= 1) return 0;
    const dec = amerToDec(americanOdds);
    const b = dec - 1;
    const q = 1 - prob;
    const f = (b * prob - q) / b;
    if (f <= 0) return 0;
    const frac = state.bankroll.kelly === 'flat' ? 0.01 : Math.min(0.08, f * Number(state.bankroll.kelly));
    return Math.round(state.bankroll.amount * frac);
  }

  function dayBadge(offset) {
    if (offset === 0) return '<span class="badge green">Hoy</span>';
    if (offset === 1) return '<span class="badge blue">Mañana</span>';
    return '<span class="badge">Pasado mañana</span>';
  }

  // Filtra log según ventana estilo Linemate
  function getWindowLog(player, win) {
    const cur = player.log.filter(g => g.cur);
    const base = cur.length >= 3 ? cur : player.log;
    if (win === '5') return base.slice(0, 5);
    if (win === '10') return base.slice(0, 10);
    if (win === '15') return base.slice(0, 15);
    if (win === '20') return base.slice(0, 20);
    if (win === 'h2h') return player.log.filter(g => g.opp === player.opp).slice(0, 10);
    if (win === 'venue') return base.filter(g => g.home === player.home).slice(0, 15);
    return base;
  }

  function calcHit(logs, mkt, line, side) {
    const valid = logs.filter(g => g[mkt] !== undefined && g[mkt] !== line);
    const hits = valid.filter(g => side === 'over' ? g[mkt] > line : g[mkt] < line).length;
    return { h: hits, n: valid.length, pct: valid.length ? Math.round((hits / valid.length) * 100) : 0 };
  }

  // Motor analítico por jugador y prop (pondera L5, L10, Temporada, DvP, Local/Visita y Bajas confirmadas OUT/IR)
  function analyzeProp(player, prop, customOverride = null) {
    const cKey = `${player.sport}_${player.id}_${prop.m}`;
    const ov = customOverride || state.customLines[cKey] || {};
    const line = ov.line !== undefined ? Number(ov.line) : Number(prop.line);
    const overOdds = ov.over !== undefined ? ov.over : prop.over;
    const underOdds = ov.under !== undefined ? ov.under : prop.under;
    const hasReal = ov.line !== undefined || Boolean(prop.has_real_odds);

    const curLogs = player.log.filter(g => g.cur);
    const logs = curLogs.length >= 3 ? curLogs : player.log;
    const vals = logs.map(g => Number(g[prop.m] || 0));
    const l5 = vals.slice(0, 5);
    const l10 = vals.slice(0, 10);
    const venueLogs = logs.filter(g => g.home === player.home).map(g => Number(g[prop.m] || 0));
    const h2hLogs = player.log.filter(g => g.opp === player.opp).map(g => Number(g[prop.m] || 0));

    let proj = 0.40 * mean(l5) + 0.35 * mean(l10) + 0.25 * mean(vals);
    if (venueLogs.length >= 3) proj = 0.85 * proj + 0.15 * mean(venueLogs);
    if (h2hLogs.length >= 2) proj = 0.90 * proj + 0.10 * mean(h2hLogs);

    // Ajuste Defensa vs Posición (DvP)
    const dvp = (player.dvp || {})[prop.m];
    if (dvp && dvp.avg > 0) {
      const ratio = Math.max(0.86, Math.min(1.16, dvp.allowed / dvp.avg));
      proj *= (1 + (ratio - 1) * 0.45);
    }

    // Ajuste por compañeros confirmados OUT / IR / Suspendido (máximo +-18%)
    let injuryBoostPct = 0;
    const activeOuts = (player.imp || []).filter(i => i.out && i.d && i.d[prop.m]);
    for (const imp of activeOuts) {
      const [withAvg, withoutAvg] = imp.d[prop.m];
      if (withAvg > 0 && imp.n >= 2) {
        const weight = Math.min(1, imp.n / 6);
        const rawDelta = (withoutAvg - withAvg) / withAvg;
        injuryBoostPct += Math.max(-0.15, Math.min(0.18, rawDelta * weight));
      }
    }
    injuryBoostPct = Math.max(-0.18, Math.min(0.20, injuryBoostPct));
    proj = Math.max(0.1, proj * (1 + injuryBoostPct));

    // Probabilidad Over / Under
    const isDiscreteLow = ['tpm', 'g', 'as', 'pt', 'td', 'pass_td', 'stl', 'blk', 'ppp'].includes(prop.m) && proj < 4.5;
    let pOver;
    if (isDiscreteLow) {
      pOver = poissonOver(proj, line);
    } else {
      const sd = Math.max(0.8, Number(prop.std) || proj * 0.32);
      pOver = 1 - normCdf((line - proj) / sd);
    }
    pOver = Math.max(0.04, Math.min(0.96, pOver));
    const pUnder = 1 - pOver;

    // Elegir mejor lado según +EV si hay momios reales, o probabilidad modelo si no hay momios aún
    const impO = implProb(overOdds);
    const impU = implProb(underOdds);
    let bestSide = pOver >= pUnder ? 'over' : 'under';
    let edgeOver = impO ? (pOver - impO) * 100 : (pOver - 0.524) * 100;
    let edgeUnder = impU ? (pUnder - impU) * 100 : (pUnder - 0.524) * 100;

    if (impO || impU) {
      bestSide = edgeOver >= edgeUnder ? 'over' : 'under';
    }

    const prob = bestSide === 'over' ? pOver : pUnder;
    const odds = bestSide === 'over' ? overOdds : underOdds;
    const imp = bestSide === 'over' ? impO : impU;
    const edge = bestSide === 'over' ? edgeOver : edgeUnder;
    const kelly = kellyAmount(prob, odds);

    // Índice de consistencia (coeficiente de variación)
    const cv = proj > 0 ? (Number(prop.std) || 1) / proj : 1;
    const consistency = cv <= 0.28 ? 'Alta' : cv <= 0.45 ? 'Media' : 'Volátil';

    const winLogs = getWindowLog(player, state.win);
    const hitInfo = calcHit(winLogs, prop.m, line, bestSide);

    return {
      line,
      overOdds,
      underOdds,
      hasReal,
      proj: Math.round(proj * 10) / 10,
      pOver,
      pUnder,
      bestSide,
      prob,
      odds,
      imp,
      edge: Math.round(edge * 10) / 10,
      kelly,
      injuryBoostPct: Math.round(injuryBoostPct * 100),
      activeOuts,
      consistency,
      hitInfo,
      fairOdds: probToAmer(prob),
    };
  }

  function buildPlayerNarrative(player, prop, a) {
    const name = MKT_NAMES[prop.m] || prop.m;
    const sideLabel = a.bestSide === 'over' ? 'MÁS DE (Over)' : 'MENOS DE (Under)';
    const l5Avg = mean(player.log.filter(g => g.cur).slice(0, 5).map(g => Number(g[prop.m] || 0)));
    const dvp = (player.dvp || {})[prop.m];
    const parts = [];

    if (player.inj) {
      parts.push(`⚠️ Reporte médico de ${player.name}: ${player.inj}${player.inj_detail ? ' (' + player.inj_detail + ')' : ''}.`);
    }
    parts.push(`Proyección del modelo: ${f1(a.proj)} ${name} vs línea ${a.line} (${sideLabel} con ${Math.round(a.prob * 100)}% de probabilidad). Promedio L5: ${f1(l5Avg)}.`);

    if (a.activeOuts.length) {
      const compNames = a.activeOuts.map(c => `${c.name} (${f1(c.d[prop.m][1])} sin él vs ${f1(c.d[prop.m][0])} con él)`).join(', ');
      parts.push(`🩹 Impacto por bajas confirmadas: fuera ${compNames}, ajustando proyección ${a.injuryBoostPct >= 0 ? '+' : ''}${a.injuryBoostPct}%.`);
    }
    if (dvp) {
      const tag = dvp.rank >= 22 ? 'defensa muy permeable' : dvp.rank <= 8 ? 'defensa top muy cerrada' : 'defensa promedio';
      parts.push(`🛡️ Rival ${player.opp} es #${dvp.rank}/${dvp.of} vs ${player.pos} (${tag}: permite ${f1(dvp.allowed)} vs ${f1(dvp.avg)} liga).`);
    }
    if (a.hasReal && a.odds) {
      parts.push(`💰 Momio real ${fmtOdds(a.odds)} (${prop.book || 'Casa'}) implica ${Math.round(a.imp * 100)}% vs ${Math.round(a.prob * 100)}% del modelo → Ventaja ${a.edge >= 0 ? '+' : ''}${f1(a.edge)}%.`);
    }
    return parts.join(' ');
  }

  // ==================== RENDERIZADO DE VISTAS ====================

  function matchDayFilter(dayOffset) {
    if (state.day === 'all') return true;
    return Number(dayOffset) === Number(state.day);
  }

  function renderPicksView() {
    const sportPlayers = (state.data[state.sport] || []).filter(p => matchDayFilter(p.day_offset));
    const sportMatches = (state.picks.matches || []).filter(m => m.league === state.sport && matchDayFilter(m.day_offset));

    let items = [];

    // 1. Evaluar todas las props de jugadores
    for (const p of sportPlayers) {
      if (p.inj_severity === 'out') continue; // No recomendar jugadores confirmados fuera
      for (const prop of p.props) {
        const a = analyzeProp(p, prop);
        if (a.prob < 0.54 && a.edge < 2.5) continue;
        items.push({
          type: 'player',
          day_offset: p.day_offset,
          time: p.time,
          hasReal: a.hasReal,
          edge: a.edge,
          prob: a.prob,
          injuryBoost: a.injuryBoostPct,
          streak: a.bestSide === 'over' ? (prop.streak_over || 0) : (prop.streak_under || 0),
          player: p,
          prop,
          analysis: a,
        });
      }
    }

    // 2. Evaluar apuestas de partidos (+EV en ML, Hándicap, Total)
    for (const m of sportMatches) {
      for (const vb of (m.value_bets || [])) {
        items.push({
          type: 'game',
          day_offset: m.day_offset,
          time: m.time,
          hasReal: true,
          edge: vb.edge,
          prob: vb.model_prob / 100,
          injuryBoost: 0,
          streak: 0,
          match: m,
          vb,
        });
      }
    }

    // Filtros rápidos
    if (state.picksFilter === 'real') items = items.filter(x => x.hasReal);
    if (state.picksFilter === 'player') items = items.filter(x => x.type === 'player');
    if (state.picksFilter === 'game') items = items.filter(x => x.type === 'game');
    if (state.picksFilter === 'injury') items = items.filter(x => x.injuryBoost >= 5);
    if (state.picksFilter === 'streak') items = items.filter(x => x.streak >= 4);

    // Ordenar: primero momios reales con mayor +EV, luego probabilidad
    items.sort((x, y) => (Number(y.hasReal) - Number(x.hasReal)) || (y.edge - x.edge) || (y.prob - x.prob));
    const topItems = items.slice(0, 24);

    const chips = [
      ['all', 'Todos los Picks'],
      ['real', '✅ Solo Momios Reales'],
      ['player', '👤 Player Props'],
      ['game', '🏟️ Partidos (ML/Spread/Total)'],
      ['injury', '🩹 Boost por Lesión'],
      ['streak', '🔥 Racha 4+'],
    ].map(([k, lbl]) => `<button class="chip ${state.picksFilter === k ? 'on' : ''}" data-pfilter="${k}">${lbl}</button>`).join('');

    if (!topItems.length) {
      return `
        <div class="filter-bar">${chips}</div>
        <div class="empty-box">
          <strong>No hay picks con estos filtros en ${state.sport} para el rango elegido.</strong>
          <p class="sub">Prueba cambiando el filtro de días a «3 Días» o revisa otra liga (NBA, NHL, NFL).</p>
        </div>`;
    }

    const cards = topItems.map(item => {
      if (item.type === 'game') {
        const { match: m, vb } = item;
        const stake = kellyAmount(vb.model_prob / 100, vb.odds);
        return `
          <article class="card">
            <div class="card-header">
              <div>
                <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                  ${dayBadge(m.day_offset)}
                  <span class="badge blue">PARTIDO · ${esc(vb.market)}</span>
                  <span class="badge green">MOMIO REAL · ${esc(vb.book)}</span>
                </div>
                <div class="player-name" style="margin-top:6px">${esc(m.away_name)} @ ${esc(m.home_name)}</div>
                <div class="sub">${esc(m.time)} MST · Marcador proyectado: <strong>${esc(m.score)}</strong></div>
              </div>
              <span class="badge green" style="font-size:13px">+${f1(vb.edge)}% EV</span>
            </div>

            <div style="margin-top:10px;font-size:15px">
              Pick: <strong class="g">${esc(vb.pick)}</strong> · Momio: <strong>${fmtOdds(vb.odds)}</strong>
            </div>

            <div class="kpi-grid">
              <div><span class="kpi-val g">${vb.model_prob}%</span><span class="kpi-lbl">Modelo</span></div>
              <div><span class="kpi-val">${vb.imp_prob}%</span><span class="kpi-lbl">Implícita</span></div>
              <div><span class="kpi-val g">+${f1(vb.edge)}%</span><span class="kpi-lbl">Ventaja</span></div>
              <div><span class="kpi-val a">$${stake}</span><span class="kpi-lbl">Kelly (${state.bankroll.currency})</span></div>
            </div>

            <div class="reason-box">${esc(m.narrative)}</div>

            <div class="card-actions">
              <button class="btn-ghost" data-open-game="${esc(m.id)}">📊 Ver Partido</button>
              <button class="btn-primary" data-add-game="${esc(m.id)}|${esc(vb.market)}|${esc(vb.pick)}|${vb.odds}|${vb.model_prob / 100}">+ Al Boleto</button>
            </div>
          </article>`;
      }

      const { player: p, prop, analysis: a, streak } = item;
      const tier = a.edge >= 8 && a.hasReal ? ['ÉLITE A+', 'green'] : a.edge >= 4 ? ['FUERTE A', 'green'] : ['VALOR B', 'blue'];
      const movTxt = prop.mov
        ? (prop.mov.line !== prop.line
          ? `<span class="badge amber">↕ Línea ${prop.mov.line} → ${prop.line}</span>`
          : `<span class="badge amber">↕ Momio ${fmtOdds(prop.mov[a.bestSide])} → ${fmtOdds(a.odds)}</span>`)
        : '';

      return `
        <article class="card">
          <div class="card-header">
            <div class="player-meta">
              <div class="avatar">${esc(p.team)}</div>
              <div style="min-width:0">
                <div class="player-name">${esc(p.name)} <span class="sub">(${esc(p.pos)})</span></div>
                <div class="sub">${p.home ? 'vs' : '@'} ${esc(p.opp)} · ${esc(p.time)} MST</div>
              </div>
            </div>
            <span class="badge ${tier[1]}">${tier[0]}</span>
          </div>

          <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:8px">
            ${dayBadge(p.day_offset)}
            ${a.hasReal ? `<span class="badge green">REAL · ${esc(prop.book || 'Casa')}</span>` : `<span class="badge">Línea Estadística</span>`}
            ${streak >= 3 ? `<span class="badge amber">🔥 Racha ${streak}</span>` : ''}
            ${a.injuryBoostPct >= 5 ? `<span class="badge green">🩹 +${a.injuryBoostPct}% por baja</span>` : ''}
            ${p.inj ? `<span class="badge red">⚠ ${esc(p.inj)}</span>` : ''}
            ${movTxt}
          </div>

          <div style="margin-top:10px;font-size:15px">
            <strong class="${a.bestSide === 'over' ? 'g' : 'r'}">${a.bestSide === 'over' ? 'MÁS DE' : 'MENOS DE'} ${a.line}</strong>
            ${esc(MKT_NAMES[prop.m] || prop.m)}
            · <strong>${fmtOdds(a.odds)}</strong>
          </div>

          <div class="kpi-grid">
            <div><span class="kpi-val g">${f1(a.proj)}</span><span class="kpi-lbl">Proyección</span></div>
            <div><span class="kpi-val">${Math.round(a.prob * 100)}%</span><span class="kpi-lbl">Prob. Modelo</span></div>
            <div><span class="kpi-val ${a.edge >= 0 ? 'g' : 'r'}">${a.edge >= 0 ? '+' : ''}${f1(a.edge)}%</span><span class="kpi-lbl">Ventaja</span></div>
            <div><span class="kpi-val a">${a.kelly > 0 ? '$' + a.kelly : '—'}</span><span class="kpi-lbl">Kelly ${state.bankroll.currency}</span></div>
          </div>

          <div class="reason-box">${esc(buildPlayerNarrative(p, prop, a))}</div>

          <div class="card-actions">
            <button class="btn-ghost" data-open-player="${esc(p.sport)}|${esc(p.id)}|${esc(prop.m)}">📈 Gráfica y Líneas</button>
            <button class="btn-primary" data-add-prop="${esc(p.sport)}|${esc(p.id)}|${esc(prop.m)}|${a.bestSide}">+ Al Boleto</button>
          </div>
        </article>`;
    }).join('');

    return `
      <div class="filter-bar">${chips}</div>
      <div class="grid-cards">${cards}</div>`;
  }

  function renderPlayersView() {
    const sportPlayers = (state.data[state.sport] || []).filter(p => matchDayFilter(p.day_offset));
    const qNorm = state.q.trim().toLowerCase();

    const mktChips = (SPORT_MKTS[state.sport] || ['all']).map(m =>
      `<button class="chip ${state.mkt === m ? 'on' : ''}" data-mkt="${m}">${m === 'all' ? 'Todos los Mercados' : (MKT_NAMES[m] || m)}</button>`
    ).join('');

    const winChips = [
      ['5', 'L5'], ['10', 'L10'], ['15', 'L15'], ['20', 'L20'],
      ['h2h', 'H2H'], ['venue', 'Local/Visita'], ['season', 'Temporada']
    ].map(([w, lbl]) => `<button class="chip ${state.win === w ? 'on' : ''}" data-win="${w}">${lbl}</button>`).join('');

    let rows = [];
    for (const p of sportPlayers) {
      if (qNorm && !p.name.toLowerCase().includes(qNorm) && !p.team.toLowerCase().includes(qNorm) && !p.opp.toLowerCase().includes(qNorm)) {
        continue;
      }
      for (const prop of p.props) {
        if (state.mkt !== 'all' && prop.m !== state.mkt) continue;
        const a = analyzeProp(p, prop);
        if (state.onlyReal && !a.hasReal) continue;
        if (state.minHit > 0 && a.hitInfo.pct < state.minHit) continue;
        rows.push({ p, prop, a });
      }
    }

    rows.sort((x, y) => {
      if (state.sort === 'hit') return (y.a.hitInfo.pct - x.a.hitInfo.pct) || (y.a.edge - x.a.edge);
      if (state.sort === 'streak') return ((y.prop.streak_over || 0) - (x.prop.streak_over || 0)) || (y.a.edge - x.a.edge);
      if (state.sort === 'injury') return (y.a.injuryBoostPct - x.a.injuryBoostPct) || (y.a.edge - x.a.edge);
      return (Number(y.a.hasReal) - Number(x.a.hasReal)) || (y.a.edge - x.a.edge);
    });

    const visible = rows.slice(0, 60);

    const toolbar = `
      <div class="filter-bar">
        <input id="inp-search" placeholder="🔍 Buscar jugador, equipo o rival..." value="${esc(state.q)}" style="flex:1;min-width:190px">
        <select id="sel-sort">
          <option value="ev" ${state.sort === 'ev' ? 'selected' : ''}>Orden: Mayor Ventaja (+EV)</option>
          <option value="hit" ${state.sort === 'hit' ? 'selected' : ''}>Orden: Mayor Hit Rate %</option>
          <option value="streak" ${state.sort === 'streak' ? 'selected' : ''}>Orden: Racha Activa</option>
          <option value="injury" ${state.sort === 'injury' ? 'selected' : ''}>Orden: Boost por Lesión</option>
        </select>
      </div>
      <div class="filter-bar">${mktChips}</div>
      <div class="filter-bar">
        ${winChips}
        <button class="chip ${state.onlyReal ? 'on' : ''}" id="btn-only-real">✅ Solo Momios Reales</button>
        <button class="chip ${state.minHit === 70 ? 'on' : ''}" id="btn-min-hit">🎯 Hit ≥ 70%</button>
      </div>`;

    if (!visible.length) {
      return toolbar + `<div class="empty-box"><strong>Sin jugadores que coincidan con los filtros.</strong><p class="sub">Desactiva «Solo Momios Reales» o «Hit ≥ 70%», o amplía el filtro de días.</p></div>`;
    }

    const cards = visible.map(({ p, prop, a }) => {
      const hitColor = a.hitInfo.pct >= 70 ? 'g' : a.hitInfo.pct <= 40 ? 'r' : 'a';
      return `
        <article class="card">
          <div class="card-header">
            <div class="player-meta">
              <div class="avatar">${esc(p.team)}</div>
              <div style="min-width:0">
                <div class="player-name">${esc(p.name)} <span class="sub">${esc(p.pos)}</span></div>
                <div class="sub">${p.home ? 'vs' : '@'} ${esc(p.opp)} · ${esc(p.time)} MST</div>
              </div>
            </div>
            ${dayBadge(p.day_offset)}
          </div>

          <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:8px">
            ${a.hasReal ? `<span class="badge green">REAL · ${esc(prop.book || 'Casa')}</span>` : `<span class="badge">Línea Ref.</span>`}
            ${p.inj ? `<span class="badge red">⚠ ${esc(p.inj)}</span>` : ''}
            ${a.injuryBoostPct >= 5 ? `<span class="badge green">🩹 +${a.injuryBoostPct}% por baja</span>` : ''}
            <span class="badge">Consistencia: ${a.consistency}</span>
          </div>

          <div style="margin-top:10px;display:flex;justify-content:space-between;align-items:center">
            <div>
              <strong class="${a.bestSide === 'over' ? 'g' : 'r'}" style="font-size:15px">${a.bestSide === 'over' ? 'Over' : 'Under'} ${a.line}</strong>
              <span>${esc(MKT_NAMES[prop.m] || prop.m)}</span>
            </div>
            <div style="text-align:right">
              <strong style="font-size:15px">${fmtOdds(a.odds)}</strong>
              <div class="sub">Fair: ${fmtOdds(a.fairOdds)}</div>
            </div>
          </div>

          <div class="kpi-grid">
            <div><span class="kpi-val ${hitColor}">${a.hitInfo.pct}%</span><span class="kpi-lbl">Hit (${a.hitInfo.h}/${a.hitInfo.n})</span></div>
            <div><span class="kpi-val g">${f1(a.proj)}</span><span class="kpi-lbl">Proyección</span></div>
            <div><span class="kpi-val ${a.edge >= 0 ? 'g' : 'r'}">${a.edge >= 0 ? '+' : ''}${f1(a.edge)}%</span><span class="kpi-lbl">Ventaja</span></div>
            <div><span class="kpi-val a">${a.kelly > 0 ? '$' + a.kelly : '—'}</span><span class="kpi-lbl">Kelly</span></div>
          </div>

          <div class="card-actions">
            <button class="btn-ghost" data-open-player="${esc(p.sport)}|${esc(p.id)}|${esc(prop.m)}">📊 Gráfica + Alt Lines</button>
            <button class="btn-primary" data-add-prop="${esc(p.sport)}|${esc(p.id)}|${esc(prop.m)}|${a.bestSide}">+ Boleto</button>
          </div>
        </article>`;
    }).join('');

    return toolbar + `<div class="grid-cards">${cards}</div>`;
  }

  function renderGamesView() {
    const matches = (state.picks.matches || []).filter(m => m.league === state.sport && matchDayFilter(m.day_offset));
    if (!matches.length) {
      return `<div class="empty-box"><strong>No hay partidos programados de ${state.sport} en el filtro seleccionado.</strong><p class="sub">Selecciona «3 Días» o cambia de liga arriba.</p></div>`;
    }

    return `<div class="grid-cards">${matches.map(m => {
      const sim = m.sim || {};
      const odds = m.odds || {};
      const pHome = Math.round((sim.p_home || 0.5) * 100);
      const pAway = 100 - pHome;
      const hOuts = (m.injuries?.home || []).filter(x => x.severity === 'out');
      const aOuts = (m.injuries?.away || []).filter(x => x.severity === 'out');
      const doubts = [...(m.injuries?.home || []), ...(m.injuries?.away || [])].filter(x => x.severity === 'doubtful' || x.severity === 'questionable');

      let oddsRows = '';
      if (odds.h2h) {
        oddsRows += `
          <tr>
            <td><strong>Moneyline</strong></td>
            <td>${esc(m.away)}: <strong>${fmtOdds(odds.h2h.away)}</strong> <span class="sub">(${esc(odds.h2h.away_book)})</span></td>
            <td>${esc(m.home)}: <strong>${fmtOdds(odds.h2h.home)}</strong> <span class="sub">(${esc(odds.h2h.home_book)})</span></td>
          </tr>`;
      }
      if (odds.spread) {
        oddsRows += `
          <tr>
            <td><strong>Hándicap</strong></td>
            <td>${esc(m.away)} ${odds.spread.away_line > 0 ? '+' : ''}${odds.spread.away_line} (<strong>${fmtOdds(odds.spread.away_odds)}</strong>)</td>
            <td>${esc(m.home)} ${odds.spread.home_line > 0 ? '+' : ''}${odds.spread.home_line} (<strong>${fmtOdds(odds.spread.home_odds)}</strong>)</td>
          </tr>`;
      }
      if (odds.total) {
        oddsRows += `
          <tr>
            <td><strong>Total (${odds.total.line})</strong></td>
            <td>Over: <strong>${fmtOdds(odds.total.over)}</strong> <span class="sub">(${Math.round((sim.p_over || 0.5) * 100)}% mod)</span></td>
            <td>Under: <strong>${fmtOdds(odds.total.under)}</strong> <span class="sub">(${Math.round((sim.p_under || 0.5) * 100)}% mod)</span></td>
          </tr>`;
      }

      return `
        <article class="card">
          <div class="card-header">
            <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
              ${dayBadge(m.day_offset)}
              <span class="badge">${esc(m.time)} MST</span>
              ${sim.b2b_away ? `<span class="badge amber">⚠ ${esc(m.away)} B2B</span>` : ''}
              ${sim.b2b_home ? `<span class="badge amber">⚠ ${esc(m.home)} B2B</span>` : ''}
            </div>
            <span class="badge ${m.confidence === 'Alta' ? 'green' : m.confidence === 'Media' ? 'blue' : ''}">Confianza: ${esc(m.confidence)}</span>
          </div>

          <div class="score-banner">
            <div class="team-col">
              <strong>${esc(m.away_name)}</strong>
              <span class="sub">Visita (${esc(m.away_rec || '—')})</span>
            </div>
            <div>
              <div class="proj-score">${m.league === 'NHL' ? `${f1(sim.proj_a)} - ${f1(sim.proj_h)}` : `${Math.round(sim.proj_a)} - ${Math.round(sim.proj_h)}`}</div>
              <span class="sub">Total proy: ${f1(sim.proj_total)}</span>
            </div>
            <div class="team-col">
              <strong>${esc(m.home_name)}</strong>
              <span class="sub">Local (${esc(m.home_rec || '—')})</span>
            </div>
          </div>

          <div style="display:flex;justify-content:space-between;font-size:12px;font-weight:700">
            <span class="r">${esc(m.away)} ${pAway}%</span>
            <span>Simulación 10,000 juegos</span>
            <span class="g">${esc(m.home)} ${pHome}%</span>
          </div>
          <div class="prob-bar"><div class="prob-fill" style="width:${pHome}%"></div></div>

          ${oddsRows
            ? `<table class="odds-table"><thead><tr><th>Mercado</th><th>Visita</th><th>Local</th></tr></thead><tbody>${oddsRows}</tbody></table>`
            : `<div class="sub" style="margin-top:8px">Sin momios publicados aún para este partido.</div>`}

          <div class="reason-box" style="margin-top:10px">
            <strong>¿Por qué pasará esto?</strong><br>${esc(m.narrative)}
          </div>

          ${(hOuts.length || aOuts.length || doubts.length) ? `
            <div class="inj-list">
              ${aOuts.map(x => `<span class="badge red">OUT ${esc(m.away)}: ${esc(x.name)}</span>`).join('')}
              ${hOuts.map(x => `<span class="badge red">OUT ${esc(m.home)}: ${esc(x.name)}</span>`).join('')}
              ${doubts.slice(0, 4).map(x => `<span class="badge amber">Duda: ${esc(x.name)}</span>`).join('')}
            </div>` : ''}

          <div class="card-actions">
            <button class="btn-ghost" data-open-game="${esc(m.id)}">📊 Tendencias Equipos y Bajas</button>
            ${(m.value_bets && m.value_bets[0])
              ? `<button class="btn-primary" data-add-game="${esc(m.id)}|${esc(m.value_bets[0].market)}|${esc(m.value_bets[0].pick)}|${m.value_bets[0].odds}|${m.value_bets[0].model_prob / 100}">+ ${esc(m.value_bets[0].pick)}</button>`
              : ''}
          </div>
        </article>`;
    }).join('')}</div>`;
  }

  function renderTrendsView() {
    const sportPlayers = (state.data[state.sport] || []).filter(p => matchDayFilter(p.day_offset) && p.inj_severity !== 'out');
    const hotStreaks = [];
    const injuryBoosts = [];
    const dvpMismatches = [];

    for (const p of sportPlayers) {
      for (const prop of p.props) {
        const a = analyzeProp(p, prop);
        if ((prop.streak_over || 0) >= 4) {
          hotStreaks.push({ p, prop, a, streak: prop.streak_over });
        }
        if (a.injuryBoostPct >= 8) {
          injuryBoosts.push({ p, prop, a });
        }
        const dvp = (p.dvp || {})[prop.m];
        if (dvp && dvp.rank >= dvp.of - 4 && a.prob >= 0.56) {
          dvpMismatches.push({ p, prop, a, dvp });
        }
      }
    }

    hotStreaks.sort((x, y) => y.streak - x.streak || y.a.edge - x.a.edge);
    injuryBoosts.sort((x, y) => y.a.injuryBoostPct - x.a.injuryBoostPct);
    dvpMismatches.sort((x, y) => y.dvp.rank - x.dvp.rank);

    const section = (title, subtitle, list, badgeFn) => `
      <section class="card" style="margin-bottom:12px">
        <h3 style="margin:0 0 2px">${title}</h3>
        <p class="sub" style="margin:0 0 10px">${subtitle}</p>
        ${list.length ? list.slice(0, 8).map(({ p, prop, a, streak, dvp }) => `
          <div class="slip-item">
            <div>
              <strong>${esc(p.name)}</strong> <span class="sub">(${esc(p.team)} ${p.home ? 'vs' : '@'} ${esc(p.opp)} · ${esc(p.time)})</span>
              <div class="sub">Over ${a.line} ${esc(MKT_NAMES[prop.m] || prop.m)} · Proy: <strong class="g">${f1(a.proj)}</strong> · ${fmtOdds(a.odds)}</div>
            </div>
            <div style="display:flex;gap:6px;align-items:center">
              ${badgeFn({ p, prop, a, streak, dvp })}
              <button class="btn-ghost" data-open-player="${esc(p.sport)}|${esc(p.id)}|${esc(prop.m)}">Ver</button>
            </div>
          </div>`).join('') : '<p class="sub">Sin alertas activas en este bloque para los filtros actuales.</p>'}
      </section>`;

    return `
      ${section('🔥 Rachas Calientes Activas (4+ juegos seguidos)', 'Jugadores que han superado su línea en 4 o más partidos consecutivos.', hotStreaks, x => `<span class="badge amber">🔥 ${x.streak} seguidos</span>`)}
      ${section('🩹 Beneficiarios Directos por Lesión (Usage Boost)', 'Compañeros clave confirmados OUT/IR hoy que disparan el volumen del jugador.', injuryBoosts, x => `<span class="badge green">+${x.a.injuryBoostPct}% Boost</span>`)}
      ${section('🎯 Mejores Matchups Defensa vs Posición (Top 5 más débiles)', 'Rivales que más puntos/estadísticas permiten a la posición del jugador.', dvpMismatches, x => `<span class="badge blue">DvP #${x.dvp.rank}/${x.dvp.of}</span>`)}
    `;
  }

  function renderToolsView() {
    const b = state.bankroll;
    const H = state.history;
    const settled = H.filter(x => x.res === 'W' || x.res === 'L');
    const wins = settled.filter(x => x.res === 'W').length;
    const netProfit = H.reduce((acc, x) => acc + (Number(x.profit) || 0), 0);
    const totalStaked = settled.reduce((acc, x) => acc + (Number(x.stake) || 0), 0);
    const roi = totalStaked > 0 ? ((netProfit / totalStaked) * 100).toFixed(1) : '0.0';

    return `
      <div class="tools-grid">
        <section class="card">
          <h3 style="margin:0 0 6px">💰 Gestión de Bankroll y Criterio de Kelly</h3>
          <p class="sub">Calcula automáticamente cuánto apostar en cada pick según tu capital real.</p>
          <div class="form-row">
            <label>Bankroll Actual</label>
            <input id="bk-amount" type="number" value="${b.amount}" min="100" step="100">
          </div>
          <div class="form-row">
            <label>Moneda</label>
            <select id="bk-currency">
              <option value="MXN" ${b.currency === 'MXN' ? 'selected' : ''}>MXN ($ Pesos)</option>
              <option value="USD" ${b.currency === 'USD' ? 'selected' : ''}>USD ($ Dólares)</option>
            </select>
          </div>
          <div class="form-row">
            <label>Fracción Kelly</label>
            <select id="bk-kelly">
              <option value="0.25" ${b.kelly === 0.25 ? 'selected' : ''}>1/4 Kelly (Recomendado)</option>
              <option value="0.5" ${b.kelly === 0.5 ? 'selected' : ''}>1/2 Kelly (Agresivo)</option>
              <option value="1" ${b.kelly === 1 ? 'selected' : ''}>Full Kelly</option>
              <option value="flat" ${b.kelly === 'flat' ? 'selected' : ''}>Unidad Fija (1%)</option>
            </select>
          </div>
          <button class="btn-primary" id="btn-save-bk" style="width:100%;margin-top:6px">Guardar Configuración</button>
        </section>

        <section class="card">
          <h3 style="margin:0 0 6px">⚖️ Calculadora No-Vig (Probabilidad Real)</h3>
          <p class="sub">Elimina la comisión (vig) de la casa para conocer el momio justo real.</p>
          <div class="form-row">
            <label>Momio Over / Lado A</label>
            <input id="nv-o" type="number" value="-115">
          </div>
          <div class="form-row">
            <label>Momio Under / Lado B</label>
            <input id="nv-u" type="number" value="-105">
          </div>
          <div id="nv-res" class="reason-box" style="margin-top:8px"></div>
        </section>

        <section class="card">
          <h3 style="margin:0 0 6px">🔄 Calculadora de Arbitraje (Surebet) y Middle</h3>
          <p class="sub">Compara dos casas distintas (ej. Pinnacle vs YoApuesto/Novibet) para asegurar ganancia o ventana doble.</p>
          <div class="form-row">
            <label>Inversión Total (${b.currency})</label>
            <input id="arb-total" type="number" value="1000">
          </div>
          <div class="form-row">
            <label>Momio Casa 1 (Over / Local)</label>
            <input id="arb-o1" type="number" value="+115">
          </div>
          <div class="form-row">
            <label>Momio Casa 2 (Under / Visita)</label>
            <input id="arb-o2" type="number" value="-105">
          </div>
          <div id="arb-res" class="reason-box" style="margin-top:8px"></div>
        </section>
      </div>

      <section class="card" style="margin-top:12px">
        <div class="card-header">
          <div>
            <h3 style="margin:0">📒 Historial de Apuestas y Rendimiento</h3>
            <span class="sub">Se califica automáticamente cuando se actualizan los boxscores reales.</span>
          </div>
          <div style="display:flex;gap:6px">
            <button class="btn-ghost" id="btn-export-hist">⬇ Exportar</button>
            <button class="btn-danger" id="btn-clear-hist">Borrar</button>
          </div>
        </div>

        <div class="kpi-grid">
          <div><span class="kpi-val">${wins}-${settled.length - wins}</span><span class="kpi-lbl">Récord W-L</span></div>
          <div><span class="kpi-val">${settled.length ? Math.round((wins / settled.length) * 100) : 0}%</span><span class="kpi-lbl">Acierto</span></div>
          <div><span class="kpi-val ${netProfit >= 0 ? 'g' : 'r'}">${netProfit >= 0 ? '+' : ''}$${Math.round(netProfit)}</span><span class="kpi-lbl">Balance ${b.currency}</span></div>
          <div><span class="kpi-val ${Number(roi) >= 0 ? 'g' : 'r'}">${roi}%</span><span class="kpi-lbl">ROI</span></div>
        </div>

        ${H.length ? H.slice().reverse().map((h, idxRev) => {
          const realIdx = H.length - 1 - idxRev;
          const badge = h.res === 'W' ? '<span class="badge green">GANADA</span>'
            : h.res === 'L' ? '<span class="badge red">PERDIDA</span>'
            : h.res === 'P' ? '<span class="badge">PUSH</span>'
            : '<span class="badge amber">PENDIENTE</span>';
          return `
            <div class="slip-item">
              <div>
                <strong>${esc(h.title)}</strong> · <strong>${fmtOdds(h.odds)}</strong>
                <div class="sub">${esc(h.date)} · Stake: $${h.stake} ${b.currency} ${h.actualVal !== undefined ? `· Real: ${h.actualVal}` : ''}</div>
              </div>
              <div style="display:flex;gap:5px;align-items:center">
                ${badge}
                ${!h.res ? `<button class="chip" data-settle="${realIdx}|W">✅</button><button class="chip" data-settle="${realIdx}|L">❌</button>` : ''}
              </div>
            </div>`;
        }).join('') : '<p class="sub">Aún no has guardado apuestas en tu historial. Agrega picks al Boleto y pulsa «Registrar en Historial».</p>'}
      </section>
    `;
  }

  // ==================== MODAL LINEMATE PRO ====================

  function openPlayerModal(sport, pid, mkt) {
    const p = (state.data[sport] || []).find(x => String(x.id) === String(pid));
    if (!p) return;
    const prop = p.props.find(x => x.m === mkt) || p.props[0];
    if (!prop) return;

    const cKey = `${sport}_${p.id}_${prop.m}`;
    const a = analyzeProp(p, prop);
    const winLogs = getWindowLog(p, state.win);
    const chartLogs = winLogs.slice().reverse();

    // SVG Bar Chart estilo Linemate
    const step = Math.max(36, Math.min(62, 540 / Math.max(1, chartLogs.length)));
    const W = Math.max(320, step * chartLogs.length);
    const vals = chartLogs.map(g => Number(g[prop.m] || 0));
    const maxV = Math.max(a.line * 1.25, 1, ...vals);
    const yPos = v => 24 + 146 * (1 - v / maxV);
    const lineY = yPos(a.line);

    const barsSvg = chartLogs.length ? `
      <svg viewBox="0 0 ${W} 215" style="width:100%;height:auto;display:block">
        ${chartLogs.map((g, i) => {
          const v = Number(g[prop.m] || 0);
          const hit = a.bestSide === 'over' ? v > a.line : v < a.line;
          const x = i * step + 5;
          const w = step - 10;
          const top = yPos(v);
          const h = Math.max(3, 170 - top);
          const cx = x + w / 2;
          return `
            <rect x="${x}" y="${top}" width="${w}" height="${h}" rx="4" fill="${hit ? 'var(--green)' : 'var(--red)'}" opacity="0.9"/>
            <text x="${cx}" y="${top - 5}" fill="var(--text)" font-size="11" font-weight="700" text-anchor="middle">${v}</text>
            <text x="${cx}" y="186" fill="var(--muted)" font-size="9" text-anchor="middle">${g.home ? 'vs' : '@'}${esc(g.opp)}</text>
            <text x="${cx}" y="199" fill="var(--muted)" font-size="8" text-anchor="middle">${esc(String(g.date).slice(5))}</text>
            ${g.min ? `<text x="${cx}" y="210" fill="var(--muted)" font-size="7.5" text-anchor="middle">${g.min}m</text>` : ''}
          `;
        }).join('')}
        <line x1="0" x2="${W}" y1="${lineY}" y2="${lineY}" stroke="var(--amber)" stroke-width="2" stroke-dasharray="6 4"/>
        <text x="6" y="${Math.max(13, lineY - 5)}" fill="var(--amber)" font-size="10" font-weight="800">Línea ${a.line}</text>
      </svg>` : '<p class="sub">Sin partidos en esta ventana.</p>';

    const mktTabs = p.props.map(pr =>
      `<button class="chip ${pr.m === prop.m ? 'on' : ''}" data-modal-mkt="${esc(sport)}|${esc(p.id)}|${esc(pr.m)}">${esc(MKT_NAMES[pr.m] || pr.m)} (${pr.line})</button>`
    ).join('');

    const winTabs = [
      ['5', 'L5'], ['10', 'L10'], ['15', 'L15'], ['20', 'L20'], ['h2h', 'H2H'], ['venue', 'Local/Visita'], ['season', 'Temporada']
    ].map(([w, lbl]) => `<button class="chip ${state.win === w ? 'on' : ''}" data-modal-win="${esc(sport)}|${esc(p.id)}|${esc(prop.m)}|${w}">${lbl}</button>`).join('');

    const booksHtml = (prop.books && prop.books.length)
      ? `<table class="odds-table"><thead><tr><th>Casa</th><th>Línea</th><th>Over</th><th>Under</th></tr></thead><tbody>
          ${prop.books.map(bk => `<tr><td><strong>${esc(bk.book)}</strong></td><td>${bk.line}</td><td class="g">${fmtOdds(bk.over)}</td><td class="r">${fmtOdds(bk.under)}</td></tr>`).join('')}
         </tbody></table>`
      : '<p class="sub">Línea estadística de referencia. Puedes ingresar arriba la línea y momio exacto de tu casa de apuestas.</p>';

    const dvp = (p.dvp || {})[prop.m];
    const impRows = (p.imp || []).filter(i => i.d && i.d[prop.m]).map(i => {
      const [wAvg, woAvg] = i.d[prop.m];
      const diff = wAvg > 0 ? Math.round(((woAvg - wAvg) / wAvg) * 100) : 0;
      return `
        <tr>
          <td><strong>${esc(i.name)}</strong> ${i.out ? '<span class="badge red">OUT HOY</span>' : i.status ? `<span class="badge amber">${esc(i.status)}</span>` : '<span class="badge">Activo</span>'}</td>
          <td>${f1(wAvg)} (${i.with_games}j)</td>
          <td><strong>${f1(woAvg)}</strong> (${i.without_games}j)</td>
          <td class="${diff >= 0 ? 'g' : 'r'}"><strong>${diff >= 0 ? '+' : ''}${diff}%</strong></td>
        </tr>`;
    }).join('');

    $('modal-body').innerHTML = `
      <div class="card-header">
        <div>
          <h2 style="margin:0">${esc(p.name)} <span class="sub">(${esc(p.team)} · ${esc(p.pos)})</span></h2>
          <div class="sub">${p.home ? 'Local vs' : 'Visita @'} ${esc(p.opp)} · ${esc(p.time)} MST</div>
        </div>
        <button class="btn-danger" id="btn-close-modal">✕ Cerrar</button>
      </div>

      <div class="filter-bar">${mktTabs}</div>

      <section class="card">
        <div class="alt-controls">
          <strong>Línea:</strong>
          <button class="btn-ghost" id="btn-line-down">-0.5</button>
          <input id="inp-custom-line" type="number" step="0.5" value="${a.line}">
          <button class="btn-ghost" id="btn-line-up">+0.5</button>
          <span>Over:</span>
          <input id="inp-custom-over" type="number" placeholder="-110" value="${a.overOdds ?? ''}">
          <span>Under:</span>
          <input id="inp-custom-under" type="number" placeholder="-110" value="${a.underOdds ?? ''}">
          <button class="btn-primary" id="btn-apply-custom" data-ckey="${esc(cKey)}" data-open="${esc(sport)}|${esc(p.id)}|${esc(prop.m)}">Recalcular</button>
        </div>

        <div class="kpi-grid">
          <div><span class="kpi-val ${a.hitInfo.pct >= 65 ? 'g' : 'a'}">${a.hitInfo.pct}%</span><span class="kpi-lbl">Hit (${a.hitInfo.h}/${a.hitInfo.n})</span></div>
          <div><span class="kpi-val g">${f1(a.proj)}</span><span class="kpi-lbl">Proyección</span></div>
          <div><span class="kpi-val ${a.edge >= 0 ? 'g' : 'r'}">${a.edge >= 0 ? '+' : ''}${f1(a.edge)}%</span><span class="kpi-lbl">Ventaja</span></div>
          <div><span class="kpi-val a">${a.kelly > 0 ? '$' + a.kelly : '—'}</span><span class="kpi-lbl">Kelly ${state.bankroll.currency}</span></div>
        </div>

        <div class="filter-bar">${winTabs}</div>
        ${barsSvg}

        <div class="card-actions">
          <button class="btn-primary" data-add-prop="${esc(sport)}|${esc(p.id)}|${esc(prop.m)}|over">+ Over ${a.line} (${fmtOdds(a.overOdds)})</button>
          <button class="btn-danger" data-add-prop="${esc(sport)}|${esc(p.id)}|${esc(prop.m)}|under">+ Under ${a.line} (${fmtOdds(a.underOdds)})</button>
        </div>
      </section>

      <section class="card">
        <h3 style="margin:0 0 6px">🧠 Análisis del Modelo</h3>
        <div class="reason-box">${esc(buildPlayerNarrative(p, prop, a))}</div>
      </section>

      <section class="card">
        <h3 style="margin:0 0 6px">🏦 Comparador de Momios Reales (Line Shopping)</h3>
        ${booksHtml}
      </section>

      ${dvp ? `
      <section class="card">
        <h3 style="margin:0 0 6px">🛡️ Defensa vs Posición (${esc(p.opp)} vs ${esc(p.pos)})</h3>
        <div class="kpi-grid cols-3">
          <div><span class="kpi-val ${dvp.rank >= 20 ? 'g' : dvp.rank <= 10 ? 'r' : ''}">#${dvp.rank} / ${dvp.of}</span><span class="kpi-lbl">Ranking (30=Peor Def)</span></div>
          <div><span class="kpi-val">${f1(dvp.allowed)}</span><span class="kpi-lbl">Permite ${esc(p.opp)}</span></div>
          <div><span class="kpi-val">${f1(dvp.avg)}</span><span class="kpi-lbl">Promedio Liga</span></div>
        </div>
      </section>` : ''}

      <section class="card">
        <h3 style="margin:0 0 6px">🩹 Impacto por Compañeros Ausentes ("¿Qué pasa si falta X?")</h3>
        ${impRows ? `<table class="odds-table"><thead><tr><th>Compañero</th><th>Con él</th><th>Sin él</th><th>Cambio</th></tr></thead><tbody>${impRows}</tbody></table>` : '<p class="sub">Sin muestras suficientes de ausencias esta temporada.</p>'}
      </section>
    `;

    $('modal').hidden = false;
  }

  function openGameModal(matchId) {
    const m = (state.picks.matches || []).find(x => String(x.id) === String(matchId));
    if (!m) return;
    const lgObj = state.equipos.leagues[m.league] || { teams: {} };
    const hLog = (lgObj.teams[m.home]?.log || []).slice(0, 10);
    const aLog = (lgObj.teams[m.away]?.log || []).slice(0, 10);

    const renderTeamLog = (name, logs) => `
      <section class="card">
        <h3 style="margin:0 0 6px">${esc(name)} · Últimos ${logs.length} partidos</h3>
        <table class="odds-table">
          <thead><tr><th>Fecha</th><th>Rival</th><th>Sede</th><th>Marcador</th><th>Total</th></tr></thead>
          <tbody>
            ${logs.map(j => `
              <tr>
                <td>${esc(j.d.slice(5))}</td>
                <td>${esc(j.opp)}</td>
                <td>${j.home ? 'Local' : 'Visita'}</td>
                <td class="${j.f > j.a ? 'g' : 'r'}"><strong>${j.f}-${j.a}</strong></td>
                <td>${j.f + j.a}</td>
              </tr>`).join('')}
          </tbody>
        </table>
      </section>`;

    $('modal-body').innerHTML = `
      <div class="card-header">
        <div>
          <h2 style="margin:0">${esc(m.away_name)} @ ${esc(m.home_name)}</h2>
          <div class="sub">${esc(m.league)} · ${esc(m.time)} MST · Proyección: <strong class="g">${esc(m.score)}</strong></div>
        </div>
        <button class="btn-danger" id="btn-close-modal">✕ Cerrar</button>
      </div>

      <section class="card">
        <h3 style="margin:0 0 6px">🧠 Predicción Detallada del Partido</h3>
        <div class="reason-box">${esc(m.narrative)}</div>
      </section>

      <div class="tools-grid">
        ${renderTeamLog(m.away_name, aLog)}
        ${renderTeamLog(m.home_name, hLog)}
      </div>
    `;
    $('modal').hidden = false;
  }

  // ==================== BOLETO & PARLAY BUILDER ====================

  function renderSlip() {
    $('slip-count').textContent = state.slip.length;
    if (!state.slip.length) {
      $('slip-drawer').innerHTML = `
        <div class="card-header"><strong>🎫 Mi Boleto (0)</strong><button class="btn-ghost" id="btn-close-slip">✕</button></div>
        <p class="sub">Agrega player props o apuestas de partidos para calcular combinaciones, correlaciones y stake Kelly.</p>`;
      return;
    }

    // Detectar correlaciones del mismo partido
    const gameCounts = {};
    state.slip.forEach(item => { gameCounts[item.matchKey] = (gameCounts[item.matchKey] || 0) + 1; });
    const hasSameGame = Object.values(gameCounts).some(c => c > 1);

    let combinedDec = 1;
    let combinedProb = 1;
    state.slip.forEach(item => {
      combinedDec *= amerToDec(item.odds || -110);
      combinedProb *= (item.prob || 0.55);
    });
    const parlayAmer = combinedDec >= 2 ? Math.round((combinedDec - 1) * 100) : -Math.round(100 / (combinedDec - 1));
    const parlayEv = ((combinedProb * combinedDec - 1) * 100).toFixed(1);
    const parlayStake = kellyAmount(combinedProb, parlayAmer);

    const itemsHtml = state.slip.map((item, idx) => {
      const isCorr = gameCounts[item.matchKey] > 1;
      const st = kellyAmount(item.prob, item.odds);
      return `
        <div class="slip-item ${isCorr ? 'corr-warn' : ''}">
          <div>
            <strong>${esc(item.title)}</strong> · <strong class="g">${fmtOdds(item.odds)}</strong>
            <div class="sub">${esc(item.sub)} · Prob: ${Math.round(item.prob * 100)}% · Kelly: $${st}</div>
          </div>
          <button class="btn-danger" data-rm-slip="${idx}">✕</button>
        </div>`;
    }).join('');

    $('slip-drawer').innerHTML = `
      <div class="card-header">
        <strong>🎫 Mi Boleto (${state.slip.length})</strong>
        <div style="display:flex;gap:6px">
          <button class="btn-ghost" id="btn-clear-slip">Vaciar</button>
          <button class="btn-ghost" id="btn-close-slip">✕</button>
        </div>
      </div>

      ${hasSameGame ? `<div class="reason-box warn" style="margin:8px 0">⚠️ <strong>Alerta de Correlación (Same-Game):</strong> Tienes selecciones del mismo partido. En parlays SGP el momio real puede variar según la correlación positiva (ej. QB + WR) o negativa.</div>` : ''}

      ${itemsHtml}

      <div class="kpi-grid cols-3" style="margin-top:10px">
        <div><span class="kpi-val g">${fmtOdds(parlayAmer)}</span><span class="kpi-lbl">Momio Parlay</span></div>
        <div><span class="kpi-val">${(combinedProb * 100).toFixed(1)}%</span><span class="kpi-lbl">Prob. Combinada</span></div>
        <div><span class="kpi-val a">$${parlayStake}</span><span class="kpi-lbl">Kelly Parlay</span></div>
      </div>

      <div class="card-actions">
        <button class="btn-primary" id="btn-save-slip">📒 Registrar en Historial (${state.bankroll.currency})</button>
      </div>
    `;
  }

  function addPropToSlip(sport, pid, mkt, side) {
    const p = (state.data[sport] || []).find(x => String(x.id) === String(pid));
    if (!p) return;
    const prop = p.props.find(x => x.m === mkt);
    if (!prop) return;
    const a = analyzeProp(p, prop);
    const odds = side === 'over' ? (a.overOdds || -110) : (a.underOdds || -110);
    const prob = side === 'over' ? a.pOver : a.pUnder;
    const key = `P_${sport}_${pid}_${mkt}_${side}`;
    if (state.slip.some(x => x.key === key)) return;
    const teams = [p.team, p.opp].sort().join('_');
    state.slip.push({
      key,
      type: 'player',
      sport,
      pid,
      mkt,
      side,
      line: a.line,
      odds,
      prob,
      date: p.iso ? p.iso.slice(0, 10) : state.data.updated_date,
      opp: p.opp,
      matchKey: `${sport}_${teams}_${p.time.slice(0, 5)}`,
      title: `${p.name} ${side === 'over' ? 'Over' : 'Under'} ${a.line} ${MKT_NAMES[mkt] || mkt}`,
      sub: `${sport} · ${p.team} vs ${p.opp} · ${p.time}`,
    });
    LS.set('slip', state.slip);
    renderSlip();
  }

  function addGameToSlip(matchId, market, pickLabel, odds, prob) {
    const m = (state.picks.matches || []).find(x => String(x.id) === String(matchId));
    if (!m) return;
    const key = `G_${matchId}_${market}_${pickLabel}`;
    if (state.slip.some(x => x.key === key)) return;
    const teams = [m.home, m.away].sort().join('_');
    state.slip.push({
      key,
      type: 'game',
      sport: m.league,
      matchId,
      market,
      odds: Number(odds),
      prob: Number(prob),
      date: m.iso ? m.iso.slice(0, 10) : state.data.updated_date,
      matchKey: `${m.league}_${teams}_${m.time.slice(0, 5)}`,
      title: `${pickLabel} (${market})`,
      sub: `${m.league} · ${m.away} @ ${m.home} · ${m.time}`,
    });
    LS.set('slip', state.slip);
    renderSlip();
  }

  function saveSlipToHistory() {
    if (!state.slip.length) return;
    for (const item of state.slip) {
      if (state.history.some(h => h.key === item.key && h.date === item.date)) continue;
      const stake = Math.max(50, kellyAmount(item.prob, item.odds) || Math.round(state.bankroll.amount * 0.01));
      state.history.push({
        ...item,
        stake,
        res: null,
        profit: 0,
      });
    }
    LS.set('history', state.history);
    state.slip = [];
    LS.set('slip', state.slip);
    renderSlip();
    $('slip-drawer').hidden = true;
    state.tab = 'tools';
    render();
  }

  function autoGradeHistory() {
    let changed = false;
    for (const h of state.history) {
      if (h.res) continue;
      if (h.type === 'player') {
        const p = (state.data[h.sport] || []).find(x => String(x.id) === String(h.pid));
        if (!p) continue;
        const g = p.log.find(x => x.opp === h.opp && Math.abs(Date.parse(x.date) - Date.parse(h.date)) <= 2 * 86400000);
        if (!g || g[h.mkt] === undefined) continue;
        const val = Number(g[h.mkt]);
        h.actualVal = val;
        if (val === h.line) {
          h.res = 'P';
          h.profit = 0;
        } else {
          const won = h.side === 'over' ? val > h.line : val < h.line;
          h.res = won ? 'W' : 'L';
          h.profit = won ? Math.round(h.stake * (amerToDec(h.odds) - 1)) : -h.stake;
        }
        changed = true;
      }
    }
    if (changed) LS.set('history', state.history);
  }

  // ==================== RENDER PRINCIPAL Y EVENTOS ====================

  function bindToolsCalculators() {
    const nvO = $('nv-o'), nvU = $('nv-u'), nvRes = $('nv-res');
    if (nvO && nvU && nvRes) {
      const calcNv = () => {
        const po = implProb(Number(nvO.value));
        const pu = implProb(Number(nvU.value));
        if (!po || !pu) { nvRes.textContent = 'Ingresa momios americanos válidos (ej. -110, +105).'; return; }
        const sum = po + pu;
        const vig = ((sum - 1) * 100).toFixed(2);
        const fairO = po / sum;
        const fairU = pu / sum;
        nvRes.innerHTML = `
          Vig / Comisión de la casa: <strong>${vig}%</strong><br>
          Probabilidad Real Sin Vig: <strong class="g">Over ${(fairO * 100).toFixed(1)}% (${fmtOdds(probToAmer(fairO))})</strong> ·
          <strong class="r">Under ${(fairU * 100).toFixed(1)}% (${fmtOdds(probToAmer(fairU))})</strong>`;
      };
      nvO.addEventListener('input', calcNv);
      nvU.addEventListener('input', calcNv);
      calcNv();
    }

    const arbTot = $('arb-total'), arb1 = $('arb-o1'), arb2 = $('arb-o2'), arbRes = $('arb-res');
    if (arbTot && arb1 && arb2 && arbRes) {
      const calcArb = () => {
        const tot = Number(arbTot.value) || 1000;
        const d1 = amerToDec(Number(arb1.value));
        const d2 = amerToDec(Number(arb2.value));
        const inv = (1 / d1) + (1 / d2);
        const s1 = tot * (1 / d1) / inv;
        const s2 = tot * (1 / d2) / inv;
        const payout = s1 * d1;
        const profit = payout - tot;
        const roi = ((profit / tot) * 100).toFixed(2);
        arbRes.innerHTML = profit > 0
          ? `<strong class="g">✅ ¡ARBITRAJE DETECTADO! Ganancia segura: +$${profit.toFixed(2)} (+${roi}%)</strong><br>Apostar <strong>$${s1.toFixed(2)}</strong> en Casa 1 y <strong>$${s2.toFixed(2)}</strong> en Casa 2.`
          : `<span class="a">Sin arbitraje puro (Margen ${roi}%).</span> Para Middle: apostar <strong>$${s1.toFixed(2)}</strong> en Casa 1 y <strong>$${s2.toFixed(2)}</strong> en Casa 2 (riesgo máximo $${Math.abs(profit).toFixed(2)} si no cae en la ventana).`;
      };
      arbTot.addEventListener('input', calcArb);
      arb1.addEventListener('input', calcArb);
      arb2.addEventListener('input', calcArb);
      calcArb();
    }
  }

  function render() {
    document.querySelectorAll('#sport-tabs .seg').forEach(b => b.classList.toggle('on', b.dataset.sport === state.sport));
    document.querySelectorAll('#day-tabs .seg').forEach(b => b.classList.toggle('on', b.dataset.day === state.day));
    document.querySelectorAll('.nav-btn').forEach(b => b.classList.toggle('on', b.dataset.tab === state.tab));

    const root = $('app-root');
    if (state.tab === 'picks') root.innerHTML = renderPicksView();
    else if (state.tab === 'players') root.innerHTML = renderPlayersView();
    else if (state.tab === 'games') root.innerHTML = renderGamesView();
    else if (state.tab === 'trends') root.innerHTML = renderTrendsView();
    else if (state.tab === 'tools') {
      root.innerHTML = renderToolsView();
      bindToolsCalculators();
    }

    const inpSearch = $('inp-search');
    if (inpSearch) {
      inpSearch.addEventListener('input', e => { state.q = e.target.value; render(); });
    }
    const selSort = $('sel-sort');
    if (selSort) {
      selSort.addEventListener('change', e => { state.sort = e.target.value; render(); });
    }
  }

  document.addEventListener('click', e => {
    const t = e.target.closest('button');
    if (!t) return;

    if (t.id === 'btn-theme') {
      state.theme = state.theme === 'dark' ? 'light' : 'dark';
      LS.set('theme', state.theme);
      applyTheme();
      return;
    }
    if (t.id === 'btn-bankroll') {
      state.tab = 'tools';
      render();
      return;
    }
    if (t.dataset.sport) {
      state.sport = t.dataset.sport;
      state.mkt = 'all';
      render();
      return;
    }
    if (t.dataset.day) {
      state.day = t.dataset.day;
      render();
      return;
    }
    if (t.dataset.tab) {
      state.tab = t.dataset.tab;
      render();
      return;
    }
    if (t.dataset.pfilter) {
      state.picksFilter = t.dataset.pfilter;
      render();
      return;
    }
    if (t.dataset.mkt) {
      state.mkt = t.dataset.mkt;
      render();
      return;
    }
    if (t.dataset.win) {
      state.win = t.dataset.win;
      render();
      return;
    }
    if (t.id === 'btn-only-real') {
      state.onlyReal = !state.onlyReal;
      render();
      return;
    }
    if (t.id === 'btn-min-hit') {
      state.minHit = state.minHit === 70 ? 0 : 70;
      render();
      return;
    }
    if (t.dataset.openPlayer) {
      const [sp, pid, mkt] = t.dataset.openPlayer.split('|');
      openPlayerModal(sp, pid, mkt);
      return;
    }
    if (t.dataset.modalMkt) {
      const [sp, pid, mkt] = t.dataset.modalMkt.split('|');
      openPlayerModal(sp, pid, mkt);
      return;
    }
    if (t.dataset.modalWin) {
      const [sp, pid, mkt, w] = t.dataset.modalWin.split('|');
      state.win = w;
      openPlayerModal(sp, pid, mkt);
      return;
    }
    if (t.id === 'btn-line-down') {
      const inp = $('inp-custom-line');
      if (inp) inp.value = Math.max(0.5, Number(inp.value) - 0.5);
      return;
    }
    if (t.id === 'btn-line-up') {
      const inp = $('inp-custom-line');
      if (inp) inp.value = Number(inp.value) + 0.5;
      return;
    }
    if (t.id === 'btn-apply-custom') {
      const cKey = t.dataset.ckey;
      const [sp, pid, mkt] = t.dataset.open.split('|');
      const ln = Number($('inp-custom-line').value);
      const ov = $('inp-custom-over').value !== '' ? Number($('inp-custom-over').value) : null;
      const un = $('inp-custom-under').value !== '' ? Number($('inp-custom-under').value) : null;
      state.customLines[cKey] = { line: ln, over: ov, under: un };
      openPlayerModal(sp, pid, mkt);
      return;
    }
    if (t.dataset.openGame) {
      openGameModal(t.dataset.openGame);
      return;
    }
    if (t.id === 'btn-close-modal') {
      $('modal').hidden = true;
      return;
    }
    if (t.dataset.addProp) {
      const [sp, pid, mkt, side] = t.dataset.addProp.split('|');
      addPropToSlip(sp, pid, mkt, side);
      return;
    }
    if (t.dataset.addGame) {
      const [mid, mkt, pk, od, pr] = t.dataset.addGame.split('|');
      addGameToSlip(mid, mkt, pk, od, pr);
      return;
    }
    if (t.id === 'slip-fab') {
      $('slip-drawer').hidden = !$('slip-drawer').hidden;
      renderSlip();
      return;
    }
    if (t.id === 'btn-close-slip') {
      $('slip-drawer').hidden = true;
      return;
    }
    if (t.id === 'btn-clear-slip') {
      state.slip = [];
      LS.set('slip', []);
      renderSlip();
      return;
    }
    if (t.dataset.rmSlip !== undefined) {
      state.slip.splice(Number(t.dataset.rmSlip), 1);
      LS.set('slip', state.slip);
      renderSlip();
      return;
    }
    if (t.id === 'btn-save-slip') {
      saveSlipToHistory();
      return;
    }
    if (t.id === 'btn-save-bk') {
      const amt = Math.max(100, Number($('bk-amount').value) || 5000);
      const cur = $('bk-currency').value;
      const kl = $('bk-kelly').value === 'flat' ? 'flat' : Number($('bk-kelly').value);
      state.bankroll = { amount: amt, currency: cur, kelly: kl };
      LS.set('bankroll', state.bankroll);
      updateBankrollHeader();
      render();
      return;
    }
    if (t.dataset.settle) {
      const [idx, res] = t.dataset.settle.split('|');
      const item = state.history[Number(idx)];
      if (item) {
        item.res = res;
        item.profit = res === 'W' ? Math.round(item.stake * (amerToDec(item.odds) - 1)) : -item.stake;
        LS.set('history', state.history);
        render();
      }
      return;
    }
    if (t.id === 'btn-clear-hist') {
      state.history = [];
      LS.set('history', []);
      render();
      return;
    }
    if (t.id === 'btn-export-hist') {
      const blob = new Blob([JSON.stringify(state.history, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'proplab_historial.json';
      a.click();
    }
  });

  async function init() {
    applyTheme();
    updateBankrollHeader();
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('sw.js').catch(() => {});
    }

    try {
      const [rData, rEq, rPicks] = await Promise.all([
        fetch('data.json', { cache: 'no-store' }),
        fetch('equipos.json', { cache: 'no-store' }),
        fetch('picks.json', { cache: 'no-store' }),
      ]);
      if (rData.ok) {
        const j = await rData.json();
        for (const lg of ['NBA', 'NHL', 'NFL']) {
          state.data[lg] = (j[lg] || []).map(p => ({ ...p, sport: lg }));
        }
        state.data.days = j.days || [];
        state.data.momios_status = j.momios_status || '';
        state.data.updated = j.updated || '';
        state.data.updated_date = j.updated_date || '';
      }
      if (rEq.ok) state.equipos = await rEq.json();
      if (rPicks.ok) state.picks = await rPicks.json();

      for (const lg of ['NBA', 'NHL', 'NFL']) {
        const el = $('cnt-' + lg);
        if (el) el.textContent = (state.picks.matches || []).filter(m => m.league === lg).length;
      }

      // Seleccionar automáticamente una liga con partidos activos si NBA está vacía
      const firstActive = ['NBA', 'NHL', 'NFL'].find(lg => (state.picks.matches || []).some(m => m.league === lg));
      if (firstActive) state.sport = firstActive;

      $('status-bar').innerHTML = `
        <span>🟢 Actualizado: <strong>${esc(state.data.updated || 'Hoy')}</strong></span>
        <span>${esc(state.data.momios_status || 'Momios reales activos (ventanas de hasta +2 días)')}</span>
      `;

      autoGradeHistory();
      renderSlip();
      render();
    } catch (err) {
      $('status-bar').innerHTML = `<span class="r">⚠️ Error cargando datos: ${esc(err.message)}. Ejecuta el workflow de GitHub Actions para generar data.json.</span>`;
    }
  }

  init();
})();
