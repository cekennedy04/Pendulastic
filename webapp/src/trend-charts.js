// Hand-rolled canvas charts for the trends view. No charting dependency: the
// webapp has no bundler, and three fixed chart types do not justify a generic
// abstraction.
//
// Shared by the on-screen render and the PNG export, so an exported figure
// cannot drift from what was on screen.

import { MAS_ORDER } from './mas-store.js';
import { trendConventionCaptions } from './score-convention.js';

const LEG_COLORS = { left: '#1D4ED8', right: '#B45309', unset: '#4B5563' };

// MANDATORY on the PT7 chart, and drawn INTO the canvas rather than into the
// DOM around it: an exported figure travels without its page, and a caveat
// that lives outside the image does not survive being pasted into a slide.
export const PT7_CAPTIONS = [
  'PT score as published (Popovic-Maneski 2018, eq. 1), from the mean of the trials of each leg in a session.',
  'Two-sided: it rises with any difference from the control average, in either direction.',
  'Recomputed against the current control reference -- a new reference moves this whole curve.',
  'Sessions recorded before 2026-12-08 did not store the published parameters and are not plotted here.',
];

// Maps a value onto a canvas y coordinate. Canvas y grows downward, so the
// largest value maps to the smallest y.
//
// A flat series is widened by half a unit either side rather than left as a
// zero-height range: dividing by (max - min) === 0 puts every point at NaN,
// and a canvas draws nothing at NaN without erroring -- a leg whose A0 never
// moved would silently vanish instead of showing as flat, which is itself the
// clinically interesting case.
//
// The default padding keeps the extreme points off the axis lines, where a
// half-clipped marker reads as a rendering fault rather than a data point.
export function chartScale(values, { height, pad = 0.05 } = {}) {
  const xs = (values || []).filter((v) => Number.isFinite(v));
  let min = xs.length ? Math.min(...xs) : 0;
  let max = xs.length ? Math.max(...xs) : 1;
  if (min === max) { min -= 0.5; max += 0.5; }
  const span = max - min;
  min -= span * pad;
  max += span * pad;
  return {
    min,
    max,
    toY: (v) => height - ((v - min) / (max - min)) * height,
  };
}

// The layout height of a chart with no captions: the stylesheet's `.chart`
// height. A chart with captions is this plus the captions' wrapped height.
export const CHART_BASE_HEIGHT = 200;
const CAPTION_FONT = '10px system-ui, sans-serif';
const PAD_B = 22;
// A chart handed less height than its captions need still draws a plot.
const MIN_PLOT_H = 24;

// How tall a chart must be so its captions sit UNDER a plot of constant
// height, rather than coming out of it. The captions name each series'
// convention and footing, so their number grows with the history; taken from
// a fixed-height canvas they left a three-series PT7 plot about 50 px.
export function chartLayout(ctx, { width, captions = [], baseHeight = CHART_BASE_HEIGHT }) {
  ctx.font = CAPTION_FONT;
  const capH = captionHeight(ctx, captions, width - 8);
  return { capH, plotH: baseHeight - PAD_B, height: baseHeight + capH };
}

