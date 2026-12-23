(function () {
  "use strict";

  const data = window.CINEMA_DATA;
  const nf = new Intl.NumberFormat("en-US");
  if (!data || !data.summary) return;
  document.documentElement.classList.add("js-ready");

  function node(tag, className, text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined) item.textContent = String(text);
    return item;
  }

  function revealOnScroll() {
    const elements = [...document.querySelectorAll(".reveal")];
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)) {
      elements.forEach((element) => element.classList.add("is-in"));
      return;
    }
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-in");
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: .12 });
    elements.forEach((element) => observer.observe(element));
  }

  function countUp(element, value) {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      element.textContent = nf.format(value);
      return;
    }
    const duration = 950;
    const started = performance.now();
    const frame = (now) => {
      const progress = Math.min(1, (now - started) / duration);
      const eased = 1 - (1 - progress) ** 3;
      element.textContent = nf.format(Math.round(value * eased));
      if (progress < 1) requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }

  function mountHeroStats() {
    const stats = [
      [data.summary.films, "film records"],
      [`${data.summary.year_min}–${data.summary.year_max}`, "known-year span"],
      [data.summary.films_with_views, "films with page views"],
    ];
    const target = document.getElementById("hero-stats");
    stats.forEach(([value, label]) => {
      const entry = node("div", "hero-stat");
      entry.dir = "auto";
      entry.append(node("b", "", typeof value === "number" ? nf.format(value) : value), node("span", "", label));
      target.append(entry);
    });

    document.querySelectorAll("[data-count]").forEach((item) => {
      const key = item.dataset.count;
      const value = Number(data.summary[key]);
      if (!Number.isFinite(value)) {
        item.textContent = "Not recorded";
        return;
      }
      item.dataset.target = String(value);
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) item.textContent = nf.format(value);
    });

    const sampleYears = data.matches.map((row) => row.release_year).filter(Number.isFinite);
    const sampleStart = sampleYears.length ? Math.min(...sampleYears) : null;
    const sampleEnd = sampleYears.length ? Math.max(...sampleYears) : null;
    const sampleRange = sampleStart === null ? "the saved year sample" : `${sampleStart}–${sampleEnd}`;
    document.querySelector("[data-wiki-range]").textContent = sampleRange;
    document.querySelector("[data-catalog-range]").textContent = `${data.summary.year_min}–${data.summary.year_max}`;
    document.querySelector("[data-view-count]").textContent = `${nf.format(data.summary.films_with_views)} films with linked monthly data`;
  }

  function mountPipeline() {
    const summary = data.summary;
    const steps = [
      ["Scrape", `Wikipedia lists in ${data.summary.wiki_year_min}–${data.summary.wiki_year_max} shape the comparison sample.`],
      ["Ingest", `${nf.format(summary.films)} published film records enter the final catalogue.`],
      ["Normalize", `${nf.format(summary.films_without_genre)} films keep a missing genre rather than an invented one.`],
      ["Match", `${nf.format(summary.wiki_matched)} of ${nf.format(summary.wiki_rows)} sample films have accepted links.`],
      ["Dates", `${nf.format(summary.films_without_year)} records have no known release year.`],
      ["Integrate", `${nf.format(summary.films_with_views)} film records connect to observed page-view months.`],
      ["Validate", `${summary.validation_passed} of ${summary.validation_total} dashboard checks pass on the final CSVs.`],
    ];
    const colors = ["#e8bb67", "#6bc7b5", "#ad9ce1", "#db8d9f", "#83b3d5", "#d9a36d", "#8dbb75"];
    const target = document.getElementById("pipeline-track");
    steps.forEach(([title, detail], index) => {
      const step = node("article", "pipeline-step");
      step.style.setProperty("--step-color", colors[index]);
      step.append(node("span", "step-number", `STAGE / ${String(index + 1).padStart(2, "0")}`));
      const description = node("p", "", detail);
      description.dir = "auto";
      step.append(node("h3", "", title), description);
      target.append(step);
    });
  }

  function mountPageCards() {
    const summary = data.summary;
    const topDirector = data.directors[0];
    const descriptions = [
      `Explore ${nf.format(summary.films)} films, their recorded years, genres and date precision.`,
      `${nf.format(summary.directors)} distinct director IDs; the leader has ${nf.format(topDirector ? topDirector.film_count : 0)} linked films.`,
      `${nf.format(summary.films_without_genre)} films have no genre. Compare genres and decades without imputing blanks.`,
      `${nf.format(summary.films_with_views)} films have observed monthly page views; coverage varies from film to film.`,
      `Search all ${nf.format(summary.films)} published films by title or director and export the filtered rows.`,
      `${summary.validation_passed}/${summary.validation_total} dashboard checks are recomputed from the final CSVs; ${nf.format(summary.first_day_non_january)} dates need a precision caveat.`,
    ];
    const pageData = [
      ["overview", "The collection", "THE RECORD", data.decades.map((row) => row.films)],
      ["directors", "Directors", "THE MAKERS", data.directors.slice(0, 7).map((row) => row.film_count)],
      ["genres", "Genres", "THE STORIES", data.genres.slice(0, 7).map((row) => row.films)],
      ["interest", "Public interest", "THE READERS", data.pageview_films.slice(0, 7).map((row) => row.total_views)],
      ["explorer", "Film explorer", "THE INDEX", data.decades.map((row) => row.films)],
      ["quality", "Data quality", "THE FOOTNOTES", data.missing_columns.slice(0, 7).map((row) => row.percent)],
    ];
    const colors = ["#e8bb67", "#ad9ce1", "#6bc7b5", "#db8d9f", "#83b3d5", "#d9a36d"];
    const target = document.getElementById("page-card-grid");
    pageData.forEach(([page, title, kicker, values], index) => {
      const link = node("a", "page-card");
      link.href = `../dashboard/index.html#${page}`;
      link.style.setProperty("--card-color", colors[index]);
      const top = node("div", "card-top");
      top.append(node("span", "card-number", `${String(index + 1).padStart(2, "0")} / ${kicker}`));
      top.append(node("span", "card-arrow", "↗"));
      const description = node("p", "", descriptions[index]);
      description.dir = "auto";
      link.append(top, node("h3", "", title), description);
      const chart = node("span", "card-mini");
      const max = Math.max(...values.map(Number), 1);
      values.forEach((value, barIndex) => {
        const bar = node("i");
        bar.style.setProperty("--bar-height", `${Math.max(14, Number(value) / max * 100)}%`);
        bar.style.setProperty("--delay", `${barIndex * 35}ms`);
        chart.append(bar);
      });
      link.append(chart);
      target.append(link);
    });
  }

  function observeCounters() {
    const counters = [...document.querySelectorAll("[data-target]")];
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    if (!("IntersectionObserver" in window)) {
      counters.forEach((element) => countUp(element, Number(element.dataset.target)));
      return;
    }
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          countUp(entry.target, Number(entry.target.dataset.target));
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: .35 });
    counters.forEach((element) => observer.observe(element));
  }

  mountHeroStats();
  mountPipeline();
  mountPageCards();
  revealOnScroll();
  observeCounters();
})();
