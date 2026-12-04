#!/usr/bin/env python3
"""Link every cached SCJN snapshot to the DOF note that published it, with the
ladder of named rules of `nota2md.snapshot_links`, and report what that
linked and what it did not. It reads the caches; the one thing it fetches
from the network is the full text of some DOF notes (see below), and
``--no-fetch`` keeps it entirely offline.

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
  reason they were not linked, with their candidates; (e) every link made by
  rule 2, `unique_same_day_decree_text`, and by rule 3, `unique_same_day_text`
  (with a column saying whether the linked note's title opens with DECRETO or
  LEY), and (f) every snapshot left with `several_decree_texts_cite_it` or
  `several_texts_cite_it`, since all are few and a person must read them all;
  two lines of how many days needed note texts and how many are complete; and, per
  collection, (g) every outcome counted before and from 02-01-1973, the first day the
  DOF has digital text (a snapshot dated earlier that no title names ends
  `before_digital_text`, and nothing is fetched for its day). Table (a) is also the
  last thing printed.

Rules 2 and 3 need the full text of notes, in two tiers fetched in this order
(for the ``--text-collection``s, default ``laws`` only), the ladder running
again after each. Tier (a), for rule 2: the DECRETO and LEY notes of every day
on which a snapshot has `no_title_names_it` after rule 1. Tier (b), for rule 3:
every note of every day on which a snapshot has `no_title_names_it` or
`no_decree_text_cites_it` after rule 2. Notes are fetched with
`nota2md.builder.get_document` (SIDOF, the DOF website as fallback) and cached
under ``<outdir>/notes/``: ``<codNota>.md`` holds its Markdown and
``<codNota>.empty`` records "fetched, no digital text", so nothing is fetched
twice and a rerun fetches only what is missing. A failed fetch is counted and
not cached, and leaves its day without complete texts (the rule then does not
apply to it). ``--decree-texts-only`` fetches tier (a) only and reads tier (b)
from the cache; ``--max-fetch-seconds N`` stops fetching cleanly after N seconds
(one budget for both tiers) and links with what is complete; ``--no-fetch`` uses
only the cache. A day's notes are the titled notes of the ``notas-archivo``
titles.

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
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
# Running this file puts `scripts/` first on `sys.path`, and the crawl
# workspace `scripts/scjn/` (where --outdir defaults) then shadows the real
# `scjn` package as a namespace package. Take `scripts/` off the path.
_SCRIPTS = Path(__file__).resolve().parent
sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != _SCRIPTS]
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


#: Where, under ``--outdir``, the fetched note texts are cached.
NOTES_DIRNAME = "notes"

#: How often (in notes) the text fetching reports its progress on stderr.
PROGRESS_EVERY = 100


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


# --- the notes' texts (rule 2) ---------------------------------------------


@dataclass
class TextStats:
    """What fetching the texts of the days rule 2 needs came to."""

    needed_days: int = 0
    complete_days: int = 0
    #: notes of the needed days, however they were obtained
    notes: int = 0
    fetched: int = 0
    cached: int = 0
    #: notes (fetched or cached) with no digital text
    no_text: int = 0
    failed: int = 0
    #: fetching stopped because ``--max-fetch-seconds`` ran out
    stopped: bool = False

    @property
    def pending_days(self) -> int:
        return self.needed_days - self.complete_days


def _day_key(day: str) -> dt.date:
    return dt.datetime.strptime(day, "%d-%m-%Y").date()


def needed_days(results: dict[str, CollectionResult], text_collections: list[str],
                reasons: tuple[str, ...]) -> list[str]:
    """The days (``DD-MM-YYYY``, oldest first) on which a snapshot of one of
    `text_collections` has one of `reasons`: the days whose notes' texts a text
    rule could still use. A day before `DIGITAL_TEXT_START` is never one: the DOF
    has no digital text then, and nothing is fetched for it."""
    days = set()
    for coleccion in text_collections:
        result = results.get(coleccion)
        if result is None:
            continue
        for _, _, link in _all_snapshots(result):
            if link.reason in reasons and _day_key(link.fecha_publicacion) >= sl.DIGITAL_TEXT_START:
                days.add(link.fecha_publicacion)
    return sorted(days, key=_day_key)


def read_cached_text(notes_dir: Path, cod_nota: int) -> tuple[bool, str | None]:
    """``(True, markdown)`` for a cached note, ``(True, None)`` for one cached
    as "fetched, no digital text", ``(False, None)`` for one not cached."""
    text_file = notes_dir / f"{cod_nota}.md"
    if text_file.is_file():
        return True, text_file.read_text(encoding="utf-8")
    if (notes_dir / f"{cod_nota}.empty").is_file():
        return True, None
    return False, None


def write_cached_text(notes_dir: Path, cod_nota: int, text: str | None) -> None:
    """Cache a fetched note: its Markdown, or an empty marker file when it has
    no digital text. Lands through a partial file renamed into place."""
    notes_dir.mkdir(parents=True, exist_ok=True)
    destination = notes_dir / (f"{cod_nota}.md" if text else f"{cod_nota}.empty")
    partial = destination.with_name(destination.name + ".parcial")
    partial.write_text(text or "", encoding="utf-8")
    partial.replace(destination)


def _tier_summary(stats: TextStats) -> str:
    return (f"{stats.complete_days}/{stats.needed_days} days complete, {stats.fetched} fetched, "
            f"{stats.cached} cached, {stats.no_text} with no digital text, {stats.failed} failed")


def default_fetcher(cod_nota: int, fecha: dt.date) -> str | None:
    """A note's Markdown through `nota2md.builder.get_document` (SIDOF, the DOF
    website as fallback; the network), ``None`` when it has no digital text.

    "No digital text" is a `cadenaContenido` that is absent, ``None`` or empty.
    The absent case is measured, not hypothetical: SIDOF has a record for the
    very large "Resolución Miscelánea Fiscal" notes (codNota 5466840, 5583033,
    5583035) that carries `existeDoc`/`existePdf` and no `cadenaContenido` key at
    all, and `get_document` returns it untouched. Such a note is a successful
    fetch with nothing to cite, so `load_texts` caches it with the "no digital
    text" marker; a real failure (an HTTP error, a timeout, a note neither
    source has) still raises and is still a failed, uncached fetch. This is a
    review fix (fix-2) found after the fact: do not turn it back into
    ``["cadenaContenido"]``, which raised `KeyError` on every run for those notes."""
    from nota2md.builder import get_document

    return get_document(cod_nota, fecha=fecha).get("cadenaContenido") or None


def load_texts(
    days: list[str], titles_by_date: dict, notes_dir: Path, fetcher, *, fetch: bool = True,
    clock=time.monotonic, max_seconds: float | None = None, log=lambda message: None,
    select=None, start: float | None = None,
) -> tuple[dict[int, str | None], TextStats]:
    """The texts of the notes of `days`, as ``codNota -> markdown or None``
    (``None``: no digital text), and what it took. `select(record)` narrows
    which notes of a day are wanted (all of them by default; the DECRETO and
    LEY notes for rule 2); a day is complete when every wanted note has a
    result. `start` is the `clock()` reading `max_seconds` counts from (now by
    default), so two calls can share one budget.

    Each note is read from the `notes_dir` cache or, unless `fetch` is false,
    fetched with ``fetcher(codNota, date)`` and cached. A fetch that raises is
    counted in `failed`, not cached, and the note is absent from the result: its
    day is not complete. Once `max_seconds` of `clock()` have passed since the
    start, nothing more is fetched (cached notes are still read) and
    `stats.stopped` says so. `stats.complete_days` counts the days whose every
    note has a result."""
    stats = TextStats(needed_days=len(days))
    texts: dict[int, str | None] = {}
    start = clock() if start is None else start
    processed = 0
    for day in days:
        fecha = _day_key(day)
        complete = True
        wanted = sorted({int(r["codNota"]) for r in titles_by_date.get(day, [])
                         if select is None or select(r)})
        for cod_nota in wanted:
            stats.notes += 1
            found, text = read_cached_text(notes_dir, cod_nota)
            if found:
                stats.cached += 1
            elif not fetch or stats.stopped:
                complete = False
                continue
            elif max_seconds is not None and clock() - start >= max_seconds:
                stats.stopped = True
                complete = False
                continue
            else:
                try:
                    text = fetcher(cod_nota, fecha)
                except Exception as exc:  # a failed fetch is counted, never fatal
                    stats.failed += 1
                    complete = False
                    log(f"  fetch failed for codNota {cod_nota} ({day}): {exc}")
                    processed += 1
                    continue
                text = text if text and text.strip() else None
                write_cached_text(notes_dir, cod_nota, text)
                stats.fetched += 1
            texts[cod_nota] = text
            if text is None:
                stats.no_text += 1
            processed += 1
            if processed % PROGRESS_EVERY == 0:
                log(f"  texts: {processed} notes ({stats.fetched} fetched, {stats.cached} "
                    f"cached, {stats.failed} failed), days {stats.complete_days}/{stats.needed_days} complete")
        if complete:
            stats.complete_days += 1
    return texts, stats


def add_texts(titles_by_date: dict, days: list[str], texts: dict[int, str | None]) -> dict:
    """`titles_by_date` with the ``"texto"`` key added, on the records of
    `days`, to every note whose text is in `texts`. A note with no result keeps
    no ``"texto"`` key, which is how rule 2 knows the day's texts are not all
    at hand. The input is not modified."""
    augmented = dict(titles_by_date)
    for day in days:
        augmented[day] = [
            dict(r, texto=texts[int(r["codNota"])]) if int(r["codNota"]) in texts else dict(r)
            for r in titles_by_date.get(day, [])
        ]
    return augmented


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


def date_split_table(result: CollectionResult) -> str:
    """Every outcome of the collection (linked by each rule, each reason it was
    not linked) counted in two columns, before `DIGITAL_TEXT_START` and from it,
    with totals."""
    before = Counter()
    since = Counter()
    for _, _, link in _all_snapshots(result):
        outcome = f"linked by `{link.rule}`" if link.codNota is not None else f"`{link.reason}`"
        side = before if _day_key(link.fecha_publicacion) < sl.DIGITAL_TEXT_START else since
        side[outcome] += 1
    rules = [r for r in sl.rule_names() if r != "before_digital_text"]
    outcomes = [f"linked by `{r}`" for r in rules] + [f"`{r}`" for r in REASONS if r != sl.REASON_LINKED]
    start = sl.DIGITAL_TEXT_START.strftime("%d-%m-%Y")
    lines = [f"| outcome | before {start} | from {start} |", "|---|---|---|"]
    for outcome in outcomes:
        lines.append(f"| {outcome} | {before.get(outcome, 0)} | {since.get(outcome, 0)} |")
    lines.append(f"| **total** | {sum(before.values())} | {sum(since.values())} |")
    return "\n".join(lines)


def _stats_line(label: str, stats: TextStats) -> str:
    line = (f"{label}: {stats.needed_days} days needed them, {stats.complete_days} "
            f"are complete ({stats.pending_days} pending); {stats.notes} notes in those days, "
            f"{stats.fetched} fetched, {stats.cached} read from the cache, {stats.no_text} "
            f"with no digital text, {stats.failed} fetches failed.")
    if stats.stopped:
        line += " Fetching stopped at --max-fetch-seconds."
    return line


def _title_class(titulo) -> str:
    return "yes" if titulo and sl.opens_with_decreto_or_ley(titulo) else "no"


def text_links_table(results: dict[str, CollectionResult], rule: str) -> str:
    """Part (e): every link made by `rule` (rule 2 or rule 3), in every
    collection. The rule 3 table has a column saying whether the linked note's
    title opens with DECRETO or LEY: rule 3 may link a note that is not a decree
    and a person should read those first."""
    extra = rule == sl.RULE_UNIQUE_SAME_DAY_TEXT
    header = ["collection", "instrument", "nombre", "archivo", "codNota", "DOF title"]
    if extra:
        header.append("title opens with DECRETO or LEY")
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    n = 0
    for coleccion, result in results.items():
        for key, nombre, link in _all_snapshots(result):
            if link.rule == rule:
                n += 1
                row = [coleccion, _cell(key), _cell(nombre), _cell(link.archivo),
                       str(link.codNota), _cell(link.titulo)]
                if extra:
                    row.append(_title_class(link.titulo))
                lines.append("| " + " | ".join(row) + " |")
    if not n:
        lines.append("| (none) |" + " |" * (len(header) - 1))
    return "\n".join(lines)


def several_texts_table(results: dict[str, CollectionResult], titles_by_date: dict,
                        reason: str = sl.REASON_SEVERAL_TEXTS_CITE_IT) -> str:
    """Part (f): every snapshot left with `reason` (`several_decree_texts_cite_it`
    or `several_texts_cite_it`), with each candidate's `codNota` and title."""
    lines = ["| collection | instrument | nombre | archivo | candidates |", "|---|---|---|---|---|"]
    n = 0
    for coleccion, result in results.items():
        for key, nombre, link in _all_snapshots(result):
            if link.reason != reason:
                continue
            n += 1
            by_cod = {int(r["codNota"]): r["titulo"]
                      for r in titles_by_date.get(link.fecha_publicacion, [])}
            candidates = "; ".join(f"{c}: {by_cod.get(c, '?')}" for c in link.candidates)
            lines.append("| " + " | ".join([
                coleccion, _cell(key), _cell(nombre), _cell(link.archivo), _cell(candidates, 1200),
            ]) + " |")
    if not n:
        lines.append("| (none) | | | | |")
    return "\n".join(lines)


