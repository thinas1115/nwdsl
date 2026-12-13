// GitHub Pages 版 playground のバックエンド。
//
// ローカルの `nwdsl serve` が Python サーバーで処理している /api/* を、
// ブラウザ内の Python (Pyodide) で同じコード (nwdsl.webapp.handle_get / handle_render) を
// 動かして処理する。D2 の SVG 化は D2 公式の WebAssembly 版で行う。
//
// scripts/build_pages.py がこのファイルを pages-backend.js として出力し、
// playground.html の本体スクリプトより前に読み込ませる。
"use strict";

(() => {
  // Pyodide のバージョンを変えるときは、pydantic / PyYAML が同梱されていることを確認する
  const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
  // @terrastruct/d2 0.1.33 は D2 v0.7.0 系を同梱しており、ローカルで使っている D2 v0.7.1 と
  // 同じ図になる (examples の全ビューで確認済み)。0.2 以降は D2 v0.10 系で配置が変わる
  const D2_URL = "https://cdn.jsdelivr.net/npm/@terrastruct/d2@0.1.33/dist/browser/index.js";
  const BUNDLE_URL = "nwdsl-bundle.zip";

  const GLUE = `
import json, os, sys
sys.path.insert(0, "/home/pyodide/nwdsl/src")
os.chdir("/home/pyodide/nwdsl")  # examples/ と docs/ を cwd から探させる
from nwdsl.webapp import handle_get, handle_render

def api_get(path, query_json):
    status, obj = handle_get(path, json.loads(query_json))
    return json.dumps(obj, ensure_ascii=False)

def api_render(payload_json):
    return json.dumps(handle_render(json.loads(payload_json), None, client_d2=True),
                      ensure_ascii=False)
`;

  const backend = {
    onProgress: null,
    api,
  };
  window.nwdslBackend = backend;

  const progress = (text) => { if (backend.onProgress) backend.onProgress(text); };

  let pyPromise = null;
  function python() {
    if (!pyPromise) {
      pyPromise = loadPython().catch((e) => { pyPromise = null; throw e; });
    }
    return pyPromise;
  }

  async function loadPython() {
    progress("Python を準備中… (初回は数秒かかります)");
    const [{ loadPyodide }, bundle] = await Promise.all([
      import(PYODIDE_URL + "pyodide.mjs"),
      fetch(BUNDLE_URL).then((r) => {
        if (!r.ok) throw new Error(`${BUNDLE_URL}: HTTP ${r.status}`);
        return r.arrayBuffer();
      }),
    ]);
    const py = await loadPyodide({ indexURL: PYODIDE_URL });
    await py.loadPackage(["pydantic", "pyyaml"]);
    py.unpackArchive(bundle, "zip", { extractDir: "/home/pyodide/nwdsl" });
    py.runPython(GLUE);
    return {
      get: py.globals.get("api_get"),
      render: py.globals.get("api_render"),
    };
  }

  let d2Promise = null;
  function d2() {
    if (!d2Promise) {
      d2Promise = import(D2_URL)
        .then((mod) => new mod.D2())
        .catch((e) => { d2Promise = null; throw e; });
    }
    return d2Promise;
  }

  // D2 の worker は応答と要求を順番でしか対応付けないので、同時に投げると
  // 別の要求の結果が返ってくる。1件ずつ順番に処理する
  let d2Queue = Promise.resolve();
  function d2ToSvg(source) {
    const job = d2Queue.then(async () => {
      const engine = await d2();
      const compiled = await engine.compile(source, { layout: "elk" });
      const svg = await engine.render(compiled.diagram, compiled.renderOptions);
      if (typeof svg !== "string") throw new Error("D2 から SVG が返りませんでした");
      return svg;
    });
    d2Queue = job.catch(() => {});
    return job;
  }

  async function api(url, opts) {
    const u = new URL(url, location.href);
    const py = await python();
    if (u.pathname !== "/api/render") {
      const query = Object.fromEntries(u.searchParams.entries());
      return JSON.parse(py.get(u.pathname, JSON.stringify(query)));
    }
    const payload = JSON.parse((opts && opts.body) || "{}");
    const result = JSON.parse(py.render(JSON.stringify(payload)));
    if (result.engine === "d2" && result.svg == null && result.d2) {
      try {
        progress("D2 で描画中…");
        result.svg = await d2ToSvg(result.d2);
      } catch (e) {
        // D2 の WASM 版が読めないときは内蔵SVGで描いて、その旨を警告に出す
        console.error(e);
        const fallback = JSON.parse(py.render(JSON.stringify({ ...payload, engine: "svg" })));
        result.svg = fallback.svg;
        result.engine = "svg";
        result.issues = (result.issues || []).concat([{
          level: "warning", code: "d2-wasm",
          message: `D2 を読み込めなかったため内蔵SVGで描画しました (${e && e.message || e})`,
        }]);
      }
    }
    return result;
  }
})();
