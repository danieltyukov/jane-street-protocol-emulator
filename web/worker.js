// SPDX-License-Identifier: Apache-2.0
// Runs the project's own Python files, the reference model and the test devices, away from the page's thread.
importScripts("https://cdn.jsdelivr.net/pyodide/v0.28.3/full/pyodide.js");

const root = new URL(".", self.location);
const files = ["tools/vernier/__init__.py", "tools/vernier/isa.py", "tools/vernier/asm.py", "tools/vernier/model.py",
  ...["__init__", "bench", "devices", "decoded", "drawn", "uart", "targets", "industry", "chips", "ports", "everyday", "sound", "more"].map(name => `test/protocols/${name}.py`),
  "docs/protocols.md"];
let bridge;

async function text(path) {
  const answer = await fetch(new URL(path, root));
  if (!answer.ok) throw new Error(`${path} did not load (${answer.status})`);
  return answer.text();
}

async function start() {
  const [python, ...sources] = await Promise.all([loadPyodide(), text("bridge.py"), ...files.map(text)]);
  python.FS.mkdirTree("/repo/programs");
  files.forEach((path, i) => {
    python.FS.mkdirTree("/repo/" + path.slice(0, path.lastIndexOf("/")));
    python.FS.writeFile("/repo/" + path, sources[i + 1]);
  });
  python.FS.writeFile("/repo/bridge.py", sources[0]);
  python.runPython("import sys; sys.path.insert(0, '/repo')");
  bridge = python.pyimport("bridge");
  return { cases: JSON.parse(bridge.cases()) };
}

const ready = start();
self.onmessage = async ({ data }) => {
  try {
    const first = await ready;
    if (data.job === "start") return postMessage({ id: data.id, ...first });
    if (data.job === "source") return postMessage({ id: data.id, source: await text(`programs/${data.file}.s`) });
    postMessage({ id: data.id, ...JSON.parse(bridge.run(data.name, data.source, JSON.stringify(data.words), JSON.stringify(data.skews || {}), data.seconds || 0)) });
  } catch (e) {
    const lines = String(e.message || e).trim().split("\n");
    postMessage({ id: data.id, error: lines[lines.length - 1].replace(/^[\w.]*(Error|Exception): /, "") });
  }
};
