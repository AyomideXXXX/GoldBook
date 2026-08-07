(() => {
  "use strict";

  // Desmos documents this development key for local/demo use with API v1.8.
  // Replace it with a project API key before any production deployment.
  const DESMOS_API_URL = "https://www.desmos.com/api/v1.8/calculator.js?apiKey=dcb31709b452b1cf9dc26972add0fda6";
  let apiPromise = null;

  function primeConnectionHints() {
    if (!document.querySelector('link[data-greenbook-desmos-preconnect]')) {
      const preconnect = document.createElement("link");
      preconnect.rel = "preconnect";
      preconnect.href = "https://www.desmos.com";
      preconnect.crossOrigin = "anonymous";
      preconnect.dataset.greenbookDesmosPreconnect = "true";
      document.head.appendChild(preconnect);
    }
  }

  primeConnectionHints();

  function loadDesmosApi() {
    if (window.Desmos?.GraphingCalculator) return Promise.resolve(window.Desmos);
    if (apiPromise) return apiPromise;

    apiPromise = new Promise((resolve, reject) => {
      const finish = () => {
        if (window.Desmos?.GraphingCalculator) resolve(window.Desmos);
        else reject(new Error("The Desmos calculator did not finish loading."));
      };

      const fail = (script) => {
        script?.remove();
        apiPromise = null;
        reject(new Error("Unable to reach Desmos."));
      };

      const existing = document.querySelector("script[data-greenbook-desmos-api]");
      if (existing) {
        existing.addEventListener("load", finish, { once: true });
        existing.addEventListener("error", () => fail(existing), { once: true });
        return;
      }

      const script = document.createElement("script");
      script.src = DESMOS_API_URL;
      script.async = true;
      script.dataset.greenbookDesmosApi = "true";
      script.addEventListener("load", finish, { once: true });
      script.addEventListener("error", () => fail(script), { once: true });
      document.head.appendChild(script);
    });

    return apiPromise;
  }

  function createNoopController() {
    return {
      setMathMode() {},
      preload() { return Promise.resolve(null); },
      close() {},
      resize() {},
      clear() {},
    };
  }

  function create({ hostId, storageKey }) {
    const host = document.getElementById(hostId);
    if (!host) return createNoopController();

    const key = storageKey || `greenbook_desmos_${hostId}`;
    host.className = "desmos-tool";
    host.hidden = true;
    host.innerHTML = `
      <div class="desmos-toolbar">
        <div>
          <span class="desmos-label">Math tool</span>
          <strong>Desmos Graphing Calculator</strong>
        </div>
        <div class="desmos-toolbar-actions">
          <a class="text-button desmos-external-link" href="https://www.desmos.com/calculator" target="_blank" rel="noopener noreferrer">Open full screen ↗</a>
          <button class="btn ghost desmos-toggle" type="button" aria-expanded="false">Open calculator</button>
        </div>
      </div>
      <div class="desmos-drawer" hidden>
        <div class="desmos-drawer-top">
          <span class="desmos-status" role="status" aria-live="polite">Calculator loads when opened. Internet access is required.</span>
          <button class="text-button desmos-clear" type="button">Clear calculator</button>
        </div>
        <div class="desmos-calculator" role="application" aria-label="Desmos graphing calculator"></div>
        <div class="desmos-fallback" hidden>
          <strong>Desmos could not load inside the demo.</strong>
          <span>Check the internet connection or use the full-screen Desmos link above.</span>
        </div>
      </div>
    `;

    const toggle = host.querySelector(".desmos-toggle");
    const drawer = host.querySelector(".desmos-drawer");
    const mount = host.querySelector(".desmos-calculator");
    const status = host.querySelector(".desmos-status");
    const fallback = host.querySelector(".desmos-fallback");
    const clearButton = host.querySelector(".desmos-clear");

    let calculator = null;
    let initialization = null;
    let saveTimer = null;

    function readSavedState() {
      try {
        return JSON.parse(sessionStorage.getItem(key) || "null");
      } catch {
        return null;
      }
    }

    function saveState() {
      if (!calculator) return;
      window.clearTimeout(saveTimer);
      saveTimer = window.setTimeout(() => {
        try {
          sessionStorage.setItem(key, JSON.stringify(calculator.getState()));
        } catch {
          // Calculator use should continue even when browser storage is unavailable.
        }
      }, 300);
    }

    async function initialize() {
      if (calculator) {
        calculator.resize();
        return calculator;
      }
      if (initialization) return initialization;

      status.textContent = "Loading Desmos…";
      fallback.hidden = true;
      mount.hidden = false;
      initialization = loadDesmosApi()
        .then(() => {
          calculator = window.Desmos.GraphingCalculator(mount, {
            expressions: true,
            expressionsCollapsed: false,
            expressionsTopbar: true,
            graphpaper: true,
            keypad: true,
            keypadActivated: false,
            pointsOfInterest: true,
            settingsMenu: true,
            trace: true,
            zoomButtons: true,
            border: false,
            autosize: true,
          });

          const saved = readSavedState();
          if (saved) {
            try {
              calculator.setState(saved);
            } catch {
              try {
                sessionStorage.removeItem(key);
              } catch {
                // Ignore storage failures.
              }
            }
          }

          if (typeof calculator.observeEvent === "function") {
            calculator.observeEvent("change.greenbook", (_eventName, event) => {
              if (!event || event.isUserInitiated !== false) saveState();
            });
          }

          status.textContent = "Use expressions, tables, graphing, and the on-screen keypad.";
          window.setTimeout(() => calculator?.resize(), 0);
          return calculator;
        })
        .catch((error) => {
          initialization = null;
          mount.hidden = true;
          fallback.hidden = false;
          status.textContent = error.message;
          throw error;
        });

      return initialization;
    }

    function preload() {
      primeConnectionHints();
      return loadDesmosApi().catch(() => null);
    }

    async function open() {
      drawer.hidden = false;
      toggle.textContent = "Close calculator";
      toggle.setAttribute("aria-expanded", "true");
      try {
        await initialize();
      } catch {
        // The visible fallback explains how to continue.
      }
    }

    function close() {
      drawer.hidden = true;
      toggle.textContent = "Open calculator";
      toggle.setAttribute("aria-expanded", "false");
      saveState();
    }

    function clear() {
      try {
        sessionStorage.removeItem(key);
      } catch {
        // Ignore storage failures.
      }
      if (calculator) {
        calculator.setBlank();
        calculator.resize();
      }
      status.textContent = "Calculator cleared.";
    }

    function setMathMode(enabled) {
      host.hidden = !Boolean(enabled);
      if (!host.hidden) {
        // Begin downloading Desmos as soon as a Math question is visible so the
        // calculator is usually ready before the learner opens the drawer.
        preload();
      }
      if (!host.hidden && !drawer.hidden) {
        window.setTimeout(() => calculator?.resize(), 0);
      }
    }

    toggle.addEventListener("click", () => {
      if (drawer.hidden) open();
      else close();
    });
    clearButton.addEventListener("click", clear);
    window.addEventListener("resize", () => {
      if (!host.hidden && !drawer.hidden) calculator?.resize();
    });
    window.addEventListener("beforeunload", saveState);

    // Warm the external calculator in idle time. It does not instantiate the
    // calculator or open the drawer, but it removes most of the wait on first use.
    const warmDesmos = () => { preload(); };
    if ("requestIdleCallback" in window) window.requestIdleCallback(warmDesmos, { timeout: 2500 });
    else window.setTimeout(warmDesmos, 1200);

    return {
      setMathMode,
      preload,
      close,
      clear,
      resize() {
        if (!host.hidden && !drawer.hidden) calculator?.resize();
      },
    };
  }

  window.GreenbookDesmos = { create };
})();
