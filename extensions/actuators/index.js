// A single dependency-free extension for Foxglove and Lichtblick.
const SERVICE = "/maritime/actuators/control";
const LEFT = "left", RIGHT = "right", CENTER = "center", HOLD = "hold";
const HEARTBEAT_MS = 150;
const RESPONSE_MS = 1500;
const TARGETS = [
  { name: "Rudder", target: "rudder", title: "Рулевой шток" },
  { name: "Servo", target: "servo", title: "Сервопривод" },
];
const LABEL = {
  left: "← Влево", right: "Вправо →", instruction: "Удерживайте кнопку. При отпускании — центр.",
  ready: "Готово к управлению", disconnected: "Нет подключения к сервисам",
  held: "Удержание запрошено", centering: "Запрошен центр", timeout: "Ответ не получен",
  unknown: "Результат неизвестен. Проверьте PWM; сработает таймер удержания, если мост доступен.",
  rejected: "Команда отклонена", releasing: "Запрос центрирования…",
};
const CAMERA_PANEL = "CameraPTZ";
const CAMERA_TITLE = "Управление камерой · PTZ";
const CAMERA_SERVICE = "/bekt/camera/control";
const CAMERA_STATE_TOPIC = "/bekt/camera/state";
const CAMERA_IMAGE_TOPIC = "/bekt/camera/image_raw/compressed";
const CAMERA_STATUS = "PTZ недоступен";
const CAMERA_STOP = "stop";
const CAMERA_SIGNAL_MS = 4500;
const CAMERA_STATE_MS = 2500;
const CAMERA_WINDOW_MS = 3000;
const CAMERA_REFRESH_MS = 250;
const CAMERA_RESPONSE_MS = 18000;
const CAMERA_WAIT = "Ожидается подтверждение камеры";
const CAMERA_UNKNOWN = "Результат неизвестен. Проверьте положение камеры.";
const CAMERA_NO_VIDEO = "Видео: нет сигнала";
const CAMERA_DPAD = [
  { label: "↑ Вверх", area: "up", action: "up" },
  { label: "← Влево", area: "left", action: LEFT },
  { label: "Стоп", area: "stop", action: CAMERA_STOP },
  { label: "Вправо →", area: "right", action: RIGHT },
  { label: "↓ Вниз", area: "down", action: "down" },
];
const CAMERA_ZOOM = [{ label: "Зум −", action: "zoom_out" }, { label: "Зум +", action: "zoom_in" }];

