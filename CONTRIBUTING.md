# Contributing

This repository builds the catalogue site for NUH research datasets. The datasets themselves (LinkML schemas, data dictionaries, HDR UK Gateway metadata) live in their own repositories; change a dataset there, not here.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) for dependency management

Install dev dependencies:

```bash
uv sync --group dev
```

---

## How the catalogue is built

`datasets.yaml` lists the dataset repositories. When MkDocs builds the site, the hook in `hooks/catalogue.py` reads each repository's latest release from GitHub:

- the LinkML schema, for the title, description, coverage annotations (`geographic_coverage`, `temporal_coverage_start`/`end`, `population_size`, `publishing_frequency`, `access_request_type`, `access_status`, `data_custodian`), the tables (`tree_root` classes) and the coding systems (schema prefixes)
- `gateway/gateway.yaml` and `gateway/metadata.yaml`, if present, for the HDR UK Gateway link and DOI

It renders these into `docs/index.md` where the `<!-- catalogue -->` marker is. If a value is missing from the catalogue, add the annotation to the dataset's schema and release it.

The docs site rebuilds on every push to `main` and once a day, so new dataset releases show up within a day. To pick one up straight away, run the **Deploy docs** workflow manually.

To pin a dataset to a particular version instead of its latest release, set `ref` on its entry in `datasets.yaml`.

---

## Adding a dataset

1. Make sure the dataset's repository has at least one release.
2. Add it to `datasets.yaml`:
    ```yaml
      - repo: health-informatics-uon/nuh-data-<name>
        schema: schemas/<name>.yaml
    ```
3. Check the site locally with `uv run mkdocs serve`, then open a PR.

---

## CI

| Check      | Command                    | Fails on                                                   |
| ---------- | -------------------------- | ---------------------------------------------------------- |
| Docs build | `mkdocs build --strict`    | Build warnings, or a dataset in `datasets.yaml` unreadable |
| PR title   | conventional-commit format | PR title not in conventional-commit format                 |
