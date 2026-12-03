"""Link every SCJN snapshot of an instrument to the DOF note (`codNota`) that
published it, one named rule at a time, and look a `codNota` up again.

A `codNota` is a DOF concept, so this link is `nota2md`'s to own: the `scjn`
package holds SCJN data only (since 0.7.0 none of its readers carries a
`codNota`) and `dofjson` holds the DOF's. This module is the seam between the
two.

**The ladder.** A snapshot is linked by the first rule of an ordered tuple
(`RULES`) that decides it; a rule is a small function whose statement fits in
two sentences, every link records the rule that made it (`SnapshotLink.rule`)
and the evidence a person checks (`SnapshotLink.titulo`), and a snapshot no
rule decides is kept with the reason it was not linked
(`SnapshotLink.reason`). A rule is added by appending one function to
`RULES`, one issue at a time, after the measured report of the previous step
(`scripts/link_scjn_snapshots.py`) has been reviewed. The ladder has three
rules. Rule 1, `RULE_UNIQUE_SAME_DAY_TITLE`, is the strictest: it reads titles
only. Rules 2 and 3 are for the snapshots no title names and read the notes'
full text, which the caller must supply: rule 2,
`RULE_UNIQUE_SAME_DAY_DECREE_TEXT`, only the text of the notes titled DECRETO
or LEY (a decree that reforms many laws at once names them in its text, not in
its title); rule 3, `RULE_UNIQUE_SAME_DAY_TEXT`, the text of every note of the
day (an amount update published in a "Resolución Miscelánea Fiscal"). An
absent link is worth more than a wrong one, and the report says what that
strictness costs. Between rule 1 and rule 2 sits a gate, `before_digital_text`:
the DOF has no digital text before `DIGITAL_TEXT_START`, so a snapshot dated
earlier that no title names ends there, final, and no rule that reads text is
tried on it.

**The store.** One gzip JSON per SCJN collection, ``<coleccion>.json.gz``, with
every snapshot listed, linked or not (`write_links`, `read_links`), under
``<nota2md.cache.CACHE_DIR>/scjn-dof-links/``. The files are destined for a
``scjn-dof-links`` release of this repository that does not exist yet; until
then a person fills the store with ``scripts/link_scjn_snapshots.py
--install``. `localiza_codNota` and `snapshot_de_codNota` read the ``leyes``
file back for `nota2md.builder.legal_provisions`; with no file they answer
``None`` and `legal_provisions` goes to the DOF.

Nothing here touches the network, and nothing here imports the first linker
(`nota2md.linking`), which stays as it was until the ladder replaces it.
"""

import datetime as dt
import gzip
import json
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

from nota2md.cache import SIN_CACHE_DIR, SUBDIR_LINKS, resuelve_cache_dir
from scjn.release import markdown_de_snapshot

#: Rule 1, the first and strictest rule of the ladder.
RULE_UNIQUE_SAME_DAY_TITLE = "unique_same_day_title"
#: Rule 2, which reads the full text of the day's DECRETO and LEY notes.
RULE_UNIQUE_SAME_DAY_DECREE_TEXT = "unique_same_day_decree_text"
#: Rule 3, which reads the full text of every note of the day.
RULE_UNIQUE_SAME_DAY_TEXT = "unique_same_day_text"

#: Why a snapshot is linked, or is not. Exactly one per snapshot.
REASON_LINKED = "linked"
REASON_DATE_NOT_IN_TITLES = "date_not_in_titles"
REASON_NO_TITLE_NAMES_IT = "no_title_names_it"
REASON_SEVERAL_TITLES_NAME_IT = "several_titles_name_it"
REASON_SAME_DAY_SNAPSHOTS = "same_day_snapshots"
#: No title names the instrument and the snapshot is dated before the DOF has
#: digital text, so no rule that reads text can apply. Final.
REASON_BEFORE_DIGITAL_TEXT = "before_digital_text"
#: Rule 2 applied (the day has DECRETO or LEY notes and all their texts are at
#: hand) and none of them, or more than one, cites the instrument. Several is
#: final; none sends the snapshot on to rule 3.
REASON_NO_DECREE_TEXT_CITES_IT = "no_decree_text_cites_it"
REASON_SEVERAL_DECREE_TEXTS_CITE_IT = "several_decree_texts_cite_it"
#: Rule 3 applied (every note's text is at hand) and no text, or more than one,
#: cites the instrument.
REASON_NO_TEXT_CITES_IT = "no_text_cites_it"
REASON_SEVERAL_TEXTS_CITE_IT = "several_texts_cite_it"

