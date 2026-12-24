(() => {
  const dataEl = document.getElementById("chart-samples");
  const canvas = document.getElementById("usage-chart");
  if (!dataEl || !canvas || typeof Chart === "undefined") return;

  let samples;
  try {
    samples = JSON.parse(dataEl.textContent || "[]");
  } catch {
    return;
  }
  if (!Array.isArray(samples) || samples.length === 0) return;

  function uiStrings() {
    const el = document.getElementById("ui-strings");
    if (!el) return {};
    try {
      return JSON.parse(el.textContent || "{}");
    } catch {
      return {};
    }
  }

  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function readJson(id) {
    const el = document.getElementById(id);
    if (!el) return null;
    try {
      return JSON.parse(el.textContent || "null");
    } catch {
      return null;
    }
  }

  function parseMs(raw) {
    const ms = new Date(raw).getTime();
    return Number.isFinite(ms) ? ms : NaN;
  }

  function endMs(raw) {
    const ms = parseMs(raw);
    if (!Number.isFinite(ms)) return ms;
    const text = String(raw || "").trim();
    const timePart = text.replace(/Z$/i, "").split("T")[1] || "";
    if (timePart && !timePart.includes(".")) return ms + 999;
    return ms;
  }

  function toPoints(key) {
    const points = [];
    for (const sample of samples) {
      const x = parseMs(sample.ts);
      const y = Number(sample[key]);
      if (Number.isFinite(x) && Number.isFinite(y)) points.push({ x, y });
    }
    return points;
  }

  function normalizeInterval(row) {
    if (!row || typeof row !== "object") return null;
    const series = row.series === "other" ? "other" : "cursor";
    const start = parseMs(row.start_ts);
    const end = endMs(row.end_ts);
    const offset = Number(row.offset);
    if (!Number.isFinite(start) || !Number.isFinite(end) || !Number.isFinite(offset)) {
      return null;
    }
    return {
      series,
      start,
      end,
      offset,
      acknowledged: Boolean(row.acknowledged),
    };
  }

  const strings = uiStrings();
  const tickFmt = new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
  });
  const tipFmt = new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

  const highlight = canvas.dataset.highlight === "1";
  const rawCandidates = readJson("chart-candidates");
  const intervals = [];
  if (highlight && Array.isArray(rawCandidates)) {
    for (const row of rawCandidates) {
      const interval = normalizeInterval(row);
      if (interval) intervals.push(interval);
    }
  }
  const focus = highlight ? normalizeInterval(readJson("chart-focus")) : null;
  if (focus) intervals.push(focus);

  function intervalAt(ts, series) {
    for (const interval of intervals) {
      if (interval.series === series && ts >= interval.start && ts <= interval.end) {
        return interval;
      }
    }
    return null;
  }

  const cursorPoints = toPoints("cursor");
  const otherPoints = toPoints("other");
  let maxY = 100;
  for (const point of cursorPoints.concat(otherPoints)) {
    if (point.y > maxY) maxY = point.y;
  }

  const xMin = Number(canvas.dataset.xMin);
  const xMax = Number(canvas.dataset.xMax);
  let chart;

  function theme() {
    return {
      ink: cssVar("--ink") || "#1c1914",
      muted: cssVar("--muted") || "#6b6358",
      line: cssVar("--line") || "rgba(28, 25, 20, 0.12)",
      accent: cssVar("--accent") || "#b54714",
      info: cssVar("--info") || "#175cd3",
      warn: cssVar("--warn") || "#9a6700",
      warnSoft: cssVar("--warn-soft") || "rgba(154, 103, 0, 0.14)",
      surface: cssVar("--surface-solid") || "#fffaf3",
    };
  }

  function pointRadius(points, series, colors) {
    if (!highlight) return points.length > 120 ? 0 : 2;
    return points.map((point) => (intervalAt(point.x, series) ? 5 : points.length > 120 ? 0 : 2));
  }

  function pointColors(points, series, base, colors) {
    if (!highlight) return base;
    return points.map((point) => (intervalAt(point.x, series) ? colors.warn : base));
  }

  function overlayPoints(series) {
    const points = [];
    for (const sample of samples) {
      const x = parseMs(sample.ts);
      const interval = intervalAt(x, series);
      if (!interval) continue;
      const y = Number(sample[series]) - interval.offset;
      if (Number.isFinite(x) && Number.isFinite(y)) points.push({ x, y });
    }
    return points;
  }

  const bandPlugin = {
    id: "correctionBands",
    beforeDraw(chartInstance) {
      if (!highlight || intervals.length === 0) return;
      const { ctx, chartArea, scales } = chartInstance;
      if (!chartArea || !scales.x) return;
      const colors = theme();
      ctx.save();
      ctx.beginPath();
      ctx.rect(
        chartArea.left,
        chartArea.top,
        chartArea.right - chartArea.left,
        chartArea.bottom - chartArea.top
      );
      ctx.clip();
      for (const interval of intervals) {
        const x1 = scales.x.getPixelForValue(interval.start);
        const x2 = scales.x.getPixelForValue(interval.end);
        const left = Math.min(x1, x2);
        const width = Math.max(Math.abs(x2 - x1), 2);
        ctx.fillStyle = interval.acknowledged
          ? colors.line
          : colors.warnSoft;
        ctx.fillRect(left, chartArea.top, width, chartArea.bottom - chartArea.top);
      }
      ctx.restore();
    },
  };

  function build() {
    const colors = theme();
    if (chart) chart.destroy();
    const datasets = [
      {
        label: strings.cursorUsage || "Cursor usage (%)",
        data: cursorPoints,
        borderColor: colors.accent,
        backgroundColor: colors.accent,
        borderWidth: 2,
        pointRadius: pointRadius(cursorPoints, "cursor", colors),
        pointBackgroundColor: pointColors(cursorPoints, "cursor", colors.accent, colors),
        pointBorderColor: pointColors(cursorPoints, "cursor", colors.accent, colors),
        pointHoverRadius: 4,
        tension: 0.15,
      },
      {
        label: strings.otherUsage || "Other usage (%)",
        data: otherPoints,
        borderColor: colors.info,
        backgroundColor: colors.info,
        borderWidth: 2,
        pointRadius: pointRadius(otherPoints, "other", colors),
        pointBackgroundColor: pointColors(otherPoints, "other", colors.info, colors),
        pointBorderColor: pointColors(otherPoints, "other", colors.info, colors),
        pointHoverRadius: 4,
        tension: 0.15,
      },
    ];
    if (highlight) {
      const cursorOverlay = overlayPoints("cursor");
      const otherOverlay = overlayPoints("other");
      if (cursorOverlay.length) {
        datasets.push({
          label: strings.correctedCursor || "Corrected Cursor (%)",
          data: cursorOverlay,
          borderColor: colors.warn,
          backgroundColor: colors.warn,
          borderWidth: 2,
          borderDash: [6, 4],
          pointRadius: 3,
          pointHoverRadius: 4,
          tension: 0.15,
        });
      }
      if (otherOverlay.length) {
        datasets.push({
          label: strings.correctedOther || "Corrected Other (%)",
          data: otherOverlay,
          borderColor: colors.warn,
          backgroundColor: colors.warn,
          borderWidth: 2,
          borderDash: [6, 4],
          pointRadius: 3,
          pointHoverRadius: 4,
          tension: 0.15,
        });
      }
    }
    chart = new Chart(canvas, {
      type: "line",
      data: { datasets },
      plugins: highlight ? [bandPlugin] : [],
      options: {
        responsive: true,
        maintainAspectRatio: false,
        parsing: false,
        interaction: { mode: "nearest", axis: "x", intersect: false },
        plugins: {
          legend: { display: false },
          decimation: {
            enabled: samples.length > 800,
            algorithm: "lttb",
          },
          tooltip: {
            backgroundColor: colors.surface,
            titleColor: colors.ink,
            bodyColor: colors.ink,
            borderColor: colors.line,
            borderWidth: 1,
            callbacks: {
              title(items) {
                if (!items.length) return "";
                return tipFmt.format(new Date(items[0].parsed.x));
              },
              label(item) {
                const value = item.parsed.y;
                const shown = Number.isFinite(value) ? String(value) : "";
                return `${item.dataset.label}: ${shown}`;
              },
            },
          },
        },
        scales: {
          x: {
            type: "linear",
            min: Number.isFinite(xMin) ? xMin : undefined,
            max: Number.isFinite(xMax) ? xMax : undefined,
            ticks: {
              color: colors.muted,
              maxRotation: 0,
              autoSkip: true,
              maxTicksLimit: 8,
              callback(value) {
                return tickFmt.format(new Date(value));
              },
            },
            grid: { color: colors.line },
          },
          y: {
            min: 0,
            max: maxY,
            title: {
              display: true,
              text: strings.usagePercent || "Usage (%)",
              color: colors.muted,
            },
            ticks: { color: colors.muted },
            grid: { color: colors.line },
          },
        },
      },
    });
  }

  build();
  const scheme = window.matchMedia("(prefers-color-scheme: dark)");
  if (typeof scheme.addEventListener === "function") {
    scheme.addEventListener("change", build);
  }
})();
