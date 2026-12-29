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
| Lluvia | IFS, media de 51 escenarios (30 %), AROME 1,3 km (21 %), IFS (21 %), ICON-EU (14 %), ARPEGE (14 %) |
| Probabilidad de lluvia | La lluvia prevista por la mezcla y la media de alrededor, ajustadas con lo que pasó de verdad |
| Cimas y crestas | Además, el aire libre a esa altitud, de ICON-EU (ARPEGE donde no llega) |
| Nubes | AROME 2,5 km (40 %), ICON-EU (30 %), IFS (30 %) |
| Energía para tormentas | AROME 2,5 km (35 %), IFS (35 %), ICON-EU (30 %) |
| Cota de 0 °C | ICON-EU (ARPEGE donde no llega) |

Donde no llega AROME (parte de Andalucía y de Portugal, y las últimas horas) cuentan ICON-EU, ARPEGE e IFS. En Canarias, IFS y ARPEGE.

La temperatura, la humedad y el viento llevan también cómo cambian con la altitud en cada sitio y a cada hora (sacado de
lo que dice AROME alrededor), y la app los lleva a la altitud del terreno. La lluvia fuerte recupera la intensidad que se
pierde al hacer la media. La nieve y la niebla las calcula la app con la lluvia, la temperatura y la humedad.

En los sitios que sobresalen (cimas y crestas) el viento, las rachas y la temperatura se van pareciendo a los del aire libre
a esa altitud, tanto más cuanto más sobresalen: los modelos ven la montaña más baja y más redonda de lo que es, y en las
cumbres se quedaban muy cortos de viento. En llano y en los valles no cambia nada.

## Cómo se ha comprobado

### Mezcla de modelos

Con las pasadas de las 00 UTC de 13 días de octubre a diciembre de 2026 frente a unas 180 estaciones de la Península,
Baleares y el lado francés de los Pirineos (NOAA GHCNh), de 4 a 52 horas por delante. Error cuadrático medio:

| | Mezcla | AROME 1,3 km | ICON-EU | ARPEGE |
| --- | --- | --- | --- | --- |
| Temperatura (°C) | **1,55** | 1,81 | 1,82 | 2,00 |
| Temperatura por encima de 900 m (°C) | **1,70** | 1,86 | 2,07 | 2,14 |
| Viento (m/s) | **1,74** | 1,89 | 1,95 | 2,09 |
| Viento por encima de 900 m (m/s) | **2,49** | 2,59 | 2,91 | 2,98 |

Niebla por encima de 900 m (menos de 1 km): mezcla **0,55**; la visibilidad del IFS, 0,25.

También se probó a añadir UKMO, AIFS, KNMI, DMI, GEM, GFS, AIGFS e ICON-D2: no mejoraba casi nada.

### Cimas (desde el 28-12-2026)

En 141 estaciones de montaña de Europa (con las que se eligió la fórmula), el error del viento en las que sobresalen de verdad baja de
6,1 a 3,9 m/s, y en los valles queda igual. En España y los Pirineos, con 9 días que no se usaron para elegir la fórmula:

| | Antes | Ahora |
| --- | --- | --- |
| Temperatura en cimas que sobresalen más de 300 m (°C, solo 3 estaciones) | 1,78 | **1,31** |
| Temperatura en las que sobresalen de 100 a 300 m (°C) | 1,21 | **1,11** |
| Viento en el Mont Aigoual (m/s) | 7,4 | **5,6** |
| Horas con 15 m/s o más en estaciones de montaña en las que se preveían al menos 12 | 14 % | **53 %** |

### Lluvia (desde el 28-12-2026)

Los datos de lluvia por horas de muchas estaciones de la GHCNh vienen mal (acumulados de varias horas apuntados como si fueran de
una). Aquí solo cuentan las unas 40 que son coherentes con sus totales del día; por eso las cifras publicadas antes no eran buenas.
Acierto (índice ETS, 1 sería perfecto) en 9 días:

| | Sin los escenarios | Con ellos |
| --- | --- | --- |
| Llueve o no (0,1 mm en una hora) | 0,335 | **0,339** |
| Lluvia de 0,5 mm o más | 0,232 | **0,244** |
| Lluvia de 2 mm o más | **0,109** | 0,083 |

Con lluvia fuerte la diferencia sale de muy pocas horas; en otra prueba de 26 días, los escenarios mejoraban un poco en los tres casos.

Probabilidad de lluvia: cuando dice 22 %, llueve el 31 % de las veces; 40 % → 46 %, 60 % → 54 %, 82 % → 74 %.

### Límites

Los pesos se eligieron con ese mismo otoño, así que falta comprobarlo en primavera y verano (calor, tormentas). La lluvia muy
fuerte de una hora concreta sigue siendo difícil para todos. En las cumbres, de cada tres veces que se prevén 15 m/s o más, una se
queda en menos de 10: se prefiere avisar de más. En Canarias no llegan ni AROME ni los escenarios.

## Licencias

- **Este programa** (los archivos de esta carpeta): © 2026 MendiPeak, GNU GPL versión 2 ([LICENSE](LICENSE)), porque usa la
  biblioteca [omfiles](https://github.com/open-meteo/python-omfiles), que lleva esa licencia. No forma parte de la app ni
  de la web, que solo leen los archivos que deja.
- **Datos de los modelos:** [Open-Meteo](https://open-meteo.com/) ([datos abiertos](https://github.com/open-meteo/open-data), CC BY 4.0), a partir de
  Météo-France (Licence Ouverte / Etalab 2.0), DWD (CC BY 4.0) y ECMWF (CC BY 4.0). Modificados: mezclados, corregidos por altitud y redondeados.
- **La previsión que sale** (`prevision/`): CC BY 4.0. Hay que citar a MendiPeak y a las fuentes de arriba.
- Las mediciones de la NOAA solo se usaron para comprobar; no están aquí.
