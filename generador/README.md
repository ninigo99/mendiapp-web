# Generador de la previsión del tiempo de MendiPeak

Programa que mezcla varios modelos del tiempo abiertos y deja la previsión en archivos pequeños para la app. Lo ejecuta
GitHub cada tres horas (`.github/workflows/web.yml`) y el resultado se publica en
`https://ninigo99.github.io/mendiapp-web/prevision/`. No se guarda en el repositorio.

- `genera.py`: lee los modelos, los mezcla y escribe los archivos.
- `lectura.py`: lee solo los trozos que hacen falta de los archivos de Open-Meteo en Amazon S3.
- `publica.py`: junta la web y la previsión. Si la nueva falla, deja la que ya estaba.

## Con qué se hace

| Dato | Modelos y cuánto cuentan |
| --- | --- |
| Temperatura | AROME 1,3 km (45 %), ICON-EU (30 %), IFS (25 %) |
| Humedad (niebla) | AROME 1,3 km (40 %), ICON-EU (35 %), IFS (25 %) |
| Viento y rachas | AROME 1,3 km (45 %), ICON-EU (35 %), IFS (20 %) |
| Lluvia | AROME 1,3 km (30 %), IFS (30 %), ICON-EU (20 %), ARPEGE (20 %) |
| Nubes | AROME 2,5 km (40 %), ICON-EU (30 %), IFS (30 %) |
| Energía para tormentas | AROME 2,5 km (35 %), IFS (35 %), ICON-EU (30 %) |
| Cota de 0 °C | ICON-EU (ARPEGE donde no llega) |

Donde no llega AROME (parte de Andalucía y de Portugal, y las últimas horas) cuentan ICON-EU, ARPEGE e IFS. En Canarias, IFS y ARPEGE.

La temperatura, la humedad y el viento llevan también cómo cambian con la altitud en cada sitio y a cada hora (sacado de
lo que dice AROME alrededor), y la app los lleva a la altitud del terreno. La lluvia fuerte recupera la intensidad que se
pierde al hacer la media. La nieve y la niebla las calcula la app con la lluvia, la temperatura y la humedad.

## Cómo se ha comprobado

Con las pasadas de las 00 UTC de 13 días de octubre a diciembre de 2026 frente a unas 180 estaciones de la Península,
Baleares y el lado francés de los Pirineos (NOAA GHCNh), de 4 a 52 horas por delante. Error cuadrático medio:

| | Mezcla | AROME 1,3 km | ICON-EU | ARPEGE |
| --- | --- | --- | --- | --- |
| Temperatura (°C) | **1,55** | 1,81 | 1,82 | 2,00 |
| Temperatura por encima de 900 m (°C) | **1,70** | 1,86 | 2,07 | 2,14 |
| Viento (m/s) | **1,74** | 1,89 | 1,95 | 2,09 |
| Viento por encima de 900 m (m/s) | **2,49** | 2,59 | 2,91 | 2,98 |

Acertar si llueve o no (0,1 mm en una hora; índice ETS, 1 sería perfecto): mezcla **0,209**; el mejor modelo suelto (IFS), 0,202.
Niebla por encima de 900 m (menos de 1 km): mezcla **0,55**; la visibilidad del IFS, 0,25.

Límites: los pesos se eligieron con ese mismo otoño, así que falta comprobarlo en primavera y verano (calor, tormentas).
La lluvia muy fuerte de una hora concreta sigue siendo difícil para todos: ahí la mezcla no mejora a AROME. En cumbres
el viento real suele ser algo mayor que el previsto.

## Licencias

- **Este programa** (los archivos de esta carpeta): © 2026 MendiPeak, GNU GPL versión 2 ([LICENSE](LICENSE)), porque usa la
  biblioteca [omfiles](https://github.com/open-meteo/python-omfiles), que lleva esa licencia. No forma parte de la app ni
  de la web, que solo leen los archivos que deja.
- **Datos de los modelos:** [Open-Meteo](https://open-meteo.com/) ([datos abiertos](https://github.com/open-meteo/open-data), CC BY 4.0), a partir de
  Météo-France (Licence Ouverte / Etalab 2.0), DWD (CC BY 4.0) y ECMWF (CC BY 4.0). Modificados: mezclados, corregidos por altitud y redondeados.
- **La previsión que sale** (`prevision/`): CC BY 4.0. Hay que citar a MendiPeak y a las fuentes de arriba.
- Las mediciones de la NOAA solo se usaron para comprobar; no están aquí.