#: Every reason, in the order the report lists them.
REASONS = (
    REASON_LINKED,
    REASON_DATE_NOT_IN_TITLES,
    REASON_NO_TITLE_NAMES_IT,
    REASON_SEVERAL_TITLES_NAME_IT,
    REASON_SAME_DAY_SNAPSHOTS,
    REASON_BEFORE_DIGITAL_TEXT,
    REASON_NO_DECREE_TEXT_CITES_IT,
    REASON_SEVERAL_DECREE_TEXTS_CITE_IT,
    REASON_NO_TEXT_CITES_IT,
    REASON_SEVERAL_TEXTS_CITE_IT,
)

#: The first day the DOF has digital text. Measured on the whole `notas-archivo`
#: cache with each titled note's `existeHtml` flag: two stray notes in
#: 1917-1972 carry it; 1973 has 86.9% (4,198 of 4,829 notes), and its first days
#: are 02-01-1973 (4 of 4), 03-01-1973 (1 of 1), 04-01-1973 (5 of 6) and
#: 05-01-1973 (59 of 59); 1976 is the worst later year (57.3%), 1987 has 71.6%,
#: 1990-1998 are 96% to 99.5%, and 1999 on is 100%. So the text exists from here,
#: is incomplete until 1998 and complete from 1999 ("pre-1999" is the year the
#: coverage reaches 100%, not where the text starts).
DIGITAL_TEXT_START = dt.date(1973, 1, 2)

#: The five SCJN collections a link file can be written for.
COLLECTIONS = ("leyes", "reglamentos", "lineamientos", "tratados", "estatutos")


def normalize_title(text: str) -> str:
    """`text` folded for comparison: accents removed (NFKD), lowercase, every
    non-alphanumeric character turned into a space, whitespace collapsed.

    Punctuation is dropped on purpose: a DOF title and an SCJN name spell the
    same instrument with different commas, quotes and dashes.
    `nota2md.text.normaliza_para_comparar` keeps punctuation, so it is not
    reused here.

    ``"LEY de Cámara,  (Reformada)"`` becomes ``"ley de camara reformada"``.
    """
    decomposed = unicodedata.normalize("NFKD", text or "")
    folded = "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in folded).split())


def names_instrument(nombre: str, titulo: str) -> bool:
    """Whether the title `titulo` contains the instrument's name `nombre`:
    `normalize_title(nombre)` is a contiguous run of whole words of
    `normalize_title(titulo)`. An empty normalized name never matches.

    Word boundaries are what keep ``LEY DE AGUA`` from matching ``LEY DE
    AGUAS NACIONALES``. The match is deliberately a plain substring: the name
    ``LEY DE AGUAS NACIONALES`` also matches ``REGLAMENTO DE LA LEY DE AGUAS
    NACIONALES``, a known limit of rule 1 that its linked sample in the report
    is there to expose.

    The name ``"LEY de Aguas"`` is in ``"DECRETO por el que se reforma la Ley
    de Aguas"``; ``"LEY de Agua"`` is not.
    """
    name = normalize_title(nombre)
    if not name:
        return False
    return f" {name} " in f" {normalize_title(titulo)} "


@dataclass
class SnapshotLink:
    """What is known about the DOF note of one SCJN snapshot.

    `codNota` and `rule` are set together, when a rule linked the snapshot, and
    both are ``None`` otherwise. `reason` is always one of `REASONS`.
    `candidates` is every same-day `codNota` whose title names the instrument,
    sorted, linked or not. `titulo` is the linked note's title: the evidence a
    person reads to check the link."""

    archivo: str
    fecha_publicacion: str
    codNota: int | None = None
    rule: str | None = None
    reason: str = ""
    candidates: list[int] = field(default_factory=list)
    titulo: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SnapshotLink":
        return cls(**data)


def _candidates(nombre: str, records: list[dict]) -> list[int]:
    """The `codNota` of every record whose title names `nombre`, sorted and
    without repeats (a note can appear twice in a day's records)."""
    return sorted({int(r["codNota"]) for r in records if names_instrument(nombre, r["titulo"])})


