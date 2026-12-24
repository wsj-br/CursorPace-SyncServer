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

  function toPoints(key) {
    const points = [];
    for (const sample of samples) {
      const x = new Date(sample.ts).getTime();
      const y = Number(sample[key]);
      if (Number.isFinite(x) && Number.isFinite(y)) points.push({ x, y });
    }
    return points;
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
      surface: cssVar("--surface-solid") || "#fffaf3",
    };
  }

  function build() {
    const colors = theme();
    if (chart) chart.destroy();
    chart = new Chart(canvas, {
      type: "line",
      data: {
        datasets: [
          {
            label: strings.cursorUsage || "Cursor usage (%)",
            data: cursorPoints,
            borderColor: colors.accent,
            backgroundColor: colors.accent,
            borderWidth: 2,
            pointRadius: cursorPoints.length > 120 ? 0 : 2,
            pointHoverRadius: 4,
            tension: 0.15,
          },
          {
            label: strings.otherUsage || "Other usage (%)",
            data: otherPoints,
            borderColor: colors.info,
            backgroundColor: colors.info,
            borderWidth: 2,
            pointRadius: otherPoints.length > 120 ? 0 : 2,
            pointHoverRadius: 4,
            tension: 0.15,
          },
        ],
      },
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