function initPanel(context, target) {
  const root = document.createElement("div");
  Object.assign(root.style, { padding: "12px", display: "grid", gap: "12px", height: "100%",
    boxSizing: "border-box", alignContent: "center", fontFamily: "inherit", userSelect: "none" });
  const info = document.createElement("div");
  info.textContent = LABEL.instruction;
  const buttons = document.createElement("div");
  Object.assign(buttons.style, { display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" });
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  const left = makeButton(LEFT), right = makeButton(RIGHT);
  buttons.append(left, right);
  root.append(info, buttons, status);
  context.panelElement.append(root);
  context.setDefaultPanelTitle?.(target.title);

  let gesture;
  let releasePending = false;
  let disposed = false;
  let interval;
  let lastStatus;

  function makeButton(direction) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = LABEL[direction];
    Object.assign(button.style, { font: "inherit", fontWeight: "600", fontSize: "18px", minHeight: "64px",
      background: "#155f99", color: "white", border: "0", borderRadius: "6px", touchAction: "none", cursor: "pointer" });
    button.addEventListener("pointerdown", event => {
      if (!event.isPrimary || event.button !== 0 || !begin(direction, button, event.pointerId)) return;
      try { button.setPointerCapture(event.pointerId); } catch { release(); }
      event.preventDefault();
    });
    for (const eventName of ["pointerup", "pointercancel", "lostpointercapture"]) {
      button.addEventListener(eventName, event => {
        if (gesture?.button === button && gesture.pointer === event.pointerId) release();
      });
    }
    button.addEventListener("keydown", event => {
      if (![" ", "Enter"].includes(event.key)) return;
      event.preventDefault();
      if (!event.repeat) begin(direction, button, undefined, event.key);
    });
    button.addEventListener("keyup", event => {
      if (gesture?.button === button && gesture.key === event.key) {
        event.preventDefault();
        release();
      }
    });
    button.addEventListener("blur", () => { if (gesture?.button === button) release(); });
    button.addEventListener("contextmenu", event => event.preventDefault());
    return button;
  }

  function refresh() {
    if (disposed) return;
    const connected = typeof context.callService === "function";
    // Не отключаем кнопку, которая удерживается: она должна получить pointerup.
    for (const button of [left, right]) {
      button.disabled = !connected || releasePending || (!!gesture && gesture.button !== button);
      button.style.opacity = button.disabled ? "0.5" : "1";
      button.style.background = gesture?.button === button ? "#08715f" : "#155f99";
      button.setAttribute("aria-pressed", String(gesture?.button === button));
    }
    status.textContent = connected ? (lastStatus ?? LABEL.ready) : LABEL.disconnected;
  }

  async function call(token, action) {
    if (typeof context.callService !== "function") throw new Error(LABEL.disconnected);
    let timer;
    try {
      return await Promise.race([
        context.callService(SERVICE, { target: target.target, token, action }),
        new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(LABEL.timeout)), RESPONSE_MS); }),
      ]);
    } finally { clearTimeout(timer); }
  }

  async function pulse(current, action) {
    if (gesture !== current || current.pending) return;
    if (document.hidden || root.isConnected === false || root.getClientRects?.().length === 0) {
      release();
      return;
    }
    current.pending = true;
    try {
      const response = await call(current.token, action);
      if (gesture !== current) return;
      if (!response?.success) {
        release(response?.message ?? LABEL.rejected);
        return;
      }
      lastStatus = action === HOLD ? LABEL.held : (response.message ?? LABEL.held);
    } catch (error) {
      if (gesture === current) release(error.message);
    } finally {
      current.pending = false;
      refresh();
    }
  }

  function begin(direction, button, pointer, key) {
    if (disposed || gesture || releasePending || typeof context.callService !== "function" || document.hidden) return false;
    const token = Array.from(crypto.getRandomValues(new Uint32Array(4)), value => value.toString(16).padStart(8, "0")).join("");
    const current = { token, button, pointer, key, pending: false };
    gesture = current;
    lastStatus = LABEL.held;
    interval = setInterval(() => { void pulse(current, HOLD); }, HEARTBEAT_MS);
    void pulse(current, direction);
    refresh();
    return true;
  }

  function release(reason) {
    const current = gesture;
    if (!current) return;
    gesture = undefined;
    clearInterval(interval);
    interval = undefined;
    releasePending = true;
    lastStatus = reason ?? LABEL.releasing;
    if (current.pointer !== undefined && current.button.hasPointerCapture(current.pointer)) {
      current.button.releasePointerCapture(current.pointer);
    }
    refresh();
    // Центр отправляется отдельно от ожидающего ответа на удержание. Токен защищает от запоздалого старта.
    void call(current.token, CENTER).then(response => {
      lastStatus = reason ?? (response?.success ? LABEL.centering : (response?.message ?? LABEL.rejected));
    }).catch(() => {
      lastStatus = reason ? `${reason}. ${LABEL.unknown}` : LABEL.unknown;
    }).finally(() => { releasePending = false; refresh(); });
  }

  const onBlur = () => release();
  const onVisibility = () => { if (document.hidden) release(); };
  window.addEventListener("blur", onBlur);
  window.addEventListener("pagehide", onBlur);
  document.addEventListener("visibilitychange", onVisibility);
  context.onRender = (_state, done) => {
    if (gesture && typeof context.callService !== "function") release(LABEL.disconnected);
    refresh();
    done();
  };
  context.watch("topics");
  refresh();
  return () => {
    disposed = true;
    release();
    window.removeEventListener("blur", onBlur);
    window.removeEventListener("pagehide", onBlur);
    document.removeEventListener("visibilitychange", onVisibility);
    root.remove();
  };
}

