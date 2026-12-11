# PropLab

Dashboard estático que se actualiza mediante GitHub Actions y GitHub Pages.

## Fuentes y claves opcionales

- ESPN público: calendario, rosters, reportes de lesiones, boxscores y estadísticas.
- The Odds API: cuotas de partido y mercados de jugador cuando el plan contratado y la casa los ofrecen.
- PropLine: integración opcional heredada.

En GitHub → Settings → Secrets and variables → Actions agrega:
- `THE_ODDS_API_KEY`: clave de The Odds API (recomendada para cuotas y player props).
- `PROPLINE_API_KEY`: solo si tienes una clave válida de PropLine.

Sin claves, el sitio sigue mostrando calendario, roster y proyecciones basadas en estadísticas disponibles, pero no inventa cuotas. Las líneas estimadas se identifican como proyecciones PropLab y no generan edge ni Kelly.

## Actualización

GitHub Actions ejecuta `actualizar.py`, `motor_simulacion.py` y `picks.py` cada hora y publica la carpeta `sitio/` en GitHub Pages. También puedes ejecutarlo manualmente desde Actions → PropLab Bot → Run workflow.

## Importante

Las predicciones son estimaciones estadísticas, no garantías ni asesoría financiera. La disponibilidad de jugadores y mercados depende de la cobertura de ESPN y del proveedor de cuotas; ninguna API pública garantiza que todos los sportsbooks publiquen todos los props.