#: The reasons part (f) lists in full, which part (d) therefore does not sample.
_LISTED_IN_FULL = (sl.REASON_SEVERAL_DECREE_TEXTS_CITE_IT, sl.REASON_SEVERAL_TEXTS_CITE_IT)


def build_report(
    results: dict[str, CollectionResult], titles_by_date: dict, *, sample: int, seed,
    generado: str, text_stats: dict[str, TextStats] | None = None,
) -> str:
    """The whole REPORT.md: the summary, the lists of the text rules and the
    per-collection parts, in order. `text_stats` maps ``"decree"`` (tier a,
    the DECRETO and LEY notes of rule 2) and ``"all"`` (tier b, every note of
    the day, rule 3) to what fetching their texts came to."""
    text_stats = text_stats or {}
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
        "",
        _stats_line("Note texts, tier (a), DECRETO and LEY notes (rule 2)",
                    text_stats.get("decree", TextStats())),
        "",
        _stats_line("Note texts, tier (b), every note of the day (rule 3)",
                    text_stats.get("all", TextStats())),
        "",
        "## (e) Every link made by the text rules",
        "",
        "### (e1) `unique_same_day_decree_text` (rule 2)",
        "",
        text_links_table(results, sl.RULE_UNIQUE_SAME_DAY_DECREE_TEXT),
        "",
        "### (e2) `unique_same_day_text` (rule 3)",
        "",
        text_links_table(results, sl.RULE_UNIQUE_SAME_DAY_TEXT),
        "",
        "## (f) Every snapshot with several citing texts",
        "",
        "### (f1) `several_decree_texts_cite_it`",
        "",
        several_texts_table(results, titles_by_date, sl.REASON_SEVERAL_DECREE_TEXTS_CITE_IT),
        "",
        "### (f2) `several_texts_cite_it`",
        "",
        several_texts_table(results, titles_by_date, sl.REASON_SEVERAL_TEXTS_CITE_IT),
    ]
    for coleccion, result in results.items():
        out += ["", f"## {coleccion}", "", f"### (b) Instruments with the most unlinked snapshots", "",
                top_unlinked_table(result), "",
                f"### (g) Outcomes before and from {sl.DIGITAL_TEXT_START.strftime('%d-%m-%Y')}", "",
                "The DOF has no digital text before that date (measured on `existeHtml`: two stray "
                "notes before it, 86.9% of the notes of 1973, complete from 1999), so no rule that "
                "reads text can apply to the earlier snapshots: they end `before_digital_text` "
                "unless a title names the instrument.", "",
                date_split_table(result), "",
                f"### (c) {sample} linked snapshots, to check by eye", "",
                linked_sample_table(result, sample, seed)]
        for reason in REASONS:
            if reason == sl.REASON_LINKED or reason in _LISTED_IN_FULL:
                continue  # linked: part (c); several texts: all listed in part (f)
            out += ["", f"### (d) {sample} snapshots with reason `{reason}`", "",
                    unlinked_sample_table(result, reason, titles_by_date, sample, seed)]
    return "\n".join(out) + "\n"


