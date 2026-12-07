const get = (id) => document.getElementById(id);
const form = get("scan-form");
const load = get("load");
const file = get("file");
const run = get("run");
const canvas = get("map");
const gridLabel = get("grid-label");
const list = get("clusters");
const status = get("status");
const context = canvas.getContext("2d");
const format = new Intl.NumberFormat();
const percent = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });
const colors = { pass: "#abc6c7", fail: "#a84520", missing: "#e0e6e4", selected: "#214eae" };

let input;
let results;
let selected;
let busy = false;

function setStatus(message, error = false) {
  status.textContent = message;
  status.classList.toggle("error", error);
}

function setBusy(value) {
  busy = value;
  load.disabled = value;
  file.disabled = value;
  run.disabled = value || !input;
  form.setAttribute("aria-busy", String(value));
}

async function request(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The analyzer could not complete the request.");
  return data;
}

async function execute(action) {
  if (busy) return;
  setBusy(true);
  try {
    await action();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setBusy(false);
  }
}

function showRate(region) {
  return region.tested
    ? percent.format(region.failed / region.tested) + " (" + region.failed + "/" + region.tested + ")"
    : "No measurements";
}

function drawMap() {
  if (!context) return;
  const side = canvas.getBoundingClientRect().width;
  if (side <= 0) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(side * ratio);
  canvas.height = Math.round(side * ratio);
  context.setTransform(ratio, 0, 0, ratio, 0, 0);

  if (!results) return;
  const { width, height, clusters, measured } = results;
  const size = (side - 12) / Math.max(width, height);
  const left = (side - size * width) / 2;
  const top = (side - size * height) / 2;
  const inset = Math.min(size * 0.18, 1) / 2;
  const measuredSites = new Set(measured);
  const failed = new Map();
  for (const group of clusters) {
    for (const site of group.sites) failed.set(site, group.id);
  }

  for (let index = 0; index < width * height; index += 1) {
    const group = failed.get(index);
    const x = left + (index % width) * size;
    const y = top + Math.floor(index / width) * size;
    if (group) {
      context.fillStyle = group === selected ? colors.selected : colors.fail;
    } else {
      context.fillStyle = measuredSites.has(index) ? colors.pass : colors.missing;
    }
    context.fillRect(x + inset, y + inset, size - 2 * inset, size - 2 * inset);
  }

  canvas.setAttribute(
    "aria-label",
    width + " by " + height + " wafer map with " + results.tested + " measured dies, " +
      results.failed + " failed dies and " + clusters.length + (clusters.length === 1 ? " group." : " groups.") +
      (selected ? " Group " + selected + " is highlighted." : "")
  );
}

function selectGroup(group) {
  selected = selected === group.id ? undefined : group.id;
  for (const button of list.querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.group) === selected));
  }
  if (selected) {
    const [xmin, ymin, xmax, ymax] = group.bounds;
    get("cluster-summary").textContent = "Group " + group.id + " spans (" + xmin + ", " + ymin +
      ") to (" + xmax + ", " + ymax + "). " + group.edge_sites + " dies in the outer band.";
  } else {
    get("cluster-summary").textContent = "Choose a group to highlight its dies.";
  }
  drawMap();
}

function render(data) {
  results = data;
  selected = undefined;
  get("scan-name").textContent = input.title;
  gridLabel.hidden = false;
  gridLabel.textContent = data.width + " × " + data.height + " · " + data.neighbors + " neighbors";
  get("measured").textContent = format.format(data.tested);
  get("failure").textContent = percent.format(data.failed / data.tested);
  get("group-count").textContent = format.format(data.clusters.length);
  get("edge").textContent = showRate(data.edge);
  get("center").textContent = showRate(data.center);
  get("cluster-summary").textContent = data.clusters.length
    ? "Choose a group to highlight its dies."
    : "This scan has no failed dies.";

  const items = document.createDocumentFragment();
  for (const group of data.clusters) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    const name = document.createElement("span");
    const count = document.createElement("span");
    button.type = "button";
    button.className = "group";
    button.dataset.group = group.id;
    button.setAttribute("aria-pressed", "false");
    name.textContent = "Group " + group.id;
    count.textContent = format.format(group.size) + (group.size === 1 ? " die" : " dies");
    button.append(name, count);
    button.addEventListener("click", () => selectGroup(group));
    item.append(button);
    items.append(item);
  }
  list.replaceChildren(items);
  drawMap();
}

async function analyze() {
  if (!input) return;
  setStatus("Analyzing " + input.title + "…");
  const body = {
    csv: input.csv,
    width: get("width").valueAsNumber,
    height: get("height").valueAsNumber,
    neighbors: Number(get("neighbors").value),
  };
  const data = await request("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  render(data);
  setStatus("Analyzed " + input.title + ".");
}

async function loadSample() {
  setStatus("Loading example…");
  const example = await request("/api/sample?profile=" + encodeURIComponent(get("sample").value));
  input = example;
  file.value = "";
  get("width").value = example.width;
  get("height").value = example.height;
  await analyze();
}

load.addEventListener("click", () => execute(loadSample));
file.addEventListener("change", () => execute(async () => {
  const chosen = file.files[0];
  if (!chosen) return;
  if (chosen.size > 100_000) {
    file.value = "";
    throw new Error("Use a UTF-8 scan no larger than 100 KB.");
  }
  let csv;
  try {
    csv = new TextDecoder("utf-8", { fatal: true }).decode(await chosen.arrayBuffer());
  } catch {
    file.value = "";
    throw new Error("Save the scan as UTF-8 CSV.");
  }
  input = { csv, title: chosen.name };
  setStatus(chosen.name + " is ready. Check the grid dimensions, then run analysis.");
}));
form.addEventListener("submit", (event) => {
  event.preventDefault();
  execute(analyze);
});

if ("ResizeObserver" in window) new ResizeObserver(drawMap).observe(canvas);
else window.addEventListener("resize", drawMap);
execute(loadSample);
