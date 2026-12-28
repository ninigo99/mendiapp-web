# MendiPeak (versión web de pruebas)

Versión web de **MendiPeak**: rutas de montaña en mapa de satélite, buscador de montes, pueblos y refugios con
filtros y orden (también por valoración), fuentes, miradores, dólmenes y otros sitios en el camino, mapa del
tiempo con 10 capas y partículas de viento, el sol (con la hora a la que llega y se va detrás de los montes), el cielo de noche (nota para ver estrellas, Luna, planetas,
contaminación lumínica y sitios oscuros cerca), y tu perfil con estadísticas, rutas publicadas y
valoraciones (guardado solo en tu navegador). En el ordenador se ve con un panel a la izquierda y el mapa grande a la derecha.

Ábrela en **https://ninigo99.github.io/mendiapp-web/** (en iPhone: Safari → Compartir →
"Añadir a pantalla de inicio" para usarla como una app y sin conexión).

Este repositorio contiene la web ya empaquetada, generada automáticamente, y el programa que prepara la previsión del
tiempo ([generador/](generador/), con su propia licencia libre). Es una versión de pruebas.

## Licencias y atribuciones

- **Código de MendiPeak:** todos los derechos reservados. No se concede ninguna licencia sobre él
  (salvo la carpeta [generador/](generador/), que es GPL v2).
- **Librerías de terceros** incluidas en la web: cada una con su licencia (MIT, BSD, Apache…),
  recogidas en [LICENCIAS-TERCEROS.txt](LICENCIAS-TERCEROS.txt).
- **Datos de toda España, Andorra y el Pirineo francés por zonas** ([datos/v1/](datos/v1/), con su
  [LICENCIA.txt](datos/v1/LICENCIA.txt)): rutas, subidas, refugios, sitios y lugares. Base de datos derivada de
  [OpenStreetMap](https://www.openstreetmap.org/copyright) © colaboradores de OpenStreetMap, disponible bajo la
  [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Altitudes: Copernicus DEM GLO-30, como abajo.
- **Rutas** ([datos/rutas-ES-PV.json](datos/rutas-ES-PV.json)): base de datos derivada de
  [OpenStreetMap](https://www.openstreetmap.org/copyright) © colaboradores de OpenStreetMap, disponible bajo la
  [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
  Las altitudes proceden de Copernicus DEM GLO-30: © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH
  2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.
- **Subidas sugeridas a las cimas** ([datos/subidas-ES-PV.json](datos/subidas-ES-PV.json)): calculadas uniendo
  caminos de OpenStreetMap; base de datos derivada de OpenStreetMap © colaboradores de OpenStreetMap, disponible
  bajo la [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) (altitudes: Copernicus DEM GLO-30, como las rutas).
  No son rutas señalizadas.
- **Lugares del buscador** ([datos/lugares-ES-PV.json](datos/lugares-ES-PV.json)): cimas, collados, refugios y
  pueblos, base de datos derivada de OpenStreetMap © colaboradores de OpenStreetMap, disponible bajo la
  [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
- **Refugios** ([datos/refugios-ES-PV.json](datos/refugios-ES-PV.json)): guardados, libres y abiertos, base de
  datos derivada de OpenStreetMap © colaboradores de OpenStreetMap, disponible bajo la
  [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) (las altitudes que faltaban: Copernicus DEM GLO-30).
  Los iconos de los refugios son propios de MendiPeak.
- **Sitios de interés** ([datos/sitios-ES-PV.json](datos/sitios-ES-PV.json)): fuentes, miradores, megalitos,
  lugares históricos, ermitas, cuevas, cascadas, árboles singulares, merenderos, torres y aparcamientos junto a
  las rutas. Base de datos derivada de OpenStreetMap © colaboradores de OpenStreetMap, disponible bajo la
  [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) (altitudes que faltaban: Copernicus DEM GLO-30).
  Los iconos son propios de MendiPeak.
- **Contaminación lumínica estimada** ([datos/cielo-ES-PV.json](datos/cielo-ES-PV.json)): cuadrícula de ~1 km
  calculada por MendiPeak (ley de Walker) a partir de los habitantes de cada pueblo. Base de datos derivada de
  OpenStreetMap © colaboradores de OpenStreetMap, disponible bajo la
  [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/); poblaciones aproximadas del INE, Eustat e INSEE
  donde faltaban. Es una estimación, no una medida.
- **Mapa:** © OpenStreetMap · © OpenMapTiles · servido por OpenFreeMap.
- **Satélite:** PNOA cedido por © Instituto Geográfico Nacional de España (CC BY 4.0) ·
  Sentinel-2 cloudless - https://s2maps.eu by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2016), CC BY 4.0.
- **Relieve y montañas del panel del sol:** Terrain Tiles (Mapzen/Tilezen, en AWS), con
  [estas fuentes](https://github.com/tilezen/joerd/blob/master/docs/attribution.md).
- **Fotos:** Wikimedia Commons; cada foto muestra su autor y su licencia (solo CC0, dominio público, CC BY y CC BY-SA).
- **Tiempo:** previsión propia hecha con datos de Météo-France, DWD y ECMWF a través de Open-Meteo (CC BY 4.0), modificados.
  Se publica en `prevision/` bajo CC BY 4.0; cómo se hace, en [generador/](generador/). Donde no llega, y para las nubes y
  la humedad de la noche: Open-Meteo.com (CC BY 4.0).
- **Luna, planetas y eclipses:** calculados con Astronomy Engine, de Don Cross (MIT); sol y crepúsculos con
  SunCalc (BSD-2).
- **Mapa del mundo del perfil:** Natural Earth (dominio público).