def unique_same_day_title(
    nombre: str, snapshot: dict, records: list[dict], snapshot_dates: list[str], previous=None
) -> SnapshotLink:
    """Rule 1 (`RULE_UNIQUE_SAME_DAY_TITLE`): A snapshot is linked to a DOF
    note when that note was published on the snapshot's `fecha_publicacion`,
    its title contains the instrument's name, it is the only note of that day
    whose title does, and the instrument has no other snapshot dated that day.

    `nombre` is the instrument's name (the `nombre` of its index entry),
    `snapshot` a ``{"archivo", "fecha_publicacion"}`` mapping, `records` the
    DOF title records published on that date and `snapshot_dates` the
    `fecha_publicacion` of every snapshot of the instrument (the snapshot's
    own included); `previous` (the record an earlier rule left) is accepted
    for the ladder's uniform call and ignored. Returns the linked `SnapshotLink`, or an unlinked one that
    carries the reason: `REASON_DATE_NOT_IN_TITLES` when `records` is empty,
    `REASON_SAME_DAY_SNAPSHOTS` when the instrument has a second snapshot that
    day (checked before counting titles, `candidates` still filled),
    `REASON_NO_TITLE_NAMES_IT` or `REASON_SEVERAL_TITLES_NAME_IT`.
    """
    fecha = snapshot["fecha_publicacion"]
    link = SnapshotLink(archivo=snapshot["archivo"], fecha_publicacion=fecha)
    if not records:
        link.reason = REASON_DATE_NOT_IN_TITLES
        return link
    link.candidates = _candidates(nombre, records)
    if snapshot_dates.count(fecha) > 1:
        link.reason = REASON_SAME_DAY_SNAPSHOTS
    elif not link.candidates:
        link.reason = REASON_NO_TITLE_NAMES_IT
    elif len(link.candidates) > 1:
        link.reason = REASON_SEVERAL_TITLES_NAME_IT
    else:
        link.codNota = link.candidates[0]
        link.rule = RULE_UNIQUE_SAME_DAY_TITLE
        link.reason = REASON_LINKED
        link.titulo = next(
            r["titulo"] for r in records if int(r["codNota"]) == link.codNota
        )
    return link


def opens_with_decreto_or_ley(titulo: str) -> bool:
    """Whether the first word of the normalized title is ``decreto`` or
    ``ley``: the note is a decree or a law. Rule 2 reads the text of exactly
    these notes."""
    words = normalize_title(titulo).split()
    return bool(words) and words[0] in ("decreto", "ley")


def _cites(nombre: str, records: list[dict]) -> list[int]:
    """The `codNota` of every record whose ``"texto"`` contains `nombre`
    (`names_instrument`), sorted and without repeats. A note whose text is
    ``None`` or empty has no digital text and cites nothing."""
    return sorted({
        int(r["codNota"]) for r in records if r["texto"] and names_instrument(nombre, r["texto"])
    })


def _text_link(snapshot: dict, records: list[dict], candidates: list[int], rule: str,
               no_reason: str, several_reason: str) -> SnapshotLink:
    """The outcome of a text rule: linked to the one citing note, or unlinked
    with `several_reason` / `no_reason`, `candidates` filled either way."""
    link = SnapshotLink(
        archivo=snapshot["archivo"], fecha_publicacion=snapshot["fecha_publicacion"],
        candidates=candidates,
    )
    if not candidates:
        link.reason = no_reason
    elif len(candidates) > 1:
        link.reason = several_reason
    else:
        link.codNota = candidates[0]
        link.rule = rule
        link.reason = REASON_LINKED
        link.titulo = next(r["titulo"] for r in records if int(r["codNota"]) == link.codNota)
    return link


def before_digital_text(
    nombre: str, snapshot: dict, records: list[dict], snapshot_dates: list[str], previous=None
) -> SnapshotLink | None:
    """The gate between rule 1 and rule 2 (not a linking rule): a snapshot that
    rule 1 left with `REASON_NO_TITLE_NAMES_IT` and whose `fecha_publicacion` is
    before `DIGITAL_TEXT_START` ends `REASON_BEFORE_DIGITAL_TEXT`, whether or not
    texts were supplied and even if one cites the instrument. The result is
    final: rules 2 and 3 only act on `no_title_names_it` and
    `no_decree_text_cites_it`, so they never see it. Returns ``None`` (does not
    apply) for every other record, which is how a snapshot before 1973 that a
    title names stays linked by rule 1."""
    if previous is None or previous.reason != REASON_NO_TITLE_NAMES_IT:
        return None
    try:
        day = dt.datetime.strptime(snapshot["fecha_publicacion"], "%d-%m-%Y").date()
    except ValueError:
        return None
    if day >= DIGITAL_TEXT_START:
        return None
    return SnapshotLink(
        archivo=snapshot["archivo"], fecha_publicacion=snapshot["fecha_publicacion"],
        candidates=list(previous.candidates), reason=REASON_BEFORE_DIGITAL_TEXT,
    )