export function drawChart(ctx, { series, width, height, kind, captions = [] }) {
  const cs = getComputedStyle(document.documentElement);
  const fg3 = cs.getPropertyValue('--fg3').trim() || '#64748B';
  const border = cs.getPropertyValue('--border').trim() || '#CBD5E1';

  ctx.clearRect(0, 0, width, height);

  // Reserve the caption's WRAPPED height, not one line per caption -- at
  // phone width these wrap to two lines each and a fixed guess would either
  // overlap the plot or leave a gap.
  ctx.font = CAPTION_FONT;
  const capH = captionHeight(ctx, captions, width - 8);
  const padL = 46;
  const padB = PAD_B;
  // Never zero or negative: a caller that did not size the canvas with
  // chartLayout gets a short plot, not an inverted or empty one.
  const plotH = Math.max(MIN_PLOT_H, height - padB - capH);
  const plotW = width - padL - 10;

  ctx.strokeStyle = border;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(padL, 0);
  ctx.lineTo(padL, plotH);
  ctx.lineTo(padL + plotW, plotH);
  ctx.stroke();

  const dates = series.flatMap((s) => s.points.map((p) => p.x));
  const minX = dates.length ? Math.min(...dates) : 0;
  const maxX = dates.length ? Math.max(...dates) : 1;
  const spanX = maxX - minX || 1;
  // A single session would otherwise sit on the y axis; centre it instead.
  const toX = (x) => (dates.length === 1 ? padL + plotW / 2 : padL + ((x - minX) / spanX) * plotW);

  // The y scale comes from chartScale, not a second copy of the same maths.
  // The MAS axis is ORDINAL with a FIXED domain -- 0..5 always -- so a
  // participant who only ever scored 1 and 2 is not drawn as though that
  // two-grade span were the whole scale of spasticity.
  const allY = series.flatMap((s) => s.points.map((p) => p.y)).filter(Number.isFinite);
  const scale = kind === 'mas'
    ? chartScale([0, MAS_ORDER.length - 1], { height: plotH, pad: 0.08 })
    : chartScale(allY, { height: plotH });
  const { toY, min: minY, max: maxY } = scale;

  ctx.fillStyle = fg3;
  ctx.font = '11px system-ui, sans-serif';
  ctx.textAlign = 'right';
  if (kind === 'mas') {
    // Grade labels, not numbers: '1+' is an ordinal position, not a value.
    MAS_ORDER.forEach((g, i) => ctx.fillText(g, padL - 6, toY(i) + 4));
  } else {
    ctx.fillText(maxY.toFixed(1), padL - 6, 10);
    ctx.fillText(minY.toFixed(1), padL - 6, plotH);
  }

  // Points joined by straight segments. No fitted line, no zone shading, no
  // improving/worsening arrow -- each would assert an interpretation the app
  // suppresses everywhere else.
  for (const s of series) {
    const pts = s.points.filter((p) => Number.isFinite(p.y)).sort((a, b) => a.x - b.x);
    ctx.strokeStyle = LEG_COLORS[s.leg] || LEG_COLORS.unset;
    ctx.fillStyle = ctx.strokeStyle;
    ctx.lineWidth = 2;
    // No segment joins points scored on different footings (crate 0.4.0
    // moved the app onto the reference footing; owner decision Q2), or under
    // different drift conventions. Each (footing, convention) run is its own
    // line: one refused trial's live point must not also cut the analysis
    // line passing either side of it.
    const runs = new Map();
    for (const p of pts) {
      const key = JSON.stringify([p.seg ?? null, p.conv ?? null]);
      if (!runs.has(key)) runs.set(key, []);
      runs.get(key).push(p);
    }
    for (const run of runs.values()) {
      // Scored points with no recorded footing are not joined: the record
      // does not say they share one. (MAS points carry neither key and join.)
      if (run[0].conv && run[0].seg == null) continue;
      ctx.beginPath();
      run.forEach((p, i) => (i ? ctx.lineTo(toX(p.x), toY(p.y)) : ctx.moveTo(toX(p.x), toY(p.y))));
      ctx.stroke();
    }
    for (const p of pts) {
      ctx.beginPath();
      // A square for the live convention, a disc for analysis (and for MAS,
      // which has neither): the caption under the plot names both.
      if (p.conv === 'live') ctx.rect(toX(p.x) - 4, toY(p.y) - 4, 8, 8);
      else ctx.arc(toX(p.x), toY(p.y), 4, 0, Math.PI * 2);
      // Hollow = thin session or partly unmeasured. Visible as such, not hidden.
      if (p.hollow) ctx.stroke(); else ctx.fill();
    }
  }

  // Captions WRAP to the canvas width. At phone width a single line of this
  // text overruns the canvas and the browser simply clips it -- which on the
  // PT7 chart silently truncates a caveat the spec makes mandatory. Measured
  // rather than guessed at a character count, because the export renders the
  // same text into a much wider canvas.
  ctx.textAlign = 'left';
  ctx.fillStyle = fg3;
  ctx.font = '10px system-ui, sans-serif';
  let capY = plotH + padB + 10;
  for (const line of captions) {
    for (const wrapped of wrapText(ctx, line, width - 8)) {
      ctx.fillText(wrapped, 4, capY);
      capY += 12;
    }
  }
}

// Greedy word wrap against the measured pixel width.
export function wrapText(ctx, text, maxWidth) {
  const words = String(text).split(' ');
  const lines = [];
  let line = '';
  for (const w of words) {
    const next = line ? `${line} ${w}` : w;
    if (line && ctx.measureText(next).width > maxWidth) {
      lines.push(line);
      line = w;
    } else {
      line = next;
    }
  }
  if (line) lines.push(line);
  return lines;
}

