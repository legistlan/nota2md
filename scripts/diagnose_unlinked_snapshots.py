#!/usr/bin/env python3
"""Say, snapshot by snapshot, why the three rules of `nota2md.snapshot_links`
left an SCJN snapshot unlinked, with approximate matching as evidence, and
write a document a person can work through by hand.

It links nothing and changes no rule. For every snapshot of the link file
(``<outdir>/<coleccion>.json.gz``, written by `scripts/link_scjn_snapshots.py`)
whose reason is one of ``--reason`` (default `no_text_cites_it`: no note of the
day contains the instrument's `nombre` word for word, and `before_digital_text`:
the snapshot is dated before 02-01-1973, when the DOF has no digital text, so
only titles can be examined), it looks for the
instrument's name *approximately* in the titles and in the texts of the day's
notes, to find out whether the law was renamed, is cited by a nickname or an
acronym, or is called by other words. Offline: it reads the link file, the
note texts cached by `link_scjn_snapshots.py` under ``<outdir>/notes/`` and the
DOF titles of the ``notas-archivo`` cache, and has no way to fetch anything.

Per snapshot it gathers the evidence (how many notes of the day, how many with
no digital text or not cached; the best approximate match of the name in the
titles and in the texts, with its score, the phrase as it reads in the note and
the note's title; the acronym of the name and the notes that contain it; how
many notes reach each score band) and decides one cause, in this order:
`before_digital_text` (from the reason), `day_without_digital_text`, `near_match`, `acronym_only`, `partial_match`,
`no_match`. It writes, into ``--outdir``:

* ``FOLLOWUP.md``: counts by cause and by instrument; the name variants found
  per instrument (the candidate historical names a person confirms); the
  options to link these snapshots, each with the number of snapshots it could
  reach, computed from this run, and its risk; and, per instrument, a table of
  every snapshot with its best candidates.
* ``followup.csv``: one row per snapshot. ``verified_codNota`` and ``comment``
  are the person's: on a rerun they are carried over by (``coleccion``,
  ``instrumento``, ``archivo``) and never overwritten, and a row whose snapshot
  is linked now is kept at the end, marked ``no_longer_unlinked``.

No option is implemented. Each would be a rule of its own, and the choice is a
person's.

Usage:

    python scripts/diagnose_unlinked_snapshots.py --outdir scripts/scjn/links
    python scripts/diagnose_unlinked_snapshots.py --instrument lgamvlv --instrument lfisan
"""

import argparse
import csv
import datetime as dt
import gzip
import importlib.util
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
# Running this file puts `scripts/` first on `sys.path`, and the crawl workspace
# `scripts/scjn/` then shadows the real `scjn` package as a namespace package
# (the same incident `link_scjn_snapshots.py` documents). Take `scripts/` off.
_SCRIPTS = Path(__file__).resolve().parent
sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != _SCRIPTS]
sys.path.insert(0, str(_ROOT))

from nota2md import snapshot_links as sl  # noqa: E402
from nota2md.snapshot_links import normalize_title  # noqa: E402


