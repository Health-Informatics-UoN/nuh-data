"""MkDocs hook that builds the dataset catalogue from each dataset repo's LinkML schema.

Reads datasets.yaml, fetches each dataset's schema (plus its HDR UK Gateway settings, if
any) at the repo's latest release, and replaces the catalogue marker in a page with an
overview table and one section per dataset. The full data dictionary for each dataset
stays on that dataset's own site; this page links out to it.

Fails the build if a dataset can't be read, so a partial catalogue is never published.
"""

from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from mkdocs.exceptions import PluginError

MARKER = "<!-- catalogue -->"
DATASETS_FILE = "datasets.yaml"

GITHUB = "https://github.com"
RAW = "https://raw.githubusercontent.com"
GATEWAY = "https://healthdatagateway.org/en/dataset"
DOI = "https://doi.org"


@dataclass
class Dataset:
    key: str
    repo: str
    ref: str
    schema_path: str
    schema_url: str
    docs_url: str
    schema: dict[str, Any]
    gateway: dict[str, Any]
    gateway_metadata: dict[str, Any]

    @property
    def annotations(self) -> dict[str, Any]:
        return self.schema.get("annotations") or {}

    @property
    def title(self) -> str:
        return self.schema.get("title") or self.schema.get("name") or self.key

    @property
    def tables(self) -> dict[str, Any]:
        """The dataset's tables: its tree_root classes (or every class, if none is marked)."""
        classes = self.schema.get("classes") or {}
        roots = {n: c for n, c in classes.items() if (c or {}).get("tree_root")}
        return roots or classes

    @property
    def field_count(self) -> int:
        return sum(
            len((c or {}).get("slots") or []) + len((c or {}).get("attributes") or {})
            for c in self.tables.values()
        )

    @property
    def code_systems(self) -> list[str]:
        """Prefixes for external coding systems (e.g. SNOMED, ICD, dmd) the schema uses."""
        skip = {"linkml", self.schema.get("default_prefix"), self.schema.get("name")}
        return [p for p in self.schema.get("prefixes") or {} if p not in skip]

    @property
    def gateway_url(self) -> str | None:
        dataset_id = self.gateway.get("dataset_id")
        return f"{GATEWAY}/{dataset_id}" if dataset_id else None

    @property
    def doi(self) -> str | None:
        return (self.gateway_metadata.get("summary") or {}).get("doiName")


# --- fetching -------------------------------------------------------------------------


