# PropLab PRO (NBA · NHL · NFL)

Plataforma cuantitativa de apuestas deportivas y análisis de player props estilo **Linemate + Sharp Bettor**, configurada en hora local de **Hermosillo, Sonora (MST, UTC-7)** para partidos de **hoy hasta 2 días siguientes**.

## Novedades principales de esta versión (rehecha desde 0)
1. **Cero momios de ESPN y cero momios falsos (`-110`)**:
   - Las estadísticas, calendarios y reportes de lesionados/suspendidos se obtienen de `sportsdataverse`, `nflverse`, `api.nhle.com` y endpoints de estadísticas/lesiones de ESPN.
   - Los **momios reales** (Moneyline, Hándicap/Spread, Total Over/Under y todos los Player Props) se descargan exclusivamente de casas de apuestas reales mediante `PROPLINE_API_KEY` o `THE_ODDS_API_KEY`.
2. **Ventana de hasta 2 días siguientes (3 días en total: Hoy, Mañana, Pasado mañana)** en horario de Hermosillo MST.
3. **Interfaz nueva estilo Linemate**:
   - Filtros interactivos `L5`, `L10`, `L15`, `L20`, `H2H`, `Local/Visita` y `Temporada`.
   - Gráficas de barras con línea móvil (`-0.5` / `+0.5`) y edición en vivo de línea y momio personalizado.
   - Comparador de momios entre casas (`Pinnacle`, `DraftKings`, `FanDuel`, `BetMGM`, `Bovada`, etc.) y detector de movimiento desde la apertura (`datos/lineas.json`).
   - Análisis de impacto por bajas de compañeros (`Con vs Sin compañero lesionado`) con ajuste automático únicamente ante bajas confirmadas (`OUT` / `IR` / `Suspendido`).
4. **Análisis completo de partidos y predicción explicada**:
   - Simulación Monte Carlo de 10,000 escenarios por partido con marcador exacto proyectado, fatiga `Back-to-Back`, reporte de lesionados/suspendidos y explicación narrativa de **por qué pasará cada resultado**.
5. **Herramientas Pro para Apostadores**:
   - Gestor de **Bankroll (MXN / USD)** y **Criterio de Kelly** (`1/4`, `1/2`, `Full`, `Unidad Fija`).
   - **Calculadora No-Vig** (probabilidad real sin comisión de la casa).
   - **Calculadora de Arbitraje (Surebet) y Middle**.
   - **Boleto / Parlay Builder con detector de correlaciones** y **Tracker de Historial Auto-Calificado**.

## Cómo instalar en tu repositorio de GitHub
1. Sube todos los archivos de esta carpeta a la raíz de tu repositorio (`Apuesta-main` / `PropLab`), reemplazando los anteriores.
2. Verifica en **Settings → Secrets and variables → Actions** que tengas guardado tu secreto `PROPLINE_API_KEY` (o `THE_ODDS_API_KEY`).
3. Ve a la pestaña **Actions → Actualizar PropLab Pro → Run workflow** para generar los datos y publicar la página automáticamente en GitHub Pages.
