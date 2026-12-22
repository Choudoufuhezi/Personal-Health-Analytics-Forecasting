// Six days of May history keep June averages independent of the viewport.
const weights = [
  84.1, 84.6, 84.3, 84.2, 84.5, 84.2,
  84.4, 83.9, 84.2, 83.5, 83.8, 83.3, 83.4, null, 83.8, 84.0,
  83.7, 84.1, 83.5, 83.6, 83.0, 83.3, 82.8, 82.5, 83.0, 82.6,
  82.4, 82.9, 83.0, 82.7, 82.3, null, 82.5, 82.0, 82.3, 82.4
];
// Fictional June totals. Independent gaps exercise the paired-day rule.
function nutritionFor(index) {
  const protein = 95 + (index * 19) % 43;
  const carbs = 170 + (index * 37) % 110;
  const fat = 54 + (index * 17) % 34;
  const intake = [4, 16, 26].includes(index) ? null : 4 * (protein + carbs) + 9 * fat;
  const expenditure = [10, 25].includes(index) ? null : 2010 + (index * 179) % 560;
  return {
    intake, expenditure,
    balance: intake === null || expenditure === null ? null : intake - expenditure,
    protein: intake === null ? null : protein,
    carbs: intake === null || index === 28 ? null : carbs,
    fat: intake === null ? null : fat
  };
}

const days = weights.slice(6).map((weight, index) => {
  const samples = weights.slice(index, index + 7).filter(x => x !== null);
  return {
    ...nutritionFor(index),
    date: "Jun " + (index + 1),
    weight,
    count: samples.length,
    average: samples.reduce((a, b) => a + b, 0) / samples.length
  };
});

const plot = document.querySelector("#plot");
const buttons = document.querySelectorAll("[data-days]");
let visibleDays;

function drawChart() {
  const width = plot.clientWidth;
  const x = i => 40 + i * (width - 68) / (visibleDays.length - 1);
  const y = kg => 192 - (kg - 82) * 58;
  const points = visibleDays.map((d, i) => x(i) + "," + y(d.average)).join(" ");
  const ticks = width < 450 ? 3 : 6;
  const labels = Array.from({length: ticks}, (_, i) =>
    Math.round(i * (visibleDays.length - 1) / (ticks - 1)));

  plot.innerHTML = `
    <defs>
      <linearGradient id="wash" x2="0" y2="1">
        <stop stop-color="var(--trend)" stop-opacity=".18"/>
        <stop offset="1" stop-color="var(--trend)" stop-opacity="0"/>
      </linearGradient>
    </defs>
    ${[85,84,83,82].map(kg => `
      <text x="4" y="${y(kg)+4}">${kg}</text>
      <path d="M36 ${y(kg)} H${width-12}" stroke="var(--rule)"/>`).join("")}
    <polygon points="40,204 ${points} ${width-28},204" fill="url(#wash)"/>
    ${visibleDays.map((day, i) => day.weight === null ? "" :
      `<circle cx="${x(i)}" cy="${y(day.weight)}" r="3.5" fill="var(--point)"/>`).join("")}
    <polyline points="${points}" fill="none" stroke="var(--trend)" stroke-width="3" stroke-linejoin="round"/>
    <circle cx="${width-28}" cy="${y(visibleDays.at(-1).average)}" r="5" fill="var(--surface)" stroke="var(--trend)" stroke-width="3"/>
    ${labels.map(i => `<text x="${x(i)}" y="226" text-anchor="middle">${visibleDays[i].date}</text>`).join("")}`;
}

const energy = document.querySelector("#energy");
const format = value => value === null ? "\u2014" : Math.round(value).toLocaleString("en-US");
const signed = value => value > 0 ? "+" + format(value) : format(value);
let selected;

function summarize(key) {
  const values = visibleDays.map(day => day[key]).filter(value => value !== null);
  const count = values.length;
  return {
    mean: count ? values.reduce((sum, n) => sum + n, 0) / count : null,
    coverage: count + "/" + visibleDays.length + " days"
  };
}

function renderMetrics() {
  const energyLabels = {intake: "Intake", expenditure: "Expenditure", balance: "Balance"};
  document.querySelector("#metrics").innerHTML = Object.entries(energyLabels).map(([key, label]) => {
    const {mean, coverage} = summarize(key);
    const value = key === "balance" ? signed(mean) : format(mean);
    return `<div class="metric"><div><div class="title"><b class="${key}"></b>${label}</div>
      <small>${coverage}</small></div><strong>${value}</strong></div>`;
  }).join("");

  const labels = {protein: "Protein", carbs: "Carbohydrates", fat: "Fat"};
  document.querySelector("#macros").innerHTML = Object.entries(labels).map(([key, label]) => {
    const {mean, coverage} = summarize(key);
    return `<div class="macro">
      <div class="row"><span>${label}</span><strong>${mean?.toFixed(1) ?? "\u2014"} g</strong></div>
      <div class="track"><div style="width:${100 * mean / 300}%;background:var(--${key})"></div></div>
      <small>${coverage}</small></div>`;
  }).join("") + "<p>Shared scale &middot; 0&ndash;300 g</p>";
}

