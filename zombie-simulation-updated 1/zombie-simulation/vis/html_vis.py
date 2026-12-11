"""Self-contained HTML animation of a completed simulation run."""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from config import simulation_config as cfg
from utils.sectoring import map_bounds_for

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root {
    --bg: #0b1020;
    --panel: #141a2e;
    --line: #232a44;
    --text: #e6e9f2;
    --muted: #a2aac2;
    --human: #4d9fff;
    --human-soft: rgba(77,159,255,.18);
    --zombie: #3ddc84;
    --zombie-soft: rgba(61,220,132,.18);
    --accent: #ffd54f;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text); font-size: 14px;
         font-family: "Segoe UI", system-ui, -apple-system, sans-serif; }
  #stage { position: relative; height: clamp(360px, 76vh, 1000px);
           display: flex; align-items: center; justify-content: center;
           background: #0b1020; overflow: hidden; }
  canvas { display: block; width: auto; height: auto; max-width: 100%; max-height: 100%; }
  #hud { position: absolute; top: 12px; left: 12px; z-index: 3;
         display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
         max-width: calc(100% - 24px);
         padding: 8px 16px; font-size: 15px; color: var(--muted);
         background: rgba(11,16,32,.74); border: 1px solid var(--line);
         border-radius: 999px; backdrop-filter: blur(4px); }
  #hud b { color: var(--text); font-variant-numeric: tabular-nums; }
  #hud .dot { width: 10px; height: 10px; margin-right: 5px; }
  #hud b { font-size: 18px; }
  #hud .human, #hud .zombie { display: none; }  /* the scoreboard shows the counts */
  #scoreboard { display: flex; align-items: center; gap: 16px; padding: 14px 24px 6px;
                background: var(--bg); }
  #scoreboard .side { font-size: 30px; font-weight: 700; line-height: 1;
                      font-variant-numeric: tabular-nums; min-width: 3.2ch; }
  #scoreboard .side small { display: block; margin-top: 4px; font-size: 12px; font-weight: 600;
                            letter-spacing: .12em; text-transform: uppercase; opacity: .85; }
  #scoreboard .side.z { text-align: right; }
  #bar { flex: 1; height: 18px; border-radius: 9px; overflow: hidden; display: flex;
         background: var(--line); border: 1px solid var(--line); }
  #bar-h { background: var(--human); transition: width .25s ease; }
  #bar-z { background: var(--zombie); transition: width .25s ease; }
  #banner { position: absolute; left: 50%; top: 12px; transform: translateX(-50%);
            z-index: 4; padding: 8px 24px; border-radius: 14px; font-size: 22px;
            font-weight: 700; text-align: center; background: rgba(11,16,32,.88);
            border: 2px solid var(--line); display: none; }
  #banner small { display: block; margin-top: 2px; font-size: 13px; font-weight: 500;
                  color: var(--muted); }
  #banner.humans { border-color: var(--human); color: var(--human); }
  #banner.zombies { border-color: var(--zombie); color: var(--zombie); }
  #view-toggle[aria-pressed="true"] { background: var(--accent); color: #0b1020; }
  #follow-box { display: none; align-items: center; gap: 12px; padding: 8px 24px;
                font-size: 13px; color: var(--muted); }
  #follow-info { color: #ffd54f; }
  button:disabled { opacity: .4; cursor: default; }
  .check { font-size: 13px; color: var(--muted); display: inline-flex; align-items: center;
           gap: 6px; white-space: nowrap; }
  #tip { position: absolute; z-index: 6; display: none; pointer-events: none;
         padding: 8px 12px; border-radius: 10px; font-size: 13px; line-height: 1.5;
         background: rgba(11,16,32,.95); border: 1px solid var(--line);
         box-shadow: 0 4px 14px rgba(0,0,0,.45); max-width: 240px; }
  #tip b { font-size: 14px; }
  #tip .row { color: var(--muted); }
  #markers-toggle { font-size: 13px; color: var(--muted); display: inline-flex;
                    align-items: center; gap: 6px; margin-left: 8px; white-space: nowrap; }
  #gear-key { margin-top: 10px; font-size: 13px; color: var(--muted); line-height: 1.9; }
  #gear-key .grp { display: block; }
  #gear-key .item { white-space: nowrap; margin-right: 4px; }
  #gear-key .pip { display: inline-block; width: 9px; height: 9px; border-radius: 50%;
                   margin: 0 4px 0 8px; vertical-align: middle; border: 1px solid rgba(0,0,0,.5); }
  #trend-card { display: flex; flex-direction: column; }
  #trend { width: 100%; flex: 1 1 0; min-height: 130px; display: block; }
  .tok-h { color: var(--human); font-weight: 600; }
  .tok-z { color: var(--zombie); font-weight: 600; }
  #controls { display: flex; gap: 10px; align-items: center; flex-wrap: wrap;
              padding: 12px 24px; background: var(--bg); }
  button { background: #1d2742; color: var(--text); border: 1px solid var(--line);
           border-radius: 8px; padding: 8px 14px; font-size: 14px; cursor: pointer; }
  button:hover { background: #253155; }
  button.primary { background: var(--accent); color: #1a1a1a; border-color: var(--accent); font-weight: 600; }
  :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  select { background: #1d2742; color: var(--text); border: 1px solid var(--line);
           border-radius: 8px; padding: 8px; font-size: 14px; }
  #scrub { flex: 1; min-width: 200px; accent-color: var(--accent); }
  #panels { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 12px; padding: 4px 24px 8px; }
  .card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 14px; }
  .card h2 { margin: 0 0 10px; font-size: 12px; text-transform: uppercase;
             letter-spacing: .14em; color: var(--muted); font-weight: 600; }
  .stat { display: flex; justify-content: space-between; font-size: 14px; padding: 3px 0; }
  .stat b { font-variant-numeric: tabular-nums; }
  .human { color: var(--human); }
  .zombie { color: var(--zombie); }
  .muted { color: var(--muted); }
  .pill { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 11px;
          border: 1px solid var(--line); letter-spacing: .06em; text-transform: uppercase; }
  .pill.combat { background: rgba(255,107,107,.14); color: #ffb3b3; border-color: rgba(255,107,107,.4); }
  .pill.quiet { background: rgba(77,159,255,.12); color: #a8d2ff; border-color: rgba(77,159,255,.35); }
  #events { list-style: none; margin: 0; padding: 0; font-size: 14px; line-height: 1.5;
            color: var(--text); max-height: 200px; overflow: auto; }
  #events li { border-bottom: 1px dashed rgba(255,255,255,.06); padding: 3px 0; }
  #events li:last-child { border-bottom: none; }
  .legend { display: flex; gap: 14px; font-size: 13px; color: var(--muted);
            align-items: center; flex-wrap: wrap; }
  .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; margin-right: 6px; }
  .dot.human { background: var(--human); box-shadow: 0 0 0 3px var(--human-soft); }
  .dot.zombie { background: var(--zombie); box-shadow: 0 0 0 3px var(--zombie-soft); }
  .dot.zombie.diamond { border-radius: 2px; transform: rotate(45deg) scale(.85); }
  .dot.hitline { width: 18px; height: 3px; border-radius: 2px; box-shadow: none; }
  .dot.hitline.h { background: var(--human); }
  .dot.hitline.z { background: var(--zombie); }
  .dot.super { background: transparent; border: 2px solid #ffffff; }
  .dot.champion { background: transparent; border: 2px solid var(--accent); }
  .dot.sector { background: var(--accent); border-radius: 2px; }
  .dot.ghost { background: linear-gradient(90deg, var(--human) 0 50%, var(--zombie) 50% 100%);
               opacity: .45; }
  details#tips { margin-top: 10px; font-size: 13px; color: var(--muted); }
  details#tips summary { cursor: pointer; }
  .tips { margin: 6px 0 0; font-size: 13px; line-height: 1.55; color: var(--muted); }
  .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
             overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
  footer { padding: 0 24px 24px; color: var(--muted); font-size: 12px; }
  footer p { margin: 0 0 3px; }
  @media (max-width: 900px) {
    /* Leave room above the map for the round pill instead of drawing over it. */
    #stage { padding-top: 54px; box-sizing: border-box; }
  }
  @media (max-width: 700px) {
    #stage { height: clamp(280px, 52vh, 640px); }
    #controls, #panels, footer { padding-left: 14px; padding-right: 14px; }
  }
</style>
</head>
<body>
<h1 class="sr-only">Zombie Simulation</h1>
<main>
<div id="scoreboard" role="status" aria-live="off">
  <div class="side human"><span id="sc-h">-</span><small>Humans</small></div>
  <div id="bar" aria-hidden="true"><div id="bar-h"></div><div id="bar-z"></div></div>
  <div class="side z zombie"><span id="sc-z">-</span><small>Zombies</small></div>
</div>
<div id="stage">
  <canvas id="map" width="900" height="900" role="img" aria-label="Simulation map"></canvas>
  <div id="hud">
    <span id="h-round">Round -</span>
    <span id="h-sector">Sector -</span>
    <span class="human"><span class="dot human" aria-hidden="true"></span><span class="sr-only">Humans </span><b id="h-humans">-</b></span>
    <span class="zombie"><span class="dot zombie" aria-hidden="true"></span><span class="sr-only">Zombies </span><b id="h-zombies">-</b></span>
    <span id="h-state" class="pill quiet">quiet</span>
  </div>
  <div id="banner" role="status"></div>
  <div id="tip" role="tooltip"></div>
</div>
<div id="controls">
  <button id="play" class="primary">Pause</button>
  <button id="prev">Prev</button>
  <button id="next">Next</button>
  <button id="restart">Restart</button>
  <button id="prev-fight" title="Jump to the start of the previous fight (P)">&laquo; Fight</button>
  <button id="next-fight" title="Jump to the start of the next fight (N)">Fight &raquo;</button>
  <input id="scrub" type="range" min="0" max="0" value="0" step="1" aria-label="Timeline">
  <select id="speed" aria-label="Playback speed">
    <option value="0.5">0.5x</option>
    <option value="1">1x</option>
    <option value="2">2x</option>
    <option value="4" selected>4x</option>
    <option value="8">8x</option>
    <option value="16">16x</option>
  </select>
  <button id="view-toggle" aria-pressed="true" title="Draw every sector of the round together">World view</button>
  <label class="check"><input type="checkbox" id="skip-quiet"> Skip quiet ticks</label>
  <label id="markers-toggle"><input type="checkbox" id="markers" checked> Gear markers</label>
</div>
<div id="follow-box" role="status">
  <span id="follow-info"></span>
  <button id="follow-stop" title="Stop following (Esc)">Stop following</button>
</div>
<section id="panels">
  <div class="card" id="trend-card">
    <h2>Population over time</h2>
    <canvas id="trend" width="600" height="130" role="img"
            aria-label="Humans and zombies alive over time"></canvas>
  </div>
  <div class="card">
    <h2>Status</h2>
    <div class="stat"><span class="muted">Round</span><b id="s-round">-</b></div>
    <div class="stat"><span class="muted">Sector</span><b id="s-sector">-</b></div>
    <div class="stat"><span class="muted">Tick</span><b id="s-tick">-</b></div>
    <div class="stat"><span class="human">Humans alive</span><b id="s-humans">-</b></div>
    <div class="stat"><span class="zombie">Zombies alive</span><b id="s-zombies">-</b></div>
    <div class="stat"><span class="muted">Frame</span><b id="s-frame">-</b></div>
    <div style="margin-top:10px; display:flex; gap:8px; align-items:center;">
      <span id="s-state" class="pill quiet">quiet</span>
      <span id="s-note" class="muted" style="font-size:12px"></span>
    </div>
  </div>
  <div class="card">
    <h2>Events</h2>
    <ul id="events"><li class="muted">No combat this tick.</li></ul>
  </div>
  <div class="card">
    <h2>Key &amp; tips</h2>
    <div class="legend">
      <span><span class="dot human"></span>Human (circle)</span>
      <span><span class="dot zombie diamond"></span>Zombie (diamond)</span>
      <span><span class="dot hitline h"></span>Human shot</span>
      <span><span class="dot hitline z"></span>Zombie bite</span>
      <span><span class="dot super"></span>Super (white ring)</span>
      <span><span class="dot champion"></span>Champion (yellow ring)</span>
      <span id="key-active"><span class="dot sector"></span>Active sector</span>
      <span id="key-ghost"><span class="dot ghost"></span>Recently seen (faded)</span>
    </div>
    <div id="gear-key"></div>
    <details id="tips">
      <summary>Tips</summary>
      <p class="tips">Hover an agent for its details. Lines show this tick's attacks: solid for a hit, faint and dashed for a
      miss. A white ring marks a super agent and a yellow ring a champion.
      Health bars appear once an agent is damaged.</p>
    </details>
  </div>
</section>
</main>
<footer>
  <p><strong>Zombie Simulation</strong></p>
  <p id="run-info">loading...</p>
  <p>Space = play/pause &middot; arrows = step &middot; N / P = next / previous fight &middot; click an agent to follow it, Esc to stop &middot; generated __GENERATED__</p>
</footer>

<script>
const FRAMES = __FRAMES__;
const RUNINFO = __RUNINFO__;
const LAYOUTS = __LAYOUTS__;
// Distinct agent details: ["h", speed, tier, weapon kind, modifier] for humans,
// ["z", speed, strength, mutation] for zombies. Frame rows hold an index.
const DETAILS = __DETAILS__;

// Map extent and grid come from the Python config via RUNINFO, so changing
// MAP_MIN/MAP_MAX never leaves the player out of sync (fallbacks keep old files
// readable).
const MAP_MIN = RUNINFO.map_min ?? -50;
const MAP_MAX = RUNINFO.map_max ?? 50;
const GRID_STEP = RUNINFO.grid_step ?? 100;
// Lines every GRID_STEP; numbers every other line so they stay readable.
const LABEL_STEP = GRID_STEP * 2;
const AGENT_STYLE = {
  human:  { fill: "#4d9fff", halo: "rgba(77,159,255,0.20)", radius: 5.4, maxHp: 150 },
  zombie: { fill: "#3ddc84", halo: "rgba(61,220,132,0.20)", radius: 6.0, maxHp: 200 },
};
// Agents leaving the active sector keep fading in place briefly.
const GHOST_MS = 500;
const FADE_IN_MS = 160;
// Health bars use the real spawn maxima from the run's config.
if (RUNINFO.human_max_hp) AGENT_STYLE.human.maxHp = RUNINFO.human_max_hp;
if (RUNINFO.zombie_max_hp) AGENT_STYLE.zombie.maxHp = RUNINFO.zombie_max_hp;
if (RUNINFO.human_super_max_hp) AGENT_STYLE.human.superMaxHp = RUNINFO.human_super_max_hp;
if (RUNINFO.zombie_super_max_hp) AGENT_STYLE.zombie.superMaxHp = RUNINFO.zombie_super_max_hp;
const canvas = document.getElementById("map");
const ctx = canvas.getContext("2d");
const W = canvas.width, H = canvas.height, PAD = 40;

// ---- World view ----------------------------------------------------------
// Sectors of one round run side by side, but frames are recorded per sector.
// A world step is one tick of one round with every sector's latest state, so
// the whole map is drawn at once and the counts are for the whole world.
const IS_MULTI = RUNINFO.sectors > 1;

function buildWorld() {
  const byRound = new Map();     // round -> Map(sector -> [{it, i}])
  const keys = new Map();        // "round:tick" -> {round, it}
  FRAMES.forEach((f, i) => {
    const m = f.meta, round = m.round || 1;
    if (!byRound.has(round)) byRound.set(round, new Map());
    const sectors = byRound.get(round);
    if (!sectors.has(m.sector)) sectors.set(m.sector, []);
    sectors.get(m.sector).push({ it: m.iteration, i });
    const key = round + ":" + m.iteration;
    if (!keys.has(key)) keys.set(key, { round, it: m.iteration });
  });
  const order = [...keys.values()].sort((a, b) => a.round - b.round || a.it - b.it);
  return order.map(({ round, it }) => {
    const parts = [];
    for (const [sector, list] of byRound.get(round)) {
      // A sector that finished earlier (or lost this tick to sampling) holds
      // its latest state; only exact ticks contribute events.
      let pick = list[0];
      for (const entry of list) { if (entry.it <= it) pick = entry; else break; }
      parts.push({ sector, frame: FRAMES[pick.i], exact: pick.it === it });
    }
    parts.sort((a, b) => a.sector - b.sector);
    let humans = 0, zombies = 0, combat = false, note = "";
    const events = [], sectorBounds = [];
    for (const { sector, frame, exact } of parts) {
      humans += frame.meta.humans_alive || 0;
      zombies += frame.meta.zombies_alive || 0;
      sectorBounds.push({ sector, bounds: frame.meta.bounds });
      if (!exact) continue;
      combat = combat || !!frame.meta.combat;
      if (!note && frame.meta.note) note = frame.meta.note;
      for (const e of frame.meta.events || []) events.push(e);
    }
    const step = {
      meta: { world: true, round, iteration: it, sector: 0, sectors: parts.length,
              humans_alive: humans, zombies_alive: zombies, combat, note, events,
              sectorBounds },
    };
    // Agent lists are joined on first use; most steps are never opened.
    let joined = null;
    Object.defineProperty(step, "agents", {
      get() {
        if (!joined) {
          joined = [];
          for (const part of parts) for (const a of part.frame.agents) joined.push(a);
        }
        return joined;
      },
    });
    return step;
  });
}

const WORLD = IS_MULTI ? buildWorld() : null;
let worldMode = IS_MULTI;
let frames = worldMode ? WORLD : FRAMES;

const ui = {
  round: document.getElementById("s-round"),
  sector: document.getElementById("s-sector"),
  tick: document.getElementById("s-tick"),
  humans: document.getElementById("s-humans"),
  zombies: document.getElementById("s-zombies"),
  frame: document.getElementById("s-frame"),
  state: document.getElementById("s-state"),
  note: document.getElementById("s-note"),
  events: document.getElementById("events"),
  scrub: document.getElementById("scrub"),
  play: document.getElementById("play"),
  speed: document.getElementById("speed"),
  hRound: document.getElementById("h-round"),
  hSector: document.getElementById("h-sector"),
  hHumans: document.getElementById("h-humans"),
  hZombies: document.getElementById("h-zombies"),
  hState: document.getElementById("h-state"),
  scH: document.getElementById("sc-h"),
  scZ: document.getElementById("sc-z"),
  barH: document.getElementById("bar-h"),
  barZ: document.getElementById("bar-z"),
  banner: document.getElementById("banner"),
  trend: document.getElementById("trend"),
};

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const ghosts = new Map();
let index = 0;
let playing = !reduceMotion;
let timer = null;
// After a jump (scrub, restart, first frame) agents are drawn at full strength;
// the short fade-in is only for agents that appear during playback.
let instant = true;

document.getElementById("run-info").textContent =
  RUNINFO.sectors + " sector(s)/round \u00b7 " + RUNINFO.agents +
  " agents \u00b7 " + RUNINFO.frames + " frames" +
  (RUNINFO.parallel
    ? " \u00b7 " + RUNINFO.parallel.backend + " x" + RUNINFO.parallel.workers
      + (RUNINFO.parallel.accel && RUNINFO.parallel.accel !== "python"
        ? " \u00b7 " + RUNINFO.parallel.accel + " nearest-enemy"
        : "")
    : "") +
  (RUNINFO.parallel && RUNINFO.parallel.seed != null
    ? " \u00b7 seed " + RUNINFO.parallel.seed
    : "");

if (frames.length === 0) {
  document.getElementById("run-info").textContent = "No frames captured.";
}

ui.scrub.max = Math.max(0, frames.length - 1);

// In the sector view the counts are for the sector on screen, not the world.
const scoreLabels = [...document.querySelectorAll("#scoreboard small")]
  .map((el) => [el, el.textContent]);
// "Active sector" and "recently seen" only mean something in the sector view of
// a run with several sectors.
function updateKeyEntries() {
  const show = IS_MULTI && !worldMode ? "" : "none";
  document.getElementById("key-active").style.display = show;
  document.getElementById("key-ghost").style.display = show;
}

function updateScoreLabels() {
  updateKeyEntries();
  const suffix = IS_MULTI && !worldMode ? " (this sector)" : "";
  for (const [el, base] of scoreLabels) el.textContent = base + suffix;
}
updateScoreLabels();

// The camera: the whole map, or a window around the agent being followed.
const FULL_VIEW = { x0: MAP_MIN, x1: MAP_MAX, y0: MAP_MIN, y1: MAP_MAX };
let view = FULL_VIEW;
function sx(x) { return PAD + (x - view.x0) / (view.x1 - view.x0) * (W - 2 * PAD); }
function sy(y) { return PAD + (view.y1 - y) / (view.y1 - view.y0) * (H - 2 * PAD); }

function drawGrid() {
  ctx.fillStyle = "#0b1020";
  ctx.fillRect(0, 0, W, H);
  const plotW = W - 2 * PAD, plotH = H - 2 * PAD;
  // The map itself is a slightly lighter field than the page around it.
  ctx.fillStyle = "#10172c";
  ctx.fillRect(PAD, PAD, plotW, plotH);

  // Lines sit on multiples of the grid step counted from the map corner, so
  // a zoomed camera shows the same lines as the full map.
  const first = (lo) => MAP_MIN + Math.ceil((lo - MAP_MIN) / GRID_STEP) * GRID_STEP;
  ctx.strokeStyle = "rgba(255,255,255,0.08)";
  ctx.lineWidth = 1;
  for (let v = first(view.x0); v <= view.x1 + 1e-9; v += GRID_STEP) {
    ctx.beginPath(); ctx.moveTo(sx(v), PAD); ctx.lineTo(sx(v), H - PAD); ctx.stroke();
  }
  for (let v = first(view.y0); v <= view.y1 + 1e-9; v += GRID_STEP) {
    ctx.beginPath(); ctx.moveTo(PAD, sy(v)); ctx.lineTo(W - PAD, sy(v)); ctx.stroke();
  }

  ctx.strokeStyle = "rgba(255,255,255,0.22)";
  ctx.strokeRect(PAD, PAD, plotW, plotH);

  // Numbers on every other line for the full map, every line once zoomed in.
  const zoomed = view !== FULL_VIEW;
  const labelStep = zoomed ? GRID_STEP : LABEL_STEP;
  ctx.fillStyle = "rgba(255,255,255,0.75)";
  ctx.font = "13px ui-monospace, monospace";
  for (let v = MAP_MIN + Math.ceil((view.x0 - MAP_MIN) / labelStep) * labelStep;
       v <= view.x1 + 1e-9; v += labelStep) {
    ctx.fillText(String(Math.round(v)), sx(v) - 10, H - PAD + 18);
  }
  for (let v = MAP_MIN + Math.ceil((view.y0 - MAP_MIN) / labelStep) * labelStep;
       v <= view.y1 + 1e-9; v += labelStep) {
    ctx.fillText(String(Math.round(v)), 6, sy(v) + 4);
  }
}

function sectorRect(bounds) {
  const [x0, y0, x1, y1] = bounds;
  return [sx(x0), sy(y1), sx(x1) - sx(x0), sy(y0) - sy(y1)];
}

// Every sector in the round stays visible, so the map does not strobe as the
// simulation moves between sectors. Only the active one is highlighted.
function drawSectors(meta) {
  const layout = LAYOUTS[meta.round] || [];
  // One sector is the whole map: a tint and a label there are only noise.
  const single = layout.length <= 1 && (meta.sectors || RUNINFO.sectors) <= 1;
  for (const bounds of layout) {
    if (!bounds) continue;
    const [x, y, w, h] = sectorRect(bounds);
    ctx.fillStyle = "rgba(255,213,79,0.03)";
    ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = "rgba(255,213,79,0.16)";
    ctx.lineWidth = 1;
    ctx.strokeRect(x, y, w, h);
  }

  if (meta.world) {
    const shown = meta.sectorBounds.filter((s) => s.bounds);
    for (const { sector, bounds } of shown) {
      const [x, y, w, h] = sectorRect(bounds);
      ctx.fillStyle = "rgba(255,213,79,0.05)";
      ctx.fillRect(x, y, w, h);
      ctx.strokeStyle = shown.length > 1 ? "rgba(255,213,79,0.5)" : "rgba(255,255,255,0.3)";
      ctx.lineWidth = 1.2;
      ctx.strokeRect(x, y, w, h);
      if (shown.length > 1) drawSectorLabel(x, y, "Sector " + sector, 0.6);
    }
    return;
  }

  if (!meta.bounds) return;
  const [x, y, w, h] = sectorRect(meta.bounds);
  if (single) {
    ctx.strokeStyle = "rgba(255,255,255,0.3)";
    ctx.lineWidth = 1.5;
    ctx.strokeRect(x, y, w, h);
    return;
  }
  ctx.fillStyle = "rgba(255,213,79,0.10)";
  ctx.fillRect(x, y, w, h);
  ctx.strokeStyle = "rgba(255,213,79,0.85)";
  ctx.lineWidth = 1.6;
  ctx.strokeRect(x, y, w, h);

  drawSectorLabel(x, y, "Sector " + meta.sector, 1);
}

function drawSectorLabel(x, y, label, strength) {
  ctx.font = "600 11px ui-monospace, monospace";
  const labelW = ctx.measureText(label).width + 12;
  roundRect(x + 6, y + 6, labelW, 18, 9);
  ctx.fillStyle = "rgba(11,16,32,0.82)";
  ctx.fill();
  ctx.strokeStyle = "rgba(255,213,79," + 0.45 * strength + ")";
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.fillStyle = "rgba(255,213,79," + strength + ")";
  ctx.fillText(label, x + 12, y + 18.5);
}

function roundRect(x, y, w, h, radius) {
  const r = Math.min(radius, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

// Colours for the labels the game can attach to an agent. A label this table
// does not know (a new weapon kind, say) falls back to white.
const KIND_COLOURS = { Pistol: "#cfd8e8", Rifle: "#ffb74d", Shotgun: "#ff7043" };
const MODIFIER_COLOURS = { Tough: "#26c6da", Swift: "#ffee58", Frail: "#b39ddb", Sluggish: "#a1887f" };
const MUTATION_COLOURS = { Brute: "#ff5252", Runner: "#ffee58", Tank: "#90a4ae", Crippled: "#b39ddb" };
const MARKER_LIMIT = 3000;       // frames with more agents than this draw no pips
let markersOn = true;

function pip(px, py, colour) {
  ctx.beginPath();
  ctx.arc(px, py, 2.6, 0, Math.PI * 2);
  ctx.fillStyle = colour || "#ffffff";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = "rgba(5,8,18,0.9)";
  ctx.stroke();
}

function drawMarkers(detailIndex, px, py, r) {
  const d = DETAILS[detailIndex];
  if (!d) return;
  if (d[0] === "h") {
    if (d[3]) pip(px + r * 0.95, py - r * 0.95, KIND_COLOURS[d[3]]);
    if (d[4]) pip(px + r * 0.95, py + r * 0.95, MODIFIER_COLOURS[d[4]]);
  } else if (d[3]) {
    pip(px + r * 1.2, py - r * 1.2, MUTATION_COLOURS[d[3]]);
  }
}

function drawAgent(agent, alpha) {
  const [, type, x, y, hp, , isSuper, isChampion, detailIndex] = agent;
  const px = sx(x), py = sy(y);
  const style = type === "human" ? AGENT_STYLE.human : AGENT_STYLE.zombie;
  ctx.globalAlpha = alpha;

  // Soft halo instead of an expensive per-agent shadow/gradient.
  ctx.beginPath();
  ctx.arc(px, py, style.radius + 2, 0, Math.PI * 2);
  ctx.fillStyle = style.halo;
  ctx.fill();

  // Body: shape as well as colour, so the sides read apart without colour
  // vision. Humans are circles, zombies are diamonds.
  ctx.beginPath();
  if (type === "human") {
    ctx.arc(px, py, style.radius, 0, Math.PI * 2);
  } else {
    const d = style.radius * 1.25;
    ctx.moveTo(px, py - d);
    ctx.lineTo(px + d, py);
    ctx.lineTo(px, py + d);
    ctx.lineTo(px - d, py);
    ctx.closePath();
  }
  ctx.fillStyle = style.fill;
  ctx.fill();
  ctx.lineWidth = 1.6;
  ctx.strokeStyle = "rgba(5,8,18,0.85)";
  ctx.stroke();

  // Gear and mutation pips (hover for the names). Skipped in very crowded
  // frames, where they would only be noise.
  if (markersOn && detailIndex !== undefined) drawMarkers(detailIndex, px, py, style.radius);

  // Super agents wear a white ring; champions a yellow one. An agent can be
  // both, so the rare combination gets two concentric rings.
  if (isSuper) {
    ctx.beginPath();
    ctx.arc(px, py, style.radius + 3.6, 0, Math.PI * 2);
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 1.4;
    ctx.stroke();
  }
  if (isChampion) {
    ctx.beginPath();
    ctx.arc(px, py, style.radius + (isSuper ? 5.8 : 3.6), 0, Math.PI * 2);
    ctx.strokeStyle = "#ffd54f";
    ctx.lineWidth = 1.4;
    ctx.stroke();
  }

  // Health bar only once damaged: a bar over every agent is most of the noise.
  const maxHp = isSuper ? (style.superMaxHp || style.maxHp) : style.maxHp;
  const fraction = Math.max(0, Math.min(1, hp / maxHp));
  if (fraction < 1) {
    const barW = 16, barH = 3.5;
    const barX = px - barW / 2;
    const barY = py - style.radius - 9;

    roundRect(barX, barY, barW, barH, barH / 2);
    ctx.fillStyle = "rgba(255,255,255,0.18)";
    ctx.fill();

    if (fraction > 0) {
      roundRect(barX, barY, barW * fraction, barH, barH / 2);
      ctx.fillStyle = fraction > 0.5 ? "#5ddb8a"
                    : fraction > 0.25 ? "#ffc857" : "#ff6b6b";
      ctx.fill();
    }
  }

  ctx.globalAlpha = 1;
}

function drawAgents(agents) {
  const live = new Set();
  for (const agent of agents) live.add(agent[0]);
  const now = performance.now();

  // Agents from the sector that was just simulated fade out in place.
  for (const [id, ghost] of ghosts) {
    if (live.has(id)) continue;
    const age = now - ghost.seenAt;
    if (age < 0 || age > GHOST_MS) {
      ghosts.delete(id);
      continue;
    }
    const style = ghost.type === "human" ? AGENT_STYLE.human : AGENT_STYLE.zombie;
    ctx.globalAlpha = 0.45 * (1 - age / GHOST_MS);
    ctx.beginPath();
    ctx.arc(sx(ghost.x), sy(ghost.y), style.radius * 0.9, 0, Math.PI * 2);
    ctx.fillStyle = style.fill;
    ctx.fill();
  }
  ctx.globalAlpha = 1;

  for (const agent of agents) {
    const [id, type, x, y] = agent;
    let record = ghosts.get(id);
    if (!record) {
      record = { type, x, y, seenAt: now, bornAt: now };
      ghosts.set(id, record);
    } else if (now - record.seenAt > GHOST_MS) {
      record.bornAt = now;  // returning after a fade-out fades back in
    }
    record.type = type;
    record.x = x;
    record.y = y;
    record.seenAt = now;
    const fadeIn = instant ? 1 : Math.min(1, 0.15 + (now - record.bornAt) / FADE_IN_MS);
    drawAgent(agent, fadeIn);
  }
}

// Event lines look like "H5 hit Z18 for 24 (...)" or "Z18 hit H5 for 41 (...)"
// or "H8 missed Z49 (...)". Parsed here so the player needs no extra data.
const ATTACK_RE = /^([HZ])(\d+) (hit|missed) ([HZ])(\d+)/;

function drawAttacks(meta, agents) {
  const events = meta.events || [];
  if (!events.length) return;
  const where = new Map();
  for (const a of agents) where.set(a[1][0].toUpperCase() + a[0], [a[2], a[3]]);
  ctx.lineCap = "round";
  for (const text of events) {
    const m = ATTACK_RE.exec(text);
    if (!m) continue;
    const from = where.get(m[1] + m[2]);
    const to = where.get(m[4] + m[5]);
    if (!from || !to) continue;
    const hit = m[3] === "hit";
    const colour = m[1] === "H" ? "77,159,255" : "61,220,132";
    ctx.beginPath();
    ctx.moveTo(sx(from[0]), sy(from[1]));
    ctx.lineTo(sx(to[0]), sy(to[1]));
    ctx.setLineDash(hit ? [] : [4, 5]);
    ctx.strokeStyle = "rgba(" + colour + "," + (hit ? "0.95" : "0.35") + ")";
    ctx.lineWidth = hit ? 2.2 : 1.2;
    ctx.stroke();
    if (hit) {
      ctx.beginPath();
      ctx.arc(sx(to[0]), sy(to[1]), 9, 0, Math.PI * 2);
      ctx.setLineDash([]);
      ctx.strokeStyle = "rgba(255,255,255,0.55)";
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }
  ctx.setLineDash([]);
}

function drawTrend() {
  const c = ui.trend;
  if (!c) return;
  const card = document.getElementById("trend-card");
  // Sector-view counts are per sector, so a run split over several sectors has
  // no single population line there; only the world view draws one.
  if ((IS_MULTI && !worldMode) || frames.length < 2) { card.style.display = "none"; return; }
  card.style.display = "";
  const g = c.getContext("2d");
  // Match the canvas to its on-screen size so the text is not scaled down.
  const dpr = window.devicePixelRatio || 1;
  const cssW = Math.max(200, c.clientWidth), cssH = Math.max(100, c.clientHeight);
  if (c.width !== Math.round(cssW * dpr) || c.height !== Math.round(cssH * dpr)) {
    c.width = Math.round(cssW * dpr);
    c.height = Math.round(cssH * dpr);
  }
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const w = cssW, h = cssH, padL = 30, padB = 18, padT = 8, padR = 8;
  g.clearRect(0, 0, w, h);
  let top = 1;
  for (const f of frames) top = Math.max(top, f.meta.humans_alive || 0, f.meta.zombies_alive || 0);
  const x = (i) => padL + i / (frames.length - 1) * (w - padL - padR);
  const y = (v) => padT + (1 - v / top) * (h - padT - padB);
  g.strokeStyle = "rgba(255,255,255,0.12)";
  g.fillStyle = "rgba(255,255,255,0.7)";
  g.font = "12px ui-monospace, monospace";
  for (const v of [0, Math.round(top / 2), top]) {
    g.beginPath(); g.moveTo(padL, y(v)); g.lineTo(w - padR, y(v)); g.stroke();
    g.fillText(String(v), 2, y(v) + 4);
  }
  for (const [key, colour] of [["humans_alive", "#4d9fff"], ["zombies_alive", "#3ddc84"]]) {
    g.beginPath();
    frames.forEach((f, i) => {
      const px = x(i), py = y(f.meta[key] || 0);
      if (i === 0) g.moveTo(px, py); else g.lineTo(px, py);
    });
    g.strokeStyle = colour; g.lineWidth = 2.5; g.stroke();
  }
  g.strokeStyle = "#ffd54f"; g.lineWidth = 1.5;
  g.beginPath(); g.moveTo(x(index), padT); g.lineTo(x(index), h - padB); g.stroke();
}

function updateScoreboard(meta) {
  const h = meta.humans_alive || 0, z = meta.zombies_alive || 0;
  ui.scH.textContent = h;
  ui.scZ.textContent = z;
  const total = Math.max(1, h + z);
  ui.barH.style.width = (100 * h / total) + "%";
  ui.barZ.style.width = (100 * z / total) + "%";

  // The closing frame of the run says who is left standing.
  if (index === frames.length - 1 && frames.length > 1 && (h === 0 || z === 0) && h + z > 0) {
    const humansWin = z === 0;
    ui.banner.className = humansWin ? "humans" : "zombies";
    ui.banner.innerHTML = (humansWin ? "Humans survive" : "Zombies win") +
      "<small>" + (humansWin ? h + " human" + (h === 1 ? "" : "s") + " left standing"
                              : z + " zombie" + (z === 1 ? "" : "s") + " left standing") + "</small>";
    ui.banner.style.display = "block";
  } else {
    ui.banner.style.display = "none";
  }
}

// ---- Hover details -------------------------------------------------------
const tip = document.getElementById("tip");
const stageEl = document.getElementById("stage");
let hover = null;                // last mouse position, in canvas pixels

function agentAt(cx, cy) {
  const frame = frames[index];
  if (!frame) return null;
  let best = null, bestD = 14 * 14;
  for (const a of frame.agents) {
    const dx = sx(a[2]) - cx, dy = sy(a[3]) - cy;
    const d = dx * dx + dy * dy;
    if (d < bestD) { bestD = d; best = a; }
  }
  return best;
}

function tipLine(parent, text, cls) {
  const row = document.createElement("div");
  if (cls) row.className = cls;
  row.textContent = text;
  parent.appendChild(row);
}

function updateTip() {
  const agent = hover ? agentAt(hover.cx, hover.cy) : null;
  canvas.style.cursor = agent ? "pointer" : "default";
  if (!agent) { tip.style.display = "none"; return; }
  const [id, type, , , hp, , isSuper, isChampion, detailIndex] = agent;
  const d = detailIndex !== undefined ? DETAILS[detailIndex] : null;
  tip.textContent = "";
  const title = document.createElement("b");
  const tags = (isSuper ? " \u00b7 super" : "") + (isChampion ? " \u00b7 champion" : "");
  title.textContent = (type === "human" ? "Human" : "Zombie") + " #" + id + tags;
  title.className = type === "human" ? "tok-h" : "tok-z";
  tip.appendChild(title);
  tipLine(tip, "Health " + hp + (d ? " \u00b7 speed " + d[1] : ""), "row");
  if (d && d[0] === "h") {
    tipLine(tip, (d[3] || "No weapon kind") + ", tier " + d[2], "row");
    if (d[4]) tipLine(tip, "Modifier: " + d[4], "row");
  } else if (d) {
    tipLine(tip, "Strength " + d[2], "row");
    if (d[3]) tipLine(tip, "Mutation: " + d[3], "row");
  }
  if (id !== followId) tipLine(tip, "Click to follow", "row");
  const box = stageEl.getBoundingClientRect();
  const scale = canvas.getBoundingClientRect().width / canvas.width;
  const canvasBox = canvas.getBoundingClientRect();
  let left = canvasBox.left - box.left + hover.cx * scale + 16;
  let top = canvasBox.top - box.top + hover.cy * scale + 12;
  tip.style.display = "block";
  left = Math.min(left, box.width - tip.offsetWidth - 8);
  top = Math.min(top, box.height - tip.offsetHeight - 8);
  tip.style.left = Math.max(4, left) + "px";
  tip.style.top = Math.max(4, top) + "px";
}

canvas.addEventListener("mousemove", (event) => {
  const r = canvas.getBoundingClientRect();
  hover = {
    cx: (event.clientX - r.left) * canvas.width / r.width,
    cy: (event.clientY - r.top) * canvas.height / r.height,
  };
  updateTip();
});
canvas.addEventListener("mouseleave", () => { hover = null; updateTip(); });

// Key for the pips: only the labels that actually occur in this run.
(function buildGearKey() {
  const seen = { kind: new Set(), modifier: new Set(), mutation: new Set() };
  for (const d of DETAILS) {
    if (d[0] === "h") { if (d[3]) seen.kind.add(d[3]); if (d[4]) seen.modifier.add(d[4]); }
    else if (d[3]) seen.mutation.add(d[3]);
  }
  const host = document.getElementById("gear-key");
  const groups = [
    ["Weapon (top right)", seen.kind, KIND_COLOURS],
    ["Modifier (bottom right)", seen.modifier, MODIFIER_COLOURS],
    ["Zombie mutation", seen.mutation, MUTATION_COLOURS],
  ];
  for (const [title, names, colours] of groups) {
    if (!names.size) continue;
    const grp = document.createElement("span");
    grp.className = "grp";
    grp.appendChild(document.createTextNode(title + ":"));
    for (const name of [...names].sort()) {
      // Pip and name wrap together, never apart.
      const item = document.createElement("span");
      item.className = "item";
      const dot = document.createElement("span");
      dot.className = "pip";
      dot.style.background = colours[name] || "#ffffff";
      item.appendChild(dot);
      item.appendChild(document.createTextNode(name));
      grp.appendChild(item);
    }
    host.appendChild(grp);
  }
  const toggle = document.getElementById("markers");
  if (!host.children.length) document.getElementById("markers-toggle").style.display = "none";
  toggle.addEventListener("change", () => { markersOn = toggle.checked; render(); });
})();

// ---- Follow camera -------------------------------------------------------
let followId = null;             // agent id being followed, or null
let followType = "human";
let followLast = null;           // last known [x, y] of that agent

function updateCamera(frame) {
  if (followId === null) { view = FULL_VIEW; return; }
  const found = frame.agents.find((a) => a[0] === followId);
  if (found) followLast = [found[2], found[3]];
  if (!followLast) { view = FULL_VIEW; return; }
  const span = Math.max((MAP_MAX - MAP_MIN) / 3, 20);
  const half = span / 2;
  const clamp = (v) => Math.min(Math.max(v, MAP_MIN + half), MAP_MAX - half);
  const cx = clamp(followLast[0]), cy = clamp(followLast[1]);
  view = { x0: cx - half, x1: cx + half, y0: cy - half, y1: cy + half };
}

function drawFollowRing(frame) {
  if (followId === null) return;
  const a = frame.agents.find((x) => x[0] === followId);
  if (!a) return;
  ctx.beginPath();
  ctx.arc(sx(a[2]), sy(a[3]), 14, 0, Math.PI * 2);
  ctx.setLineDash([4, 3]);
  ctx.strokeStyle = "#ffd54f";
  ctx.lineWidth = 1.8;
  ctx.stroke();
  ctx.setLineDash([]);
}

const followBox = document.getElementById("follow-box");
const followInfo = document.getElementById("follow-info");
function updateFollowBox(frame) {
  if (followId === null) { followBox.style.display = "none"; return; }
  const a = frame.agents.find((x) => x[0] === followId);
  const who = (followType === "human" ? "Human" : "Zombie") + " #" + followId;
  let text = "Following " + who;
  if (!a) {
    text += " \u00b7 not in this frame";
  } else {
    const d = a[8] !== undefined ? DETAILS[a[8]] : null;
    text += " \u00b7 health " + a[4];
    if (d && d[0] === "h" && d[3]) text += " \u00b7 " + d[3] + " tier " + d[2];
    if (d && d[0] === "z" && d[3]) text += " \u00b7 " + d[3];
  }
  followInfo.textContent = text;
  followBox.style.display = "flex";
}

function stopFollowing() {
  followId = null;
  followLast = null;
  render();
}

canvas.addEventListener("click", (event) => {
  const r = canvas.getBoundingClientRect();
  const agent = agentAt((event.clientX - r.left) * canvas.width / r.width,
                        (event.clientY - r.top) * canvas.height / r.height);
  if (!agent) return;
  followId = agent[0];
  followType = agent[1];
  followLast = [agent[2], agent[3]];
  render();
});
document.getElementById("follow-stop").addEventListener("click", stopFollowing);

// ---- Fight jumps and quiet-tick skipping ---------------------------------
let fightStarts = [];            // frame indexes where a fight begins
function computeFights() {
  fightStarts = [];
  frames.forEach((f, i) => {
    if (f.meta.combat && (i === 0 || !frames[i - 1].meta.combat)) fightStarts.push(i);
  });
}
const prevFightBtn = document.getElementById("prev-fight");
const nextFightBtn = document.getElementById("next-fight");
function updateFightButtons() {
  prevFightBtn.disabled = !fightStarts.some((i) => i < index);
  nextFightBtn.disabled = !fightStarts.some((i) => i > index);
}
function jumpFight(direction) {
  const target = direction > 0
    ? fightStarts.find((i) => i > index)
    : [...fightStarts].reverse().find((i) => i < index);
  if (target === undefined) return;
  setPlaying(false);
  setFrame(target);
}
prevFightBtn.addEventListener("click", () => jumpFight(-1));
nextFightBtn.addEventListener("click", () => jumpFight(1));

const skipQuiet = document.getElementById("skip-quiet");
// Where playback goes after frame i: the next frame, or with "skip quiet
// ticks" the next one with combat (the last frame if none is left).
function nextPlayIndex(i) {
  let n = i + 1;
  if (skipQuiet.checked) {
    while (n < frames.length - 1 && !frames[n].meta.combat) n++;
  }
  return Math.min(n, frames.length - 1);
}

function render() {
  const frame = frames[index];
  if (frame) updateCamera(frame);
  drawGrid();
  if (!frame) return;

  // Map content is clipped to the plot area so a zoomed camera never draws
  // over the axis numbers.
  ctx.save();
  ctx.beginPath();
  ctx.rect(PAD, PAD, W - 2 * PAD, H - 2 * PAD);
  ctx.clip();
  drawSectors(frame.meta);
  drawAttacks(frame.meta, frame.agents);
  markersOn = document.getElementById("markers").checked && frame.agents.length <= MARKER_LIMIT;
  drawAgents(frame.agents);
  drawFollowRing(frame);
  ctx.restore();
  updateFollowBox(frame);
  updateFightButtons();
  updatePanel(frame.meta);
  updateTip();
  updateScoreboard(frame.meta);
  drawTrend();
}

function updatePanel(meta) {
  const round = meta.round || 1;
  const sectors = meta.sectors || RUNINFO.sectors;
  const state = meta.combat ? "combat" : "quiet";

  ui.round.textContent = round;
  ui.sector.textContent = meta.world ? "all (" + sectors + ")" : meta.sector + "/" + sectors;
  ui.tick.textContent = meta.iteration;
  ui.humans.textContent = meta.humans_alive;
  ui.zombies.textContent = meta.zombies_alive;
  ui.frame.textContent = (index + 1) + "/" + frames.length;

  ui.state.textContent = state;
  ui.state.className = "pill " + state;
  ui.note.textContent = meta.note || "";

  ui.hRound.textContent = "Round " + round;
  ui.hSector.textContent = meta.world ? "All sectors (" + sectors + ")"
                                      : "Sector " + meta.sector + "/" + sectors;
  ui.hHumans.textContent = meta.humans_alive;
  ui.hZombies.textContent = meta.zombies_alive;
  ui.hState.textContent = state;
  ui.hState.className = "pill " + state;

  canvas.setAttribute(
    "aria-label",
    "Round " + round + ", " +
    (meta.world ? "all " + sectors + " sector(s)" : "sector " + meta.sector + " of " + sectors) + ", " +
    meta.humans_alive + " humans and " + meta.zombies_alive +
    " zombies alive, " + state + "."
  );

  const events = meta.events || [];
  if (events.length === 0) {
    ui.events.innerHTML = '<li class="muted">No combat this tick.</li>';
  } else {
    ui.events.innerHTML = "";
    for (const event of events) {
      const li = document.createElement("li");
      // Colour the H5 / Z18 tokens by side; everything else stays plain text.
      for (const part of event.split(/\b([HZ]\d+)\b/)) {
        if (/^[HZ]\d+$/.test(part)) {
          const span = document.createElement("span");
          span.className = part[0] === "H" ? "tok-h" : "tok-z";
          span.textContent = part;
          li.appendChild(span);
        } else {
          li.appendChild(document.createTextNode(part));
        }
      }
      ui.events.appendChild(li);
    }
  }
}

function setFrame(next) {
  const clamped = Math.max(0, Math.min(frames.length - 1, next));
  // Jumping or stepping backwards must not leave stale ghost trails.
  instant = clamped !== index + 1;
  if (instant) ghosts.clear();
  index = clamped;
  ui.scrub.value = index;
  render();
}

function setPlaying(value) {
  playing = value;
  ui.play.textContent = playing ? "Pause" : "Play";
  schedule();
}

function schedule() {
  clearTimeout(timer);
  if (!playing || frames.length === 0) return;
  const speed = parseFloat(ui.speed.value) || 1;
  timer = setTimeout(() => {
    if (index >= frames.length - 1) {
      setPlaying(false);
      return;
    }
    setFrame(nextPlayIndex(index));
    schedule();
  }, Math.max(20, 240 / speed));
}

ui.play.addEventListener("click", () => {
  if (!playing && index >= frames.length - 1) setFrame(0);
  setPlaying(!playing);
});
document.getElementById("prev").addEventListener("click", () => { setPlaying(false); setFrame(index - 1); });
document.getElementById("next").addEventListener("click", () => { setPlaying(false); setFrame(index + 1); });
document.getElementById("restart").addEventListener("click", () => { setFrame(0); setPlaying(true); });
ui.scrub.addEventListener("input", () => { setPlaying(false); setFrame(parseInt(ui.scrub.value, 10)); });
ui.speed.addEventListener("change", () => schedule());

window.addEventListener("keydown", (event) => {
  if (event.code === "Escape" && followId !== null) { stopFollowing(); return; }
  const tag = (event.target && event.target.tagName) || "";
  if (tag === "INPUT" || tag === "SELECT") return;
  // A focused button handles its own Space activation.
  if (tag === "BUTTON" && event.code === "Space") return;

  if (event.code === "Space") {
    event.preventDefault();
    if (!playing && index >= frames.length - 1) setFrame(0);
    setPlaying(!playing);
  } else if (event.code === "ArrowRight") {
    setPlaying(false);
    setFrame(index + 1);
  } else if (event.code === "ArrowLeft") {
    setPlaying(false);
    setFrame(index - 1);
  } else if (event.code === "KeyN") {
    jumpFight(1);
  } else if (event.code === "KeyP") {
    jumpFight(-1);
  }
});

// Closest step in `list` to a round and tick, so switching views keeps the moment.
function locate(list, round, tick) {
  let lastInRound = -1;
  for (let i = 0; i < list.length; i++) {
    const m = list[i].meta;
    if ((m.round || 1) !== round) continue;
    lastInRound = i;
    if (m.iteration >= tick) return i;
  }
  return Math.max(0, lastInRound);
}

const viewToggle = document.getElementById("view-toggle");
if (!IS_MULTI) viewToggle.style.display = "none";
viewToggle.addEventListener("click", () => {
  const current = frames[index] ? frames[index].meta : { round: 1, iteration: 0 };
  worldMode = !worldMode;
  frames = worldMode ? WORLD : FRAMES;
  viewToggle.setAttribute("aria-pressed", worldMode ? "true" : "false");
  ui.scrub.max = Math.max(0, frames.length - 1);
  updateScoreLabels();
  computeFights();
  setFrame(locate(frames, current.round || 1, current.iteration));
});
viewToggle.setAttribute("aria-pressed", worldMode ? "true" : "false");

ui.play.textContent = playing ? "Pause" : "Play";
computeFights();
setFrame(0);
schedule();
</script>
</body>
</html>
"""


def _grid_step(span: int, divisions: int = 20) -> int:
    """Round grid step giving roughly ``divisions`` cells across the map."""
    if span <= 0 or divisions <= 0:
        return 1
    raw = max(1, span // divisions)
    magnitude = 10 ** (len(str(raw)) - 1)
    return max(magnitude, round(raw / magnitude) * magnitude)


def _clear_old_runs(directory: Path, keep: Path, since: float) -> None:
    """Delete players from before this run started, leaving ``keep``.

    A player written by another process *while* this run was going is not
    "old": deleting it would silently remove that run's output.
    """
    for old in directory.glob("simulation_*.html"):
        if old == keep:
            continue
        try:
            if old.stat().st_mtime >= since:
                continue
            old.unlink()
        except OSError:
            # A browser still holding the file must not fail the run.
            pass


class HtmlVisualizer:
    """Collects frames and writes a standalone HTML player at the end."""

    def __init__(self, path: str | Path | None = None):
        # Only the default output folder is pruned; an explicit path may point
        # at a directory this run does not own.
        self._output_dir: Path | None = None
        self._started = time.time()
        if path is None:
            # Project-relative so the file does not land in whatever directory
            # the app was started from; microseconds keep runs from colliding.
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            root = Path(__file__).resolve().parents[1]
            self._output_dir = root / cfg.HTML_OUTPUT_DIR
            path = self._output_dir / f"simulation_{stamp}.html"
        self.path = Path(path)
        self.frames: list[dict] = []
        # Sector rectangles per round, collected from frame metadata so every
        # sector stays visible even when frames are sampled away.
        self.layouts: dict[int, list[list[float]]] = {}
        # Per-agent details (weapon, modifier, mutation...) repeat a lot, so each
        # distinct one is stored once and a frame row carries its index.
        self.details: list[list] = []
        self._detail_index: dict[tuple, int] = {}
        self.sector_count = 0
        self.agent_count = 0
        self.info: dict = {}
        self._written = False
        self._records = 0

    # ------------------------------------------------------------------ #
    def start(self, sector_count: int, agent_count: int, info: dict | None = None) -> None:
        self.sector_count = sector_count
        self.agent_count = agent_count
        self.info = info or {}

    def frame(self, snapshot: list[tuple], meta: dict) -> None:
        round_index = int(meta.get("round", 1) or 1)
        bounds = meta.get("bounds")
        if bounds:
            layout = self.layouts.setdefault(round_index, [])
            if bounds not in layout:
                layout.append(bounds)
        snapshot = self._intern_details(snapshot)
        frame = {"meta": meta, "agents": snapshot}
        self._records += len(frame["agents"])
        # Keep a sample of the whole run: halve the stored frames when a budget
        # is hit, instead of dropping everything after the cap.
        if len(self.frames) > 1 and (
            len(self.frames) >= cfg.MAX_FRAMES
            or self._records > cfg.MAX_FRAME_RECORDS
        ):
            self.frames = self.frames[::2]
            self._records = sum(len(item["agents"]) for item in self.frames)
        if len(self.frames) >= cfg.MAX_FRAMES:
            if meta.get("ended") and self.frames:
                self.frames[-1] = frame
            return
        self.frames.append(frame)

    def _intern_details(self, snapshot: list[tuple]) -> list[tuple]:
        """Replace each row's detail tuple (position 8) with a table index."""
        rows = []
        for row in snapshot:
            if len(row) > 8:
                detail = tuple(row[8])
                index = self._detail_index.get(detail)
                if index is None:
                    index = len(self.details)
                    self._detail_index[detail] = index
                    self.details.append(list(detail))
                row = tuple(row[:8]) + (index,)
            rows.append(row)
        return rows

    def finish(self, prune: bool = True) -> None:
        if self._written:
            return
        self._written = True
        # A one-sided run never starts the visualiser, so it must not replace
        # a real player with an empty page.
        if not self.frames:
            return

        min_x, min_y, max_x, max_y = self.info.get("map_bounds") or map_bounds_for(0)
        run_info = {
            "sectors": self.sector_count,
            "agents": self.agent_count,
            "frames": len(self.frames),
            "map_min": min_x,
            "map_max": max_x,
            "grid_step": _grid_step(int(max_x - min_x)),
            "human_max_hp": cfg.HUMAN_HEALTH_RANGE[1],
            "zombie_max_hp": cfg.ZOMBIE_HEALTH_RANGE[1],
            "human_super_max_hp": (
                cfg.HUMAN_HEALTH_RANGE[1] * cfg.SUPER_HEALTH_MULTIPLIER
            ),
            "zombie_super_max_hp": (
                cfg.ZOMBIE_HEALTH_RANGE[1] * cfg.SUPER_HEALTH_MULTIPLIER
            ),
            "parallel": self.info,
        }
        html = (
            HTML_TEMPLATE.replace("__RUNINFO__", json.dumps(run_info))
            .replace("__LAYOUTS__", json.dumps(self.layouts, separators=(",", ":")))
            .replace("__DETAILS__", json.dumps(self.details, separators=(",", ":")))
            .replace("__TITLE__", "Zombie Simulation")
            .replace("__GENERATED__", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            # Last: the frames are the only huge value, so copy it once.
            .replace("__FRAMES__", json.dumps(self.frames, separators=(",", ":")))
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(html, encoding="utf-8")
        # Write first, then prune: a failed write must not leave zero players.
        # An aborted run passes prune=False so the last complete player stays.
        if prune and self._output_dir is not None:
            _clear_old_runs(self._output_dir, self.path, self._started)