def _get(url: str, *, optional: bool = False) -> str | None:
    request = urllib.request.Request(url, headers={"User-Agent": "nuh-data-catalogue"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read().decode()
    except urllib.error.HTTPError as e:
        if optional and e.code == 404:
            return None
        raise PluginError(f"catalogue: GET {url} failed: {e}") from e
    except urllib.error.URLError as e:
        raise PluginError(f"catalogue: GET {url} failed: {e.reason}") from e


def _latest_release(repo: str) -> str:
    """Tag of the repo's latest release, read from where /releases/latest redirects to.

    Uses the github.com redirect rather than the REST API so no token or rate limit applies.
    """
    url = f"{GITHUB}/{repo}/releases/latest"
    request = urllib.request.Request(url, headers={"User-Agent": "nuh-data-catalogue"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            final = response.geturl()
    except urllib.error.URLError as e:
        raise PluginError(f"catalogue: GET {url} failed: {e}") from e
    if "/releases/tag/" not in final:
        raise PluginError(
            f"catalogue: {repo} has no releases; publish one or set `ref` in {DATASETS_FILE}"
        )
    return urllib.parse.unquote(final.rsplit("/releases/tag/", 1)[1])


def _load_yaml(text: str | None) -> dict[str, Any]:
    return (yaml.safe_load(text) or {}) if text else {}


def _load_dataset(entry: dict[str, Any]) -> Dataset:
    try:
        repo, schema_path = entry["repo"], entry["schema"]
    except KeyError as e:
        raise PluginError(f"catalogue: {DATASETS_FILE} entry {entry!r} is missing {e}") from e

    ref = entry.get("ref") or _latest_release(repo)
    base = f"{RAW}/{repo}/{ref}"
    schema_url = f"{base}/{schema_path}"
    owner, name = repo.split("/", 1)

    return Dataset(
        key=name,
        repo=repo,
        ref=ref,
        schema_path=schema_path,
        schema_url=schema_url,
        docs_url=entry.get("docs") or f"https://{owner.lower()}.github.io/{name}/",
        schema=_load_yaml(_get(schema_url)),
        gateway=_load_yaml(_get(f"{base}/gateway/gateway.yaml", optional=True)),
        gateway_metadata=_load_yaml(_get(f"{base}/gateway/metadata.yaml", optional=True)),
    )


def _load_datasets(config_dir: Path) -> list[Dataset]:
    entries = _load_yaml((config_dir / DATASETS_FILE).read_text()).get("datasets") or []
    return [_load_dataset(entry) for entry in entries]


# --- rendering ------------------------------------------------------------------------


def _cell(value: Any) -> str:
    return " ".join(str(value).split()).replace("|", "\\|")


def _month(value: Any) -> str:
    try:
        return date.fromisoformat(str(value)).strftime("%b %Y")
    except ValueError:
        return str(value)


def _period(ds: Dataset) -> str | None:
    start = ds.annotations.get("temporal_coverage_start")
    end = ds.annotations.get("temporal_coverage_end")
    if start and end:
        return f"{_month(start)} – {_month(end)}"
    if start:
        return f"{_month(start)} onwards"
    if end:
        return f"Up to {_month(end)}"
    return None


def _population(ds: Dataset) -> str | None:
    size = ds.annotations.get("population_size")
    try:
        return f"{int(size):,} people"
    except (TypeError, ValueError):
        return str(size) if size else None


def _access(ds: Dataset) -> str | None:
    kind = ds.annotations.get("access_request_type")
    status = ds.annotations.get("access_status")
    if kind and status:
        return f"{kind} ({status.lower()})"
    return kind or status


def _overview(datasets: list[Dataset]) -> str:
    lines = [
        "| Dataset | Time period | Population | Updated | Version |",
        "|---|---|---|---|---|",
    ]
    for ds in datasets:
        lines.append(
            "| "
            + " | ".join(
                _cell(v)
                for v in (
                    f"[{ds.title}](#{ds.key})",
                    _period(ds) or "—",
                    _population(ds) or "—",
                    ds.annotations.get("publishing_frequency") or "—",
                    ds.ref,
                )
            )
            + " |"
        )
    return "\n".join(lines)


def _section(ds: Dataset) -> str:
    tables = ds.tables
    rows = [
        ("Coverage", ds.annotations.get("geographic_coverage")),
        ("Time period", _period(ds)),
        ("Population", _population(ds)),
        ("Updated", ds.annotations.get("publishing_frequency")),
        (
            "Tables" if len(tables) != 1 else "Table",
            ", ".join(f"`{t}`" for t in tables) + f" ({ds.field_count} fields)",
        ),
        ("Code systems", ", ".join(ds.code_systems)),
        ("Data custodian", ds.annotations.get("data_custodian")),
        ("Access", _access(ds)),
        ("Version", f"[{ds.ref}]({GITHUB}/{ds.repo}/releases/tag/{ds.ref})"),
        ("DOI", f"[{ds.doi}]({DOI}/{ds.doi})" if ds.doi else None),
    ]

    links = [f"[Data dictionary]({ds.docs_url}){{ .md-button .md-button--primary }}"]
    if ds.gateway_url:
        links.append(f"[HDR UK Gateway]({ds.gateway_url}){{ .md-button }}")
    links.append(f"[GitHub]({GITHUB}/{ds.repo}){{ .md-button }}")
    links.append(
        f"[LinkML schema]({GITHUB}/{ds.repo}/blob/{ds.ref}/{ds.schema_path}){{ .md-button }}"
    )

    description = " ".join(str(ds.schema.get("description") or "").split())
    return "\n\n".join(
        [
            f"### {ds.title} {{ #{ds.key} }}",
            description,
            "| | |\n|---|---|\n"
            + "\n".join(f"| **{k}** | {_cell(v)} |" for k, v in rows if v),
            " ".join(links),
        ]
    )


def render(datasets: list[Dataset]) -> str:
    return "\n\n".join([_overview(datasets), *(_section(ds) for ds in datasets)])


# --- mkdocs hooks ---------------------------------------------------------------------


def on_page_markdown(markdown: str, page, config, files) -> str:
    if MARKER not in markdown:
        return markdown
    datasets = _load_datasets(Path(config.config_file_path).parent)
    return markdown.replace(MARKER, render(datasets))


def on_serve(server, config, builder):
    server.watch(str(Path(config.config_file_path).parent / DATASETS_FILE))
    return server
