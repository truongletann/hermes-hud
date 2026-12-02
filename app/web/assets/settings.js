"use strict";

const byId = (id) => document.getElementById(id);
const controls = {
  background: byId("background"),
  accent: byId("accent"),
  fontScale: byId("font-scale"),
};
const names = { cpu: "CPU", ram: "RAM", disk: "Ổ đĩa", hermes: "Hermes Agent" };
const preview = byId("preview");
const status = byId("status");
const requestHeaders = { "Content-Type": "application/json", "X-Settings-Request": "1" };
const screenControls = byId("screen-controls");
const screenBrightness = byId("screen-brightness");
const screenPower = byId("screen-power");
const screenMessage = byId("screen-message");
let theme, defaults, saved, timer, previewRequest, previewUrl;
let screenSettings;

function message(text, isError = false) {
  status.textContent = text;
  status.dataset.error = String(isError);
}

function drawScreenControls() {
  screenBrightness.value = screenSettings.brightness;
  byId("brightness-value").value = `${screenSettings.brightness}%`;
  byId("screen-state").textContent = screenSettings.power ? "Đang bật" : "Đang ngủ";
  screenPower.textContent = screenSettings.power ? "Cho màn hình ngủ" : "Đánh thức màn hình";
}

function showScreenError(text) {
  screenMessage.textContent = text;
  screenMessage.dataset.error = "true";
  screenMessage.hidden = false;
}

async function updateScreen(changes) {
  const focused = document.activeElement;
  screenControls.disabled = true;
  screenMessage.hidden = true;
  try {
    const response = await fetch("/settings/screen", {
      method: "PUT", headers: requestHeaders, body: JSON.stringify(changes),
    });
    if (!response.ok) throw new Error("Screen update failed");
    screenSettings = await response.json();
  } catch {
    showScreenError("Không gửi được lệnh. Vui lòng thử lại.");
  } finally {
    drawScreenControls();
    screenControls.disabled = false;
    if (screenControls.contains(focused) && document.activeElement === document.body) focused.focus();
  }
}

screenBrightness.addEventListener("input", () => {
  byId("brightness-value").value = `${screenBrightness.value}%`;
});
screenBrightness.addEventListener("change", () => updateScreen({ brightness: Number(screenBrightness.value) }));
screenPower.addEventListener("click", () => updateScreen({ power: !screenSettings.power }));

async function loadScreenControls() {
  try {
    const response = await fetch("/settings/screen");
    if (!response.ok) throw new Error("Screen settings unavailable");
    screenSettings = await response.json();
    drawScreenControls();
    screenControls.disabled = false;
  } catch {
    showScreenError("Không tải được điều khiển màn hình. Hãy tải lại trang.");
  }
}

function setSaveState() {
  byId("save").disabled = JSON.stringify(theme) === JSON.stringify(saved);
}

function drawControls(focus) {
  controls.background.value = theme.background;
  controls.accent.value = theme.accent;
  controls.fontScale.value = theme.font_scale;
  byId("scale-value").value = `${theme.font_scale}%`;

  const blocks = theme.order.map((panel, index) => {
    const item = document.createElement("li");
    const label = document.createElement("label");
    label.className = "block-label";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = !theme.hidden.includes(panel);
    checkbox.addEventListener("change", () => {
      theme.hidden = theme.order.filter((name) => name === panel ? !checkbox.checked : theme.hidden.includes(name));
      schedulePreview();
    });
    label.append(checkbox, names[panel]);
    item.append(label);
    for (const [offset, arrow, direction] of [[-1, "↑", "lên"], [1, "↓", "xuống"]]) {
      const button = document.createElement("button");
      button.type = "button";
      button.id = `move-${panel}-${offset}`;
      button.textContent = arrow;
      button.setAttribute("aria-label", `Đưa ${names[panel]} ${direction}`);
      const next = index + offset;
      button.disabled = next < 0 || next >= theme.order.length;
      button.addEventListener("click", () => {
        [theme.order[index], theme.order[next]] = [theme.order[next], theme.order[index]];
        drawControls([button.id, `move-${panel}-${-offset}`]);
        schedulePreview();
      });
      item.append(button);
    }
    return item;
  });
  byId("blocks").replaceChildren(...blocks);
  if (focus) focus.map(byId).find((button) => !button.disabled)?.focus();
}

async function refreshPreview() {
  if (!theme || document.hidden) return;
  previewRequest?.abort();
  const request = new AbortController();
  previewRequest = request;
  try {
    const response = await fetch("/settings/preview", {
      method: "POST", headers: requestHeaders, body: JSON.stringify(theme), signal: request.signal,
    });
    if (!response.ok) throw new Error("Preview unavailable");
    const image = await response.blob();
    if (request.signal.aborted) return;
    const nextUrl = URL.createObjectURL(image);
    preview.src = nextUrl;
    preview.hidden = false;
    byId("loading").hidden = true;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = nextUrl;
  } catch (error) {
    if (error.name !== "AbortError") {
      byId("loading").textContent = "Không thể tải bản xem trước. Đang thử lại…";
      byId("loading").hidden = false;
    }
  }
}

function schedulePreview() {
  message("");
  setSaveState();
  clearTimeout(timer);
  previewRequest?.abort();
  timer = setTimeout(refreshPreview, 140);
}

for (const [control, key] of [
  [controls.background, "background"], [controls.accent, "accent"], [controls.fontScale, "font_scale"],
]) {
  control.addEventListener("input", () => {
    theme[key] = key === "font_scale" ? Number(control.value) : control.value;
    byId("scale-value").value = `${theme.font_scale}%`;
    schedulePreview();
  });
}

byId("reset").addEventListener("click", () => {
  theme = structuredClone(defaults);
  drawControls();
  schedulePreview();
  message("Đã khôi phục bản xem trước. Bấm Lưu giao diện để áp dụng.");
});

byId("editor").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = byId("save");
  button.disabled = true;
  for (const id of ["appearance", "layout-controls", "reset"]) byId(id).disabled = true;
  message("Đang lưu…");
  try {
    const response = await fetch("/settings/theme", {
      method: "PUT", headers: requestHeaders, body: JSON.stringify(theme),
    });
    if (!response.ok) throw new Error("Save failed");
    saved = await response.json();
    message("Đã lưu giao diện.");
  } catch {
    message("Không lưu được giao diện. Vui lòng thử lại.", true);
  } finally {
    for (const id of ["appearance", "layout-controls", "reset"]) byId(id).disabled = false;
    setSaveState();
  }
});

async function load() {
  try {
    const response = await fetch("/settings/theme");
    if (!response.ok) throw new Error("Settings unavailable");
    const data = await response.json();
    saved = data.theme;
    theme = structuredClone(saved);
    defaults = data.defaults;
    byId("resolution").textContent = `${data.width} × ${data.height}`;
    drawControls();
    for (const id of ["appearance", "layout-controls", "reset"]) byId(id).disabled = false;
    refreshPreview();
    setInterval(refreshPreview, 2000);
    document.addEventListener("visibilitychange", refreshPreview);
  } catch {
    byId("loading").textContent = "Không thể tải cài đặt. Hãy tải lại trang.";
  }
}

load();
loadScreenControls();