function initCameraPanel(context) {
  const root = document.createElement("div");
  Object.assign(root.style, { padding: "12px", display: "grid", gap: "14px", height: "100%",
    boxSizing: "border-box", alignContent: "center", fontFamily: "inherit", overflow: "auto" });
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  status.textContent = CAMERA_STATUS;
  const directions = document.createElement("div");
  Object.assign(directions.style, { display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))",
    gridTemplateAreas: '". up ." "left stop right" ". down ."', gap: "8px" });
  const zoom = document.createElement("div");
  Object.assign(zoom.style, { display: "grid", gridTemplateColumns: "1fr 1fr", gap: "8px" });
  const buttons = [];
  const clock = () => globalThis.performance?.now() ?? Date.now();
  let state, stateAt, frameAt, lastStamp, firstFrameAt, disposed = false, pending, sequence = 0, lastResult;
  let transportFault = false;
  let frames = [];
  const waits = new Set();

  function available(now = clock()) {
    return !disposed && !transportFault && typeof context.callService === "function" && stateAt !== undefined &&
      now - stateAt <= CAMERA_STATE_MS;
  }

  function enabled(action) {
    if (!available()) return false;
    if (action === CAMERA_STOP) return state?.stop_available === true && pending !== CAMERA_STOP;
    return state?.control_available === true && !state.busy && !pending;
  }

  function refresh() {
    if (disposed) return;
    const now = clock();
    frames = frames.filter(time => now - time <= CAMERA_WINDOW_MS);
    const hasVideo = frameAt !== undefined && now - frameAt <= CAMERA_SIGNAL_MS;
    const duration = Math.max(1000, Math.min(CAMERA_WINDOW_MS, now - (firstFrameAt ?? now)));
    const fps = frames.length * 1000 / duration;
    const videoLabel = hasVideo ? `Видео: ${fps.toFixed(1)} кадр/с` : CAMERA_NO_VIDEO;
    for (const { button, action } of buttons) {
      button.disabled = !enabled(action);
      button.style.opacity = button.disabled ? "0.6" : "1";
      button.style.cursor = button.disabled ? "not-allowed" : "pointer";
    }
    const ptz = available(now) ? (state?.status ?? CAMERA_STATUS) : CAMERA_STATUS;
    const position = available(now) && state?.position_valid ?
      ` · ${(state.azimuth / 10).toFixed(1)}° / ${(state.elevation / 10).toFixed(1)}° / ${(state.absolute_zoom / 10).toFixed(1)}×` : "";
    status.textContent = `${videoLabel} · ${ptz}${position}${lastResult ? ` · ${lastResult}` : ""}`;
  }

  async function send(action) {
    if (!enabled(action)) return;
    const serial = ++sequence;
    pending = action;
    lastResult = CAMERA_WAIT;
    refresh();
    let timer, cancelWait;
    try {
      const result = await Promise.race([
        context.callService(CAMERA_SERVICE, { action }),
        new Promise((_, reject) => {
          cancelWait = () => { clearTimeout(timer); reject(new Error(CAMERA_UNKNOWN)); };
          timer = setTimeout(cancelWait, CAMERA_RESPONSE_MS);
          waits.add(cancelWait);
        }),
      ]);
      if (!disposed && sequence === serial) lastResult = result?.message ?? CAMERA_UNKNOWN;
    } catch {
      if (!disposed && sequence === serial) {
        lastResult = CAMERA_UNKNOWN;
        // API панели не предоставляет список сервисов. После отказа не предлагаем повтор до обновления источника.
        transportFault = true;
      }
    } finally {
      clearTimeout(timer);
      waits.delete(cancelWait);
      if (!disposed && sequence === serial) { pending = undefined; refresh(); }
    }
  }

  function reset() {
    state = stateAt = frameAt = firstFrameAt = lastStamp = pending = lastResult = undefined;
    frames = [];
    transportFault = false;
    sequence++;
    for (const cancel of waits) cancel();
  }

  function makeCameraButton(config) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = config.label;
    button.disabled = true;
    Object.assign(button.style, { font: "inherit", fontWeight: "600", minHeight: "54px", padding: "6px",
      overflowWrap: "anywhere", borderRadius: "6px", border: "1px solid currentColor", opacity: "0.6",
      cursor: "not-allowed", color: "inherit", background: "transparent" });
    if (config.area) button.style.gridArea = config.area;
    buttons.push({ button, action: config.action });
    button.addEventListener("click", () => { void send(config.action); });
    return button;
  }

  directions.append(...CAMERA_DPAD.map(makeCameraButton));
  zoom.append(...CAMERA_ZOOM.map(makeCameraButton));
  root.append(directions, zoom, status);
  context.panelElement.append(root);
  context.setDefaultPanelTitle?.(CAMERA_TITLE);
  context.onRender = (render, done) => {
    if (render.didSeek) reset();
    if (render.topics && !render.topics.some(topic => topic.name === CAMERA_STATE_TOPIC)) {
      state = stateAt = pending = undefined;
      transportFault = false;
      sequence++;
    }
    if (render.topics && !render.topics.some(topic => topic.name === CAMERA_IMAGE_TOPIC)) {
      frameAt = firstFrameAt = lastStamp = undefined;
      frames = [];
    }
    const now = clock();
    for (const event of render.currentFrame ?? []) {
      if (event.topic === CAMERA_STATE_TOPIC) {
        if (stateAt === undefined || now - stateAt > CAMERA_STATE_MS) transportFault = false;
        state = event.message;
        stateAt = now;
      } else if (event.topic === CAMERA_IMAGE_TOPIC) {
        const stamp = event.message?.header?.stamp;
        const key = stamp && (stamp.sec || stamp.nanosec || stamp.nsec) ? `${stamp.sec}:${stamp.nanosec ?? stamp.nsec}` : undefined;
        if (key !== undefined && lastStamp === key) continue;
        lastStamp = key;
        if (frameAt === undefined || now - frameAt > CAMERA_SIGNAL_MS) { frames = []; firstFrameAt = now; }
        frameAt = now;
        frames.push(now);
      }
    }
    refresh();
    done();
  };
  context.watch("topics");
  context.watch("currentFrame");
  context.watch("didSeek");
  context.subscribe([{ topic: CAMERA_STATE_TOPIC }, { topic: CAMERA_IMAGE_TOPIC }]);
  const refreshTimer = setInterval(refresh, CAMERA_REFRESH_MS);
  refresh();
  return () => { disposed = true; reset(); clearInterval(refreshTimer); context.unsubscribeAll?.(); root.remove(); };
}

// Foxglove передаёт объект module, но не гарантирует отдельную переменную exports.
module.exports = {
  activate(context) {
    for (const target of TARGETS) context.registerPanel({ name: target.name, initPanel: panel => initPanel(panel, target) });
    context.registerPanel({ name: CAMERA_PANEL, initPanel: initCameraPanel });
  },
};