function drawEnergy() {
  const width = energy.clientWidth;
  const slot = (width - 48) / visibleDays.length;
  const bar = Math.min(18, slot * 0.36);
  const x = i => 40 + slot * (i + 0.5);
  const y = kcal => 172 - kcal / 3000 * 156;
  const ticks = width < 450 ? 3 : 5;
  const labels = Array.from({length: ticks}, (_, i) =>
    Math.round(i * (visibleDays.length - 1) / (ticks - 1)));
  const tickX = i => Math.min(width - 22, Math.max(23, x(i)));

  energy.innerHTML = `
    <rect x="${x(selected) - slot / 2}" y="6" width="${slot}" height="171" rx="4" fill="var(--tint)"/>
    ${[0,1000,2000,3000].map(n => `
      <text x="0" y="${y(n)+4}">${format(n)}</text>
      <path d="M38 ${y(n)} H${width}" stroke="var(--rule)"/>`).join("")}
    ${visibleDays.map((day, i) => ["intake", "expenditure"].map((key, side) => {
      const value = day[key];
      if (value === null) return "";
      const left = side ? x(i)+0.6 : x(i)-bar-0.6;
      return `<rect x="${left}" y="${y(value)}" width="${bar}" height="${y(0)-y(value)}"
        rx="${Math.min(3, bar/3)}" fill="var(--${key})"/>`;
    }).join("")).join("")}
    ${labels.map(i => `<text x="${tickX(i)}" y="195" text-anchor="middle">${visibleDays[i].date}</text>`).join("")}
    <path d="M${x(selected)-slot/2} 174 h${slot}" stroke="var(--ink)" stroke-width="3"/>`;
}

function inspect(index) {
  selected = Math.max(0, Math.min(visibleDays.length - 1, index));
  const day = visibleDays[selected];
  document.querySelector("#day").textContent =
    `${day.date} \u00b7 In ${format(day.intake)} \u00b7 Out ${format(day.expenditure)} \u00b7 Net ${signed(day.balance)} kcal`;
  document.querySelector("#prev").disabled = selected === 0;
  document.querySelector("#next").disabled = selected === visibleDays.length - 1;
  drawEnergy();
}

document.querySelector("#prev").onclick = () => inspect(selected - 1);
document.querySelector("#next").onclick = () => inspect(selected + 1);
energy.onclick = event => {
  const relative = (event.clientX - energy.getBoundingClientRect().left - 40) / (energy.clientWidth - 48);
  inspect(Math.floor(relative * visibleDays.length));
};

function showRange(length) {
  visibleDays = days.slice(-length);
  for (const button of buttons) {
    button.setAttribute("aria-pressed", Number(button.dataset.days) === length);
  }
  const latest = visibleDays.at(-1);
  document.querySelector("#period").textContent = visibleDays[0].date + " \u2013 " + latest.date + ", 2026";
  renderMetrics();
  inspect(length - 1);
  const change = latest.average - visibleDays[0].average;
  document.querySelector("#value").textContent = latest.average.toFixed(1);
  document.querySelector("#summary").textContent =
    `7-day average · ${latest.count}/7 days recorded · ${change.toFixed(1)} kg since ${visibleDays[0].date}`;
  document.querySelector("tbody").innerHTML = visibleDays.slice().reverse().map(day =>
    `<tr><th scope="row">${day.date}</th><td>${day.weight?.toFixed(1) ?? "—"}</td>
     <td>${day.average.toFixed(1)}</td>
     <td>${format(day.intake)}</td><td>${format(day.expenditure)}</td><td>${signed(day.balance)}</td>
     <td>${format(day.protein)}</td><td>${format(day.carbs)}</td><td>${format(day.fat)}</td></tr>`).join("");
  drawChart();
}

const theme = document.querySelector("#theme");
function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  theme.setAttribute("aria-pressed", dark);
  const styles = getComputedStyle(document.documentElement);
  const roles = ["ink", "action", "trend", "point", "intake", "expenditure", "protein", "carbs", "fat", "estimate", "error"];
  document.querySelector("#swatches").innerHTML = roles.map(role => {
    const color = styles.getPropertyValue("--" + role).trim();
    return `<div class="chip"><div style="background:${color}"></div>
      ${role[0].toUpperCase() + role.slice(1)}<code>${color}</code></div>`;
  }).join("");
}

theme.onclick = () => setTheme(document.documentElement.dataset.theme !== "dark");
for (const button of buttons) button.onclick = () => showRange(Number(button.dataset.days));
setTheme(matchMedia("(prefers-color-scheme: dark)").matches);
showRange(30);
new ResizeObserver(drawChart).observe(plot);
new ResizeObserver(drawEnergy).observe(energy);
