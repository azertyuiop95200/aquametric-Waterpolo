"""Application installable (PWA) : manifest, service worker et page hors connexion.

Sur téléphone (Android : « Installer l'application », iPhone : Partager › « Sur l'écran d'accueil ») et sur
PC (Edge / Chrome : icône « Installer » dans la barre d'adresse), le site s'ouvre alors dans sa propre
fenêtre, sans onglets ni barre d'adresse.

Le service worker est servi à la racine pour couvrir tout le site. Il ne garde en cache que la page hors
connexion, les icônes et les feuilles de style / scripts versionnés : les pages et les données passent
toujours par le réseau (pas de données périmées, pas de session mise en cache).
"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response

router = APIRouter()

PWA_VERSION = "1"
THEME_COLOR = "#07141d"

MANIFEST = {
    "name": "AquaMetric · Water-polo",
    "short_name": "AquaMetric",
    "description": "Analyses, résultats, scouting et tactique de water-polo.",
    "lang": "fr",
    "id": "/",
    "start_url": "/?source=app",
    "scope": "/",
    "display": "standalone",
    "display_override": ["window-controls-overlay", "standalone"],
    "orientation": "any",
    "background_color": THEME_COLOR,
    "theme_color": THEME_COLOR,
    "categories": ["sports", "productivity"],
    "icons": [
        {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/static/icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png",
         "purpose": "maskable"},
    ],
    "shortcuts": [
        {"name": "Matchs", "url": "/matches", "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
        {"name": "Joueuses", "url": "/players", "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
    ],
}

SERVICE_WORKER = """// AquaMetric — service worker v%(version)s (généré par pwa_routes.py)
const CACHE = "aquametric-pwa-v%(version)s";
const OFFLINE_URL = "/static/offline.html";
const PRECACHE = [OFFLINE_URL, "/static/icons/icon-192.png", "/static/icons/icon-512.png"];
const ASSET = /\\/static\\/.+\\.(css|js|png|svg|ico|woff2?)$/;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("aquametric-pwa-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;                       // envois, connexions, vidéos : jamais interceptés
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (req.mode === "navigate") {                          // pages : toujours le réseau, page d'attente si coupé
    event.respondWith(fetch(req).catch(() => caches.match(OFFLINE_URL)));
    return;
  }
  if (ASSET.test(url.pathname) && !req.headers.has("range")) {   // styles / scripts versionnés : cache puis mise à jour
    event.respondWith(
      caches.open(CACHE).then((cache) =>
        cache.match(req).then((hit) => {
          const fresh = fetch(req).then((res) => {
            if (res.ok && res.type === "basic") cache.put(req, res.clone());
            return res;
          });
          if (hit) { fresh.catch(() => {}); return hit; }
          return fresh;
        })
      )
    );
  }
});
"""


@router.get("/manifest.webmanifest", include_in_schema=False)
def web_manifest():
    return JSONResponse(MANIFEST, media_type="application/manifest+json",
                        headers={"Cache-Control": "public, max-age=3600"})


@router.get("/sw.js", include_in_schema=False)
def service_worker():
    return Response(SERVICE_WORKER % {"version": PWA_VERSION}, media_type="application/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})
