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
  const transport = [], subscriptions = [];
  const cameraState = { topic: "/bekt/camera/state", message: { control_available: true, busy: false,
    stop_available: true, position_valid: true, azimuth: 2680, elevation: 117, absolute_zoom: 10, status: "PTZ готов" } };
  const image = stamp => ({ topic: "/bekt/camera/image_raw/compressed", message: { header: { stamp: { sec: stamp, nanosec: 0 } } } });
  let time = 0;
  Object.defineProperty(globalThis, "performance", { configurable: true, value: { now: () => time } });
  let cameraRespond = () => Promise.resolve({ success: true, result: "confirmed", message: "Положение подтверждено" });
  const context = { panelElement, watch() {}, subscribe: items => subscriptions.push(...items),
    callService: (...args) => { transport.push(args); return cameraRespond(...args); } };
  const cleanup = panels.get("CameraPTZ").initPanel(context);
  const root = panelElement.children[0];
  const controls = [...root.children[0].children, ...root.children[1].children];
  assert(controls.length === 7, "four directions, stop and two zoom controls");
  assert(controls.map(button => button.textContent).join("|") ===
    "↑ Вверх|← Влево|Стоп|Вправо →|↓ Вниз|Зум −|Зум +", "PTZ labels");
  assert(subscriptions.length === 2, "state and image subscriptions");
  for (const button of controls) {
    assert(button.disabled === true, "PTZ unavailable without fresh state");
    button.emit("click", pointer);
  }
  assert(transport.length === 0, "opening and disabled controls never command motion");
  context.onRender({ currentFrame: [cameraState, image(1)] }, () => {});
  assert(controls.every(button => !button.disabled), "fresh camera state enables commands");
  assert(root.children[2].textContent.includes("кадр/с"), "status shows client frame rate");
  for (const button of controls) { button.emit("click", pointer); await flush(); }
  assert(transport.map(item => item[1].action).join(",") === "up,left,stop,right,down,zoom_out,zoom_in", "one call per press");
  assert(transport.every(item => item[0] === "/bekt/camera/control"), "camera calls only its own ROS 2 service");
  let moving;
  cameraRespond = (_, request) => request.action === "left" ? new Promise(resolve => { moving = resolve; }) :
    Promise.resolve({ success: true, message: "Стоп подтверждён" });
  controls[1].emit("click", pointer);
  controls[3].emit("click", pointer);
  assert(controls[3].disabled && !controls[2].disabled, "pending step blocks another step, not stop");
  controls[2].emit("click", pointer);
  await flush();
  moving({ success: true, message: "late" });
  await flush();
  assert(root.children[2].textContent.includes("Стоп подтверждён"), "old result cannot overwrite stop");
  assert(transport.length === 9, "no second movement while pending");
  time = 6000;
  pulse();
  assert(controls.every(button => button.disabled), "stale state disables controls");
  assert(root.children[2].textContent.includes("нет сигнала"), "signal loss within five seconds");
  context.onRender({ currentFrame: [cameraState, image(2)] }, () => {});
  assert(controls.every(button => !button.disabled), "recover after fresh video and PTZ state");
  context.onRender({ didSeek: true }, () => {});
  assert(controls.every(button => button.disabled), "seek clears stale control state");
  cleanup();
  await flush();
  assert(root.removed, "camera panel cleaned up");
  assert(transport.length === 9 && intervals.size === 0 && timeouts.size === 0, "no automatic PTZ commands or leaked timers");
}
run().then(() => {
  if (typeof print === "function") print("Actuator panel: OK");
  else console.log("Actuator panel: OK");
}).catch(error => {
  if (typeof quit === "function") { print(error.stack); quit(1); }
  else { console.error(error); process.exitCode = 1; }
});
