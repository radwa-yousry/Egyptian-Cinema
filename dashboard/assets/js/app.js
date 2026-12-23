(function () {
  "use strict";

  const data = window.CINEMA_DATA;
  const pages = window.CinemaPages.pages;
  const titles = window.CinemaPages.pageTitles;
  const labels = {
    overview: "The collection",
    directors: "Directors",
    genres: "Genres",
    interest: "Public interest",
    explorer: "Film explorer",
    quality: "Data quality",
  };
  const heading = document.getElementById("page-heading");
  const kpis = document.getElementById("kpi-grid");
  const panels = document.getElementById("page-panels");
  const navLinks = [...document.querySelectorAll(".rail-nav a[data-page]")];
  const previous = document.getElementById("prev-page");
  const next = document.getElementById("next-page");
  const nf = new Intl.NumberFormat("en-US");

  if (!data || !data.summary) {
    heading.textContent = "Dashboard data is missing. Run the data builder first.";
    return;
  }

  document.getElementById("chip-films").textContent = `${nf.format(data.summary.films)} FILMS`;
  document.getElementById("chip-years").textContent = `${data.summary.year_min}–${data.summary.year_max}`;

  function currentPage() {
    const wanted = location.hash.replace(/^#/, "");
    return pages.includes(wanted) ? wanted : "overview";
  }

  function draw() {
    const page = currentPage();
    const pageIndex = pages.indexOf(page);
    heading.replaceChildren();
    const intro = document.createElement("div");
    const eyebrow = document.createElement("p");
    eyebrow.className = "eyebrow";
    eyebrow.textContent = titles[page][0];
    const title = document.createElement("h1");
    title.textContent = labels[page];
    const question = document.createElement("p");
    question.textContent = titles[page][1];
    intro.append(eyebrow, title, question);
    const meta = document.createElement("div");
    meta.className = "heading-meta";
    const tag = document.createElement("span");
    tag.className = "heading-tag";
    const strong = document.createElement("strong");
    strong.textContent = "OFFLINE";
    tag.append(strong, document.createTextNode(" / SNAPSHOT"));
    const coverage = document.createElement("span");
    coverage.className = "heading-tag";
    coverage.textContent = `${data.summary.year_min}–${data.summary.year_max} RECORDS`;
    meta.append(tag, coverage);
    heading.append(intro, meta);

    navLinks.forEach((link) => {
      if (link.dataset.page === page) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    const previousPage = pages[(pageIndex + pages.length - 1) % pages.length];
    const nextPage = pages[(pageIndex + 1) % pages.length];
    previous.href = `#${previousPage}`;
    previous.querySelector("span").textContent = `← ${labels[previousPage]}`;
    next.href = `#${nextPage}`;
    next.querySelector("span").textContent = `${labels[nextPage]} →`;
    document.getElementById("pager-count").textContent = `${String(pageIndex + 1).padStart(2, "0")} / ${String(pages.length).padStart(2, "0")}`;

    window.CinemaPages.renderKpis(page, data, kpis);
    window.CinemaPages.render(page, panels, data);
    document.title = `${labels[page]} — Egyptian Cinema Data Atlas`;
    window.scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }

  window.addEventListener("hashchange", draw);
  window.addEventListener("keydown", (event) => {
    const target = event.target;
    if (target && (target.closest("input, textarea, select, [contenteditable='true']"))) return;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const page = currentPage();
    const index = pages.indexOf(page);
    if (event.key === "ArrowRight") {
      event.preventDefault();
      location.hash = pages[(index + 1) % pages.length];
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      location.hash = pages[(index + pages.length - 1) % pages.length];
    }
  });
  // Charts are drawn at panel width: redraw when the width changes, but never
  // while a search box or filter is in use.
  let lastWidth = window.innerWidth;
  let resizeTimer;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if (window.innerWidth === lastWidth || document.activeElement?.closest("input, select")) return;
      lastWidth = window.innerWidth;
      if (currentPage() !== "explorer") window.CinemaPages.render(currentPage(), panels, data);
    }, 200);
  });
  draw();
})();
