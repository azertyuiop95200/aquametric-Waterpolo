// AquaMetric — application installable (téléphone / PC).
// Enregistre le service worker et propose un bouton « Installer l'appli » quand le navigateur le permet.
(function () {
  "use strict";
  var host = location.hostname;
  var isLocal = host === "127.0.0.1" || host === "localhost";      // logiciel local : déjà dans sa fenêtre
  var standalone = (window.matchMedia && matchMedia("(display-mode: standalone)").matches) || navigator.standalone === true;
  if (standalone) document.documentElement.classList.add("is-installed-app");

  if ("serviceWorker" in navigator && (location.protocol === "https:" || isLocal)) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {});
    });
  }
  if (isLocal || standalone) return;

  var KEY = "aquametric-install-dismissed";
  function dismissed() { try { return localStorage.getItem(KEY) === "1"; } catch (e) { return false; } }
  function remember() { try { localStorage.setItem(KEY, "1"); } catch (e) {} }

  function banner(text, onInstall) {
    if (dismissed() || document.getElementById("pwa-install")) return;
    var box = document.createElement("div");
    box.id = "pwa-install";
    box.className = "pwa-install";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "Installer AquaMetric");
    box.innerHTML = '<img src="/static/icons/icon-192.png" alt="" width="40" height="40">' +
      '<span class="pwa-install-text"></span>' +
      (onInstall ? '<button type="button" class="btn primary small" data-pwa-install>Installer</button>' : "") +
      '<button type="button" class="pwa-install-close" data-pwa-close aria-label="Fermer">×</button>';
    box.querySelector(".pwa-install-text").textContent = text;
    document.body.appendChild(box);
    box.querySelector("[data-pwa-close]").addEventListener("click", function () { remember(); box.remove(); });
    if (onInstall) box.querySelector("[data-pwa-install]").addEventListener("click", function () { box.remove(); onInstall(); });
  }

  // Android, Edge, Chrome : le navigateur fournit l'invite d'installation.
  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    banner("Installer AquaMetric comme une application", function () {
      event.prompt();
      event.userChoice.then(function (choice) { if (choice && choice.outcome !== "accepted") remember(); });
    });
  });
  window.addEventListener("appinstalled", function () {
    remember();
    var box = document.getElementById("pwa-install");
    if (box) box.remove();
  });

  // iPhone / iPad (Safari) : pas d'invite automatique, on explique le geste.
  var ua = navigator.userAgent || "";
  var iOS = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  if (iOS && /Safari/.test(ua) && !/CriOS|FxiOS|EdgiOS/.test(ua)) {
    window.addEventListener("load", function () {
      setTimeout(function () { banner("Pour l'installer : bouton Partager, puis « Sur l'écran d'accueil »", null); }, 2500);
    });
  }
})();
