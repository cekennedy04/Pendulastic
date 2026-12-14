// Runs fixture_hub_page.html's script against a pretend hub and pretend motion sensors, and
// prints one JSON line: for each scenario, what the page sent to /upload and what it showed.
// Used by tests/test_fixture_hub_page.py. No browser needed.
//
// Time: the page's clock moves on every read, as a real one does, and by 1/60 s per motion event.
// Its timers really fire, a thousand times faster (a 3 s wait takes 3 ms). Its 0.3 s status check
// does not run by itself: a scenario calls poll() where the real page would have checked.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const html = fs.readFileSync(process.env.FIXTURE_PAGE || path.join(__dirname, "..", "fixture_hub_page.html"), "utf8");
const script = html.match(/<script>([\s\S]*)<\/script>/)[1];

function page(hub, touch = 0) {
  const els = {};
  const el = id => els[id] || (els[id] = {id, textContent: "", className: "", value: "pretend", hidden: id === "keep",
                                          disabled: false, onclick: null});
  const listeners = {}, intervals = [], timeouts = [];
  let sock = null, clock = 1000;
  class FakeSocket {
    constructor() { this.readyState = 1; this.sent = []; sock = this; }
    send(t) { this.sent.push(JSON.parse(t)); }
  }
  const ctx = {
    console, JSON, Math, Map, Promise, String, Number, Infinity, isFinite,
    URL: {createObjectURL: () => "blob:x", revokeObjectURL() {}},
    Blob: function (parts) { this.parts = parts; },
    AbortController: function () { this.signal = {}; this.abort = () => {}; },
    setTimeout: (f, ms) => { timeouts.push(ms); return setTimeout(f, (ms || 0) / 1000); },
    clearTimeout: t => clearTimeout(t),
    setInterval: (f, ms) => { intervals.push({f, ms}); return intervals.length; },
    performance: {now: () => (clock += 0.5)},
    location: {protocol: "https:", host: "hub", hostname: "hub"},
    navigator: {userAgent: "pretend", maxTouchPoints: touch},
    window: {isSecureContext: true, addEventListener: (k, f) => { listeners[k] = f; }},
    document: {getElementById: el, addEventListener: (k, f) => { listeners["doc:" + k] = f; },
               createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}, visibilityState: "visible"},
    DeviceMotionEvent: function () {}, DeviceOrientationEvent: undefined,
    WebSocket: FakeSocket,
    fetch: async (url, opt) => hub(url, opt),
  };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  return {
    el, timeouts,
    msg: m => sock.onmessage({data: JSON.stringify(m)}),
    tick: ms => { clock += ms; },
    poll: () => intervals.find(i => i.ms === 300).f(),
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

const settle = (ms = 30) => new Promise(r => setTimeout(r, ms));

// A pretend hub. `status`: what /status says (or a function giving it). `upload`: the answer to an
// upload, a number (HTTP status) or "down" (the network fails).
function hubWith({status = {}, upload = 200} = {}) {
  const uploads = [];
  const hub = async (url, opt) => {
    if (url === "/status") {
      const s = typeof status === "function" ? await status() : status;
      return {ok: true, json: async () => ({connected: true, angle_deg: 0, recording: null, run: null, ...s})};
    }
    if (url === "/upload") {
      uploads.push(JSON.parse(opt.body));
      const code = typeof upload === "function" ? upload() : upload;
      if (code === "down") throw new Error("network down");
      return {ok: code === 200, status: code, json: async () => (code === 200 ? {ok: true} : {text: "refused"})};
    }
    throw new Error("unexpected " + url);
  };
  return {hub, uploads};
}

const stopped = (trial, run) => ({k: "stopped", trial, run, encoder_file: trial + ".csv", samples: 900, warnings: []});
const sent = h => h.uploads.map(u => [u.encoder_file, u.motion.length]);
const out = {};

(async () => {
  {   // an ordinary recording
    const h = hubWith(), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_001", run: "r1"}); p.move(200); p.msg(stopped("pf1214_001", "r1"));
    await settle();
    out.ordinary = {uploads: sent(h), msg: p.el("msg").textContent, keep: p.el("keep").hidden,
                    clock_step_ms: h.uploads[0].clock_step_ms, timeouts: p.timeouts};
  }
  {   // a failed Stop, then a Start this page missed that reuses the name
    const h = hubWith(), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_001", run: "r1"}); p.move(200);
    p.msg({k: "error", text: "the board stopped answering ... nothing was saved", not_saved: true, run: "r1"});
    p.msg(stopped("pf1214_001", "r2"));
    await settle();
    out.missed_start_after_failed_stop = {uploads: sent(h), msg: p.el("msg").textContent};
  }
  {   // a second phone is refused: no Save (that file would overwrite the kept one)
    const h = hubWith({upload: 409}), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_002", run: "r3"}); p.move(200); p.msg(stopped("pf1214_002", "r3"));
    await settle();
    out.refused_second_phone = {uploads: h.uploads.length, keep: p.el("keep").hidden, msg: p.el("msg").textContent};
  }
  {   // missed Stop, then heard the next Start: the earlier part goes, as it was when that recording ended
    const h = hubWith({status: {last_saved: stopped("pf1214_003", "r4"), recording: "pf1214_004", run: "r5"}});
    const p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_003", run: "r4"}); p.move(200);
    p.msg({k: "started", trial: "pf1214_004", run: "r5"}); p.move(50);
    await settle();
    out.missed_stop_then_start = {uploads: sent(h), msg: p.el("msg").textContent, counter: p.el("nm").textContent};
  }
  {   // sending fails after the next recording has begun: the failure is added, the instructions stay
    const h = hubWith({upload: "down"}), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_005", run: "r6"}); p.move(200); p.msg(stopped("pf1214_005", "r6"));
    p.msg({k: "started", trial: "pf1214_006", run: "r7"});
    await settle(60);
    out.late_failure = {tries: h.uploads.length, keep: p.el("keep").hidden, msg: p.el("msg").textContent,
                        cls: p.el("msg").className};
  }
  {   // the poll finds the recording ended unheard (missed Stop): it sends what was recorded until then
    const h = hubWith({status: {last_saved: stopped("pf1214_007", "r8")}}), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_007", run: "r8"}); p.move(200); p.tick(2000);
    await p.poll(); p.move(30);
    await settle();
    out.poll_missed_stop = {uploads: sent(h), msg: p.el("msg").textContent};
  }
  {   // missed both the Stop and the next Start: the poll sees another recording running
    const h = hubWith({status: {last_saved: stopped("pf1214_008", "r9"), recording: "pf1214_009", run: "r10"}});
    const p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_008", run: "r9"}); p.move(200); p.tick(2000);
    await p.poll(); p.move(30);
    await settle();
    out.poll_missed_stop_and_start = {uploads: sent(h), stop_enabled: !p.el("stop").disabled};
  }
  {   // a status reply asked for before Start, arriving after it, must not end the new recording
    let release;
    const gate = new Promise(r => { release = r; });
    const h = hubWith({status: async () => { await gate; return {recording: null}; }}), p = page(h.hub);
    await p.enable();
    p.tick(5000);
    const asked = p.poll();
    p.msg({k: "started", trial: "pf1214_010", run: "r11"}); p.tick(2000);
    release(); await asked; await settle();
    out.stale_reply = {uploads: h.uploads.length, still_recording: !p.el("stop").disabled};
  }
  {   // a second tap on Stop: the result already shown stays
    const h = hubWith(), p = page(h.hub);
    p.msg({k: "started", trial: "pf1214_011", run: "r12"}); p.msg(stopped("pf1214_011", "r12"));
    await settle();
    const before = p.el("msg").textContent;
    p.msg({k: "error", text: "nothing is recording", nothing_to_stop: true});
    out.double_stop = {same: p.el("msg").textContent === before, msg: p.el("msg").textContent};
  }
  {   // the poll finds the recording ended and the hub saved some other one: this one was not saved
    const h = hubWith({status: {last_saved: stopped("pf1214_012", "r99")}}), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_013", run: "r13"}); p.move(200); p.tick(2000);
    await p.poll(); await settle();
    out.poll_ended_unsaved = {uploads: sent(h), msg: p.el("msg").textContent};
  }
  {   // the poll sends a part whose Stop it missed; then the Stop arrives late: it is not sent twice
    const h = hubWith({status: {last_saved: stopped("pf1214_014", "r14")}}), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_014", run: "r14"}); p.move(200); p.tick(2000);
    await p.poll(); p.msg(stopped("pf1214_014", "r14"));
    await settle();
    out.stop_after_poll = {uploads: sent(h)};
  }
  {   // missed a failed Stop AND the restart under the same name: the restart's Stop must not take this motion
    const h = hubWith(), p = page(h.hub);
    await p.enable();
    p.msg({k: "started", trial: "pf1214_015", run: "r15"}); p.move(200);
    p.msg(stopped("pf1214_015", "r16"));
    await settle();
    out.missed_failure_and_restart = {uploads: sent(h), msg: p.el("msg").textContent};
  }
  {   // a second tap on Start: Start greys at once, and the hub's refusal does not cover the instructions
    const h = hubWith(), p = page(h.hub);
    await p.enable();
    p.el("start").onclick();
    const greyed = p.el("start").disabled;
    p.msg({k: "started", trial: "pf1214_016", run: "r17"});
    p.msg({k: "error", text: "pf1214_016 is still recording; stop it first", already_recording: true});
    out.double_start = {greyed, msg: p.el("msg").textContent, cls: p.el("msg").className};
    p.msg(stopped("pf1214_016", "r17")); await settle();
  }
  {   // Start refused (not zeroed): Start can be pressed again
    const h = hubWith(), p = page(h.hub);
    p.el("start").onclick();
    p.msg({k: "error", text: "the encoder has not been zeroed"});
    out.refused_start = {start_enabled: !p.el("start").disabled};
  }
  {   // a phone that never tapped Enable motion is told, in red; the laptop is not
    const phone = page(hubWith().hub, 5), laptop = page(hubWith().hub, 0);
    for (const p of [phone, laptop]) { p.msg({k: "started", trial: "pf1214_017", run: "r18"}); p.msg(stopped("pf1214_017", "r18")); }
    await settle();
    out.no_enable = {phone: [phone.el("msg").className, phone.el("msg").textContent],
                     laptop: [laptop.el("msg").className, laptop.el("msg").textContent]};
  }
  console.log(JSON.stringify(out));
})().catch(e => { console.log(JSON.stringify({error: String(e.stack || e)})); process.exit(1); });
