// Six days of May history keep June averages independent of the viewport.
const weights = [
  84.1, 84.6, 84.3, 84.2, 84.5, 84.2,
  84.4, 83.9, 84.2, 83.5, 83.8, 83.3, 83.4, null, 83.8, 84.0,
  83.7, 84.1, 83.5, 83.6, 83.0, 83.3, 82.8, 82.5, 83.0, 82.6,
  82.4, 82.9, 83.0, 82.7, 82.3, null, 82.5, 82.0, 82.3, 82.4
];
const days = weights.slice(6).map((weight, index) => {
  const samples = weights.slice(index, index + 7).filter(x => x !== null);
  return {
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

function showRange(length) {
  visibleDays = days.slice(-length);
  for (const button of buttons) {
    button.setAttribute("aria-pressed", Number(button.dataset.days) === length);
  }
  const latest = visibleDays.at(-1);
  const change = latest.average - visibleDays[0].average;
  document.querySelector("#value").textContent = latest.average.toFixed(1);
  document.querySelector("#summary").textContent =
    `7-day average · ${latest.count}/7 days recorded · ${change.toFixed(1)} kg since ${visibleDays[0].date}`;
  document.querySelector("tbody").innerHTML = visibleDays.slice().reverse().map(day =>
    `<tr><th scope="row">${day.date}</th><td>${day.weight?.toFixed(1) ?? "—"}</td>
     <td>${day.average.toFixed(1)}</td></tr>`).join("");
  drawChart();
}

const theme = document.querySelector("#theme");
function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  theme.setAttribute("aria-pressed", dark);
  const styles = getComputedStyle(document.documentElement);
  const roles = ["ink", "action", "trend", "point", "estimate", "error"];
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