# --- the command line -------------------------------------------------------


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Link every cached SCJN snapshot to the DOF note that published it "
        "(rule ladder of nota2md.snapshot_links) and write the link files and REPORT.md. "
        "Reads the scjn and dofjson caches; fetches the texts of some DOF notes "
        "(rules 2 and 3) unless --no-fetch."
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
    parser.add_argument("--text-collection", action="append",
                        choices=sorted(COLLECTION_BY_CLI_NAME),
                        help="collection whose snapshots may need the full text of a day's notes "
                        "(rules 2 and 3); repeatable (default: laws only)")
    parser.add_argument("--no-fetch", action="store_true",
                        help="never fetch a note text: use only <outdir>/notes/, no network at all")
    parser.add_argument("--decree-texts-only", action="store_true",
                        help="fetch only the texts of the DECRETO and LEY notes (rule 2, tier a); "
                        "the texts of every note of a day (rule 3, tier b) are read from "
                        "<outdir>/notes/ but not fetched")
    parser.add_argument("--max-fetch-seconds", type=float, default=None, metavar="N",
                        help="stop fetching note texts after N seconds and link with what is "
                        "complete (rerun to continue: fetched texts are cached)")
    parser.add_argument("--scjn-cache-dir", type=Path, default=None,
                        help="the scjn cache (default: scjn.cache.CACHE_DIR)")
    parser.add_argument("--dof-cache-dir", type=Path, default=None,
                        help="the dofjson notas-archivo cache (default: dofjson.titulos.CACHE_DIR)")
    return parser.parse_args(argv)


