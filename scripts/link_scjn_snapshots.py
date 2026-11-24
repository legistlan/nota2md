#!/usr/bin/env python3
"""Link every cached SCJN snapshot to the DOF note that published it, with the
ladder of named rules of `nota2md.snapshot_links`, and report what that
linked and what it did not. Offline: it reads the caches and nothing else.

For each of the five SCJN collections (``laws``, ``regulations``,
``guidelines``, ``treaties``, ``bylaws``, the names `scjn download` uses) it
reads the collection's index and, per instrument with snapshots, the snapshot
file names and dates out of the instrument's cached tarball; it reads the DOF
titles from the cached ``notas-archivo`` assets (only the days some snapshot
is dated on are kept in memory); and it runs `nota2md.snapshot_links
.link_instrument` per instrument. It writes, into ``--outdir``:

* ``<coleccion>.json.gz`` per collection: the link file
  (`nota2md.snapshot_links.write_links`), every snapshot listed, linked or
  not, each with its rule, reason, candidates and the note's title. With
  ``--install`` the files are also copied into
  ``<nota2md.cache.CACHE_DIR>/scjn-dof-links/``, where `legal_provisions`
  reads them (``leyes`` only).
* ``REPORT.md``: (a) one table with a row per collection and a total, a
  count and a percentage per reason; (b) per collection the 15 instruments
  with the most unlinked snapshots; (c) per collection a seeded sample of
  linked snapshots with the DOF title they were linked to, for a person to
  check by eye; (d) per collection a seeded sample of the snapshots of each
  reason they were not linked, with their candidates. Table (a) is also the
  last thing printed.

The report is the deliverable: a person reads it before the next rule is
planned, so a low number is a finding, not something to patch over here.

An instrument whose tarball is not cached is counted as ``not_cached`` and
skipped. A missing index or an empty titles cache ends the run with a
one-line message and exit status 2: nothing is downloaded.

Usage:

    python scripts/link_scjn_snapshots.py --outdir scripts/scjn/links
    python scripts/link_scjn_snapshots.py --collection laws --instrument lfca
"""

import argparse
import datetime as dt
import random
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT))

import dofjson.titulos as dof_titles  # noqa: E402
import scjn.cache as scjn_cache  # noqa: E402
import scjn.release as release  # noqa: E402
from nota2md import snapshot_links as sl  # noqa: E402
from nota2md.snapshot_links import REASONS, SnapshotLink  # noqa: E402

DEFAULT_OUTDIR = _ROOT / "scripts" / "scjn" / "links"

#: The internal collection name for each name a caller passes with
#: ``--collection`` (the names `scjn download` takes).
COLLECTION_BY_CLI_NAME = {cli: name for name, cli in scjn_cache.COLLECTION_CLI_NAMES.items()}

#: How many instruments the "most unlinked" lists show per collection.
TOP_UNLINKED = 15

#: Longest title or name a report cell shows; the full text is in the link file.
_CELL_LIMIT = 200


class MissingCache(Exception):
    """A cache this run cannot do without is not there; the message names the
    command that fills it."""


@dataclass
class CollectionResult:
    """The outcome of linking one collection."""

    coleccion: str
    #: key -> {"nombre": ..., "snapshots": [SnapshotLink, ...]}
    instrumentos: dict = field(default_factory=dict)
    #: keys of the instruments whose tarball is not cached (skipped)
    not_cached: list = field(default_factory=list)


# --- reading the caches ---------------------------------------------------


def read_index(coleccion: str, scjn_cache_dir) -> dict:
    """The collection's index, from the `scjn` cache."""
    reader = getattr(release, f"download_scjn_{coleccion}_index")
    try:
        return reader(cache_dir=scjn_cache_dir)
    except release.AssetNotCached as exc:
        raise MissingCache(
            f"the {coleccion!r} index is not cached ({exc}); run: scjn download --all"
        ) from exc


def read_snapshots(coleccion: str, key: str, scjn_cache_dir) -> list[dict] | None:
    """``[{"archivo", "fecha_publicacion"}, ...]`` oldest first for one
    instrument, or ``None`` when its tarball is not cached (or the SCJN
    serves no text for it). The Markdown bodies are decoded by the reader and
    dropped at once."""
    reader = getattr(release, f"download_scjn_{coleccion}_corpus")
    try:
        corpus = reader(key, cache_dir=scjn_cache_dir)
    except (release.AssetNotCached, release.SinTextoEnSCJN):
        return None
    return [
        {"archivo": s["archivo"], "fecha_publicacion": s["fecha_publicacion"]}
        for s in corpus["snapshots"]
    ]