def unique_same_day_decree_text(
    nombre: str, snapshot: dict, records: list[dict], snapshot_dates: list[str], previous=None
) -> SnapshotLink | None:
    """Rule 2 (`RULE_UNIQUE_SAME_DAY_DECREE_TEXT`): A snapshot that no title
    names is linked to a DOF note of that day whose title opens with DECRETO or
    LEY when the full text of every such note is at hand and exactly one of
    those texts contains the instrument's name.

    The text travels on the day's `records` as an optional ``"texto"`` key,
    the note's Markdown (``None`` or ``""`` means the note has no digital
    text and cites nothing); only the DECRETO and LEY notes need one here.
    Tried only on a snapshot dated on or after `DIGITAL_TEXT_START` (the
    `before_digital_text` gate stops the earlier ones). Returns ``None``, "does
    not apply, the previous record stands", unless
    `previous` is the record rule 1 left with `REASON_NO_TITLE_NAMES_IT`, the day
    has at least one note whose title opens with DECRETO or LEY
    (`opens_with_decreto_or_ley`) and each of them carries ``"texto"``. When it
    applies: exactly one citing text links the snapshot (`candidates` is that
    `codNota`); several give `REASON_SEVERAL_DECREE_TEXTS_CITE_IT` with all of
    them as `candidates` (final: rule 3 does not try it), never picking by how
    often a text cites the name; none give `REASON_NO_DECREE_TEXT_CITES_IT`,
    and rule 3 is tried. "Cites" is `names_instrument` on the text, the test
    rule 1 applies to titles: no fuzzy matching, no name variants.
    """
    if previous is None or previous.reason != REASON_NO_TITLE_NAMES_IT:
        return None
    decrees = [r for r in records if opens_with_decreto_or_ley(r["titulo"])]
    if not decrees or any("texto" not in r for r in decrees):
        return None
    return _text_link(
        snapshot, decrees, _cites(nombre, decrees), RULE_UNIQUE_SAME_DAY_DECREE_TEXT,
        REASON_NO_DECREE_TEXT_CITES_IT, REASON_SEVERAL_DECREE_TEXTS_CITE_IT,
    )


def unique_same_day_text(
    nombre: str, snapshot: dict, records: list[dict], snapshot_dates: list[str], previous=None
) -> SnapshotLink | None:
    """Rule 3 (`RULE_UNIQUE_SAME_DAY_TEXT`): A snapshot still unlinked, because
    no title names it and no DECRETO or LEY note cites it, is linked to a DOF
    note when the full text of every note of that day is at hand and exactly
    one of those texts contains the instrument's name.

    Tried only on a snapshot dated on or after `DIGITAL_TEXT_START`. Works on
    every day, with or without a decree, so the note it links may not
    be a decree at all (the report says which). Returns ``None``, "does not
    apply, the previous record stands", unless `previous` carries
    `REASON_NO_TITLE_NAMES_IT` or `REASON_NO_DECREE_TEXT_CITES_IT` (never
    `REASON_SEVERAL_DECREE_TEXTS_CITE_IT`) and every record of the day carries
    ``"texto"``. When it applies: exactly one citing text links the snapshot
    (`candidates` is that `codNota`); several give `REASON_SEVERAL_TEXTS_CITE_IT`
    with all of them as `candidates`, never picking by how often a text cites
    the name; none give `REASON_NO_TEXT_CITES_IT`.
    """
    if previous is None or previous.reason not in (
        REASON_NO_TITLE_NAMES_IT, REASON_NO_DECREE_TEXT_CITES_IT
    ):
        return None
    if not records or any("texto" not in r for r in records):
        return None
    return _text_link(
        snapshot, records, _cites(nombre, records), RULE_UNIQUE_SAME_DAY_TEXT,
        REASON_NO_TEXT_CITES_IT, REASON_SEVERAL_TEXTS_CITE_IT,
    )


