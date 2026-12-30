/**
 * Front end of PatinaeView.
 *
 * It runs the unmodified Patinae widget front end and adds two things.
 *
 * 1. Files that Patinae would hand to the browser as downloads (png, save) can be
 *    captured and sent to the Python kernel instead. Patinae makes a download by
 *    creating a blob URL, putting it on an <a download> element, and clicking it.
 *    The hook below watches for that sequence while a capture request from Python
 *    is waiting.
 *
 * 2. Atom picking is completed. The widget front end of Patinae 0.5.5 submits a pick
 *    on a click but never collects the result, and it leaves the selection overlay
 *    off, so a click has no effect. Here the viewer object is captured when it is
 *    created, the overlay is switched on, and finished picks are collected on every
 *    frame and reported to Python.
 */
const UPSTREAM_SRC = __UPSTREAM_SRC__;

function installHook() {
  if (window.__patinaeJupyterHook) return window.__patinaeJupyterHook;
  const hook = { jobs: [], blobs: new Map() };
  const origCreate = URL.createObjectURL.bind(URL);
  URL.createObjectURL = function (obj) {
    const url = origCreate(obj);
    if (hook.jobs.length && obj instanceof Blob) hook.blobs.set(url, obj);
    return url;
  };
  const origClick = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    if (hook.jobs.length && this.download && hook.blobs.has(this.href)) {
      const blob = hook.blobs.get(this.href);
      hook.blobs.delete(this.href);
      const job = hook.jobs.shift();
      clearTimeout(job.timer);
      job.deliver(this.download, blob);
      if (!job.alsoDownload) return;
    }
    return origClick.call(this);
  };
  window.__patinaeJupyterHook = hook;
  return hook;
}

/**
 * Give the upstream front end a model whose glue source records each viewer that it
 * creates, keyed by canvas id. Nothing else about the model changes.
 */
function withViewerCapture(model) {
  const glue = model.get("_glue_js") || "";
  const m = glue.match(/([A-Za-z_$][\w$]*) as WebViewer\b/);
  if (!m) return model;
  const picking = model.get("_picking") ? "true" : "false";
  const patched = glue + `
;(() => {
  const C = ${m[1]};
  const create = C.create;
  C.create = function (...args) {
    // The upstream front end passes only the canvas id, which leaves picking
    // without its render target. Ask for picking and the overlay at creation.
    if (args.length < 2) args = [args[0], ${picking}, ${picking}];
    return Promise.resolve(create.apply(C, args)).then((viewer) => {
      (globalThis.__patinaeJupyterViewers ||= new Map()).set(args[0], viewer);
      return viewer;
    });
  };
})();
`;
  return new Proxy(model, {
    get(target, prop) {
      if (prop === "get") return (key) => (key === "_glue_js" ? patched : target.get(key));
      const value = target[prop];
      return typeof value === "function" ? value.bind(target) : value;
    },
  });
}

export default {
  async render({ model, el }) {
    const hook = installHook();

    const onMsg = (msg) => {
      if (!msg || msg.pj !== 1) return;
      if (msg.method === "arm") {
        // Several views of one widget all receive the request. Only one may hold it.
        if (!hook.jobs.some((j) => j.id === msg.id)) {
          const job = {
            id: msg.id,
            alsoDownload: !!msg.also_download,
            deliver: async (name, blob) => {
              const buf = await blob.arrayBuffer();
              model.send({ pj: 1, id: msg.id, name, size: buf.byteLength }, undefined, [buf]);
            },
          };
          job.timer = setTimeout(() => {
            hook.jobs = hook.jobs.filter((j) => j !== job);
          }, msg.timeout_ms || 120000);
          hook.jobs.push(job);
        }
        model.send({ pj: 1, id: msg.id, armed: true });
      } else if (msg.method === "disarm") {
        hook.jobs = hook.jobs.filter((j) => j.id !== msg.id);
      }
    };
    model.on("msg:custom", onMsg);

    const url = URL.createObjectURL(new Blob([UPSTREAM_SRC], { type: "application/javascript" }));
    let upstream;
    try {
      upstream = await import(/* webpackIgnore: true */ url);
    } finally {
      URL.revokeObjectURL(url);
    }
    const cleanup = await upstream.default.render({ model: withViewerCapture(model), el });

    // Complete the picks that the upstream front end leaves pending.
    const canvas = el.querySelector("canvas");
    const viewer = canvas && window.__patinaeJupyterViewers
      ? window.__patinaeJupyterViewers.get(canvas.id) : null;
    let pickFrame = 0;
    const syncOverlay = () => {
      try {
        if (viewer) viewer.set_selection_overlay_enabled(!!model.get("_picking"));
      } catch (e) {
        console.warn("patinae_jupyter: could not switch the selection overlay", e);
      }
    };
    if (viewer) {
      syncOverlay();
      model.on("change:_picking", syncOverlay);
      const pickLoop = () => {
        try {
          viewer.poll_pending_picks();
          const pick = viewer.take_completed_pick();
          if (pick !== undefined) model.send({ pj: 1, event: "pick", pick: pick ?? null });
        } catch (e) {
          console.warn("patinae_jupyter: picking stopped", e);
          return;
        }
        pickFrame = requestAnimationFrame(pickLoop);
      };
      pickFrame = requestAnimationFrame(pickLoop);
    } else {
      console.warn("patinae_jupyter: the Patinae viewer object was not found, so picking is unavailable.");
    }

    return () => {
      cancelAnimationFrame(pickFrame);
      model.off("msg:custom", onMsg);
      model.off("change:_picking", syncOverlay);
      if (canvas && window.__patinaeJupyterViewers) window.__patinaeJupyterViewers.delete(canvas.id);
      if (typeof cleanup === "function") cleanup();
    };
  },
};
