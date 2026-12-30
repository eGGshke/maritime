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

exports.activate = context => {
  for (const target of TARGETS) context.registerPanel({ name: target.name, initPanel: panel => initPanel(panel, target) });
};