#: The ladder, in the order the rules are tried. A rule takes the
#: instrument's name, one snapshot, that day's DOF title records, the dates of
#: every snapshot of the instrument and `previous`, the record the earlier
#: rules left for this snapshot (``None`` for the first rule). It returns a
#: `SnapshotLink`: linked (`codNota` set) when it decided, in which case the
#: ladder stops; unlinked, carrying why it did not, in which case that record
#: replaces `previous` and the next rule is tried; or ``None``, "this rule does
#: not apply here", in which case `previous` (and its reason and candidates)
#: stands. Rules 2 and 3 each look at `previous.reason` to decide whether they
#: apply, which is how a final reason (`several_decree_texts_cite_it`) keeps rule
#: 3 away and how a day whose full texts were not fetched keeps the reason rule 2
#: left. `before_digital_text` is a gate, not a linking rule: the plainest way to
#: end a snapshot with a final reason inside this structure is one more function
#: of the same shape, placed after rule 1 and before the rules that read text,
#: which then never see its result. A later issue adds a rule by appending one
#: function here.
RULES = (unique_same_day_title, before_digital_text, unique_same_day_decree_text, unique_same_day_text)


def link_instrument(
    nombre: str, snapshots: list[dict], titles_by_date: dict[str, list[dict]], rules=RULES
) -> list[SnapshotLink]:
    """One `SnapshotLink` per snapshot of the instrument `nombre`, in the
    order given (oldest first).

    `snapshots` is a list of ``{"archivo", "fecha_publicacion"}`` and
    `titles_by_date` maps ``DD-MM-YYYY`` to that day's DOF title records
    (``{"codNota", "titulo", ...}``, with the optional ``"texto"`` rule 2
    reads). Each snapshot goes down `rules` until one links it; a snapshot no
    rule links keeps the unlinked record of the last rule that applied, so it
    always carries a reason."""
    dates = [s["fecha_publicacion"] for s in snapshots]
    links = []
    for snapshot in snapshots:
        records = titles_by_date.get(snapshot["fecha_publicacion"], [])
        link = None
        for rule in rules:
            result = rule(nombre, snapshot, records, dates, link)
            if result is None:
                continue
            link = result
            if link.codNota is not None:
                break
        links.append(link)
    return links


# --- the link store -------------------------------------------------------


def rule_names(rules=RULES) -> list[str]:
    """The name of every rule of `rules`, in ladder order. Rule functions are
    named after the rule they implement; `RULE_UNIQUE_SAME_DAY_TITLE` is
    ``unique_same_day_title`` and so is its function."""
    return [rule.__name__ for rule in rules]


