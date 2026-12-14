// Runs fixture_hub_page.html's script against a pretend hub and pretend motion sensors, and
// prints one JSON line per scenario: what the page sent to /upload and what it showed.
// Used by tests/test_fixture_hub_page.py. No browser needed.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const html = fs.readFileSync(path.join(__dirname, "..", "fixture_hub_page.html"), "utf8");
const script = html.match(/<script>([\s\S]*)<\/script>/)[1];

function page(hub) {
  const els = {};
  const el = id => els[id] || (els[id] = {id, textContent: "", className: "", value: "pretend", hidden: id === "keep",
                                          disabled: false, onclick: null});
  const listeners = {};
  let sock = null, clock = 1000;
  class FakeSocket {
    constructor() { this.readyState = 1; this.sent = []; sock = this; }
    send(t) { this.sent.push(JSON.parse(t)); }
  }
  const ctx = {
    console, JSON, Math, Map, Promise, String, Number, Infinity, isFinite, URL: {createObjectURL: () => "blob:x", revokeObjectURL() {}},
    Blob: function (parts) { this.parts = parts; },
    AbortController: function () { this.signal = {}; this.abort = () => {}; },
    setTimeout: (f, ms) => (ms >= 3000 ? 0 : setTimeout(f, 0)), clearTimeout() {},
    setInterval: () => 0,
    performance: {now: () => (clock += 0.5)},          // moves on its own, as a real clock does
    location: {protocol: "https:", host: "hub", hostname: "hub"},
    navigator: {userAgent: "pretend"},
    window: {isSecureContext: true, addEventListener: (k, f) => { listeners[k] = f; }},
    document: {getElementById: el, addEventListener: (k, f) => { listeners["doc:" + k] = f; },
               createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}, visibilityState: "visible"},
    DeviceMotionEvent: function () {}, DeviceOrientationEvent: undefined,
    WebSocket: FakeSocket,
    fetch: async (url, opt) => hub(url, opt),
  };
  vm.createContext(ctx);
  vm.runInContext(script + "\n;globalThis.__finish = finish;", ctx);
  return {
    ctx, el, listeners,
    msg: m => sock.onmessage({data: JSON.stringify(m)}),
    tick: ms => { clock += ms; },
    async enable() { await el("enable").onclick(); },
    move(n) {
      for (let i = 0; i < n; i++) {
        clock += 1000 / 60;
        listeners.devicemotion({timeStamp: clock - 1, accelerationIncludingGravity: {x: 0, y: 9.8, z: 0},
                                rotationRate: {alpha: 0, beta: 1, gamma: 0}, acceleration: {x: 0, y: 0, z: 0}});
      }
    },
  };
}

const settle = () => new Promise(r => setTimeout(r, 20));

function hubWith(status = {}, uploadStatus = 200) {
  const uploads = [];
  const hub = async (url, opt) => {
    if (url === "/status") return {ok: true, json: async () => ({connected: true, angle_deg: 0, recording: null, ...status})};
    if (url === "/upload") {
      uploads.push(JSON.parse(opt.body));
      return {ok: uploadStatus === 200, status: uploadStatus,
              json: async () => (uploadStatus === 200 ? {ok: true} : {text: "another page"})};
    }
    throw new Error("unexpected " + url);
  };
  return {hub, uploads};
}

const stopped = (trial, run) => ({k: "stopped", trial, run, encoder_file: trial + ".csv", samples: 900, warnings: []});
const out = {};

(async () => {
  {   // an ordinary recording
    const h = hubWith(), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_001", run: "r1"}); p.move(200); p.msg(stopped("pf1214_001", "r1"));
    await settle();
    out.ordinary = {uploads: h.uploads.map(u => [u.encoder_file, u.motion.length]), msg: p.el("msg").textContent,
                    keep: p.el("keep").hidden};
  }
  {   // the page missed this Start: it must not send the last recording's motion under the new name
    const h = hubWith(), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_001", run: "r1"}); p.move(200);
    p.msg({k: "error", text: "the board stopped answering ... nothing was saved", not_saved: true, run: "r1"});
    // the next Start reuses the name pf1214_001 (no file was written) and the page misses it
    p.msg(stopped("pf1214_001", "r2"));
    await settle();
    out.missed_start_after_failed_stop = {uploads: h.uploads.length, msg: p.el("msg").textContent};
  }
  {   // a second phone is refused: it must not offer Save (that file would overwrite the kept one)
    const h = hubWith({}, 409), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_002", run: "r3"}); p.move(200); p.msg(stopped("pf1214_002", "r3"));
    await settle();
    out.refused_second_phone = {uploads: h.uploads.length, keep: p.el("keep").hidden, msg: p.el("msg").textContent};
  }
  {   // the page missed Stop, and the next Start arrived before it noticed: the earlier part is still sent
    const h = hubWith({last_saved: stopped("pf1214_003", "r4")}), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_003", run: "r4"}); p.move(200);
    p.msg({k: "started", trial: "pf1214_004", run: "r5"}); p.move(50);
    await settle();
    out.missed_stop_then_start = {uploads: h.uploads.map(u => [u.encoder_file, u.motion.length]),
                                  msg: p.el("msg").textContent};
  }
  {   // a send that fails keeps the recording for Save; a later recording's message is not replaced
    let fail = true;
    const uploads = [];
    const hub = async (url, opt) => {
      if (url === "/status") return {ok: true, json: async () => ({connected: true, angle_deg: 0, recording: null})};
      uploads.push(JSON.parse(opt.body));
      if (fail) throw new Error("network down");
      return {ok: true, status: 200, json: async () => ({ok: true})};
    };
    const p = page(hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_005", run: "r6"}); p.move(200); p.msg(stopped("pf1214_005", "r6"));
    await settle();
    const keepAfterFail = p.el("keep").hidden;
    fail = false;
    p.msg({k: "started", trial: "pf1214_006", run: "r7"});
    out.failed_send = {tries: uploads.length, keep_hidden: keepAfterFail, msg: p.el("msg").textContent};
  }
  console.log(JSON.stringify(out));
})().catch(e => { console.log(JSON.stringify({error: String(e.stack || e)})); process.exit(1); });
