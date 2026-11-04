(() => {
  const dtFmt = new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

  function uiStrings() {
    const el = document.getElementById("ui-strings");
    if (!el) return {};
    try {
      return JSON.parse(el.textContent || "{}");
    } catch {
      return {};
    }
  }

  function fill(template, values) {
    return String(template || "").replace(/\{(\w+)\}/g, (_, key) =>
      Object.prototype.hasOwnProperty.call(values, key) ? String(values[key]) : `{${key}}`
    );
  }

  const strings = uiStrings();

  function relativeLabel(date, now) {
    const seconds = Math.round((now.getTime() - date.getTime()) / 1000);
    if (seconds < 45) return strings.justNow || "just now";
    const minutes = Math.max(1, Math.floor(seconds / 60));
    if (minutes < 60) {
      return minutes === 1
        ? strings.minuteAgo || "1 minute ago"
        : fill(strings.minutesAgo || "{minutes} minutes ago", { minutes });
    }
    const hours = Math.floor(seconds / 3600);
    if (hours < 24) {
      return hours === 1
        ? strings.hourAgo || "1 hour ago"
        : fill(strings.hoursAgo || "{hours} hours ago", { hours });
    }
    const days = Math.floor(seconds / 86400);
    if (days === 1) return strings.yesterday || "yesterday";
    if (days < 7) return fill(strings.daysAgo || "{days} days ago", { days });
    return dtFmt.format(date);
  }

  const now = new Date();
  document.querySelectorAll("time[data-utc]").forEach((el) => {
    const date = new Date(el.dateTime);
    if (Number.isNaN(date.getTime())) return;
    const local = dtFmt.format(date);
    el.textContent = local;
    el.removeAttribute("title");
    el.title = `${local} (${el.dateTime})`;
    const rel = el.closest(".when")?.querySelector("[data-relative]");
    if (rel) rel.textContent = relativeLabel(date, now);
  });

  document.querySelectorAll("[data-copy]").forEach((btn) => {
    const original = btn.textContent;
    btn.addEventListener("click", async () => {
      const value = btn.getAttribute("data-copy") || "";
      try {
        await navigator.clipboard.writeText(value);
        btn.textContent = strings.copied || "Copied";
      } catch {
        btn.textContent = strings.copyFailed || "Copy failed";
      }
      window.setTimeout(() => {
        btn.textContent = original;
      }, 1600);
    });
  });
})();
