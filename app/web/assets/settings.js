"use strict";

const byId = (id) => document.getElementById(id);
const colorNames = {
  background: "Màu nền", accent: "Màu nhấn", text: "Màu chữ", muted: "Chữ phụ", warn: "Cảnh báo", card: "Nền khối",
};
const preview = byId("preview");
const status = byId("status");
const requestHeaders = { "Content-Type": "application/json", "X-Settings-Request": "1" };
const screenControls = byId("screen-controls");
const screenBrightness = byId("screen-brightness");
const screenPower = byId("screen-power");
const screenMessage = byId("screen-message");
let view, draft, saved, timer, previewRequest, previewUrl;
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

async function refreshPreview() {
  if (!view || document.hidden) return;
  previewRequest?.abort();
  const request = new AbortController();
  previewRequest = request;
  try {
    const response = await fetch("/settings/preview", {
      method: "POST", headers: requestHeaders, body: view.paired ? "null" : JSON.stringify(draft), signal: request.signal,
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

function setSaveState() {
  byId("save").disabled = JSON.stringify(draft) === saved;
}

function schedulePreview() {
  message("");
  setSaveState();
  clearTimeout(timer);
  previewRequest?.abort();
  timer = setTimeout(refreshPreview, 140);
}

function draftFrom(data) {
  const { background, ...palette } = data.colors;
  return {
    title: data.title,
    background,
    palette,
    hidden: data.widgets.filter((widget) => widget.hidden).map((widget) => widget.id),
  };
}

function drawControls() {
  byId("title").value = draft.title;
  byId("colors").replaceChildren(...Object.entries(colorNames).map(([key, name]) => {
    const label = document.createElement("label");
    label.className = "color";
    const input = document.createElement("input");
    input.type = "color";
    input.value = (key === "background" ? draft.background : draft.palette[key]).toLowerCase();
    input.addEventListener("input", () => {
      if (key === "background") draft.background = input.value;
      else draft.palette[key] = input.value;
      schedulePreview();
    });
    label.append(name, input);
    return label;
  }));
  byId("blocks").replaceChildren(...view.widgets.map((widget) => {
    const item = document.createElement("li");
    const label = document.createElement("label");
    label.className = "block-label";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = !draft.hidden.includes(widget.id);
    checkbox.addEventListener("change", () => {
      draft.hidden = draft.hidden.filter((id) => id !== widget.id);
      if (!checkbox.checked) draft.hidden.push(widget.id);
      schedulePreview();
    });
    label.append(checkbox, widget.name);
    item.append(label);
    return item;
  }));
}

function drawHub() {
  const host = new URL(view.hub_url).host;
  byId("hub").hidden = !view.hub_enabled;
  byId("editor").hidden = view.paired;
  byId("pair").hidden = view.paired;
  byId("hub-code").hidden = !view.pairing_code;
  byId("hub-code").textContent = view.pairing_code
    ? `${view.pairing_code.slice(0, 3)}-${view.pairing_code.slice(3)}` : "";
  const text = byId("hub-text");
  if (view.paired) {
    const link = document.createElement("a");
    link.href = view.hub_url;
    link.textContent = `Chỉnh ở ${host}`;
    text.replaceChildren("Máy đã ghép, trang này chỉ để xem. ", link, ".");
  } else if (view.pairing_code) {
    text.textContent = `Nhập mã này ở ${host}. Mã đổi sau 10 phút.`;
  } else {
    text.textContent = `Chưa ghép. Máy vẫn chạy bình thường nếu không ghép với ${host}.`;
  }
}

async function readView() {
  const response = await fetch("/settings/design");
  if (!response.ok) throw new Error("Settings unavailable");
  const data = await response.json();
  data.colors = { background: data.background, ...data.palette };
  return data;
}

function adopt(data) {
  view = data;
  draft = draftFrom(data);
  saved = JSON.stringify(draft);
  drawControls();
  drawHub();
  setSaveState();
}

async function refreshHub() {
  if (document.hidden) return;
  try {
    const data = await readView();
    if (data.paired !== view.paired) adopt(data);
    else {
      view.pairing_code = data.pairing_code;
      drawHub();
    }
  } catch {
    // The preview reports connection problems.
  }
}

byId("title").addEventListener("input", () => {
  draft.title = byId("title").value;
  schedulePreview();
});

byId("pair").addEventListener("click", async () => {
  await fetch("/settings/pair", { method: "POST", headers: requestHeaders });
  setTimeout(refreshHub, 1500);
});

byId("reset").addEventListener("click", async () => {
  draft = { title: "", hidden: [] };
  await save("Đã khôi phục mặc định.");
});

async function save(done) {
  byId("save").disabled = true;
  message("Đang lưu…");
  try {
    const response = await fetch("/settings/design", {
      method: "PUT", headers: requestHeaders, body: JSON.stringify(draft),
    });
    if (!response.ok) throw new Error("Save failed");
    const data = await response.json();
    data.colors = { background: data.background, ...data.palette };
    adopt(data);
    message(done);
    refreshPreview();
  } catch {
    message("Không lưu được giao diện. Vui lòng thử lại.", true);
    setSaveState();
  }
}

byId("editor").addEventListener("submit", (event) => {
  event.preventDefault();
  save("Đã lưu giao diện.");
});

async function load() {
  try {
    const data = await readView();
    byId("resolution").textContent = `${data.width} × ${data.height}`;
    adopt(data);
    refreshPreview();
    setInterval(refreshPreview, 2000);
    setInterval(refreshHub, 10000);
    document.addEventListener("visibilitychange", refreshPreview);
  } catch {
    byId("loading").textContent = "Không thể tải cài đặt. Hãy tải lại trang.";
  }
}

load();
loadScreenControls();