def write_links(
    directory, coleccion: str, instrumentos: dict, generado: str, rules=RULES
) -> Path:
    """Write ``<directory>/<coleccion>.json.gz`` and return its path.

    `instrumentos` maps an instrument's key (its slug for ``leyes``, its
    `id_ordenamiento` string for the other collections) to
    ``{"nombre": ..., "snapshots": [SnapshotLink, ...]}``. `generado` is an
    ISO timestamp. Every snapshot is listed, linked or not. The bytes are the
    same for the same inputs (the gzip header carries no clock), and the file
    lands through a partial file renamed into place."""
    if coleccion not in COLLECTIONS:
        raise ValueError(f"coleccion must be one of {COLLECTIONS}, got {coleccion!r}")
    payload = {
        "generado": generado,
        "coleccion": coleccion,
        "rules": rule_names(rules),
        "instrumentos": {
            key: {
                "nombre": entry["nombre"],
                "snapshots": [
                    s.to_dict() if isinstance(s, SnapshotLink) else dict(s)
                    for s in entry["snapshots"]
                ],
            }
            for key, entry in instrumentos.items()
        },
    }
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    destino = directory / f"{coleccion}.json.gz"
    parcial = destino.with_name(destino.name + ".parcial")
    contenido = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(parcial, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
        gz.write(contenido)
    parcial.replace(destino)
    return destino


#: `read_links`'s in-process memo, keyed by the resolved file. Only a file
#: that was found is remembered: a store installed later must be seen.
_MEMO_LINKS: dict[str, dict] = {}


def clear_links_memo() -> None:
    """Forget what `read_links` memoized (tests, and a process that installs
    a new link file and reads it again)."""
    _MEMO_LINKS.clear()


def links_directory(cache_dir=SIN_CACHE_DIR) -> Path | None:
    """Where the link files live: ``<cache_dir>/scjn-dof-links``, with
    `cache_dir` resolved as `nota2md.cache.resuelve_cache_dir` does
    (``nota2md.cache.CACHE_DIR`` when omitted). ``None`` for ``cache_dir=None``
    ("no cache")."""
    base = resuelve_cache_dir(cache_dir)
    if base is None:
        return None
    return base.joinpath(*SUBDIR_LINKS)


def read_links(coleccion: str, *, cache_dir=SIN_CACHE_DIR) -> dict | None:
    """The link file of `coleccion` as `write_links` wrote it, or ``None``
    when it is not on disk. A disk read and nothing else; memoized per
    resolved file for the life of the process (`clear_links_memo`)."""
    directory = links_directory(cache_dir)
    if directory is None:
        return None
    archivo = directory / f"{coleccion}.json.gz"
    clave = str(archivo)
    if clave in _MEMO_LINKS:
        return _MEMO_LINKS[clave]
    if not archivo.is_file():
        return None
    datos = json.loads(gzip.decompress(archivo.read_bytes()).decode("utf-8"))
    _MEMO_LINKS[clave] = datos
    return datos


# --- from a codNota back to the snapshot --------------------------------


def localiza_codNota(
    cod_nota: int, *, instrumento: str | None = None, cache_dir=None, links_dir=SIN_CACHE_DIR
) -> tuple[str, str] | None:
    """Which snapshot of which law the reform `cod_nota` enacted produced, as
    ``(slug, archivo)``: the one the ``leyes`` link file links to it. ``None``
    when there is no link file, or no snapshot is linked to `cod_nota`.

    `links_dir` is where the link store is read (``nota2md.cache.CACHE_DIR``
    when omitted, see `links_directory`); `cache_dir` is the `scjn` cache and
    is not used here, it is accepted so this and `snapshot_de_codNota` share
    one signature. Nothing is read from the `scjn` index.

    A decree that reformed several laws is linked to a snapshot of each. That
    raises `ValueError` listing the laws unless `instrumento` (a slug) says
    which one is wanted; an `instrumento` the `cod_nota` is linked to no
    snapshot of, while it is linked to others, raises `ValueError` too.
    """
    links = read_links("leyes", cache_dir=links_dir)
    if links is None:
        return None
    wanted = int(cod_nota)
    found: dict[str, list[str]] = {}
    for slug, entry in links["instrumentos"].items():
        for snapshot in entry["snapshots"]:
            if snapshot["codNota"] == wanted:
                found.setdefault(slug, []).append(snapshot["archivo"])
    if not found:
        return None

    if instrumento is not None:
        if instrumento not in found:
            raise ValueError(
                f"codNota {cod_nota} is not linked to a snapshot of {instrumento!r} "
                "in the 'leyes' link file"
            )
        found = {instrumento: found[instrumento]}
    if len(found) > 1:
        names = ", ".join(
            f"{slug} ({links['instrumentos'][slug].get('nombre', '?')})" for slug in found
        )
        raise ValueError(
            f"codNota {cod_nota} is linked to more than one law: {names}. "
            "Pass instrumento=<slug> to pick one"
        )
    slug, archivos = next(iter(found.items()))
    # Several snapshots of one law linked to one codNota cannot come out of
    # rule 1 (it needs the date to be unique), but a later rule may; the
    # newest one is the law as it reads after that note.
    return slug, archivos[-1]


def snapshot_de_codNota(
    cod_nota: int, *, instrumento: str | None = None, cache_dir=None, links_dir=SIN_CACHE_DIR
) -> tuple[str, str, str] | None:
    """The consolidated law text the SCJN holds for the reform `cod_nota`
    enacted, as ``(slug, archivo, markdown)``, or ``None`` when no snapshot is
    linked to it (see `localiza_codNota`, which also says how `instrumento`
    and `links_dir` work).

    `archivo` is the snapshot's file name inside the tarball (``DD-MM-YYYY.md``,
    with a ``-N`` suffix when a law was reformed more than once on the same
    date); `markdown` is that file's text, its ``fuente: scjn`` provenance
    header included and its outline markers taken out. None is not an error:
    it is "not covered", and `nota2md.builder.legal_provisions` goes to the
    DOF.

    `cache_dir` is the `scjn` cache (``scjn.cache.CACHE_DIR`` when omitted),
    a different directory from `links_dir`. Raises
    `scjn.release.AssetNotCached` while the law's tarball is not cached there.
    """
    ubicacion = localiza_codNota(
        cod_nota, instrumento=instrumento, cache_dir=cache_dir, links_dir=links_dir
    )
    if ubicacion is None:
        return None
    slug, archivo = ubicacion
    markdown = markdown_de_snapshot(slug, archivo, cache_dir=cache_dir, outline=False)
    return slug, archivo, markdown
