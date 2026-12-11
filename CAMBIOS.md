# Mejoras incluidas en esta versión

1. **Más jugadores:** se eliminó el recorte artificial de 12 jugadores por equipo y se consultan estadísticas individuales de ESPN para los jugadores activos del roster.
2. **Más props:** se combinan mercados de sportsbook, props de ESPN y proyecciones basadas en promedios de temporada disponibles. Las props sin línea de casa se identifican como estimaciones.
3. **Cuotas honestas:** las proyecciones sin momio real ya no reciben edge ni Kelly ficticios y no entran al Top 10 de apuestas.
4. **Partidos analizados:** cada juego muestra marcador proyectado, total de puntos/goles, probabilidad, spread, moneyline, récords, bajas y contexto por deporte.
5. **Directorio de jugadores:** la página de jugadores incluye también el roster activo aunque un jugador aún no tenga mercado publicado.
6. **Corrección de ingesta:** se completó `actualizar.py`, que en el ZIP recibido terminaba a mitad de una función y no ejecutaba el proceso de actualización.
7. **Separación de claves:** PropLine y The Odds API usan secretos independientes en GitHub Actions.

## Configuración necesaria para cuotas de sportsbook

En el repositorio GitHub: **Settings → Secrets and variables → Actions → New repository secret**.

Crea el secreto `THE_ODDS_API_KEY` con tu clave de The Odds API. Sin esa clave el sitio seguirá mostrando los datos públicos de ESPN y proyecciones estadísticas, pero no podrá consultar todos los momios de sportsbook. La cobertura de props depende de la liga, el evento, el plan y las casas disponibles en el proveedor.

Después de subir los archivos, abre **Actions → PropLab Bot → Run workflow** para forzar una actualización. El proceso también está programado cada hora.
