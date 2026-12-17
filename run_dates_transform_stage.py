"""Role 5 stage: dates, reshaping, aggregation and the six figures (offline)."""
import logging

import yaml

from src.figures import build_figures
from src.raw_snapshot import setup_logging
from src.transform import build_tables


def run_stage(config_path: str = "config.yaml") -> None:
    with open(config_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    setup_logging(cfg["paths"]["log_file"])
    logging.info("Starting the dates and transformation stage.")
    tables = build_tables(cfg)
    pending = build_figures(cfg, tables)
    logging.info("Dates and transformation stage completed.")
    print(f"Films: {len(tables['films_dated'])} | invalid dates: {len(tables['invalid_dates'])}")
    print(f"Figures made: {6 - len(pending)}/6" + (f" | pending: {', '.join(pending)}" if pending else ""))


if __name__ == "__main__":
    run_stage()
