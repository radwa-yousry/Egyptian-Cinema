# Egyptian Cinema Dashboard

Open `index.html` directly in a modern browser. It works offline from `file://`; it has no server, framework, CDN or build step.

## Pages

| Page | Question |
| --- | --- |
| Overview | How big is the record, and how did it grow? |
| Directors | Who made the most films, and when? |
| Genres | What kinds of films does the record hold? |
| Public interest | Which films do people still read about? |
| Film explorer | Find a film. |
| Data quality | What can this data say, and what can it not? |

Use the left icon rail, the previous/next controls or `#overview`, `#directors`, `#genres`, `#interest`, `#explorer` and `#quality` URL fragments to move between pages. Left and right arrow keys also navigate when focus is not in a text field or select.

## Data

The final CSVs in `../data/final/` are the only source of truth. No CSV copies are kept in this directory. The offline-compatible `data/dashboard_data.js` and downloadable `data/dashboard_data.json` are generated from those CSVs:

```bash
python data/build_dashboard_data.py
```

Run the command from this directory using Python 3.12 with pandas available, or from the repository root with:

```bash
python dashboard/data/build_dashboard_data.py
```

The dashboard uses vanilla JavaScript and project-specific SVG charts. Data values are inserted as text, missing values remain missing, and all charts include descriptive labels and exact-value tooltips.