def read_titles(dof_cache_dir, wanted_dates: set[str], log=lambda message: None) -> dict:
    """The DOF titles of the days in `wanted_dates`, as ``DD-MM-YYYY`` -> list
    of ``{"codNota", "titulo"}``, read straight out of the cached
    ``notas-<year>[-<month>].tgz`` assets. Offline (`dofjson`'s own streaming
    reader first asks GitHub which assets exist) and cheap in memory: a day no
    snapshot is dated on is never kept. A day absent from the result is a day
    with no titled note in the cache."""
    directory = Path(dof_cache_dir)
    assets = sorted(directory.glob("notas-*.tgz")) if directory.is_dir() else []
    if not assets:
        raise MissingCache(
            f"no notas-archivo asset is cached in {directory}; "
            "run: nota2md download gazette-metadata"
        )
    titles: dict[str, list[dict]] = {}
    for i, path in enumerate(assets, 1):
        for note in dof_titles.notas_de_tgz(path.read_bytes()):
            fecha = note.get("fecha")
            if fecha in wanted_dates and note.get("titulo"):
                titles.setdefault(fecha, []).append(
                    {"codNota": note["codNota"], "titulo": note["titulo"]}
                )
        if i % 20 == 0 or i == len(assets):
            log(f"  titles: {i}/{len(assets)} assets read")
    return titles


# --- the core: in-memory in, in-memory out --------------------------------


def link_collection(
    coleccion: str, index: dict, snapshots_by_key: dict, titles_by_date: dict,
    keys: list[str] | None = None,
) -> CollectionResult:
    """Run the ladder over one collection.

    `index` is the collection's index (``{"instrumentos": {key: {"nombre",
    "snapshots", ...}}}``), `snapshots_by_key` maps an instrument's key to its
    snapshot list (``None`` when its tarball is not cached) and
    `titles_by_date` the DOF titles by ``DD-MM-YYYY``. Only instruments the
    index gives snapshots are linked; `keys`, if given, narrows the run to
    those instruments. An instrument whose snapshot list is ``None`` (or
    absent) goes to `not_cached`."""
    result = CollectionResult(coleccion)
    for key, entry in sorted(index["instrumentos"].items(), key=lambda kv: _sort_key(kv[0])):
        if keys is not None and key not in keys:
            continue
        if not entry.get("snapshots"):
            continue
        snapshots = snapshots_by_key.get(key)
        if snapshots is None:
            result.not_cached.append(key)
            continue
        result.instrumentos[key] = {
            "nombre": entry["nombre"],
            "snapshots": sl.link_instrument(entry["nombre"], snapshots, titles_by_date),
        }
    return result


def _sort_key(key: str):
    """Digit keys (an `id_ordenamiento`) numerically, slugs as text; a stable
    order for every file and table written."""
    return (0, int(key), "") if key.isdigit() else (1, 0, key)


def reason_counts(result: CollectionResult) -> dict[str, int]:
    """How many of the collection's snapshots have each reason."""
    counts = dict.fromkeys(REASONS, 0)
    for entry in result.instrumentos.values():
        for link in entry["snapshots"]:
            counts[link.reason] += 1
    return counts


def snapshot_total(result: CollectionResult) -> int:
    return sum(len(entry["snapshots"]) for entry in result.instrumentos.values())


# --- the report -------------------------------------------------------------