// How tall the caption block will be, so the plot can be shortened to make
// room for it instead of the two overlapping.
export function captionHeight(ctx, captions, maxWidth) {
  if (!captions.length) return 0;
  const n = captions.reduce((acc, c) => acc + wrapText(ctx, c, maxWidth).length, 0);
  return n * 12 + 8;
}

export function seriesFor(points, key) {
  const legs = [...new Set(points.map((p) => p.leg))];
  return legs.map((leg) => ({
    leg,
    points: points
      .filter((p) => p.leg === leg)
      .map((p) => ({
        x: p.date, y: p[key], hollow: p.thin || p.anyUnmeasured,
        seg: p.footing ?? null,
        // The drift convention, a second key beside the footing. Absent on a
        // point that carries none, so such points still join each other.
        ...(p.convention ? { conv: p.convention } : {}),
      })),
  }));
}

// A pending row carries rank null and is filtered out here, which is what
// leaves a GAP rather than a point at zero.
export function masChartSeries(history) {
  const legs = [...new Set(history.mas.map((m) => m.leg))];
  return legs.map((leg) => ({
    leg,
    points: history.mas
      .filter((m) => m.leg === leg && m.rank !== null)
      .map((m) => ({ x: m.date, y: m.rank, hollow: false })),
  }));
}

function fit(canvas, scale = 1) {
  const w = canvas.clientWidth || 320;
  const h = canvas.clientHeight || 200;
  canvas.width = w * scale;
  canvas.height = h * scale;
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  return { ctx, width: w, height: h };
}

export function chartSpecs(history) {
  // Which convention and footing each marker is, drawn into both charts of
  // scored values so the exported figure says it too.
  const conventions = trendConventionCaptions(history.points);
  return [
    ['chart-mas', masChartSeries(history), 'mas', []],
    ['chart-a0', seriesFor(history.points, 'a0'), 'a0', conventions],
    ['chart-pt7', seriesFor(history.points, 'pt7'), 'pt7', [...conventions, ...PT7_CAPTIONS]],
  ];
}

export function renderCharts(el, history) {
  for (const [id, series, kind, captions] of chartSpecs(history)) {
    const canvas = el(id);
    if (!canvas) continue;
    // Sized before fitting: the box grows by the captions' height, so the
    // plot keeps the height it has with none. Set from the constant on every
    // render, never from the current box, or each render would grow it again.
    const layout = chartLayout(canvas.getContext('2d'), { width: canvas.clientWidth || 320, captions });
    canvas.style.height = `${layout.height}px`;
    const { ctx, width, height } = fit(canvas, window.devicePixelRatio || 1);
    drawChart(ctx, { series, width, height, kind, captions });
  }
}

// Re-runs the SAME renderer into an offscreen canvas at print scale, so an
// exported figure cannot drift from what was on screen.
//
// 3x because a phone screenshot of a 200px-tall chart is unusable in a slide
// or a paper. The background is painted explicitly: a canvas starts
// transparent, and a transparent PNG dropped on a dark slide would render the
// axis labels and the mandatory PT7 captions invisible.
export function renderFigure(history, which, { scale = 3, width = 900, height: baseHeight = 420 } = {}) {
  const spec = chartSpecs(history).find(([id]) => id === `chart-${which}`);
  if (!spec) throw new Error(`unknown figure "${which}"`);
  const [, series, kind, captions] = spec;

  const canvas = document.createElement('canvas');
  // The figure grows by its captions too, as the on-screen chart does.
  const { height } = chartLayout(canvas.getContext('2d'), { width, captions, baseHeight });
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--surface').trim() || '#FFFFFF';
  ctx.fillRect(0, 0, width, height);

  drawChart(ctx, { series, width, height, kind, captions });
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
}

// The figure's filename, sharing the session export's stem so a trend PNG
// files alongside the trials it was derived from.
export function figureName(clinicPatientId, which, now = new Date()) {
  const id = String(clinicPatientId ?? '').replace(/[^A-Za-z0-9_-]+/g, '_') || 'unknown-patient';
  const stamp = now.toISOString().slice(0, 10).replace(/-/g, '');
  return `pendulastic-${id}-${stamp}-trend-${which}.png`;
}