def run(
    args, log=lambda message: print(message, file=sys.stderr), fetcher=None, clock=time.monotonic
) -> tuple[dict, dict, str]:
    """Read the caches, link, fetch the texts rule 2 needs, link again, write
    the files and the report; returns ``(results, titles_by_date,
    summary_table)``. `fetcher` (``fetcher(codNota, date) -> markdown or None``)
    defaults to `default_fetcher`, the network; `clock` times
    ``--max-fetch-seconds``. Raises `MissingCache`."""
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

    def link_all(titles_by_date):
        return {
            c: link_collection(c, indexes[c], snapshots[c], titles_by_date, keys=args.instrument)
            for c in names
        }

    # First pass: no texts on the records, so rules 2 and 3 apply nowhere and
    # the result is rule 1's. It says which days need their notes' texts.
    results = link_all(titles)
    text_names = [COLLECTION_BY_CLI_NAME[c] for c in (args.text_collection or ["laws"])]
    notes_dir = args.outdir / NOTES_DIRNAME
    fetch_one = fetcher or default_fetcher
    start = clock()
    stats_by_tier = {}

    def keep_text_collections(new):
        # Only the text collections get the texts: a collection nobody asked
        # texts for keeps its earlier answer, even on a day whose texts are at
        # hand because another collection needed them.
        return {c: new[c] if c in text_names else results[c] for c in names}

    # Tier (a), the cheap one, first so a bounded run finishes it: the DECRETO
    # and LEY notes of every day on which a snapshot no title names, for rule 2.
    days_a = needed_days(results, text_names, (sl.REASON_NO_TITLE_NAMES_IT,))
    texts_a: dict = {}
    if days_a:
        log(f"rule 2 needs the DECRETO and LEY notes of {len(days_a)} days")
        texts_a, stats_by_tier["decree"] = load_texts(
            days_a, titles, notes_dir, fetch_one, fetch=not args.no_fetch, clock=clock,
            max_seconds=args.max_fetch_seconds, log=log, start=start,
            select=lambda r: sl.opens_with_decreto_or_ley(r["titulo"]),
        )
        log(f"  tier (a): {_tier_summary(stats_by_tier['decree'])}")
        titles_a = add_texts(titles, days_a, texts_a)
        results = keep_text_collections(link_all(titles_a))
    # Tier (b): every note of every day on which a snapshot is still unlinked
    # for lack of a title or a DECRETO/LEY text that names it, for rule 3.
    # --decree-texts-only reads the cache for it and fetches nothing.
    days_b = needed_days(results, text_names,
                         (sl.REASON_NO_TITLE_NAMES_IT, sl.REASON_NO_DECREE_TEXT_CITES_IT))
    if days_b:
        log(f"rule 3 needs every note of {len(days_b)} days")
        texts_b, stats_by_tier["all"] = load_texts(
            days_b, titles, notes_dir, fetch_one,
            fetch=not (args.no_fetch or args.decree_texts_only), clock=clock,
            max_seconds=args.max_fetch_seconds, log=log, start=start,
        )
        log(f"  tier (b): {_tier_summary(stats_by_tier['all'])}")
        titles = add_texts(add_texts(titles, days_a, texts_a), days_b, texts_b)
        results = keep_text_collections(link_all(titles))
    elif days_a:
        titles = add_texts(titles, days_a, texts_a)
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
    report = build_report(results, titles, sample=args.sample, seed=args.seed,
                          generado=generado, text_stats=stats_by_tier)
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