def _cell(text, limit=_CELL_LIMIT) -> str:
    """`text` as one Markdown table cell: no pipes, no line breaks, and not
    longer than `limit` characters."""
    text = " ".join(str(text if text is not None else "").replace("|", "\\|").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _count(n: int, total: int) -> str:
    return f"{n} ({100 * n / total:.1f}%)" if total else f"{n} (-)"


def summary_table(results: dict[str, CollectionResult]) -> str:
    """Table (a): a row per collection and a total row, with the number of
    instruments, of snapshots, and each reason as a count and the percentage
    of that collection's snapshots. `not_cached` counts instruments skipped
    for lack of their tarball (they have no snapshots in the table)."""
    header = ["collection", "instruments", "snapshots", *REASONS, "not_cached"]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    total_counts = dict.fromkeys(REASONS, 0)
    total_instruments = total_snapshots = total_not_cached = 0
    for coleccion, result in results.items():
        counts = reason_counts(result)
        snapshots = snapshot_total(result)
        lines.append("| " + " | ".join([
            coleccion, str(len(result.instrumentos)), str(snapshots),
            *(_count(counts[r], snapshots) for r in REASONS),
            str(len(result.not_cached)),
        ]) + " |")
        total_instruments += len(result.instrumentos)
        total_snapshots += snapshots
        total_not_cached += len(result.not_cached)
        for r in REASONS:
            total_counts[r] += counts[r]
    lines.append("| " + " | ".join([
        "**total**", str(total_instruments), str(total_snapshots),
        *(_count(total_counts[r], total_snapshots) for r in REASONS),
        str(total_not_cached),
    ]) + " |")
    return "\n".join(lines)


def _unlinked(entry) -> list[SnapshotLink]:
    return [s for s in entry["snapshots"] if s.codNota is None]


def top_unlinked_table(result: CollectionResult, n: int = TOP_UNLINKED) -> str:
    """Table (b): the `n` instruments of the collection with the most
    unlinked snapshots, with their unlinked counts per reason."""
    reasons = [r for r in REASONS if r != sl.REASON_LINKED]
    ranked = sorted(
        ((key, entry) for key, entry in result.instrumentos.items() if _unlinked(entry)),
        key=lambda kv: (-len(_unlinked(kv[1])), _sort_key(kv[0])),
    )[:n]
    header = ["instrument", "nombre", "snapshots", "unlinked", *reasons]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for key, entry in ranked:
        per_reason = [sum(1 for s in entry["snapshots"] if s.reason == r) for r in reasons]
        lines.append("| " + " | ".join([
            _cell(key), _cell(entry["nombre"]), str(len(entry["snapshots"])),
            str(len(_unlinked(entry))), *map(str, per_reason),
        ]) + " |")
    if not ranked:
        lines.append("| (none) |" + " |" * (len(header) - 1))
    return "\n".join(lines)


def _sample(items: list, n: int, seed, label: str) -> list:
    """`n` of `items` (all of them when there are fewer), chosen with a
    generator seeded by `seed` and `label` only: the same inputs, the same
    sample, whatever else the run did."""
    items = list(items)
    if len(items) <= n:
        return items
    rng = random.Random(f"{seed}:{label}")
    return [items[i] for i in sorted(rng.sample(range(len(items)), n))]


def _all_snapshots(result: CollectionResult):
    """Every ``(key, nombre, SnapshotLink)`` of the collection, in key order."""
    for key, entry in result.instrumentos.items():
        for link in entry["snapshots"]:
            yield key, entry["nombre"], link


def linked_sample_table(result: CollectionResult, n: int, seed) -> str:
    """Table (c): a seeded sample of linked snapshots with the DOF title they
    were linked to, for a person to check by eye."""
    linked = [t for t in _all_snapshots(result) if t[2].codNota is not None]
    chosen = _sample(linked, n, seed, f"{result.coleccion}:linked")
    lines = ["| instrument | nombre | archivo | codNota | DOF title |", "|---|---|---|---|---|"]
    for key, nombre, link in chosen:
        lines.append("| " + " | ".join([
            _cell(key), _cell(nombre), _cell(link.archivo), str(link.codNota), _cell(link.titulo),
        ]) + " |")
    if not chosen:
        lines.append("| (none) | | | | |")
    return "\n".join(lines)


def unlinked_sample_table(
    result: CollectionResult, reason: str, titles_by_date: dict, n: int, seed
) -> str:
    """Table (d) for one reason: a seeded sample of the snapshots that were
    not linked for it, with their candidate `codNota` values and titles."""
    rows = [t for t in _all_snapshots(result) if t[2].reason == reason]
    chosen = _sample(rows, n, seed, f"{result.coleccion}:{reason}")
    lines = ["| instrument | nombre | archivo | candidates |", "|---|---|---|---|"]
    for key, nombre, link in chosen:
        by_cod = {int(r["codNota"]): r["titulo"] for r in titles_by_date.get(link.fecha_publicacion, [])}
        candidates = "; ".join(f"{c}: {by_cod.get(c, '?')}" for c in link.candidates) or "-"
        lines.append("| " + " | ".join([
            _cell(key), _cell(nombre), _cell(link.archivo), _cell(candidates, 600),
        ]) + " |")
    if not chosen:
        lines.append("| (none) | | | |")
    return "\n".join(lines)


def build_report(
    results: dict[str, CollectionResult], titles_by_date: dict, *, sample: int, seed, generado: str
) -> str:
    """The whole REPORT.md: the four parts, in order."""
    out = [
        "# SCJN snapshot to DOF note links",
        "",
        f"Generated {generado}. Rules: {', '.join(sl.rule_names())}. "
        f"Sample size {sample}, seed {seed}.",
        "",
        "Every snapshot has exactly one reason: "
        + ", ".join(f"`{r}`" for r in REASONS) + ".",
        "",
        "## (a) Summary",
        "",
        summary_table(results),
        "",
        "`not_cached` counts instruments whose tarball is not in the cache "
        "(skipped, not in the snapshot counts).",
    ]
    for coleccion, result in results.items():
        out += ["", f"## {coleccion}", "", f"### (b) Instruments with the most unlinked snapshots", "",
                top_unlinked_table(result), "",
                f"### (c) {sample} linked snapshots, to check by eye", "",
                linked_sample_table(result, sample, seed)]
        for reason in REASONS:
            if reason == sl.REASON_LINKED:
                continue
            out += ["", f"### (d) {sample} snapshots with reason `{reason}`", "",
                    unlinked_sample_table(result, reason, titles_by_date, sample, seed)]
    return "\n".join(out) + "\n"


# --- the command line -------------------------------------------------------


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Link every cached SCJN snapshot to the DOF note that published it "
        "(rule ladder of nota2md.snapshot_links) and write the link files and REPORT.md. "
        "Offline: reads the scjn and dofjson caches only."
    )
    parser.add_argument("--outdir", type=Path, default=DEFAULT_OUTDIR,
                        help="where <collection>.json.gz and REPORT.md are written "
                        "(default: scripts/scjn/links)")
    parser.add_argument("--collection", action="append", choices=sorted(COLLECTION_BY_CLI_NAME),
                        help="collection to link; repeatable (default: all five)")
    parser.add_argument("--instrument", action="append", metavar="KEY",
                        help="narrow the run to this instrument (a slug for laws, an "
                        "id_ordenamiento otherwise); repeatable")
    parser.add_argument("--sample", type=int, default=40,
                        help="size of each sample in the report (default: 40)")
    parser.add_argument("--seed", type=int, default=0,
                        help="seed of the report's samples (default: 0)")
    parser.add_argument("--install", action="store_true",
                        help="also copy the link files into the nota2md link store "
                        "(<nota2md cache>/scjn-dof-links/), where legal_provisions reads them")
    parser.add_argument("--scjn-cache-dir", type=Path, default=None,
                        help="the scjn cache (default: scjn.cache.CACHE_DIR)")
    parser.add_argument("--dof-cache-dir", type=Path, default=None,
                        help="the dofjson notas-archivo cache (default: dofjson.titulos.CACHE_DIR)")
    return parser.parse_args(argv)


