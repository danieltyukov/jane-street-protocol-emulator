// SPDX-License-Identifier: Apache-2.0
// The reference model in a worker of its own, shared by all parts of the page that run programs.
"use strict";
const Model = {
  worker: null, waiting: new Map(), count: 0, started: null,
  start() {
    if (this.started) return this.started;
    this.worker = new Worker("worker.js");
    this.worker.onmessage = ({ data }) => { const done = this.waiting.get(data.id); this.waiting.delete(data.id); if (done) done(data); };
    this.worker.onerror = e => this.drop("The model did not start: " + (e.message || "the browser blocked it"));
    return this.started = this.ask({ job: "start" });
  },
  ask(message) { return new Promise(done => { message.id = ++this.count; this.waiting.set(message.id, done); this.worker.postMessage(message); }); },
  drop(error) { for (const done of this.waiting.values()) done({ error }); this.waiting.clear(); },
  stop() { if (this.worker) this.worker.terminate(); this.started = null; this.drop("Stopped"); },
};
