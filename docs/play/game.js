// Keep or recompile? Ten rounds from cases.json. No libraries, no tracking, nothing is stored.
"use strict";

const ROUNDS = 10;
const $ = (id) => document.getElementById(id);
let cases = [], game = null;

// ---- choosing cases

function generator(seed) { // mulberry32: small, and the same in every browser
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function hash(text) { // FNV-1a
  let h = 0x811c9dc5;
  for (const c of text) h = Math.imul(h ^ c.charCodeAt(0), 0x01000193);
  return h >>> 0;
}

function pick(random) {
  const left = cases.map((_, i) => i);
  return Array.from({ length: ROUNDS }, () => cases[left.splice(Math.floor(random() * left.length), 1)[0]]);
}

const today = () => new Date().toISOString().slice(0, 10); // UTC

// ---- drawing

const points = (n) => `${n.toFixed(1)}`;

function summary(c) {
  const last = c.old.length - 1;
  const ahead = c.old.filter((v, i) => c.new[i] > v).length;
  return `Line chart of 14 days. Old circuit: from ${points(c.old[0])}% to ${points(c.old[last])}%, ` +
    `lowest ${points(Math.min(...c.old))}%. New circuit: from ${points(c.new[0])}% to ${points(c.new[last])}%, ` +
    `lowest ${points(Math.min(...c.new))}%. The new circuit was ahead on ${ahead} of 14 days.`;
}

function draw(c) {
  const box = $("chart"), w = Math.max(280, box.clientWidth), h = w < 480 ? 220 : 280;
  const left = 48, right = 12, top = 12, bottom = 30, all = [...c.old, ...c.new];
  let lo = Math.min(...all), hi = Math.max(...all);
  const step = [0.5, 1, 2, 5, 10, 20, 25].find((s) => (hi - lo) / s <= 4) || 50;
  lo = Math.floor(lo / step) * step;
  hi = Math.max(lo + step, Math.ceil(hi / step) * step);
  const x = (i) => left + (w - left - right) * i / 13;
  const y = (v) => top + (h - top - bottom) * (hi - v) / (hi - lo);
  let out = "";
  for (let v = lo; v <= hi + 1e-9; v += step) {
    out += `<path class="grid" d="M${left} ${y(v)}H${w - right}"/>` +
      `<text x="${left - 8}" y="${y(v) + 4}" text-anchor="end">${+v.toFixed(1)}%</text>`;
  }
  out += `<text x="${left}" y="${h - 8}">13 days ago</text><text x="${w - right}" y="${h - 8}" text-anchor="end">today</text>`;
  const line = (values) => "M" + values.map((v, i) => `${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("L");
  out += `<path class="new" d="${line(c.new)}"/><path class="old" d="${line(c.old)}"/>`;
  const label = (v, i) => `<title>${i === 13 ? "Today" : `${13 - i} days ago`}: ${points(v)}%</title>`;
  c.new.forEach((v, i) => { out += `<circle class="new-mark" cx="${x(i)}" cy="${y(v)}" r="5">${label(v, i)}</circle>`; });
  c.old.forEach((v, i) => { out += `<rect class="old-mark" x="${x(i) - 4}" y="${y(v) - 4}" width="8" height="8">${label(v, i)}</rect>`; });
  box.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${summary(c)}">${out}</svg>`;
}

function bars(c) {
  return ["old", "new"].map((name, i) =>
    `<div class="bar"><span>${name === "old" ? "Old" : "New"} circuit</span>` +
    `<svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect class="${name}-mark" width="${c.truth[i]}" height="10"/></svg>` +
    `<span>${points(c.truth[i])}%</span></div>`).join("");
}

// ---- playing

function show(id, focus) {
  for (const s of ["start", "round", "end"]) $(s).hidden = s !== id;
  window.scrollTo(0, 0);
  focus.focus();
}

function start(daily) {
  const date = daily ? today() : null;
  game = { date, list: pick(daily ? generator(hash(date)) : Math.random), at: 0, right: [], answered: false };
  round();
}

function round() {
  const c = game.list[game.at];
  game.answered = false;
  $("progress").textContent = `${game.date ? `Puzzle for ${game.date}. ` : ""}Round ${game.at + 1} of ${ROUNDS}. ` +
    `Right so far: ${game.right.filter(Boolean).length}.`;
  $("facts").textContent = `${c.circuit}, on ${c.chip}, ${c.date}. The old circuit was compiled ${c.age} days ago.`;
  $("answer").hidden = true;
  $("choices").hidden = false;
  show("round", $("question"));
  draw(c);
}

const recompileWins = (c) => c.gain > 0;
const ruleRight = (c) => (c.rule === "RECOMPILE") === recompileWins(c); // NOT SURE counts as keep

function choose(recompile) {
  if (game.answered) return;
  game.answered = true;
  const c = game.list[game.at], right = recompile === recompileWins(c);
  game.right.push(right);
  $("verdict").textContent = `${right ? "✓ Right." : "✗ Not this time."} ` +
    `Recompiling ${c.gain > 0 ? "helped" : "hurt"} by ${points(Math.abs(c.gain))} points.`;
  $("truth").innerHTML = `<p>Simulated success on the next day's published rates:</p>${bars(c)}`;
  $("why").textContent = c.why;
  const said = { KEEP: "keep", RECOMPILE: "recompile", "NOT SURE": "not sure, which counts as keep" }[c.rule];
  $("rule").textContent = `The 14-day rule said: ${said}. That was ${ruleRight(c) ? "right" : "wrong"}.`;
  $("next").textContent = game.at + 1 < ROUNDS ? "Next round" : "See your score";
  $("choices").hidden = true;
  $("answer").hidden = false;
  $("verdict").focus();
}

function next() {
  game.at += 1;
  if (game.at < ROUNDS) round(); else finish();
}

function totals() {
  return [["You", game.right.filter(Boolean).length], ["The 14-day rule", game.list.filter(ruleRight).length],
    ["Always recompile", game.list.filter(recompileWins).length]];
}

const marks = () => game.right.map((r) => (r ? "✓" : "✗")).join(" ");

function finish() {
  const scores = totals(), [you, rule] = scores.map((s) => s[1]);
  $("total").textContent = `You got ${you} of ${ROUNDS}. ` +
    (you > rule ? "You beat the rule." : you === rule ? "You tied with the rule." : "The rule won this time.");
  $("scores").innerHTML = scores.map(([n, s]) => `<tr><th scope="row">${n}</th><td>${s} of ${ROUNDS}</td></tr>`).join("");
  $("marks").textContent = `Your rounds: ${marks()}`;
  $("copied").textContent = "";
  show("end", $("total"));
}

async function copy() {
  const text = `Keep or recompile? ${game.date || "Random game"}\n${marks()}\n` +
    `${totals().map(([n, s]) => `${n}: ${s}/${ROUNDS}`).join(", ")}\n${location.href.split(/[?#]/)[0]}`;
  let done = false;
  try {
    await navigator.clipboard.writeText(text);
    done = true;
  } catch { // older browsers, or no permission
    const area = document.createElement("textarea");
    area.value = text;
    document.body.append(area);
    area.select();
    done = document.execCommand("copy");
    area.remove();
    $("copy").focus();
  }
  $("copied").textContent = done ? "Copied." : "Your browser did not allow copying.";
}

$("daily").addEventListener("click", () => start(true));
$("random").addEventListener("click", () => start(false));
$("again").addEventListener("click", () => start(false));
$("keep").addEventListener("click", () => choose(false));
$("recompile").addEventListener("click", () => choose(true));
$("next").addEventListener("click", next);
$("copy").addEventListener("click", copy);
window.addEventListener("resize", () => { if (game && !$("round").hidden) draw(game.list[game.at]); });

fetch("cases.json").then((r) => {
  if (!r.ok) throw new Error(r.status);
  return r.json();
}).then((data) => {
  cases = data;
  $("daily").disabled = $("random").disabled = false;
  $("status").textContent = "";
}).catch(() => {
  $("status").textContent = "The cases could not be loaded. Reload the page, or run a local server if you opened the file directly.";
});
