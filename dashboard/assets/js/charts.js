(function () {
  "use strict";

  const NS = "http://www.w3.org/2000/svg";
  const COLORS = ["#e8bb67", "#6bc7b5", "#ad9ce1", "#db8d9f", "#83b3d5", "#8dbb75", "#d9a36d"];

  function svgNode(name, attrs) {
    const node = document.createElementNS(NS, name);
    Object.entries(attrs || {}).forEach(([key, value]) => node.setAttribute(key, String(value)));
    return node;
  }

  function svgText(svg, text, x, y, attrs) {
    const node = svgNode("text", Object.assign({ x, y, direction: "auto" }, attrs || {}));
    node.textContent = String(text);
    svg.appendChild(node);
    return node;
  }

  // Draw at the panel's real width, so text keeps its size in narrow panels.
  function chartWidth(container) {
    return Math.round(Math.min(1100, Math.max(300, container.clientWidth || 820)));
  }

  // Round axis maximum split into four whole-number steps.
  function niceMax(max) {
    const raw = max / 4;
    if (raw <= 1) return 4;
    const magnitude = 10 ** Math.floor(Math.log10(raw));
    const steps = magnitude >= 10 ? [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10] : [1, 2, 3, 4, 5, 6, 8, 10];
    return steps.find((step) => step * magnitude >= raw) * magnitude * 4;
  }

  function setup(container, title, height) {
    container.replaceChildren();
    const svg = svgNode("svg", {
      class: "chart-svg",
      viewBox: `0 0 ${chartWidth(container)} ${height}`,
      role: "img",
      "aria-label": title,
      preserveAspectRatio: "xMidYMid meet",
    });
    const desc = svgNode("title");
    desc.textContent = title;
    svg.appendChild(desc);
    container.appendChild(svg);
    return svg;
  }

  function tooltip(node, text) {
    node.setAttribute("tabindex", "0");
    node.setAttribute("role", "img");
    node.setAttribute("aria-label", text);
    const title = svgNode("title");
    title.textContent = text;
    node.appendChild(title);
    node.addEventListener("pointerenter", (event) => showTooltip(event, text));
    node.addEventListener("pointermove", (event) => moveTooltip(event));
    node.addEventListener("pointerleave", hideTooltip);
    node.addEventListener("focus", () => showTooltip({ clientX: node.getBoundingClientRect().left, clientY: node.getBoundingClientRect().top }, text));
    node.addEventListener("blur", hideTooltip);
  }

  function showTooltip(event, text) {
    const target = document.getElementById("chart-tooltip");
    if (!target) return;
    target.textContent = text;
    target.classList.add("is-visible");
    moveTooltip(event);
  }

  function moveTooltip(event) {
    const target = document.getElementById("chart-tooltip");
    if (!target) return;
    target.style.left = `${Math.min(window.innerWidth - 275, Math.max(8, event.clientX + 13))}px`;
    target.style.top = `${Math.min(window.innerHeight - 80, Math.max(8, event.clientY + 13))}px`;
  }

  function hideTooltip() {
    const target = document.getElementById("chart-tooltip");
    if (target) target.classList.remove("is-visible");
  }

  function noData(container, title, detail) {
    container.replaceChildren();
    const message = document.createElement("div");
    message.className = "no-data";
    const strong = document.createElement("strong");
    strong.textContent = title;
    const note = document.createElement("span");
    note.textContent = detail;
    message.append(strong, note);
    container.appendChild(message);
  }

  function horizontalBars(container, rows, options) {
    const opts = Object.assign({ label: (row) => row.label, value: (row) => row.value, color: COLORS[0], axis: "Count", format: (value) => Number(value).toLocaleString("en-US"), maxRows: 20 }, options || {});
    const selected = rows.filter((row) => Number.isFinite(Number(opts.value(row)))).slice(0, opts.maxRows);
    if (!selected.length) return noData(container, "No recorded values", "The source has no values to chart.");
    const height = Math.max(190, 53 + selected.length * 25);
    const svg = setup(container, opts.title || `${opts.axis} by category`, height);
    const width = chartWidth(container);
    const left = Math.min(170, Math.round(width * .36)), right = width - 62, top = 14, rowHeight = 24;
    const labelChars = Math.floor((left - 34) / 6.2);
    const max = opts.max || niceMax(Math.max(...selected.map((row) => Number(opts.value(row))), 1));
    const ticks = 4;
    for (let tick = 0; tick <= ticks; tick += 1) {
      const x = left + (right - left) * tick / ticks;
      svg.appendChild(svgNode("line", { x1: x, y1: top, x2: x, y2: height - 33, class: "grid-line" }));
      svgText(svg, opts.format(max * tick / ticks), x, height - 19, { "text-anchor": "middle" });
    }
    selected.forEach((row, index) => {
      const y = top + index * rowHeight + 3;
      const rawLabel = String(opts.label(row) ?? "Not recorded");
      const label = rawLabel.length > labelChars ? `${rawLabel.slice(0, labelChars - 1)}…` : rawLabel;
      svgText(svg, label, left - 12, y + 13, { "text-anchor": "end" });
      const value = Number(opts.value(row));
      const barLength = Math.max(value > 0 ? 2 : 0, (right - left) * value / max);
      const bar = svgNode("rect", {
        x: left, y, width: barLength, height: 12, rx: 5, fill: typeof opts.color === "function" ? opts.color(row, index) : opts.color,
        class: "bar-mark", style: `animation-delay:${Math.min(index * 28, 450)}ms`,
      });
      tooltip(bar, `${rawLabel}: ${opts.format(value)} ${opts.unit || opts.axis.toLowerCase()}`);
      svg.appendChild(bar);
      svgText(svg, opts.format(value), Math.min(right + 10, left + barLength + 8), y + 11, { fill: "#f1efdf" });
    });
    svgText(svg, opts.axis, (left + right) / 2, height - 2, { "text-anchor": "middle", class: "axis-label" });
    svgText(svg, opts.dimension || "Category", 12, height / 2, {
      "text-anchor": "middle", class: "axis-label", transform: `rotate(-90 12 ${height / 2})`,
    });
  }

  function verticalBars(container, rows, options) {
    const opts = Object.assign({ label: (row) => row.label, value: (row) => row.value, color: COLORS[0], axis: "Films", dimension: "Category", format: (value) => Number(value).toLocaleString("en-US") }, options || {});
    const selected = rows.filter((row) => Number.isFinite(Number(opts.value(row))));
    if (!selected.length) return noData(container, "No recorded values", "The source has no values to chart.");
    const height = 265;
    const svg = setup(container, opts.title || `${opts.axis} by category`, height);
    const left = 60, right = chartWidth(container) - 14, top = 13, bottom = 213;
    const max = opts.max || niceMax(Math.max(...selected.map((row) => Number(opts.value(row))), 1));
    for (let tick = 0; tick <= 4; tick += 1) {
      const y = bottom - (bottom - top) * tick / 4;
      svg.appendChild(svgNode("line", { x1: left, y1: y, x2: right, y2: y, class: "grid-line" }));
      svgText(svg, opts.format(max * tick / 4), left - 8, y + 3, { "text-anchor": "end" });
    }
    const slot = (right - left) / selected.length;
    const barWidth = Math.min(42, slot * .58);
    selected.forEach((row, index) => {
      const value = Number(opts.value(row));
      const barHeight = (bottom - top) * value / max;
      const x = left + slot * index + (slot - barWidth) / 2;
      const y = bottom - barHeight;
      const label = String(opts.label(row) ?? "Not recorded");
      const bar = svgNode("rect", {
        x, y, width: barWidth, height: Math.max(value > 0 ? 2 : 0, barHeight), rx: 4,
        fill: typeof opts.color === "function" ? opts.color(row, index) : opts.color,
        class: "bar-mark", style: `transform-origin:${x}px ${bottom}px;animation-delay:${Math.min(index * 25, 420)}ms`,
      });
      tooltip(bar, `${label}: ${opts.format(value)} ${opts.unit || opts.axis.toLowerCase()}`);
      svg.appendChild(bar);
      const step = Math.max(1, Math.ceil(38 / slot));
      if (index % step === 0) {
        svgText(svg, label.length > 10 ? `${label.slice(0, 9)}…` : label, x + barWidth / 2, bottom + 17, { "text-anchor": "middle" });
      }
    });
    svgText(svg, opts.dimension, (left + right) / 2, 255, { "text-anchor": "middle", class: "axis-label" });
    svgText(svg, opts.axis, 13, (top + bottom) / 2, { "text-anchor": "middle", class: "axis-label", transform: `rotate(-90 13 ${(top + bottom) / 2})` });
  }

  function lineSeries(container, series, options) {
    const opts = Object.assign({ axis: "Films", dimension: "Decade", format: (value) => Number(value).toLocaleString("en-US") }, options || {});
    const allX = [...new Set(series.flatMap((item) => item.points.map((point) => point.x)))].sort((a, b) => String(a).localeCompare(String(b), "en", { numeric: true }));
    if (!allX.length || !series.length) return noData(container, "No recorded values", "There are no values for this selection.");
    const height = 280, left = 62, right = chartWidth(container) - 16, top = 16, bottom = 222;
    const svg = setup(container, opts.title || `${opts.axis} over ${opts.dimension.toLowerCase()}`, height);
    const allValues = series.flatMap((item) => item.points.map((point) => Number(point.y))).filter(Number.isFinite);
    const max = niceMax(Math.max(...allValues, 1));
    const xAt = (x) => left + (allX.length === 1 ? .5 : allX.indexOf(x) / (allX.length - 1)) * (right - left);
    const yAt = (y) => bottom - Number(y) / max * (bottom - top);
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = max * tick / 4, y = yAt(value);
      svg.appendChild(svgNode("line", { x1: left, y1: y, x2: right, y2: y, class: "grid-line" }));
      svgText(svg, opts.format(value), left - 9, y + 3, { "text-anchor": "end" });
    }
    const tickEvery = Math.max(1, Math.ceil(allX.length / Math.floor((right - left) / 68)));
    allX.forEach((label, index) => {
      if (index % tickEvery === 0) svgText(svg, label, xAt(label), bottom + 18, { "text-anchor": "middle" });
    });
    series.forEach((item, index) => {
      const color = item.color || COLORS[index % COLORS.length];
      let path = "";
      let lastIndex = -2;
      item.points.forEach((point) => {
        const indexX = allX.indexOf(point.x);
        path += indexX > lastIndex + 1 ? `M ${xAt(point.x)} ${yAt(point.y)} ` : `L ${xAt(point.x)} ${yAt(point.y)} `;
        lastIndex = indexX;
      });
      const line = svgNode("path", { d: path.trim(), class: "line-mark", pathLength: 1400, stroke: color, "stroke-width": 2.4 });
      tooltip(line, `${item.name}: ${opts.format(item.points.reduce((sum, point) => sum + Number(point.y || 0), 0))} ${opts.axis.toLowerCase()} total`);
      svg.appendChild(line);
      item.points.forEach((point) => {
        const circle = svgNode("circle", { cx: xAt(point.x), cy: yAt(point.y), r: 2.4, fill: color, class: "point-mark" });
        tooltip(circle, `${item.name} · ${point.x}: ${opts.format(point.y)} ${opts.axis.toLowerCase()}`);
        svg.appendChild(circle);
      });
    });
    svgText(svg, opts.dimension, (left + right) / 2, 268, { "text-anchor": "middle", class: "axis-label" });
    svgText(svg, opts.axis, 13, (top + bottom) / 2, { "text-anchor": "middle", class: "axis-label", transform: `rotate(-90 13 ${(top + bottom) / 2})` });
    const legend = document.createElement("div");
    legend.className = "legend";
    series.forEach((item, index) => {
      const entry = document.createElement("span");
      entry.className = "legend-item";
      const swatch = document.createElement("i");
      swatch.className = "legend-swatch";
      swatch.style.background = item.color || COLORS[index % COLORS.length];
      const label = document.createElement("span");
      label.textContent = item.name;
      label.dir = "auto";
      entry.append(swatch, label);
      legend.appendChild(entry);
    });
    container.appendChild(legend);
  }

  function stackedBars(container, rows, keys, options) {
    const opts = Object.assign({ axis: "Films", dimension: "Decade", label: (row) => row.decade, value: (row, key) => row.genres[key] || 0 }, options || {});
    if (!rows.length) return noData(container, "No recorded values", "There are no values for this selection.");
    const height = opts.height || 280, left = 62, right = chartWidth(container) - 16, top = 16, bottom = height - 58;
    const svg = setup(container, opts.title || `${opts.axis} by ${opts.dimension.toLowerCase()} and category`, height);
    const max = niceMax(Math.max(...rows.map((row) => keys.reduce((sum, key) => sum + Number(opts.value(row, key)), 0)), 1));
    for (let tick = 0; tick <= 4; tick += 1) {
      const y = bottom - (bottom - top) * tick / 4;
      svg.appendChild(svgNode("line", { x1: left, y1: y, x2: right, y2: y, class: "grid-line" }));
      svgText(svg, opts.format ? opts.format(max * tick / 4) : Math.round(max * tick / 4).toLocaleString("en-US"), left - 9, y + 3, { "text-anchor": "end" });
    }
    const slot = (right - left) / rows.length;
    const width = Math.min(42, slot * .58);
    rows.forEach((row, index) => {
      const x = left + slot * index + (slot - width) / 2;
      let y = bottom;
      keys.forEach((key, keyIndex) => {
        const value = Number(opts.value(row, key));
        if (!value) return;
        const h = value / max * (bottom - top);
        y -= h;
        const mark = svgNode("rect", { x, y, width, height: h, fill: COLORS[keyIndex % COLORS.length], class: "bar-mark" });
        tooltip(mark, `${row.decade}s · ${key}: ${value.toLocaleString("en-US")} films`);
        svg.appendChild(mark);
      });
      if (index % Math.max(1, Math.ceil(38 / slot)) === 0) svgText(svg, `${row.decade}s`, x + width / 2, bottom + 18, { "text-anchor": "middle" });
    });
    svgText(svg, opts.dimension, (left + right) / 2, height - 12, { "text-anchor": "middle", class: "axis-label" });
    svgText(svg, opts.axis, 13, (top + bottom) / 2, { "text-anchor": "middle", class: "axis-label", transform: `rotate(-90 13 ${(top + bottom) / 2})` });
    const legend = document.createElement("div");
    legend.className = "legend";
    keys.forEach((key, index) => {
      const item = document.createElement("span");
      item.className = "legend-item";
      const color = document.createElement("i");
      color.className = "legend-swatch";
      color.style.background = COLORS[index % COLORS.length];
      const label = document.createElement("span");
      label.textContent = key;
      label.dir = "auto";
      item.append(color, label);
      legend.appendChild(item);
    });
    container.appendChild(legend);
  }

  window.CinemaCharts = { COLORS, horizontalBars, verticalBars, lineSeries, stackedBars, noData, tooltip };
})();