def _load_link_script():
    """`scripts/link_scjn_snapshots.py` imported by path (the scripts are not a
    package): its `read_titles` and `read_cached_text` are reused, not copied,
    so the cache layout has one definition. The plainest of the two choices the
    fix allowed (the other was moving the readers into the package)."""
    spec = importlib.util.spec_from_file_location(
        "link_scjn_snapshots", _SCRIPTS / "link_scjn_snapshots.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


linker = _load_link_script()

DEFAULT_OUTDIR = linker.DEFAULT_OUTDIR

#: The reasons diagnosed when `--reason` is not given.
DEFAULT_REASONS = (sl.REASON_NO_TEXT_CITES_IT, sl.REASON_BEFORE_DIGITAL_TEXT)

#: The causes, in the order they are decided. `before_digital_text` comes from
#: the snapshot's own reason (the DOF has no digital text before
#: `sl.DIGITAL_TEXT_START`, 02-01-1973): title evidence only, as for
#: `day_without_digital_text`, which stays for a day from 1973 on whose notes all
#: lack text.
CAUSE_BEFORE_DIGITAL_TEXT = "before_digital_text"
CAUSE_DAY_WITHOUT_TEXT = "day_without_digital_text"
CAUSE_NEAR_MATCH = "near_match"
CAUSE_ACRONYM_ONLY = "acronym_only"
CAUSE_PARTIAL_MATCH = "partial_match"
CAUSE_NO_MATCH = "no_match"
CAUSES = (CAUSE_BEFORE_DIGITAL_TEXT, CAUSE_DAY_WITHOUT_TEXT, CAUSE_NEAR_MATCH, CAUSE_ACRONYM_ONLY,
          CAUSE_PARTIAL_MATCH, CAUSE_NO_MATCH)
#: Marks a kept row of followup.csv whose snapshot is linked now.
CAUSE_NO_LONGER_UNLINKED = "no_longer_unlinked"

#: From 0.85 up, a best match is a renamed law or a wording variant. Measured
#: on the 332 `no_text_cites_it` snapshots of `leyes` with token-level
#: `SequenceMatcher`: the renamed `lgimh` ("...Igualdad entre Mujeres y Hombres"
#: against "...Igualdad Sustantiva...") scores 0.9 and `lgamvlv` ("...Vida Libre
#: de Violencia" against "...Violencias") 0.923, and the one-or-two-words-apart
#: variants (`ltfccg`, `lcmopfih`, `lfgfaga`, ...) 0.8-0.96. Overall 40
#: snapshots reached 0.9, 17 more 0.8-0.9.
NEAR_MATCH = 0.85
#: Below 0.6 there is nothing: the false match measured, `lapp` (Ley de
#: Asociaciones Público Privadas) against "la ley de asociaciones religiosas",
#: scores 0.6, and short names (`lmin`, `lfd`, `lih`) score 0.6-0.75 against "la
#: ley de" / "la ley federal de", so 0.6 to 0.85 is a partial match that needs a
#: person (an older, shorter or different name), never a match.
PARTIAL_MATCH = 0.6
#: A phrase matched at this score or more is a candidate name variant.
VARIANT_MIN = 0.8
#: The band edges counted per day (a note alone at a high score is a very
#: different case from five).
BAND_HIGH = 0.9

#: Words that carry no weight in a name.
STOPWORDS = frozenset("de del la las los el y e en para que al a con por o u se su sus lo "
                      "un una sobre".split())
#: Skipped when building an acronym (`sobre` is kept: ISAN, ISR).
ACRONYM_SKIP = frozenset("de del la las los el y e en para que al a con por o u un una lo".split())
#: The generic head of a name, stripped before the acronym is built.
HEAD_WORDS = frozenset("ley codigo reglamento constitucion decreto estatuto federal general "
                       "organica reglamentaria".split())
#: The head words a variant phrase is widened to start at.
VARIANT_HEADS = ("ley", "codigo", "reglamento", "constitucion", "estatuto")
#: The shortest acronym worth looking for.
MIN_ACRONYM = 3

#: Work bounds per note, so one 10 MB Miscelánea note cannot stall the run: only
#: the first characters of a text are read, and only the first anchor positions
#: of a name are windowed.
MAX_TEXT_CHARS = 3_000_000
MAX_ANCHORS = 40
#: Windows of the name's length +- this many tokens, shifted +- this many.
WINDOW_SLACK = 2
#: How far below the best score a window of the name's own length may be and
#: still be the span reported (see `best_window`).
SPAN_TIE = 0.05
#: Candidates kept per snapshot, by text score.
TOP_TEXT_CANDIDATES = 3


# --- the pure core: names, windows, scores ----------------------------------


def name_tokens(nombre: str) -> list[str]:
    """The instrument's name as `normalize_title` tokens."""
    return normalize_title(nombre).split()


def content_words(tokens: list[str]) -> list[str]:
    """The distinct words of a name that carry weight, in order."""
    seen = []
    for t in tokens:
        if t not in STOPWORDS and t not in seen:
            seen.append(t)
    return seen


def acronym_of(nombre: str) -> str | None:
    """The acronym built from the initials of the name's words after its
    generic head, or ``None`` when it would have fewer than `MIN_ACRONYM`
    letters. ``Ley Federal del Impuesto sobre Automóviles Nuevos`` is ``isan``,
    ``Ley del Impuesto al Valor Agregado`` is ``iva``."""
    tokens = name_tokens(nombre)
    while tokens and tokens[0] in HEAD_WORDS:
        tokens = tokens[1:]
    acronym = "".join(t[0] for t in tokens if t not in ACRONYM_SKIP)
    return acronym if len(acronym) >= MIN_ACRONYM else None


def index_tokens(tokens: list[str]) -> dict[str, list[int]]:
    """``token -> positions`` of a note, built once and shared by every
    instrument looked for on its day."""
    index: dict[str, list[int]] = {}
    for position, token in enumerate(tokens):
        index.setdefault(token, []).append(position)
    return index


def best_window(name: list[str], tokens: list[str], index: dict[str, list[int]]):
    """The best approximate match of the name `name` (tokens) inside the note
    `tokens`, as ``(score, start, end)``, or ``None``.

    The note is skipped when it holds fewer than half of the name's content
    words. Otherwise windows of the name's length +- `WINDOW_SLACK` tokens, shifted
    by as much, are anchored at the occurrences (the first `MAX_ANCHORS`) of the
    rarest content word of the name present in the note, and each is scored
    `SequenceMatcher(None, name, window, autojunk=False).ratio()`. An exact
    citation scores 1.0.

    The score is the best over all windows. The reported span is the best
    window of exactly the name's length when it scores within `SPAN_TIE` of
    that best: a window that drops the last word of a renamed name ("...libre de
    violencia" against "...violencias") can outscore the full phrase by a hair,
    and the phrase a person reads should be the one the note says."""
    content = content_words(name)
    if not content:
        return None
    present = [w for w in content if w in index]
    if not present or len(present) < math.ceil(len(content) / 2):
        return None
    anchor = min(present, key=lambda w: (len(index[w]), -len(w), w))
    offset = name.index(anchor)
    n = len(name)
    best = None
    best_full = None
    seen = set()
    for position in index[anchor][:MAX_ANCHORS]:
        for length in range(max(1, n - WINDOW_SLACK), n + WINDOW_SLACK + 1):
            for shift in range(-WINDOW_SLACK, WINDOW_SLACK + 1):
                start = position - offset + shift
                if start < 0 or (start, length) in seen:
                    continue
                seen.add((start, length))
                window = tokens[start:start + length]
                if not window:
                    continue
                score = SequenceMatcher(None, name, window, autojunk=False).ratio()
                # Equal scores: prefer the window aligned with the name's first and
                # last word ("ley ... violencia" over "la ley ... de").
                key = (round(score, 9), (window[0] == name[0]) + (window[-1] == name[-1]))
                if best is None or key > best[3]:
                    best = (score, start, start + len(window), key)
                    if score >= 0.999:
                        return best[:3]
                if len(window) == n and (best_full is None or key > best_full[3]):
                    best_full = (score, start, start + len(window), key)
    if best is None:
        return None
    if best_full is not None and best_full[0] >= best[0] - SPAN_TIE:
        return (best[0], best_full[1], best_full[2])
    return best[:3]


def widen_phrase(tokens: list[str], start: int, end: int) -> str:
    """The matched phrase as a candidate name: it starts at its head word
    (`VARIANT_HEADS`). A window that began before the head word is trimmed to it;
    one that began after it, within two tokens, is widened back to it."""
    window = tokens[start:end]
    heads = [i for i, t in enumerate(window) if t in VARIANT_HEADS]
    if heads:
        return " ".join(window[heads[0]:])
    for back in (1, 2):
        if start - back >= 0 and tokens[start - back] in VARIANT_HEADS:
            return " ".join(tokens[start - back:end])
    return " ".join(window)


@dataclass
class Candidate:
    """A note that approximately names the instrument."""

    codNota: int
    titulo: str
    score: float
    phrase: str
    #: "title" or "text"
    source: str


@dataclass
class PreparedNote:
    """A note of the day, tokenized once for every instrument looked for on
    its day. `texto` absent from the record means "not in the cache" (`in_cache`
    false); ``None`` or empty means the note has no digital text."""

    codNota: int
    titulo: str
    title_tokens: list[str]
    title_index: dict[str, list[int]]
    in_cache: bool
    text_tokens: list[str] | None = None
    text_index: dict[str, list[int]] | None = None
    text_words: frozenset = frozenset()

    @property
    def has_text(self) -> bool:
        return self.text_tokens is not None


def prepare_day(records: list[dict]) -> list[PreparedNote]:
    """The day's ``{"codNota", "titulo", "texto"?}`` records, tokenized."""
    notes = []
    for record in records:
        title_tokens = normalize_title(record["titulo"]).split()
        note = PreparedNote(
            codNota=int(record["codNota"]), titulo=record["titulo"],
            title_tokens=title_tokens, title_index=index_tokens(title_tokens),
            in_cache="texto" in record,
        )
        text = record.get("texto")
        if text:
            tokens = normalize_title(text[:MAX_TEXT_CHARS]).split()
            note.text_tokens = tokens
            note.text_index = index_tokens(tokens)
            note.text_words = frozenset(tokens)
        notes.append(note)
    return notes


@dataclass
class Diagnosis:
    """The evidence about one snapshot and the cause decided from it."""

    notes_in_day: int = 0
    notes_without_text: int = 0
    notes_not_in_cache: int = 0
    best_title: Candidate | None = None
    text_candidates: list[Candidate] = field(default_factory=list)
    acronym: str | None = None
    acronym_notes: list[int] = field(default_factory=list)
    #: notes whose best score (title or text) reaches BAND_HIGH, and VARIANT_MIN
    #: without reaching it
    notes_high: int = 0
    notes_mid: int = 0
    cause: str = CAUSE_NO_MATCH

    @property
    def best(self) -> Candidate | None:
        """The best candidate of all, title or text (a text on a tie)."""
        candidates = ([self.best_title] if self.best_title else []) + self.text_candidates
        return max(candidates, key=lambda c: (c.score, c.source == "text"), default=None)

    @property
    def best_score(self) -> float:
        return self.best.score if self.best else 0.0


def diagnose_snapshot(nombre: str, day, reason: str | None = None) -> Diagnosis:
    """The diagnosis of one snapshot of the instrument `nombre`; `day` is the
    list of the day's ``{"codNota", "titulo", "texto"?}`` records, or what
    `prepare_day` returned for them. `reason` is the snapshot's reason in the
    link file: `before_digital_text` makes that the cause (the evidence is still
    gathered, titles only in practice since no text is fetched for those days)."""
    notes = day if day and isinstance(day[0], PreparedNote) else prepare_day(day)
    name = name_tokens(nombre)
    acronym = acronym_of(nombre)
    diagnosis = Diagnosis(
        notes_in_day=len(notes),
        notes_without_text=sum(1 for n in notes if n.in_cache and not n.has_text),
        notes_not_in_cache=sum(1 for n in notes if not n.in_cache),
        acronym=acronym,
    )
    text_candidates = []
    per_note_best: dict[int, float] = {}
    for note in notes:
        title_match = best_window(name, note.title_tokens, note.title_index)
        text_match = (best_window(name, note.text_tokens, note.text_index)
                      if note.has_text else None)
        if title_match is not None:
            candidate = Candidate(note.codNota, note.titulo, title_match[0],
                                  widen_phrase(note.title_tokens, title_match[1], title_match[2]),
                                  "title")
            if diagnosis.best_title is None or candidate.score > diagnosis.best_title.score:
                diagnosis.best_title = candidate
            per_note_best[note.codNota] = max(per_note_best.get(note.codNota, 0.0), candidate.score)
        if text_match is not None:
            text_candidates.append(Candidate(
                note.codNota, note.titulo, text_match[0],
                widen_phrase(note.text_tokens, text_match[1], text_match[2]), "text"))
            per_note_best[note.codNota] = max(per_note_best.get(note.codNota, 0.0), text_match[0])
        if acronym and (acronym in note.title_index or acronym in note.text_words):
            diagnosis.acronym_notes.append(note.codNota)
    # Top candidates by text score, distinct notes (a note has one text match).
    text_candidates.sort(key=lambda c: (-c.score, c.codNota))
    diagnosis.text_candidates = text_candidates[:TOP_TEXT_CANDIDATES]
    diagnosis.notes_high = sum(1 for s in per_note_best.values() if s >= BAND_HIGH)
    diagnosis.notes_mid = sum(1 for s in per_note_best.values() if VARIANT_MIN <= s < BAND_HIGH)
    diagnosis.cause = (CAUSE_BEFORE_DIGITAL_TEXT if reason == sl.REASON_BEFORE_DIGITAL_TEXT
                       else decide_cause(diagnosis))
    return diagnosis


def decide_cause(diagnosis: Diagnosis) -> str:
    """The one cause, in this order: `day_without_digital_text` (no note of the
    day has text; title evidence only), `near_match` (best score >= NEAR_MATCH),
    `acronym_only` (below it and the acronym is found), `partial_match`
    (PARTIAL_MATCH up to NEAR_MATCH: needs a person), `no_match`."""
    has_text = diagnosis.notes_in_day - diagnosis.notes_without_text - diagnosis.notes_not_in_cache
    if has_text <= 0:
        return CAUSE_DAY_WITHOUT_TEXT
    if diagnosis.best_score >= NEAR_MATCH:
        return CAUSE_NEAR_MATCH
    if diagnosis.acronym_notes:
        return CAUSE_ACRONYM_ONLY
    if diagnosis.best_score >= PARTIAL_MATCH:
        return CAUSE_PARTIAL_MATCH
    return CAUSE_NO_MATCH


# --- the unit of work: one unlinked snapshot --------------------------------


@dataclass
class Item:
    """One unlinked snapshot, with its diagnosis."""

    coleccion: str
    instrumento: str
    nombre: str
    archivo: str
    fecha: str
    reason: str
    diagnosis: Diagnosis


def diagnose_all(targets: list[dict], titles_by_date: dict, notes_dir: Path,
                 log=lambda message: None) -> list[Item]:
    """Diagnose every target (``{"coleccion", "instrumento", "nombre", "archivo",
    "fecha", "reason"}``), day by day so each day's notes are tokenized once.
    The texts come from the `notes_dir` cache `link_scjn_snapshots.py` fills."""
    by_day: dict[str, list[dict]] = {}
    for target in targets:
        by_day.setdefault(target["fecha"], []).append(target)
    items = []
    for done, (day, group) in enumerate(sorted(by_day.items(), key=lambda kv: _day_key(kv[0])), 1):
        records = []
        for record in titles_by_date.get(day, []):
            found, text = linker.read_cached_text(notes_dir, int(record["codNota"]))
            records.append(dict(record, texto=text) if found else dict(record))
        prepared = prepare_day(records)
        for target in group:
            items.append(Item(
                target["coleccion"], target["instrumento"], target["nombre"], target["archivo"],
                day, target["reason"], diagnose_snapshot(target["nombre"], prepared, target["reason"])))
        if done % 25 == 0 or done == len(by_day):
            log(f"  diagnosed {len(items)} snapshots, {done}/{len(by_day)} days")
    items.sort(key=lambda i: (sl.COLLECTIONS.index(i.coleccion), _key_order(i.instrumento),
                              _day_key(i.fecha), i.archivo))
    return items


def _day_key(day: str) -> dt.date:
    return dt.datetime.strptime(day, "%d-%m-%Y").date()


def _key_order(key: str):
    return (0, int(key), "") if key.isdigit() else (1, 0, key)


# --- name variants and the options -------------------------------------------


def name_variants(items: list[Item]) -> dict[str, Counter]:
    """Per instrument, the phrases matched at VARIANT_MIN or more, counted in
    snapshots (each snapshot contributes its best phrase once): the candidate
    historical names a person confirms. An exact citation is not a variant, and
    neither is a phrase made only of a generic head ("ley de", measured on the short
    names `lmin`, `lfd`, `lih`)."""
    variants: dict[str, Counter] = {}
    for item in items:
        best = item.diagnosis.best
        if best is None or best.score < VARIANT_MIN or best.score >= 0.999:
            continue
        if all(t in STOPWORDS or t in HEAD_WORDS for t in best.phrase.split()):
            continue   # "ley de", "ley federal de": a generic head names no law
        variants.setdefault((item.coleccion, item.instrumento), Counter())[best.phrase] += 1
    return variants


@dataclass
class Reach:
    """How many snapshots each option could reach, computed from this run."""

    a: int
    b: int
    c: int
    d: int
    total: int


def option_reach(items: list[Item]) -> Reach:
    """A: snapshots whose instrument has a variant (`name_variants`) plus the
    `acronym_only` ones; B: `near_match` with exactly one note at BAND_HIGH or
    more; C: `before_digital_text` and `day_without_digital_text` (no digital text
    to read); D: `no_match`."""
    with_variants = set(name_variants(items))
    a = sum(1 for i in items if (i.coleccion, i.instrumento) in with_variants
            or i.diagnosis.cause == CAUSE_ACRONYM_ONLY)
    b = sum(1 for i in items if i.diagnosis.cause == CAUSE_NEAR_MATCH and i.diagnosis.notes_high == 1)
    c = sum(1 for i in items if i.diagnosis.cause in (CAUSE_BEFORE_DIGITAL_TEXT, CAUSE_DAY_WITHOUT_TEXT))
    d = sum(1 for i in items if i.diagnosis.cause == CAUSE_NO_MATCH)
    return Reach(a, b, c, d, len(items))


# --- the documents -------------------------------------------------------------


def _cell(text, limit=160) -> str:
    text = " ".join(str(text if text is not None else "").replace("|", "\\|").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _candidate(c: Candidate | None) -> str:
    return "-" if c is None else f"{c.codNota} ({c.score:.2f}) “{c.phrase}” — {c.titulo}"


def cause_tables(items: list[Item]) -> str:
    """Part (a): counts by cause, and by instrument."""
    by_cause = Counter(i.diagnosis.cause for i in items)
    lines = ["| cause | snapshots |", "|---|---|"]
    lines += [f"| `{c}` | {by_cause.get(c, 0)} |" for c in CAUSES]
    lines += [f"| **total** | {len(items)} |", "",
              "| instrument | nombre | snapshots | " + " | ".join(CAUSES) + " |",
              "|---|---|---|" + "---|" * len(CAUSES)]
    per: dict[tuple, list[Item]] = {}
    for item in items:
        per.setdefault((item.coleccion, item.instrumento), []).append(item)
    for (coleccion, key), group in sorted(per.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        counts = Counter(i.diagnosis.cause for i in group)
        lines.append("| " + " | ".join([
            _cell(f"{coleccion}/{key}"), _cell(group[0].nombre), str(len(group)),
            *(str(counts.get(c, 0)) for c in CAUSES)]) + " |")
    return "\n".join(lines)


def variants_section(items: list[Item]) -> str:
    """Part (b): the candidate historical names per instrument."""
    variants = name_variants(items)
    if not variants:
        return "(no phrase reached the variant threshold)"
    names = {(i.coleccion, i.instrumento): i.nombre for i in items}
    lines = []
    for key, counter in sorted(variants.items(), key=lambda kv: (-sum(kv[1].values()), kv[0])):
        lines.append(f"- **{key[0]}/{key[1]}** ({names[key]}):")
        for phrase, n in counter.most_common():
            lines.append(f"    - “{phrase}”: {n} snapshot{'s' if n != 1 else ''}")
    return "\n".join(lines)


def options_section(items: list[Item]) -> str:
    """Part (c): the options, each with its reach and its risk."""
    r = option_reach(items)
    return "\n".join([
        f"Reach is counted on the {r.total} snapshots of this run. **No option is implemented:** "
        "the choice is a person's, and each would be a rule of its own, added in its own issue.",
        "",
        f"- **A. A reviewed table of historical names and acronyms per instrument.** The three "
        f"rules then accept any of an instrument's names. Reach: {r.a} snapshots (those whose "
        "instrument has a variant in part (b), plus the `acronym_only` ones). Risk: the table is "
        "hand-made and must be confirmed per instrument; a common acronym or a name shared with "
        "another instrument would link the wrong note.",
        f"- **B. A rule that accepts an approximate match above a threshold when exactly one "
        f"note of the day reaches it.** Reach: {r.b} `near_match` snapshots with exactly one "
        f"note at {BAND_HIGH} or more. Risk: the `lapp` kind of false match (a different law "
        "with a similar name scoring high); short names score deceptively against generic "
        "phrases.",
        f"- **C. For `before_digital_text` and `day_without_digital_text`:** title-level variants (\"artículo N "
        "constitucional\", \"Código Penal para el Distrito…\") or OCR of the day's notes through "
        f"the `ocr` extra. Reach: {r.c} snapshots. Cost: OCR of old scanned notes; title "
        "variants are weak evidence.",
        f"- **D. Leave `no_match` unlinked** and resolve by hand in `followup.csv`. "
        f"Reach: {r.d} snapshots.",
    ])


def instrument_tables(items: list[Item]) -> str:
    """Part (d): per instrument, every snapshot with its best candidates."""
    per: dict[tuple, list[Item]] = {}
    for item in items:
        per.setdefault((item.coleccion, item.instrumento), []).append(item)
    out = []
    for (coleccion, key), group in sorted(per.items(), key=lambda kv: (kv[0][0], _key_order(kv[0][1]))):
        out += ["", f"### {coleccion}/{key}: {group[0].nombre}", "",
                "| date | cause | notes / without text | best title | best texts |",
                "|---|---|---|---|---|"]
        for item in group:
            d = item.diagnosis
            texts = "; ".join(_candidate(c) for c in d.text_candidates) or "-"
            out.append("| " + " | ".join([
                item.fecha, f"`{d.cause}`", f"{d.notes_in_day} / {d.notes_without_text + d.notes_not_in_cache}",
                _cell(_candidate(d.best_title), 300), _cell(texts, 600)]) + " |")
    return "\n".join(out)


def build_followup(items: list[Item], *, generado: str, reasons: list[str]) -> str:
    """The whole FOLLOWUP.md."""
    acronyms = sorted({(i.instrumento, i.diagnosis.acronym) for i in items
                       if i.diagnosis.cause == CAUSE_ACRONYM_ONLY})
    return "\n".join([
        "# Unlinked snapshots: follow-up",
        "",
        f"Generated {generado}. {len(items)} snapshots with reason "
        + ", ".join(f"`{r}`" for r in reasons) + ". Scores are token-level "
        "`SequenceMatcher` ratios (0-1) of the instrument's name against the best window of "
        f"the note; `near_match` is {NEAR_MATCH} or more, `partial_match` {PARTIAL_MATCH} to "
        f"{NEAR_MATCH}. Nothing here links anything.",
        "",
        "## (a) Counts by cause and by instrument", "", cause_tables(items), "",
        "## (b) Name variants found", "",
        f"Phrases matched at {VARIANT_MIN} or more, per instrument, counted in snapshots. "
        "Each is a candidate historical name or wording to confirm by hand.", "",
        variants_section(items), "",
        *( ["Acronyms found (`acronym_only`): "
            + ", ".join(f"{k} `{a}`" for k, a in acronyms) + ".", ""] if acronyms else []),
        "## (c) Options to link these snapshots", "", options_section(items), "",
        "## (d) Every snapshot, per instrument",
        instrument_tables(items), "",
    ])


CSV_FIELDS = ("coleccion", "instrumento", "nombre", "archivo", "fecha", "reason", "cause",
              "best_codNota", "best_score", "best_phrase", "best_titulo", "notes_in_day",
              "notes_without_text", "verified_codNota", "comment")


def csv_row(item: Item) -> dict:
    d = item.diagnosis
    best = d.best
    return {
        "coleccion": item.coleccion, "instrumento": item.instrumento, "nombre": item.nombre,
        "archivo": item.archivo, "fecha": item.fecha, "reason": item.reason, "cause": d.cause,
        "best_codNota": best.codNota if best else "", "best_score": f"{best.score:.3f}" if best else "",
        "best_phrase": best.phrase if best else "",
        "best_titulo": " ".join(best.titulo.split()) if best else "",
        "notes_in_day": d.notes_in_day, "notes_without_text": d.notes_without_text + d.notes_not_in_cache,
        "verified_codNota": "", "comment": "",
    }


def read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def merge_csv(existing: list[dict], items: list[Item], linked_now: set[tuple]) -> list[dict]:
    """The rows of followup.csv after a run: one per item, with the person's
    `verified_codNota` and `comment` carried over from `existing` by
    (coleccion, instrumento, archivo) and never overwritten; then the existing
    rows this run did not regenerate, at the end: those whose snapshot is in
    `linked_now` marked ``cause=no_longer_unlinked``, the others (out of this
    run's scope) unchanged."""
    previous = {(r["coleccion"], r["instrumento"], r["archivo"]): r for r in existing}
    rows, seen = [], set()
    for item in items:
        row = csv_row(item)
        key = (row["coleccion"], row["instrumento"], row["archivo"])
        old = previous.get(key)
        if old:
            row["verified_codNota"] = old.get("verified_codNota", "")
            row["comment"] = old.get("comment", "")
        seen.add(key)
        rows.append(row)
    for key, old in previous.items():
        if key in seen:
            continue
        row = {f: old.get(f, "") for f in CSV_FIELDS}
        if key in linked_now:
            row["cause"] = CAUSE_NO_LONGER_UNLINKED
        rows.append(row)
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


# --- the command line -------------------------------------------------------


def read_link_file(outdir: Path, coleccion: str) -> dict:
    path = outdir / f"{coleccion}.json.gz"
    if not path.is_file():
        raise linker.MissingCache(
            f"{path} does not exist; run: python scripts/link_scjn_snapshots.py --outdir {outdir}")
    return json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))


def select_targets(links: dict, coleccion: str, reasons: list[str],
                   instruments: list[str] | None) -> list[dict]:
    """The unlinked snapshots of a link file with one of `reasons`."""
    targets = []
    for key, entry in links["instrumentos"].items():
        if instruments and key not in instruments:
            continue
        for snapshot in entry["snapshots"]:
            if snapshot["reason"] in reasons:
                targets.append({
                    "coleccion": coleccion, "instrumento": key, "nombre": entry["nombre"],
                    "archivo": snapshot["archivo"], "fecha": snapshot["fecha_publicacion"],
                    "reason": snapshot["reason"]})
    return targets


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Diagnose why snapshots are unlinked (approximate matching of the "
        "instrument's name in the day's titles and cached texts) and write FOLLOWUP.md and "
        "followup.csv. Offline; links nothing.")
    parser.add_argument("--outdir", type=Path, default=DEFAULT_OUTDIR,
                        help="where the link files and notes/ are read and FOLLOWUP.md and "
                        "followup.csv written (default: scripts/scjn/links)")
    parser.add_argument("--collection", action="append",
                        choices=sorted(linker.COLLECTION_BY_CLI_NAME),
                        help="collection to diagnose; repeatable (default: laws)")
    parser.add_argument("--reason", action="append", choices=sl.REASONS, metavar="REASON",
                        help="reason of the snapshots to diagnose; repeatable "
                        "(default: no_text_cites_it and before_digital_text)")
    parser.add_argument("--instrument", action="append", metavar="KEY",
                        help="narrow the run to this instrument; repeatable")
    parser.add_argument("--dof-cache-dir", type=Path, default=None,
                        help="the dofjson notas-archivo cache (default: dofjson.titulos.CACHE_DIR)")
    return parser.parse_args(argv)


def run(args, log=lambda message: print(message, file=sys.stderr)) -> list[Item]:
    """Read the link files, the titles and the cached texts, diagnose, and write
    FOLLOWUP.md and followup.csv; returns the items. Raises
    `link_scjn_snapshots.MissingCache`."""
    reasons = args.reason or list(DEFAULT_REASONS)
    names = [linker.COLLECTION_BY_CLI_NAME[c] for c in (args.collection or ["laws"])]
    names = [c for c in sl.COLLECTIONS if c in names]
    outdir = args.outdir
    dof_dir = args.dof_cache_dir if args.dof_cache_dir is not None else linker.dof_titles.CACHE_DIR

    targets, current = [], {}
    for coleccion in names:
        links = read_link_file(outdir, coleccion)
        targets += select_targets(links, coleccion, reasons, args.instrument)
        for key, entry in links["instrumentos"].items():
            for snapshot in entry["snapshots"]:
                current[(coleccion, key, snapshot["archivo"])] = snapshot["reason"]
    log(f"{len(targets)} snapshots with reason {', '.join(reasons)}")
    titles = linker.read_titles(dof_dir, {t["fecha"] for t in targets}, log) if targets else {}
    items = diagnose_all(targets, titles, outdir / linker.NOTES_DIRNAME, log)

    generado = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "FOLLOWUP.md").write_text(
        build_followup(items, generado=generado, reasons=reasons), encoding="utf-8")
    csv_path = outdir / "followup.csv"
    linked_now = {k for k, reason in current.items() if reason == sl.REASON_LINKED}
    write_csv(csv_path, merge_csv(read_csv(csv_path), items, linked_now))
    log(f"wrote {outdir / 'FOLLOWUP.md'} and {csv_path}")
    return items


def summary(items: list[Item]) -> str:
    by_cause = Counter(i.diagnosis.cause for i in items)
    reach = option_reach(items)
    lines = [f"{len(items)} snapshots"]
    lines += [f"  {c}: {by_cause.get(c, 0)}" for c in CAUSES]
    lines.append(f"reach: A {reach.a}, B {reach.b}, C {reach.c}, D {reach.d}")
    return "\n".join(lines)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        items = run(args)
    except linker.MissingCache as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(summary(items))
    return 0


if __name__ == "__main__":
    sys.exit(main())