def run(args, log=lambda message: print(message, file=sys.stderr)) -> tuple[dict, dict, str]:
    """Read the caches, link, write the files and the report; returns
    ``(results, titles_by_date, summary_table)``. Raises `MissingCache`."""
    names = [COLLECTION_BY_CLI_NAME[c] for c in (args.collection or COLLECTION_BY_CLI_NAME)]
    # Keep the five collections in their canonical order whatever the flags' order.
    names = [c for c in sl.COLLECTIONS if c in names]
    scjn_dir = args.scjn_cache_dir
    dof_dir = args.dof_cache_dir if args.dof_cache_dir is not None else dof_titles.CACHE_DIR

    indexes = {c: read_index(c, scjn_dir) for c in names}
    snapshots: dict[str, dict] = {}
    for c in names:
        log(f"reading the snapshots of {c}")
        snapshots[c] = {}
        for key, entry in indexes[c]["instrumentos"].items():
            if args.instrument and key not in args.instrument:
                continue
            if entry.get("snapshots"):
                snapshots[c][key] = read_snapshots(c, key, scjn_dir)

    wanted = {
        s["fecha_publicacion"]
        for per_key in snapshots.values()
        for lst in per_key.values() if lst
        for s in lst
    }
    log(f"reading the DOF titles of {len(wanted)} days")
    titles = read_titles(dof_dir, wanted, log)
    if not titles and wanted:
        raise MissingCache(
            f"the notas-archivo cache in {dof_dir} holds no title for any snapshot date; "
            "run: nota2md download gazette-metadata"
        )

    results = {
        c: link_collection(c, indexes[c], snapshots[c], titles, keys=args.instrument)
        for c in names
    }
    generado = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    args.outdir.mkdir(parents=True, exist_ok=True)
    for c, result in results.items():
        written = sl.write_links(args.outdir, c, result.instrumentos, generado)
        log(f"wrote {written}")
        if args.install:
            store = sl.links_directory()
            store.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(written, store / written.name)
            log(f"installed {store / written.name}")
    report = build_report(results, titles, sample=args.sample, seed=args.seed, generado=generado)
    (args.outdir / "REPORT.md").write_text(report, encoding="utf-8")
    log(f"wrote {args.outdir / 'REPORT.md'}")
    return results, titles, summary_table(results)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.install and args.instrument:
        print("--install writes whole link files: do not combine it with --instrument",
              file=sys.stderr)
        return 2
    try:
        _, _, table = run(args)
    except MissingCache as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
