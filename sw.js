/*
 * MendiPeak, versión web: "service worker" para que la app funcione sin conexión.
 *
 * - La app (esta web): se pide a internet y, si no hay conexión (o tarda más de 4 s),
 *   se usa la copia guardada.
 * - Mapa (estilo, letras, iconos de OpenFreeMap): igual que la app.
 * - Cuadros del mapa: si están descargados (src/offline/tiles.web.ts) o se han visto hace poco, se usan esos; si no, se
 *   piden y se guardan. De los vistos se quedan los últimos; los descargados no se borran nunca solos.
 * - Relieve: el descargado, y si no, el de internet.
 *
 * Los nombres de los almacenes y tileKey() tienen que coincidir con src/offline/tiles.web.ts.
 */
const APP_CACHE = 'mendiapp-app-v1';
const MAP_CACHE = 'mendiapp-mapa-v1';
/** Los cuadros del mapa que se van viendo. */
const TILE_CACHE = 'mendiapp-teselas-v1';
/** Los de las zonas descargadas para usar sin conexión. */
const SAVED_CACHE = 'mendiapp-descargas-v1';
/** Cuántos de los vistos se conservan. */
const MAX_SEEN = 3000;
/** Rutas, refugios y sitios de cada zona: los guarda la propia app (src/zones/files.web.ts). */
const DATA_CACHE = 'mendiapp-datos-v1';
const KNOWN_CACHES = [APP_CACHE, MAP_CACHE, TILE_CACHE, SAVED_CACHE, DATA_CACHE];
const TIMEOUT_MS = 4000;
const TILE_PATH = /\/\d+\/\d+\/\d+\.\w+$/;

function tileKey(url) {
  return url.replace(/\/[^/]*\d{8}[^/]*(?=\/\d+\/\d+\/\d+\.\w+$)/, '/_');
}

// Al instalarse, guardar ya la página y sus archivos (JavaScript, estilos, iconos), para que
// la app abra sin conexión aunque solo se haya visitado una vez.
self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      try {
        const cache = await caches.open(APP_CACHE);
        const response = await fetch('./', { cache: 'no-cache' });
        if (response.ok) {
          const html = await response.clone().text();
          await cache.put('./', response);
          const files = [...html.matchAll(/(?:src|href)="([^"]+)"/g)]
            .map((match) => match[1])
            .filter((file) => !/^[a-z]+:/i.test(file));
          await Promise.all(files.map((file) => cache.add(file).catch(() => {})));
        }
      } catch {
        // Sin conexión al instalar: se guardará en la próxima visita.
      }
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if (name.startsWith('mendiapp-') && !KNOWN_CACHES.includes(name)) await caches.delete(name);
      }
      await self.clients.claim();
    })(),
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  // Las descargas de mapas sin conexión las guarda la propia app (src/offline/tiles.web.ts).
  if (request.cache === 'no-store') return;
  const url = new URL(request.url);
  if (url.origin === self.location.origin) {
    if (url.pathname.includes('/datos/')) return; // De esto se encarga la app.
    event.respondWith(networkFirst(request, APP_CACHE));
  } else if (url.hostname === 'tiles.openfreemap.org') {
    event.respondWith(TILE_PATH.test(url.pathname) ? tile(request) : networkFirst(request, MAP_CACHE));
  } else if (url.hostname === 's3.amazonaws.com' && url.pathname.startsWith('/elevation-tiles-prod/')) {
    event.respondWith(relief(request));
  }
});

async function networkFirst(request, cacheName) {
  const cache = await caches.open(cacheName);
  // La página se guarda siempre con la misma clave: así no quedan guardadas las direcciones con códigos de
  // un solo uso (al volver de Google o desde un enlace del correo). Las otras páginas (privacidad.html…), con la suya.
  const key = request.mode === 'navigate' && !/\.html$/.test(new URL(request.url).pathname) ? './' : request;
  const network = fetch(request).then((response) => {
    if (response.ok) cache.put(key, response.clone());
    return response;
  });
  network.catch(() => {});
  const timeout = new Promise((resolve) => setTimeout(resolve, TIMEOUT_MS, 'timeout'));
  try {
    const first = await Promise.race([network, timeout]);
    if (first !== 'timeout') return first;
  } catch {
    // Sin conexión: se usa la copia guardada.
  }
  const cached = await cache.match(key);
  return cached || network;
}

async function tile(request) {
  const key = tileKey(request.url);
  const cache = await caches.open(TILE_CACHE);
  const cached = (await (await caches.open(SAVED_CACHE)).match(key)) || (await cache.match(key));
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok) {
    cache.put(key, response.clone());
    if (Math.random() < 0.01) forgetOldest(cache);
  }
  return response;
}

async function relief(request) {
  return (await (await caches.open(SAVED_CACHE)).match(request.url)) || fetch(request);
}

/** Borra los cuadros vistos hace más tiempo. Los mapas descargados con la versión 0.13 aún pueden estar aquí: antes se mudan. */
async function forgetOldest(cache) {
  const moved = (await caches.open(APP_CACHE)).match('/__mapas-mudados__');
  if (!(await moved)) return;
  const keys = await cache.keys();
  for (const key of keys.slice(0, Math.max(0, keys.length - MAX_SEEN))) await cache.delete(key);
}
