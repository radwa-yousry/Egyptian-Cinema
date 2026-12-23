(function () {
  "use strict";

  const charts = window.CinemaCharts;
  const COLORS = charts.COLORS;
  const nf = new Intl.NumberFormat("en-US");
  const pages = ["overview", "directors", "genres", "interest", "explorer", "quality"];
  const pageTitles = {
    overview: ["01 / THE COLLECTION", "How big is the record, and how did it grow?"],
    directors: ["02 / THE FILMMAKERS", "Who made the most films, and when?"],
    genres: ["03 / THE STORIES", "What kinds of films does the record hold?"],
    interest: ["04 / THE AUDIENCE", "Which films do people still read about?"],
    explorer: ["05 / THE INDEX", "Find a film, then follow its connections."],
    quality: ["06 / THE FOOTNOTES", "What can this data say, and what can it not?"],
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function option(value, text) {
    const item = el("option", "", text);
    item.value = value;
    return item;
  }

  function panel(container, title, subtitle, span) {
    const card = el("section", `panel span-${span || 6}`);
    const heading = el("header", "panel-head");
    const textGroup = el("div");
    textGroup.append(el("h2", "panel-title", title));
    if (subtitle) textGroup.append(el("p", "panel-subtitle", subtitle));
    heading.append(textGroup);
    const mark = el("span", "panel-index", "DATA / 11");
    mark.setAttribute("aria-hidden", "true");
    heading.append(mark);
    const body = el("div", "chart-wrap");
    card.append(heading, body);
    container.appendChild(card);
    return { card, body };
  }

  function insight(container, text, emphasis) {
    const bar = el("div", "insight");
    bar.append(el("span", "insight-mark", "↗"));
    const copy = el("span");
    if (emphasis && text.startsWith(emphasis)) {
      const strong = el("strong", "", emphasis);
      copy.append(strong, document.createTextNode(text.slice(emphasis.length)));
    } else {
      copy.textContent = text;
    }
    bar.append(copy);
    container.appendChild(bar);
  }

  function statusPill(status) {
    const labels = {
      not_in_sample: "Not in Wikipedia sample",
      unmatched: "Unmatched candidate",
      missing_article_title: "Missing article title",
    };
    const pill = el("span", `status-pill ${String(status || "").toLowerCase().replace(/[^a-z0-9_-]/g, "_")}`, labels[status] || status || "Not recorded");
    return pill;
  }

  function cellText(text, autoDir) {
    const cell = el("td", "", text === null || text === undefined || text === "" || text === "Not recorded" ? "—" : text);
    if (autoDir) cell.dir = "auto";
    return cell;
  }

  function makeTable(headers, rows, emptyText) {
    const holder = el("div", "table-scroll");
    if (!rows.length) {
      holder.append(el("div", "empty-state", emptyText || "No records match these filters."));
      return holder;
    }
    const table = el("table", "data-table");
    const thead = el("thead");
    const headingRow = el("tr");
    headers.forEach((header) => headingRow.append(el("th", header.numeric ? "numeric" : "", header.label)));
    thead.append(headingRow);
    const tbody = el("tbody");
    rows.forEach((row) => {
      const tr = el("tr");
      row.forEach((value, index) => {
        const type = headers[index].type;
        if (type === "status") {
          const td = el("td");
          td.append(statusPill(value));
          tr.append(td);
        } else {
          const td = cellText(value, type === "auto");
          if (headers[index].numeric) td.classList.add("numeric");
          tr.append(td);
        }
      });
      tbody.append(tr);
    });
    table.append(thead, tbody);
    holder.append(table);
    return holder;
  }

  function compactBars(container, rows, options) {
    const opts = Object.assign({ label: (row) => row.label, value: (row) => row.value, colors: COLORS, formatter: (value) => nf.format(value), axis: "Film records" }, options || {});
    container.replaceChildren();
    if (!rows.length) return charts.noData(container, "No recorded values", "The source has no values to chart.");
    const max = Math.max(...rows.map((row) => Number(opts.value(row)) || 0), 1);
    const axis = el("p", "chart-unit", `Bar length · ${opts.axis}`);
    axis.setAttribute("aria-label", `Horizontal bar chart, bar length is ${opts.axis}`);
    const list = el("div", "compact-bars");
    rows.forEach((row, index) => {
      const value = Number(opts.value(row)) || 0;
      const line = el("div", "compact-bar-row");
      const label = el("span", "compact-bar-label", opts.label(row));
      label.dir = "auto";
      label.title = String(opts.label(row));
      const track = el("span", "compact-bar-track");
      const fill = el("i", "compact-bar-fill");
      fill.style.setProperty("--value", `${Math.max(0, value / max * 100)}%`);
      fill.style.setProperty("--bar-color", opts.colors[index % opts.colors.length]);
      track.append(fill);
      const count = el("b", "compact-bar-value", opts.formatter(value));
      line.append(label, track, count);
      list.append(line);
    });
    container.append(axis, list);
  }

  function countValue(value) {
    return value === null || value === undefined ? "Not recorded" : nf.format(value);
  }

  function percent(value, total) {
    return total ? `${(value / total * 100).toFixed(1)}%` : "Not recorded";
  }

  function computeKpis(id, data) {
    const summary = data.summary;
    const wikiRange = `${summary.wiki_year_min}–${summary.wiki_year_max}`;
    const colors = ["#e8bb67", "#6bc7b5", "#ad9ce1", "#db8d9f", "#83b3d5"];
    if (id === "overview") return [
      ["Film records", summary.films, `${summary.year_min}–${summary.year_max} where known`, colors[0]],
      ["Known release year", summary.known_year, `${countValue(summary.films_without_year)} year values absent`, colors[1]],
      ["Distinct directors", summary.directors, "Counted by person ID", colors[2]],
      ["Wikipedia matches", summary.wiki_matched, `${percent(summary.wiki_matched, summary.wiki_rows)} of the ${wikiRange} sample`, colors[3]],
      ["Films with page views", summary.films_with_views, "Small linked-article subset", colors[4]],
    ];
    if (id === "directors") {
      const leader = data.directors[0];
      return [
        ["Distinct directors", summary.directors, "Unique person IDs", colors[2]],
        ["Most film records", leader ? leader.film_count : null, leader ? leader.person_name : "No recorded director", colors[0]],
        ["Year values absent", summary.films_without_year, "Excluded from decade lines", colors[1]],
      ];
    }
    if (id === "genres") return [
      ["Films in record", summary.films, "One film record per film ID", colors[0]],
      ["Films with a genre", summary.films - summary.films_without_genre, `${countValue(summary.films_without_genre)} without genre`, colors[1]],
      ["Distinct genres", data.genres.length, "A film may appear in multiple genres", colors[2]],
    ];
    if (id === "interest") return [
      ["Monthly observations", summary.view_rows_ok, "Status = ok", colors[0]],
      ["Films with views", summary.films_with_views, "Not all linked films have data", colors[1]],
      ["Films in the Wikipedia sample", summary.wiki_rows, `Year lists ${wikiRange}`, colors[2]],
    ];
    if (id === "explorer") return [
      ["Film records", summary.films, "Filterable local index", colors[0]],
      ["Unknown release year", summary.films_without_year, "Kept as unknown, never imputed", colors[1]],
      ["No recorded genre", summary.films_without_genre, "Genre filters omit these records", colors[2]],
    ];
    return [
      ["Matched Wikipedia", summary.wiki_matched, "Accepted links in final films", colors[1]],
      ["Monthly view rows", summary.view_rows_ok, "Different months covered by film", colors[2]],
      ["Checks passing", summary.validation_passed, `of ${summary.validation_total} recomputed`, colors[0]],
    ];
  }

  function renderKpis(id, data, target) {
    target.replaceChildren();
    target.style.setProperty("--kpi-count", computeKpis(id, data).length);
    computeKpis(id, data).forEach(([label, value, note, color]) => {
      const card = el("article", "kpi-card");
      card.style.setProperty("--accent", color);
      card.append(el("span", "kpi-label", label));
      const number = el("strong", "kpi-value", countValue(value));
      number.dataset.countup = String(value ?? "");
      const noteNode = el("span", "kpi-note", note);
      noteNode.dir = "auto";
      card.append(number, noteNode);
      target.append(card);
    });
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    target.querySelectorAll("[data-countup]").forEach((node) => {
      const end = Number(node.dataset.countup);
      if (!Number.isFinite(end)) return;
      const started = performance.now();
      const duration = 550;
      const step = (now) => {
        const ratio = Math.min(1, (now - started) / duration);
        const eased = 1 - (1 - ratio) ** 3;
        node.textContent = nf.format(Math.round(end * eased));
        if (ratio < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
  }

  function renderOverview(target, data) {
    const decadePanel = panel(target, "Films per decade", "Known release years only · Wikidata coverage, not total production.", 7);
    charts.verticalBars(decadePanel.body, data.decades, {
      title: "Films by release decade", axis: "Film records", dimension: "Release decade",
      label: (row) => `${row.decade}s`, value: (row) => row.films, color: COLORS[0], unit: "films",
    });
    const genrePanel = panel(target, "Most recorded genres", `${countValue(data.summary.films_without_genre)} films have no recorded genre.`, 5);
    charts.horizontalBars(genrePanel.body, data.genres, {
      title: "Distinct films per genre", axis: "Distinct films", dimension: "Genre", label: (row) => row.genre,
      value: (row) => row.films, color: COLORS[1], maxRows: 10, unit: "films",
    });
    const directorPanel = panel(target, "Directors with the most films", "Grouped by person ID · director links only.", 6);
    charts.horizontalBars(directorPanel.body, data.directors, {
      title: "Top directors by linked film count", axis: "Films", dimension: "Director",
      label: (row) => row.person_name, value: (row) => row.film_count,
      color: COLORS[2], maxRows: 8, unit: "films",
    });
    const precisionPanel = panel(target, "Release-date precision", "The stored precision labels; missing dates remain unknown.", 6);
    charts.horizontalBars(precisionPanel.body, data.precision, {
      title: "Film records by date precision", axis: "Film records", dimension: "Precision",
      label: (row) => row.precision, value: (row) => row.films,
      color: (row) => row.precision === "day" ? COLORS[0] : row.precision === "year" ? COLORS[1] : COLORS[3],
      unit: "film records",
    });
    insight(target, `${countValue(data.summary.films_without_year)} films have no known release year and are excluded from decade counts. Decades reflect Wikidata coverage; the ${data.summary.latest_decade}s are incomplete.`);
  }

  function directorTableRows(directors) {
    return directors.map((director, index) => [
      String(index + 1).padStart(2, "0"),
      director.person_name,
      countValue(director.film_count),
      director.first_year === null ? "Not recorded" : String(director.first_year),
      director.last_year === null ? "Not recorded" : String(director.last_year),
    ]);
  }

  function renderDirectors(target, data) {
    const ranking = panel(target, "Top 15 directors", "Distinct film IDs grouped by person ID in film_person.csv.", 6);
    charts.horizontalBars(ranking.body, data.directors, {
      title: "Top 15 directors by number of linked films", axis: "Linked films", dimension: "Director",
      label: (row) => row.person_name, value: (row) => row.film_count, color: COLORS[0], maxRows: 15, unit: "films",
    });
    const decade = panel(target, "Career across decades · top 6", "Count of linked films with a known release year.", 6);
    const allDecades = data.decades.map((row) => `${row.decade}s`);
    const lines = data.directors.slice(0, 6).map((director, index) => ({
      name: director.person_name,
      color: COLORS[index % COLORS.length],
      points: allDecades.map((label) => {
        const year = Number(label.slice(0, 4));
        return { x: label, y: director.by_decade[String(year)] || 0 };
      }),
    }));
    charts.lineSeries(decade.body, lines, { title: "Top six directors' film counts by decade", axis: "Film records", dimension: "Release decade" });
    const searchPanel = panel(target, "Director leaderboard", "Search names; first and last years use available linked films.", 12);
    const toolbar = el("div", "control-row");
    const search = el("input", "control-input control-search");
    search.type = "search";
    search.placeholder = "Search director name or ID";
    search.setAttribute("aria-label", "Search director name or ID");
    const count = el("span", "result-meta");
    toolbar.append(search, count);
    const holder = el("div");
    const pager = el("div", "table-pager");
    const pagerLabel = el("span");
    const pagerButtons = el("div", "pager-buttons");
    const previous = el("button", "", "Previous");
    const next = el("button", "", "Next");
    previous.type = next.type = "button";
    pagerButtons.append(previous, next);
    pager.append(pagerLabel, pagerButtons);
    let page = 0;
    const redraw = () => {
      const query = search.value.trim().toLocaleLowerCase();
      const matches = data.director_leaderboard.filter((row) =>
        `${row.person_name} ${row.person_id}`.toLocaleLowerCase().includes(query)
      );
      count.textContent = `${nf.format(matches.length)} directors`;
      const pageSize = 25;
      const pagesCount = Math.max(1, Math.ceil(matches.length / pageSize));
      page = Math.max(0, Math.min(page, pagesCount - 1));
      holder.replaceChildren(makeTable(
        [{ label: "#" }, { label: "Director", type: "auto" }, { label: "Films", numeric: true }, { label: "First known year", numeric: true }, { label: "Last known year", numeric: true }],
        directorTableRows(matches.slice(page * pageSize, (page + 1) * pageSize)).map((row, index) => [
          String(page * pageSize + index + 1).padStart(2, "0"), ...row.slice(1),
        ]),
        "No director matches this search."
      ));
      pagerLabel.textContent = `Page ${page + 1} of ${pagesCount}`;
      previous.disabled = page === 0;
      next.disabled = page >= pagesCount - 1;
    };
    search.addEventListener("input", () => { page = 0; redraw(); });
    previous.addEventListener("click", () => { page -= 1; redraw(); });
    next.addEventListener("click", () => { page += 1; redraw(); });
    redraw();
    searchPanel.body.remove();
    searchPanel.card.append(toolbar, holder, pager);
    insight(target, `${countValue(data.summary.films_without_year)} films have no known year; they remain in director totals but do not enter the decade chart.`);
  }

  function renderGenres(target, data) {
    const genrePanel = panel(target, "Films by recorded genre", "A film with multiple genres appears once in each distinct genre.", 6);
    charts.horizontalBars(genrePanel.body, data.genres, {
      title: "Distinct films per genre", axis: "Distinct films", dimension: "Genre",
      label: (row) => row.genre, value: (row) => row.films, color: COLORS[1], maxRows: data.genres.length, unit: "films",
    });
    const heatPanel = panel(target, "Genre mix by decade", "Top seven recorded genres; select a decade to compare them.", 6);
    const controls = el("div", "control-row");
    const label = el("label", "", "Release decade");
    const select = el("select", "control-select");
    select.setAttribute("aria-label", "Filter genres by release decade");
    select.append(option("all", "All decades"));
    data.decades.forEach((row) => select.append(option(String(row.decade), `${row.decade}s`)));
    label.append(select);
    controls.append(label);
    const chart = el("div", "chart-wrap");
    const note = el("p", "decade-note");
    const draw = () => {
      const chosen = select.value;
      const rows = chosen === "all" ? data.genre_by_decade : data.genre_by_decade.filter((row) => String(row.decade) === chosen);
      charts.stackedBars(chart, rows, data.genres.slice(0, 7).map((row) => row.genre), {
        title: chosen === "all" ? "Genre counts by release decade" : `Recorded genre counts in the ${chosen}s`,
        height: 430, axis: "Film–genre pairs", dimension: "Release decade",
      });
      const decade = chosen === "all" ? null : Number(chosen);
      const missing = data.films.filter((film) => {
        const year = film.release_year;
        const inDecade = year !== null && Math.floor(year / 10) * 10 === decade;
        return (chosen === "all" || inDecade) && !String(film.genres || "").trim();
      }).length;
      note.textContent = chosen === "all"
        ? `${countValue(data.summary.films_without_genre)} films have no genre and are not represented in this panel. Decades without a known year are excluded.`
        : `${countValue(missing)} films in the selected decade have no recorded genre.`;
    };
    select.addEventListener("change", draw);
    heatPanel.body.remove();
    heatPanel.card.append(controls, chart, note);
    draw();
    insight(target, `There are ${nf.format(data.genres.length)} recorded genre labels. Multi-genre films are counted once in every distinct genre they list; ${nf.format(data.summary.films_without_genre)} films have no genre.`);
  }

  function renderInterest(target, data) {
    const linePanel = panel(target, "Monthly page views", "Top five films by total recorded views by default; gaps are not filled.", 8);
    const controls = el("div", "control-row");
    const label = el("label", "", "Film selection");
    const select = el("select", "control-select");
    select.setAttribute("aria-label", "Choose page-view film series");
    select.append(option("top5", "Top 5 by total views"));
    data.pageview_films.forEach((film) => {
      const item = option(film.film_id, film.title);
      item.dir = "auto";
      select.append(item);
    });
    label.append(select);
    controls.append(label);
    const chart = el("div", "chart-wrap");
    const draw = () => {
      let films = select.value === "top5" ? data.pageview_films.slice(0, 5) : data.pageview_films.filter((film) => film.film_id === select.value);
      if (!films.length) {
        charts.noData(chart, "No page-view months available", "No film has monthly views in the selected data.");
        return;
      }
      const series = films.map((film, index) => ({
        name: film.title,
        color: COLORS[index % COLORS.length],
        points: film.months.map((month) => ({ x: month.month, y: month.views })),
      }));
      charts.lineSeries(chart, series, { title: "Monthly English Wikipedia page views", axis: "Views / month", dimension: "Month (UTC)" });
    };
    select.addEventListener("change", draw);
    linePanel.body.remove();
    linePanel.card.append(controls, chart);
    draw();
    const totals = panel(target, "Total page views per film", "Each row shows total recorded views and the number of months available.", 4);
    compactBars(totals.body, data.pageview_films, {
      label: (film) => film.title, value: (film) => film.total_views,
      colors: COLORS, formatter: (value) => nf.format(value), axis: "Total views by film",
    });
    const rows = data.pageview_films.map((film) => [
      film.title, nf.format(film.total_views), nf.format(film.month_count),
      film.average_views === null ? "Not recorded" : film.average_views.toLocaleString("en-US", { maximumFractionDigits: 1 }),
      film.months.length ? `${film.months[0].month} — ${film.months[film.months.length - 1].month}` : "Not recorded",
    ]);
    const months = panel(target, "Coverage by film", "Months covered differ; the time series shows observed months only.", 12);
    months.body.replaceWith(makeTable(
      [{ label: "Film", type: "auto" }, { label: "Total views", numeric: true }, { label: "Months covered", numeric: true }, { label: "Average views / month", numeric: true }, { label: "Observed range" }],
      rows,
      "No page-view months are available."
    ));
    insight(target, `${nf.format(data.summary.films_with_views)} films have page-view data, drawn from a small set of linked pages in the ${data.summary.wiki_year_min}–${data.summary.wiki_year_max} sample. Months covered differ by film. Views indicate page reading, not popularity or box-office sales.`);
  }

  function recordMatchStatus(film, matchById) {
    if (film.wiki_matched) return "accepted";
    const match = film.wiki_row_id ? matchById.get(film.wiki_row_id) : null;
    return match ? match.match_status : "not_in_sample";
  }

  function renderExplorer(target, data) {
    const searchPanel = panel(target, "Film index", "Search title or director; “—” means not recorded, never zero.", 12);
    const controls = el("div", "filter-row");
    const search = el("input", "control-input control-search");
    search.type = "search";
    search.placeholder = "Search title or director";
    search.setAttribute("aria-label", "Search title or director");
    const decade = el("select", "control-select");
    decade.setAttribute("aria-label", "Filter by decade");
    decade.append(option("all", "All decades"));
    data.decades.forEach((row) => decade.append(option(String(row.decade), `${row.decade}s`)));
    decade.append(option("unknown", "Unknown year"));
    const genre = el("select", "control-select");
    genre.setAttribute("aria-label", "Filter by genre");
    genre.append(option("all", "All genres"));
    data.genres.forEach((row) => genre.append(option(row.genre, row.genre)));
    const match = el("select", "control-select");
    match.setAttribute("aria-label", "Filter by match status");
    [["all", "All match statuses"], ["accepted", "Accepted"], ["review", "Review"], ["unmatched", "Unmatched candidate"], ["not_in_sample", "Not in Wikipedia sample"]]
      .forEach(([value, label]) => match.append(option(value, label)));
    const sort = el("select", "control-select");
    sort.setAttribute("aria-label", "Sort results");
    [["title", "Sort: title"], ["year-asc", "Sort: year (oldest)"], ["year-desc", "Sort: year (newest)"], ["views-desc", "Sort: page views"]]
      .forEach(([value, label]) => sort.append(option(value, label)));
    const download = el("button", "control-button primary", "↓ Download CSV");
    download.type = "button";
    controls.append(search, decade, genre, match, sort, download);
    const resultLabel = el("p", "result-meta");
    const tableHolder = el("div");
    const pager = el("div", "table-pager");
    const pagerText = el("span");
    const buttons = el("div", "pager-buttons");
    const previous = el("button", "", "Previous");
    const next = el("button", "", "Next");
    previous.type = next.type = "button";
    buttons.append(previous, next);
    pager.append(pagerText, buttons);
    let page = 0;
    let filtered = [];
    const matchById = new Map(data.matches.map((item) => [item.wiki_row_id, item]));

    function filteredFilms() {
      const query = search.value.trim().toLocaleLowerCase();
      return data.films.filter((film) => {
        const title = String(film.title || "");
        const names = String(film.directors || "");
        const textMatch = !query || `${title} ${names} ${film.film_id || ""}`.toLocaleLowerCase().includes(query);
        const year = film.release_year;
        const decadeMatch = decade.value === "all" || (decade.value === "unknown"
          ? year === null : year !== null && String(Math.floor(year / 10) * 10) === decade.value);
        const genres = String(film.genres || "").split("|").map((value) => value.trim());
        const genreMatch = genre.value === "all" || genres.includes(genre.value);
        const state = recordMatchStatus(film, matchById);
        const statusMatch = match.value === "all" || state === match.value;
        return textMatch && decadeMatch && genreMatch && statusMatch;
      });
    }

    function sortedFilms() {
      const rows = filteredFilms();
      if (sort.value === "year-asc") rows.sort((a, b) => (a.release_year ?? Infinity) - (b.release_year ?? Infinity));
      else if (sort.value === "year-desc") rows.sort((a, b) => (b.release_year ?? -Infinity) - (a.release_year ?? -Infinity));
      else if (sort.value === "views-desc") rows.sort((a, b) => (b.total_pageviews ?? -Infinity) - (a.total_pageviews ?? -Infinity));
      else rows.sort((a, b) => String(a.title || "").localeCompare(String(b.title || ""), "en"));
      return rows;
    }

    function exportCsv() {
      const fields = ["film_id", "title", "release_year", "date_precision", "genres", "directors", "wiki_matched", "pageview_status", "total_pageviews"];
      const quote = (value) => `"${String(value ?? "").replace(/"/g, '""')}"`;
      const lines = [fields.map(quote).join(",")];
      filtered.forEach((film) => lines.push(fields.map((field) => quote(film[field])).join(",")));
      const blob = new Blob(["\ufeff", lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = el("a");
      link.href = url;
      link.download = "egyptian-cinema-filtered-films.csv";
      link.style.display = "none";
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    function draw() {
      filtered = sortedFilms();
      const pageSize = 25;
      const pagesCount = Math.max(1, Math.ceil(filtered.length / pageSize));
      page = Math.max(0, Math.min(page, pagesCount - 1));
      const visible = filtered.slice(page * pageSize, (page + 1) * pageSize);
      resultLabel.textContent = `${nf.format(filtered.length)} matching film records · ${nf.format(data.summary.films_without_year)} records have unknown year`;
      tableHolder.replaceChildren(makeTable(
        [
          { label: "Film", type: "auto" }, { label: "Year", numeric: true },
          { label: "Genre", type: "auto" }, { label: "Director(s)", type: "auto" },
          { label: "Match status", type: "status" }, { label: "Page views", numeric: true },
        ],
        visible.map((film) => [
          film.title || film.film_id, film.release_year === null ? "Not recorded" : String(film.release_year), film.genres,
          film.directors, recordMatchStatus(film, matchById),
          film.total_pageviews === null ? "Not recorded" : nf.format(film.total_pageviews),
        ]),
        "No films match these filters. Try clearing a filter or broadening the search."
      ));
      pagerText.textContent = `Page ${page + 1} of ${pagesCount}`;
      previous.disabled = page === 0;
      next.disabled = page >= pagesCount - 1;
    }
    [search, decade, genre, match, sort].forEach((control) => control.addEventListener(control === search ? "input" : "change", () => { page = 0; draw(); }));
    previous.addEventListener("click", () => { page -= 1; draw(); });
    next.addEventListener("click", () => { page += 1; draw(); });
    download.addEventListener("click", exportCsv);
    searchPanel.body.remove();
    searchPanel.card.append(controls, resultLabel, tableHolder, pager);
    draw();
    insight(target, `${nf.format(data.summary.films_without_genre)} films have no genre and ${nf.format(data.summary.films_without_year)} have no release year. Unknown years can be selected explicitly; no missing value is imputed.`);
  }

  function renderQuality(target, data) {
    const missing = panel(target, "Missing values by film column", "Blank cells in films.csv. Wikipedia and page-view columns are filled only for matched films, so their high share is expected.", 7);
    charts.horizontalBars(missing.body, data.missing_columns, {
      title: "Missing-value percentage by films.csv column", axis: "Missing (%)", dimension: "Column",
      label: (row) => row.column, value: (row) => row.percent, max: 100,
      format: (value) => `${Number(value).toFixed(0)}%`, color: COLORS[3], maxRows: 17, unit: "% missing",
    });
    const source = panel(target, "Wikipedia match coverage", `The list sample is ${data.summary.wiki_year_min}–${data.summary.wiki_year_max}; Wikidata contains many films outside that window.`, 5);
    compactBars(source.body, [
      { label: "Matched to Wikipedia", value: data.summary.wiki_matched },
      { label: "Wikidata only", value: data.summary.wikidata_only },
      { label: "Wikipedia only", value: data.summary.wikipedia_only },
    ], { colors: [COLORS[1], COLORS[0], COLORS[3], COLORS[2]], axis: "Film records" });
    const viewPanel = panel(target, "Page-view row status", "Computed from the saved final page_views.csv.", 5);
    compactBars(viewPanel.body, Object.entries(data.summary.view_status_counts).map(([label, value]) => ({ label, value })), {
      colors: [COLORS[1], COLORS[3], COLORS[0]], axis: "Page-view rows",
    });
    const notes = panel(target, "What this snapshot cannot resolve", "Limitations derived from the saved records.", 7);
    const ambiguous = data.summary.first_day_non_january;
    const example = data.summary.date_precision_example;
    const list = el("ul", "limitation-list");
    [
      `${countValue(data.summary.films_without_genre)} films (${percent(data.summary.films_without_genre, data.summary.films)}) have no recorded genre; genre charts exclude them.`,
      `${countValue(data.summary.films_without_year)} films have no known year; decade charts exclude them.`,
      `${countValue(ambiguous)} dates marked “day” fall on the first of a non-January month; the CSV has no month-precision flag, so none are relabelled.${example ? ` Example: ${example.title} (${example.date}).` : ""}`,
      `The ${data.summary.latest_decade}s are incomplete, and decade counts measure Wikidata coverage rather than total film production.`,
      `Cast links exist only for the matched ${data.summary.wiki_year_min}–${data.summary.wiki_year_max} sample; actors are not ranked.`,
    ].forEach((text) => list.append(el("li", "", text)));
    notes.body.replaceWith(list);
    const review = panel(target, "Title-match review", "Scores and reasons are read from title_match_review.csv.", 12);
    const reviewRows = data.matches.map((row) => [
      row.wiki_title, row.release_year === null ? "Not recorded" : String(row.release_year),
      row.best_wikidata_title, row.best_score === null ? "Not recorded" : Number(row.best_score).toFixed(1),
      row.runner_up_score === null ? "Not recorded" : Number(row.runner_up_score).toFixed(1),
      row.score_margin === null ? "Not recorded" : Number(row.score_margin).toFixed(1),
      row.match_status, row.decision_reason,
    ]);
    review.body.replaceWith(makeTable(
      [
        { label: "Wikipedia title", type: "auto" }, { label: "Year", numeric: true },
        { label: "Wikidata candidate", type: "auto" }, { label: "Best score", numeric: true },
        { label: "Runner-up score", numeric: true }, { label: "Score margin", numeric: true }, { label: "Status", type: "status" },
        { label: "Decision reason", type: "auto" },
      ],
      reviewRows,
      "No title-match review records are available."
    ));
    const validation = panel(target, "Checks recomputed from final CSVs", `${data.summary.validation_passed} of ${data.summary.validation_total} checks pass for this generated payload.`, 12);
    const checkList = el("div", "check-list");
    data.validation_checks.forEach((check) => {
      const item = el("article", "check-card");
      item.append(el("span", `check-icon${check.passed ? "" : " fail"}`, check.passed ? "✓" : "!"));
      const body = el("span");
      body.append(el("strong", "check-title", check.name), el("span", "check-detail", check.detail));
      item.append(body);
      checkList.append(item);
    });
    validation.body.replaceWith(checkList);
    insight(target, "These checks are recalculated from the four final CSVs when the dashboard data is built; they are not a substitute for the full project pipeline.");
  }

  function render(id, target, data) {
    target.replaceChildren();
    const renderers = {
      overview: renderOverview, directors: renderDirectors, genres: renderGenres,
      interest: renderInterest, explorer: renderExplorer, quality: renderQuality,
    };
    (renderers[id] || renderOverview)(target, data);
  }

  window.CinemaPages = { pages, pageTitles, render, renderKpis, nf };
})();
