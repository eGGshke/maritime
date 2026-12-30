// Run from the repository root with `node tests/test_actuator_panel.js` or `jsc tests/test_actuator_panel.js`.
const assert = (condition, message) => { if (!condition) throw new Error(message); };
class Element {
  constructor() { this.style = {}; this.children = []; this.events = {}; this.capture = new Set(); }
  append(...children) { this.children.push(...children); }
  setAttribute() {}
  remove() { this.removed = true; }
  addEventListener(name, callback) { (this.events[name] ??= new Set()).add(callback); }
  removeEventListener(name, callback) { this.events[name]?.delete(callback); }
  emit(name, event = {}) { for (const callback of this.events[name] ?? []) callback(event); }
  setPointerCapture(id) { this.capture.add(id); }
  hasPointerCapture(id) { return this.capture.has(id); }
  releasePointerCapture(id) { this.capture.delete(id); this.emit("lostpointercapture", { pointerId: id }); }
}
const windowMock = new Element();
const documentMock = Object.assign(new Element(), { hidden: false, createElement: () => new Element() });
let timerId = 0, token = 0;
const intervals = new Map(), timeouts = new Map();
const timer = map => callback => { map.set(++timerId, callback); return timerId; };
Object.assign(globalThis, { window: windowMock, document: documentMock,
  setInterval: timer(intervals), clearInterval: id => intervals.delete(id),
  setTimeout: timer(timeouts), clearTimeout: id => timeouts.delete(id) });
Object.defineProperty(globalThis, "crypto", { configurable: true, value: { getRandomValues: output => output.fill(++token) } });
// Загрузчик Foxglove предоставляет module и require, но не exports.
const extensionPath = "extensions/actuators/index.js";
const source = typeof require === "function" ? require("node:fs").readFileSync(extensionPath, "utf8") : readFile(extensionPath);
const hostModule = { exports: {} };
Function("module", "require", "exports", source)(hostModule, undefined, undefined);
const extension = hostModule.exports;
const panels = new Map();
extension.activate({ registerPanel: panel => panels.set(panel.name, panel) });
const calls = [];
let respond = () => Promise.resolve({ success: true });
const pointer = { isPrimary: true, button: 0, pointerId: 7, preventDefault() {} };
const flush = async () => { for (let i = 0; i < 10; i++) await Promise.resolve(); };
const pulse = () => { for (const callback of intervals.values()) callback(); };
const actions = () => calls.map(call => call.action).join(",");

async function run() {
  assert(panels.size === 3, "rudder, servo and camera panels registered");
  for (const [name, target] of [["Rudder", "rudder"], ["Servo", "servo"]]) {
    calls.length = 0;
    const panelElement = new Element();
    const context = { panelElement, watch() {}, callService(service, request) {
      assert(service === "/maritime/actuators/control", "correct service");
      assert(request.target === target, "correct target");
      calls.push(request);
      return respond(request);
    } };
    const cleanup = panels.get(name).initPanel(context);
    const [left, right] = panelElement.children[0].children[1].children;
    assert(calls.length === 0, "opening panel never commands motion");
    left.emit("pointerdown", pointer);
    await flush();
    pulse();
    await flush();
    left.emit("pointerup", pointer);
    await flush();
    assert(actions() === "left,hold,center", "press, heartbeat and release");
    assert(new Set(calls.map(call => call.token)).size === 1, "same gesture token");
    assert(intervals.size === 0, "no heartbeat after release");
    right.emit("pointerdown", pointer);
    await flush();
    windowMock.emit("blur");
    await flush();
    assert(actions() === "left,hold,center,right,center", "blur centers");
    assert(calls[3].token !== calls[0].token, "new press gets a new token");
    calls.length = 0;
    let answer;
    respond = request => request.action === "left" ? new Promise(resolve => { answer = resolve; }) : Promise.resolve({ success: true });
    left.emit("pointerdown", pointer);
    left.emit("pointercancel", pointer);
    await flush();
    assert(actions() === "left,center", "release does not wait for motion response");
    answer({ success: true });
    await flush();
    pulse();
    await flush();
    assert(actions() === "left,center", "late response does not resume motion");
    respond = () => Promise.resolve({ success: true });
    calls.length = 0;
    right.emit("pointerdown", pointer);
    cleanup();
    await flush();
    assert(actions() === "right,center", "unmount centers even with outstanding response");
    assert(intervals.size === 0, "no timers after unmount");
  }
  const panelElement = new Element();
  const transport = [];
  const context = { panelElement, callService: (...args) => transport.push(args),
    advertise: (...args) => transport.push(args), publish: (...args) => transport.push(args) };
  const cleanup = panels.get("CameraPTZ").initPanel(context);
  const root = panelElement.children[0];
  const controls = [...root.children[0].children, ...root.children[1].children];
  assert(controls.length === 7, "four directions, stop and two zoom controls");
  assert(controls.map(button => button.textContent).join("|") ===
    "↑ Вверх|← Влево|Стоп|Вправо →|↓ Вниз|Зум −|Зум +", "PTZ labels");
  for (const button of controls) {
    assert(button.disabled === true, "PTZ placeholder is disabled");
    button.emit("pointerdown", pointer);
    button.emit("pointerup", pointer);
    button.emit("click", pointer);
  }
  cleanup();
  await flush();
  assert(root.removed, "camera panel cleaned up");
  assert(transport.length === 0 && intervals.size === 0 && timeouts.size === 0, "camera panel never invokes transport or timers");
}
run().then(() => {
  if (typeof print === "function") print("Actuator panel: OK");
  else console.log("Actuator panel: OK");
}).catch(error => {
  if (typeof quit === "function") { print(error.stack); quit(1); }
  else { console.error(error); process.exitCode = 1; }
});
