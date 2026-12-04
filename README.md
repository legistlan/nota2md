# nota2md

[![test](https://github.com/legistlan/nota2md/actions/workflows/test.yml/badge.svg)](https://github.com/legistlan/nota2md/actions/workflows/test.yml)
[![PyPI](https://badge.fury.io/py/nota2md.svg)](https://badge.fury.io/py/nota2md)

One DOF note to Markdown. `legal_provisions(codNota)` returns the SCJN's consolidated text of the
whole law at that reform when the `scjn-leyes` release covers the `codNota`, else the DOF's own
HTML, image or PDF source (`source="dof"` forces it); `reconstruct_legal_provisions` replays a
law's current text from its reform decrees; `nota2md.snapshot_links` links an SCJN snapshot to the DOF
`codNota` that published it, with a ladder of named rules (two so far). The DOF (*Diario Oficial de la Federación*, read through
[`dofjson`](https://github.com/legistlan/dofjson)) is the official source of legal text; the SCJN
(read through [`scjn`](https://github.com/legistlan/scjn)) is not, and `fuente: scjn` in a provenance
header means exactly that. `nota2md` is one package of the Legistlan project and the one a caller
reaches for first: it requires `scjn>=0.7.0` and `dofjson>=0.5.0` from PyPI and re-exports their
entry points, and nothing in either imports back from it.

## Documentation

- **Using the package:** [legistlan.github.io/nota2md](https://legistlan.github.io/nota2md/)
- **Extending the package:** [legistlan.github.io/nota2md/dev](https://legistlan.github.io/nota2md/dev/)

*The version notes in the blockquotes below are a changelog and keep the issue and rule numbers of the day they were written; `md2akn`'s `RULES.md` maps every old `md2akn` rule number to the present list.*

> **v0.6.0 (unreleased): the link from an SCJN snapshot to its DOF `codNota` is rebuilt, one rule at
> a time** (issue #2). `scjn` 0.7.0 holds SCJN data only: none of its readers returns a `codNota`
> any more (the `scjn-leyes` index has no `codNota` section and a law's tarball has no `indice.json`
> or `notas/`), so `scjn>=` is now `0.7.0` and `nota2md` owns the link. The new
> `nota2md.snapshot_links` links a snapshot to a DOF note with a ladder of named rules, one rule
> per issue; the first and strictest is `unique_same_day_title`, the second
> `unique_same_day_decree_text` (it reads the full text of the day's DECRETO and LEY notes), the
> third `unique_same_day_text` (the full text of every note of the day), and every link records the rule that made it and the
> note's title. `scripts/link_scjn_snapshots.py` runs the ladder over the five SCJN collections
> (offline with `--no-fetch`; it otherwise fetches note texts for `laws`) and writes one link file
> per collection and a report. The link files
> are destined for a `scjn-dof-links` release of this repository that does not exist yet.
> `legal_provisions` reads the `leyes` link file, and with no file it answers from the DOF, silently:
> `source="auto"` answers differently than 0.5.x did, hence a minor step. `nota2md.linking` and
> `scripts/enlaza_scjn_legislacion.py` are the legacy linker, untouched until the ladder replaces them.
>
> **v0.5.1:** a
> snapshot `scjn` writes now carries the outline the SCJN's API states, one
> `<!-- scjn:block ... -->` marker line before each block (`scjn.outline`). `nota2md`
> reads the text, not the outline, so `legal_provisions`' SCJN path and the
> legacy `codNota` linking read the snapshot with the markers taken out
> (`markdown_de_snapshot(..., outline=False)`, `scjn.outline.strip_markers`) and
> return exactly what they always did. Both are new in `scjn` 0.5.1, so the
> `scjn>=` floor is now `0.5.1`, and `scjn` 0.5.1 must reach PyPI before or
> together with this release.
>
> **v0.5.0 (still unreleased) also makes `nota2md download all` mean *all*
> five releases** (issues #225, #277): `international-treaties`, a third such
> subcommand, puts the `scjn-tratados` release (every international treaty
> the SCJN serves) on disk the same way, and `all` downloads it too; its
> `scjn>=` floor is now `0.5.0`, the first version to ship
> `download_scjn_tratados_assets`. Before that (issue #225): `federal-regulations`/`federal-guidelines`,
> two new subcommands, put the `scjn-reglamentos`/`scjn-lineamientos`
> releases on disk (delegating to `scjn.release`'s own downloaders, keyed by
> `--id` rather than `--slug` — neither collection has an `abrev`), and `all`
> now downloads all four instead of two. `nota2md` still reads nothing from
> either corpus itself — this only widens the convenience downloader. Its own
> `scjn>=` floor moved to `0.2.0`, the first version to ship
> `download_scjn_lineamientos_assets`, and `all` then downloaded four.
>
> **v0.5.0 (still unreleased) also carries the SCJN package split** (issues
> #206-#212) alongside the default-source change below — a minor bump, not a
> patch, on purpose: `nota2md.scjn`/`nota2md.scjn_api` are deleted outright, a
> reader's contract changed (no more download-on-read), and a cache directory
> moved. It ships as the same v0.5.0 rather than a further v0.6.0 because
> nothing between 0.4.1 and 0.5.0 has reached PyPI yet — `scripts/
> check_package_versions.py`'s single-step-ahead gate (issue #194) blocks a
> second minor bump before the first one publishes. The four names below
> keep importing from `nota2md` unchanged either way.
>
> **The `scjn-leyes` release's own readers moved to the `scjn` package**
> (`scjn.release`, issue #209) — `nota2md.scjn` and `nota2md.scjn_api` no
> longer exist. `download_scjn_leyes_corpus`/`download_scjn_leyes_index`/
> `download_scjn_leyes_catalog`/`iter_current_federal_laws` keep working
> unchanged from `nota2md` (re-exported), but the release's own on-disk cache
> moved to `scjn.cache.CACHE_DIR` — a **separate directory** from `nota2md`'s
> own (`$SCJN_CACHE_DIR`, not `$NOTA2MD_CACHE_DIR`); an existing
> `~/.cache/nota2md/scjn-leyes/` is migrated there automatically, once, the
> first time `nota2md download federal-laws`/`all` runs. Every reader is now
> **disk-only**: none of them download on demand any more (that is
> `download_scjn_leyes_assets`'s job alone, via `scjn download` or `nota2md
> download federal-laws`), and a `codNota`/law not yet cached raises
> `scjn.release.AssetNotCached` — `legal_provisions` still falls back to the
> DOF for it, exactly as it did for the old `KeyError`. See [the SCJN
> path](#the-scjn-path--a-laws-consolidated-text-at-each-reform) and [the
> `scjn` package](https://github.com/legistlan/scjn) for the readers' own docs.
>
> **`download_legal_provisions_provenance_ids` is gone** (issue #187). It read
> the `historial-legislativo` release, which was built by scraping the Cámara
> de Diputados' LeyesBiblio; the project now rests on the SCJN and the DOF
> alone (issue #184). There is no shim and the name is not kept.
>
> A law's reform history is the
> [`scjn-leyes`](https://github.com/legistlan/scjn/releases/tag/scjn-leyes)
> release itself: `download_scjn_leyes_corpus("<abrev>")` gives one entry per
> reform, oldest first, each with the `codNota` that published it — which is
> exactly what `reconstruct_legal_provisions` takes.
>
> **"Reform N" is redefined**, once and deliberately: it is now the position
> of the reform in the SCJN's own chronological reform table, not Diputados'
> numbering. The two count different things — Diputados filed errata, peso
> restatements, Court rulings and entry-into-force declarations in the same
> numbered column — so a saved "reform 139 of the Constitution" may not point
> at the same decree it used to. This is not measured against the old
> numbering, and cannot be: its source is gone.

> **v0.5.0 changes what `legal_provisions` returns by default**, makes its
> `outdir` optional, and replaces `download_legal_provisions_titles` with the
> `legal_provisions_titles` stream (issues #117, #165, #166).
>
> Left out, `outdir` puts the Markdown in `nota2md`'s own cache and returns its
> `Path`: `legal_provisions(5773097)` →
> `<CACHE_DIR>/scjn-leyes/md/ccf-14-11-2025.md`. Passing an `outdir` behaves
> exactly as before. And by default a `codNota`
> the [`scjn-leyes`](https://github.com/legistlan/scjn/releases/tag/scjn-leyes)
> release covers now comes back as **the law's whole consolidated text at that
> reform** (written to `outdir/{slug}-{fecha}.md`, `fuente: scjn` header
> included), not as the reform decree the DOF published. Pass
> `source="dof"` — or `--source dof` — for the previous behaviour, which is
> unchanged in every other respect. See [the SCJN
> path](#the-scjn-path--a-laws-consolidated-text-at-each-reform).

Nine entry points, all re-exported off the package itself
(`from nota2md import ...`), for Mexico's official gazette (DOF, Diario
Oficial de la Federación) and the federal laws it publishes:

| Entry point | Given | Returns/writes |
|---|---|---|
| [`legal_provisions`](#legal_provisions--a-single-dof-legal-provision-as-markdown) | a legal provision's `codNota` (an `outdir` is optional) | the law's consolidated text at that reform, from the SCJN corpus (`outdir/{slug}-{fecha}.md`) — or, when the corpus does not cover it, the DOF's own Markdown (`outdir/nota-{codNota}.md`); with no `outdir`, written into the cache and returned as a `Path` |
| [`reconstruct_legal_provisions`](#reconstruct_legal_provisions--a-laws-current-text-from-its-dof-legal-provisions) | a law's reform history (`codNota` list) | its current text, written to `outdir/ley-{codNota}.md` |
| [`fetch_daily_legal_provisions`](#cutting-a-legal-provision-out-of-its-page) | a date (or a day already in hand) | that whole day's legal provisions as one flat list, each naming its `edicion` |
| [`get_document`](#get_document--a-note-whose-text-is-already-markdown) | a legal provision's `codNota`, or a `get_nota` record already in hand | that same record, with `cadenaContenido` holding its **Markdown** instead of DOF HTML |
| [`legal_provisions_titles`](#legal_provisions_titles--every-legal-provision-ever-published-as-titles) | nothing (reads the whole `notas-archivo` cache) | every legal provision ever published, as a stream of `codNota`+`titulo`+`fecha`+`codOrgaUno` records |
| [`download_scjn_leyes_corpus`](#the-scjn-path--a-laws-consolidated-text-at-each-reform) | a law's `slug` | every snapshot of that law in the `scjn-leyes` release (`archivo`, `fecha_publicacion`, Markdown), in memory |
| [`download_scjn_leyes_index`](#the-scjn-path--a-laws-consolidated-text-at-each-reform) | nothing (reads one small release asset) | the release's index, one entry per law with its name, tarball and classification, in memory |
| [`download_scjn_leyes_catalog`](#the-scjn-path--a-laws-consolidated-text-at-each-reform) | nothing (the index, plus one tarball per law for `actualizado`) | every federal law the release publishes, as `abrev`+`nombre`+`actualizado`+`materia`+`vigencia`+`resumen` |
| [`iter_current_federal_laws`](#the-scjn-path--a-laws-consolidated-text-at-each-reform) | nothing (the release, read lazily) | the current text of every federal law, one snapshot per law, as a lazy iterator |

They compose: the `leyes` link file of `nota2md.snapshot_links` gives you a law's `codNota`
list, which `reconstruct_legal_provisions` replays, and `reconstruct_legal_provisions` gets you a
law's current text the same way `legal_provisions` gets you a single legal
provision's — built from nothing but the DOF's own legal provisions, one
Markdown file at a time.

```python
from nota2md import reconstruct_legal_provisions
from nota2md.snapshot_links import read_links

# One entry per snapshot of the law, oldest first, linked or not: `codNota` is
# None where no rule linked it (its `reason` says why). `read_links` returns
# None until the link file is installed (see "The link between a snapshot and
# its DOF note" below).
links = read_links("leyes")
cpeum = links["instrumentos"]["cpeum"]["snapshots"]
historial = [s["codNota"] for s in cpeum if s["codNota"]]

dest = reconstruct_legal_provisions(historial, "output", nombre_ley="CONSTITUCIÓN Política de los Estados Unidos Mexicanos")
print(dest)
```

## `legal_provisions` — a single DOF legal provision as Markdown

Builds the Markdown of a **single DOF legal provision**, identified by its
`codNota`.

Where [`document2md`](https://github.com/legistlan/document2md) converts a whole edition PDF and
[`dofjson`](https://github.com/legistlan/dofjson) is a thin client for SIDOF's JSON service,
`legal_provisions` ties them together to produce the Markdown for one legal
provision, from any of four sources:

| Source | How | When |
|---|---|---|
| **SCJN** | Reads the law's consolidated text as it read right after this reform out of the `scjn-leyes` release — no DOF request at all. See [the SCJN path](#the-scjn-path--a-laws-consolidated-text-at-each-reform). | The default, whenever the `leyes` link file links a snapshot to this `codNota`. `source="dof"` turns it off. |
| **HTML** | Converts the legal provision's `cadenaContenido` HTML directly (a DOF-tailored BeautifulSoup converter). | The legal provision has digital text. Preferred: clean, already scoped to the one legal provision, no OCR. |
| **Image** | Downloads the legal provision's scanned page image(s) via `dofjson`, OCRs them with `document2md`/mineru, then slices out the one legal provision. | Image-only legal provisions — or any legal provision, when you want the certified scanned original. |
| **PDF** | Downloads the legal provision's own PDF (the edition PDF sliced to the legal provision's pages, via `dofjson.download_nota_pdf`), OCRs it with `document2md`/mineru, then slices out the one legal provision. | When you'd rather OCR a PDF than page images. |

Both OCR paths (image and PDF) mirror the HTML path's output style (`#`/`##`
headings, `**bold**`, `*italic*`, GitHub tables — `document2md` rewrites mineru's
HTML tables to Markdown), so a legal provision's Markdown looks much the same
whichever source it came from.

### Legal provisions SIDOF does not have

SIDOF is missing whole days of the gazette (see [`dofjson`](https://github.com/legistlan/dofjson)), and
the legal provisions published on them have no SIDOF record at all — no
`cadenaContenido`, and no `codDiario` or page numbers for the OCR paths to
start from. When SIDOF answers `{"Nota": []}` for a `codNota`,
`legal_provisions` looks the legal provision up on the DOF's own website
instead, which serves the same HTML:

```bash
nota2md 4997808 --outdir output   # DOF 03-03-1999, a day SIDOF lost
```

The HTML path is the only one that can build these legal provisions; asking
for `--source image` or `--source pdf` on one raises rather than fetching the
wrong pages.

### Cutting a legal provision out of its page

A scanned page (or a sliced PDF) usually holds more than one legal provision:
it can begin with the tail of the previous legal provision and end with the
start of the next. `legal_provisions` uses the per-day legal provision index —
which lists every legal provision's title in order — to locate two boundaries
in the OCR'd text (where **this** legal provision's title appears, and where
the **next** legal provision's title appears) and keeps only what lies
between. Matching is fuzzy (accent-folded, marker-stripped, `difflib`
alignment) to tolerate OCR differences, and it also drops the next legal
provision's organism header that the DOF prints above its title.

`fetch_daily_legal_provisions(date)` is the whole day — every legal
provision published on it (title, `codNota`, `pagina`...) as one flat list in
publication order, each note naming the `edicion` it appeared in, from SIDOF
and, when SIDOF has nothing for that day, from the DOF's own website:

```python
from nota2md import fetch_daily_legal_provisions
import datetime as dt

for nota in fetch_daily_legal_provisions(dt.date(2026, 7, 15)):
    print(nota["edicion"], nota["codNota"], nota["titulo"])
```

It is `dofjson.fetch_daily_legal_provisions`, re-exported (issue #180, the
same pattern as `legal_provisions_titles`). It also takes a day already in
hand instead of a date, in which case nothing is fetched. The underlying
`dofjson.get_notas()` answers the day keyed by edition
(`NotasMatutinas`/`NotasVespertinas`/`NotasExtraordinarias`) — the wire shape
of both sources — so indexing one of those keys silently drops the rest of
the day; this flattens all three, in publication order (issue #169).

### `get_document` — a note whose text is already Markdown

`dofjson.get_nota(codNota)` answers the note's record with its digital text
in `cadenaContenido`, as DOF HTML. `get_document` is that same record with
`cadenaContenido` holding the **Markdown** instead — every other key
(`codNota`, `titulo`, `fecha`, `fuente`, `codDiario`, page numbers...) passed
through untouched, so it can go anywhere a `get_nota` record can, including
as `legal_provisions`' own `nota` argument:

```python
from nota2md import get_document

documento = get_document(5793655)
documento["titulo"]            # unchanged
documento["cadenaContenido"]   # Markdown, not HTML
```

This is the package's single note-to-Markdown step (issue #170): the pairing
of `cadenaContenido` with `html_to_markdown` is spelled out here and nowhere
else. Given a record already in hand, the call is pure and offline, and the
dict passed in is never mutated:

```python
documento = get_document(nota=fetch_nota(5793655))
```

A note with no digital text (scanned: the DOF has digital text from 2 January 1973, incomplete until 1998 (about one note in eight missing in 1973-1989) and complete from 1999) comes back with
`cadenaContenido` as it was — `None` or empty, and no error raised. It is not
silently OCR'd: OCR is `document2md`'s heavy path, and `legal_provisions` already
owns the decision of when to take it. `html_to_markdown` itself stays public,
as the string-to-string primitive this is built on.

### The SCJN path — a law's consolidated text at each reform

Since v0.5.0, `legal_provisions` answers **the whole law, not the reform
decree**, whenever it can. The SCJN's legislative database keeps, for every
reform of every federal law, a snapshot of the law's consolidated text
exactly as it read right after that reform; those snapshots are crawled —
through the SCJN's own SCOW JSON API since issue #172, which replaced the
legacy WebForms Buscador and, unlike it, indexes laws as new as the LEY
FEDERAL DE CINE Y EL AUDIOVISUAL — and published as the
[`scjn-leyes`](https://github.com/legistlan/scjn/releases/tag/scjn-leyes)
release, which holds SCJN data only: a snapshot's text and its dates, no `codNota`.
The link from a snapshot to the DOF note that published it is `nota2md`'s own (see
[the link](#the-link-between-a-snapshot-and-its-dof-note)). A `codNota` that link
file links to a snapshot is answered straight out of the release — which is what
[`reconstruct_legal_provisions`](#reconstruct_legal_provisions--a-laws-current-text-from-its-dof-legal-provisions)
otherwise has to *infer* by replaying every reform decree in order.

**The SCJN is not an official source of legal text.** dof.gob.mx/SIDOF is.
Every file this path writes therefore keeps the corpus' own provenance header
(`fuente: scjn`, `ordenamiento`, `fecha_publicacion`, …) intact, and lands
under a different name — so the file alone says where it came from:

| | file written | with no `outdir` (v0.5.0) |
|---|---|---|
| SCJN path | `outdir/{slug}-{fecha}.md` (e.g. `lfca-05-01-1999.md`) | `<CACHE_DIR>/scjn-leyes/md/{slug}-{fecha}.md` |
| every DOF path | `outdir/nota-{codNota}.md` (unchanged) | `<CACHE_DIR>/dof/nota-{codNota}.md` |

```python
from nota2md import legal_provisions

# no outdir at all: written into nota2md's cache, path returned (v0.5.0)
legal_provisions(4967917)     # -> <CACHE_DIR>/scjn-leyes/md/lfca-05-01-1999.md

# default: the whole law at that reform, if the corpus covers this codNota
legal_provisions(4967917, "output")                  # -> output/lfca-05-01-1999.md

# the original source, always — DOF/SIDOF, with OCR/reconstruction as needed
legal_provisions(4967917, "output", source="dof")    # -> output/nota-4967917.md
```

A `codNota` whose decree reformed several laws at once resolves to more than
one law, and that raises `ValueError` listing the candidates rather than
picking one; say which with `instrumento="<slug>"`. A `codNota` no snapshot is
linked to, and a missing link file, fall back to the DOF path silently (no link
file is the normal state until a `scjn-dof-links` release exists); a tarball not
cached or a network failure reading the release fall back too, with a
`warnings.warn`, so that fallback is never silent.

Three readers of the release are exported for working with the corpus directly:

```python
from nota2md import (
    download_scjn_leyes_catalog,
    download_scjn_leyes_corpus,
    download_scjn_leyes_index,
)

indice = download_scjn_leyes_index()          # {"instrumentos": {slug: {"nombre", "snapshots", ...}}}
lfca = download_scjn_leyes_corpus("lfca")     # every snapshot of one law

# which federal laws exist, their name and their freshness
catalogo = download_scjn_leyes_catalog(freshness=False)
# -> [{"abrev": "ccf", "nombre": "CÓDIGO Civil Federal"}, ...]  (315 laws)
```

`download_scjn_leyes_catalog` is the federal-law **catalogue**: one
`{"abrev", "nombre", "actualizado", "materia", "vigencia", "resumen"}` dict
per law, sorted by `abrev`.
`abrev`/`nombre` come from the release's index; `actualizado` — the date of
the law's most recent reform as of the crawl — comes from each law's own
`estado.json`, and is **absent** rather than null for the three laws that
have none (absent means "freshness unknown, always review"). Reading
`actualizado` means opening one tarball per law, so `freshness=False`
answers off the index alone; run `nota2md download federal-laws` first (see
below) and the default costs no request either.

`materia`/`vigencia`/`resumen` (issue #215) are the SCJN's own subject
classification, in-force status (`VIGENTE`, `ABROGADO (A)`, … — seven
values, not a boolean) and one-paragraph abstract of the law. One value per
law, not per reform, read off the index like `nombre`, so they survive
`freshness=False` too; each is absent rather than null for a law the SCJN
has no value for.

Beware one thing if you are joining this against a catalogue of your own: the
release slug is the *normalized* `abrev`, so the 14 laws whose abbreviation
carries an underscore (`lif_2026`, `pef_2026`, `ligie_2022`, `reg_senado`,
the `lrart*`/`lrf*` reglamentarias …) come back hyphenated. Match on
`scjn.catalog.slug_instrumento` and keep your own `abrev`.

A fourth reader, `iter_current_federal_laws`, answers a narrower question
lazily instead of loading a whole law's history to answer it: not "every
snapshot", just the *current* text of every federal law, one at a time.

```python
from nota2md import iter_current_federal_laws

# run `nota2md download federal-laws` first to avoid downloading on the fly
for ley in iter_current_federal_laws():
    print(ley["slug"], ley["fecha_publicacion"], len(ley["markdown"]))
```

Each item is `{"slug", "nombre", "materia", "vigencia", "resumen",
"fecha_publicacion", "archivo", "markdown", ...}` — the law's newest
snapshot plus that law's own classification (issue #215: stratify by
`materia`, keep only `VIGENTE`, without a second pass), picked by `fecha_publicacion`
without decoding any of its other snapshots or its `notas/`. `slugs=[...]`
narrows the laws visited (and their order); left out, it walks every law the
release currently ships a tarball for. It is a generator: iterating one law
at a time never opens more than one `<slug>.tgz`, so consuming the whole
corpus this way never holds more than one law in memory.

#### The link between a snapshot and its DOF note

A `codNota` is a DOF concept, so the link lives here, in `nota2md.snapshot_links`, and not in
`scjn`. A snapshot is linked by a ladder of named rules, one rule per issue; today there are three.
Rule 1, `unique_same_day_title`: *A snapshot is linked to a DOF note when that note was published on the
snapshot's `fecha_publicacion`, its title contains the instrument's name, it is the only note of
that day whose title does, and the instrument has no other snapshot dated that day.* Rule 2,
`unique_same_day_decree_text`, is for a decree that reforms many laws and names them in its text, not
its title: *A snapshot that no title names is linked to a DOF note of that day whose title opens with DECRETO or LEY when the full text of every such note is at hand and exactly one of those texts contains the instrument's name.* Rule 3, `unique_same_day_text`, works on every day, with or
without a decree (an amount update published in a "Resolución Miscelánea Fiscal"): *A snapshot still unlinked, because no title names it and no DECRETO or LEY note cites it, is linked to a DOF note when the full text of every note of that day is at hand and exactly one of those texts contains the instrument's name.* Every
snapshot gets exactly one reason, linked or not: `linked`, `date_not_in_titles`,
`no_title_names_it`, `several_titles_name_it`, `same_day_snapshots`, `no_decree_text_cites_it`,
`several_decree_texts_cite_it`, `no_text_cites_it`, `several_texts_cite_it` or `before_digital_text`.
The last is final and comes from the date: the DOF has digital text only from 2 January 1973
(`DIGITAL_TEXT_START`), so a snapshot dated earlier that no title names ends there, and rules 2 and 3
are tried only from that day on. A link records its rule, its
`codNota` and the note's title; an unlinked snapshot records its candidates.

The links are one gzip JSON per SCJN collection (`leyes`, `reglamentos`, `lineamientos`,
`tratados`, `estatutos`) under `<CACHE_DIR>/scjn-dof-links/`, written by
`scripts/link_scjn_snapshots.py`, which also writes a `REPORT.md` that a person reads before the
next rule is planned. `legal_provisions` reads the `leyes` file only. `nota2md.linking` and
`scripts/enlaza_scjn_legislacion.py`, the first linker, are legacy and untouched.

#### Cache

Since issue #209, the release assets the SCJN path reads live in the `scjn`
package's **own** cache directory, not `nota2md`'s:

```
<SCJN_CACHE_DIR>/scjn-leyes/indice-global.json.gz
<SCJN_CACHE_DIR>/scjn-leyes/<slug>.tgz
```

`SCJN_CACHE_DIR` defaults to the OS per-user cache directory (`~/.cache/scjn`
on Linux), overridable with `$SCJN_CACHE_DIR` or by reassigning
`scjn.cache.CACHE_DIR` — see [the `scjn` package](https://github.com/legistlan/scjn) for the readers
themselves. Every reader is disk-only: none of them download on demand, so a
`cache_dir` passed to `legal_provisions`/`download_scjn_leyes_corpus`/etc.
either names a directory explicitly (used as-is, both for this release and
for `nota2md`'s own output) or is left out, in which case `scjn.cache.CACHE_DIR`
is what gets read — `cache_dir=None` no longer means "skip the cache,
download into memory" for this path (it still does for the DOF path's own
cache, see `nota2md.cache`). `refrescar=True` is now the *downloader*'s flag
(`download_scjn_leyes_assets`, or `scjn download`/`nota2md download
federal-laws`) — an asset already on disk is a hit **by file name, never
revalidated**, since this corpus is only ever republished by hand.

### Usage

```bash
# no --outdir: written into nota2md's cache, path printed
nota2md 5793655

# the law's consolidated text from the SCJN corpus when it covers this
# codNota, otherwise the DOF (HTML when available, else OCR)
nota2md 5793655 --outdir output

# the original source only: DOF/SIDOF, never the SCJN
nota2md 5793655 --source dof --outdir output

# one decree, several laws: say which one
nota2md 5793655 --instrumento lft --outdir output

# cache: a directory of your own, or none at all
nota2md 5793655 --cache-dir /mnt/datos/nota2md --outdir output
nota2md 5793655 --cache-dir none --refrescar --outdir output

# fetch the whole SCJN corpus up front instead of asset by asset on demand
# (see `nota2md download` below)
nota2md download federal-laws

# force the scanned-image + OCR path, sourcing the next legal provision's
# title from a saved notas index (avoids an extra request; works offline)
dofjson 2026-07-15 --outdir output          # writes 15072026-notas.json
nota2md 5793655 --source image --notas output/15072026-notas.json --outdir output

# force the PDF + OCR path (edition PDF sliced to the legal provision's pages)
nota2md 5793655 --source pdf --notas output/15072026-notas.json --outdir output
```

Programmatically:

```python
from nota2md import legal_provisions

legal_provisions(5793655, "output")                 # SCJN if covered, else DOF
legal_provisions(5793655, "output", source="dof")   # -> output/nota-5793655.md
```

The HTML path needs only `beautifulsoup4`; the image and PDF paths additionally
need `document2md` (and mineru), imported lazily so the HTML path works without them.

### Batch conversion — reusing one OCR server across many legal provisions

Left alone, every `legal_provisions(..., source="image"|"pdf")` call manages
its own OCR server as needed. Building many legal provisions in one run
(e.g. every legal provision in a law's `historial` that has no HTML) can
instead share one already-warm `mineru-api` server across all of them, by
passing an already-`__enter__`'d `document2md.BatchConverter` as `converter`:

```python
from document2md import BatchConverter
from nota2md import legal_provisions

with BatchConverter() as ins:
    for cod_nota in codigos_sin_html:
        legal_provisions(cod_nota, "output", source="image", converter=ins)
```

This is the same `BatchConverter` [`document2md`](https://github.com/legistlan/document2md) itself uses to
convert any batch of documents — DOF-sourced or not.

## `reconstruct_legal_provisions` — a law's current text from its DOF legal provisions

Builds a law's current (vigente) text from nothing but its DOF legal
provisions: starts from the original publication and replays each reform
decree's own "se
reforma/adiciona/deroga el artículo N... para quedar como sigue" instruction
on top of it, article by article — filling back in, from the article's own
previous text, every fracción or inciso a reform elides with "..." instead of
repeating. It never reads anyone else's consolidated text of the law:
`tests/test_leyes_44.py` checks it against the SCJN's own consolidated text at
each law's most recent reform, over 42 real federal laws, and that test says in
full what the check does and does not establish (issue #188).

The SCJN corpus becoming `legal_provisions`' default source (issue #117) does
not retire this function (issue #129's audit): the corpus covers nothing outside
federal laws and only the reforms a link file links to a `codNota` — so
replaying a law's own reform decrees remains the only route for everything it
does not reach, as well as the independent cross-check on what it does.

```python
from nota2md import reconstruct_legal_provisions

# a law's own historial: [5592105, 5730586, ...] — oldest first, index 0 the
# original publication (see the link file of `nota2md.snapshot_links` for where
# a law's own historial list comes from).
dest = reconstruct_legal_provisions(
    [5592105, 5730586], "output", nombre_ley="LEY de Amnistía",
)
print(dest.read_text(encoding="utf-8"))   # -> output/ley-5592105.md
```

Each legal provision it needs is fetched through `legal_provisions` into the
same `outdir`, as `nota-{codNota}.md` — a legal provision already there from
an earlier call (this law's own previous run, or another law's sharing the
same `outdir`) is read back from disk instead of fetched again.

`nombre_ley` (the catalogue's own `nombre`, e.g. `"LEY de Amnistía"`) scopes
every legal provision to the one instrument among the several a single decree
may touch — pass it whenever a legal provision is shared with another law's
history, which nothing marks on its own (a decree that reformed several laws is
linked to a snapshot of each of them in the link file). Left out, a legal provision is assumed to concern only
this law, which holds for most of them but silently mixes in another law's
articles for the rest.

`source`, `min_confidence` and `keep_pages` are the same parameters
`legal_provisions` itself takes, forwarded as-is to the call made for every
legal provision in the history. The default here is `source="html"`, not
`legal_provisions`'s own `"auto"`: the article-merge this function does
(`_fusiona_articulo`) was designed and checked against HTML-derived
Markdown, so a legal provision missing `cadenaContenido` still fails by
default. Passing `source="image"` or `"pdf"` OCRs it instead of failing, but
the merge's behavior on OCR output has not been validated — review the
result before trusting it.

## `legal_provisions_titles` — every legal provision ever published, as titles

Implemented in [`dofjson.titulos`](https://github.com/legistlan/dofjson) and re-exported here so it sits
alongside the rest of `nota2md`'s entry points. Yields a compact `codNota` +
`titulo` + `fecha` + `codOrgaUno` record for every legal provision published
since 1917 (~1.2 million of them), streamed off the `notas-archivo` cache —
nothing is written, and a populated cache means no network at all (issue
#166; it used to write a `titulos.jsonl.gz` dataset):

```bash
nota2md download gazette-metadata    # populate the cache, once
```

```python
from nota2md import legal_provisions_titles

for titulo in legal_provisions_titles():
    ...
```

## `nota2md download` — putting the releases on disk

Everything above reads from the GitHub releases this project reads,
downloading whatever it needs on the fly. `nota2md download` fetches them
ahead of time instead, into the per-user cache directory each package already
uses — so a notebook, a batch run or an offline session finds them already
there, and no script has to be written first:

```bash
nota2md download federal-laws         # the scjn-leyes release (~320 MB, 315 laws)
nota2md download federal-regulations  # the scjn-reglamentos release (~76 MB, 1087 instruments)
nota2md download federal-guidelines   # the scjn-lineamientos release (~1.4 MB, 163 instruments)
nota2md download international-treaties  # the scjn-tratados release (~1,456 instruments)
nota2md download gazette-metadata     # the notas-archivo release (~59 MB, 117 assets)
nota2md download all                  # all five, each into its own cache
```

`federal-laws` brings down the index plus one tarball per law.
`--slug` (repeatable) narrows it to the laws you actually want; the index
always comes along, since the readers need it to find a law:

```bash
nota2md download federal-laws --slug lft --slug lfca
```

`federal-regulations`, `federal-guidelines` and `international-treaties` are
the same shape, but keyed by `id_ordenamiento` rather than slug — neither a
reglamento, a lineamiento nor a treaty has an `abrev` (the SCJN reissues one as a brand-new id rather than reforming
the previous one), so they take `--id` (repeatable), never `--slug`:

```bash
nota2md download federal-regulations --id 12345
```

Every subcommand is **idempotent**: an asset already on disk is matched by
file name and never revalidated, so a second run downloads nothing and
finishes in milliseconds. Each line of output says how many assets were
downloaded versus already cached, and names the directory written to:

```console
$ nota2md download federal-laws --slug lfca
[1/2] indice-global.json.gz: already cached
[2/2] lfca.tgz: already cached
scjn-leyes: 2 assets in /home/user/.cache/scjn/scjn-leyes (0 downloaded, 2 already cached)
```

Pass `--refrescar` to re-download over what is there — the only way a release
re-published under the same asset names reaches an already-populated cache.

### Where the data lands

The five releases keep **two separate cache directories**, by package: they
have different lifecycles, and clearing one must not clear the other.
`nota2md download` does not merge them; `all` is a shorthand for five
invocations, not a shared destination.

| | `federal-laws` (`scjn-leyes`) | `federal-regulations` (`scjn-reglamentos`) | `federal-guidelines` (`scjn-lineamientos`) | `international-treaties` (`scjn-tratados`) | `gazette-metadata` (`notas-archivo`) |
|---|---|---|---|---|---|
| Package | `scjn` | `scjn` | `scjn` | `scjn` | `dofjson` |
| Linux | `~/.cache/scjn/scjn-leyes/` | `~/.cache/scjn/scjn-reglamentos/` | `~/.cache/scjn/scjn-lineamientos/` | `~/.cache/scjn/scjn-tratados/` | `~/.cache/dofjson/` |
| macOS | `~/Library/Caches/scjn/scjn-leyes/` | `~/Library/Caches/scjn/scjn-reglamentos/` | `~/Library/Caches/scjn/scjn-lineamientos/` | `~/Library/Caches/scjn/scjn-tratados/` | `~/Library/Caches/dofjson/` |
| Windows | `%LOCALAPPDATA%\scjn\Cache\scjn-leyes\` | `%LOCALAPPDATA%\scjn\Cache\scjn-reglamentos\` | `%LOCALAPPDATA%\scjn\Cache\scjn-lineamientos\` | `%LOCALAPPDATA%\scjn\Cache\scjn-tratados\` | `%LOCALAPPDATA%\dofjson\Cache\` |
| Override | `$SCJN_CACHE_DIR`, or `scjn.cache.CACHE_DIR` | `$SCJN_CACHE_DIR`, or `scjn.cache.CACHE_DIR` | `$SCJN_CACHE_DIR`, or `scjn.cache.CACHE_DIR` | `$SCJN_CACHE_DIR`, or `scjn.cache.CACHE_DIR` | `dofjson.titulos.CACHE_DIR` |
| Per-run override | `--cache-dir DIR` | `--cache-dir DIR` | `--cache-dir DIR` | `--cache-dir DIR` | `--cache-dir DIR` |

The four SCJN releases share `scjn`'s own cache directory (a subdirectory
each, issue #209 moved them out of `nota2md`'s own cache — not the
`~/.cache/nota2md/scjn-leyes/` layout an earlier version of this table used
to show), while `notas-archivo` keeps `dofjson`'s. `--cache-dir` therefore
means a different thing depending on the subcommand — an `scjn` directory on
the first four, a `dofjson` one on `gazette-metadata` — which each
subcommand's own `--help` says plainly. `--cache-dir none` (valid on
`nota2md <codNota>`, where it means "skip the cache, download into memory")
is rejected on every `download` subcommand: each one exists to write a
release to disk, and "no cache" has nowhere to write.

`nota2md` reads nothing from `scjn-reglamentos`/`scjn-lineamientos`/
`scjn-tratados` itself — this verb is a convenience downloader for them, not a
sign that `nota2md`'s own build path consumes them (see the `scjn` package
for readers over those corpora).

From Python, the five downloads are `scjn.release.download_scjn_leyes_assets`,
`scjn.release.download_scjn_reglamentos_assets`,
`scjn.release.download_scjn_lineamientos_assets`,
`scjn.release.download_scjn_tratados_assets` and
`dofjson.download_dof_assets`.

## Installation

```bash
pip install nota2md          # legal_provisions' HTML path, plus reconstruct_legal_provisions
                              # and the scjn-leyes release readers
pip install nota2md[ocr]     # also pulls in document2md, for legal_provisions' image/PDF OCR paths
```

`dofjson`, `scjn`, `beautifulsoup4`, `platformdirs` and `requests` are hard dependencies and install
automatically, from PyPI: `nota2md` requires `scjn>=0.7.0` and `dofjson>=0.5.0`, the two packages of
the project it builds on, and a published package never carries a URL dependency. Publish order
across repositories is therefore `scjn` and `dofjson` before the `nota2md` release that raises their
floor, and [`document2md`](https://github.com/legistlan/document2md) before any `nota2md` whose `ocr`
extra requires it.

## The releases it reads

`nota2md` publishes no dataset of its own. It reads two releases owned by its dependencies, and
`nota2md download` is a convenience downloader for five:

| Release | Owner | What `nota2md` does with it |
|---|---|---|
| [`scjn-leyes`](https://github.com/legistlan/scjn/releases/tag/scjn-leyes) | `scjn` | the SCJN path of `legal_provisions`, the four re-exported readers, the snapshots the `codNota` linking links |
| [`notas-archivo`](https://github.com/legistlan/dofjson/releases/tag/notas-archivo) | `dofjson` | `legal_provisions_titles`, the DOF titles the linking matches against |
| `scjn-reglamentos`, `scjn-lineamientos`, `scjn-tratados` | `scjn` | downloaded by `nota2md download`, read by nothing here |

The links themselves (`scjn-dof-links`, one file per SCJN collection) are destined for a release of
this repository that does not exist yet; until then `scripts/link_scjn_snapshots.py --install` fills
the local store. `historial-legislativo` is this repository's one release, a frozen record: its notes are
[`.github/historial-legislativo.md`](.github/historial-legislativo.md), and nothing here can regenerate
its assets.

## The scripts

Five scripts live here because what they produce or read is this package's own:

- `scripts/link_scjn_snapshots.py` runs the ladder of `nota2md.snapshot_links` over the five cached
  SCJN collections (`laws`, `regulations`, `guidelines`, `treaties`, `bylaws`) and writes
  one `<collection>.json.gz` link file per collection and a `REPORT.md` (a summary table, the
  instruments with the most unlinked snapshots, seeded samples of linked and unlinked
  snapshots, and every link of rules 2 and 3). It reaches the network only to fetch the texts of the
  notes rules 2 and 3 need (for `laws` unless `--text-collection` adds others), cached under
  `<outdir>/notes/`, the DECRETO and LEY notes first; `--decree-texts-only` fetches only those,
  `--no-fetch` keeps it offline, `--max-fetch-seconds N` bounds the fetching.
  `--install` also copies the files into the link store `legal_provisions` reads.
- `scripts/diagnose_unlinked_snapshots.py` says why the rules left snapshots unlinked (by default
  `no_text_cites_it`). Offline, it links nothing: it matches each instrument's name approximately in
  the day's titles and cached texts, decides one cause per snapshot (a renamed law or wording variant,
  an acronym, a partial match, no match, or a day with no digital text) and writes `FOLLOWUP.md` (counts,
  the name variants found, the options to link them with their reach) and `followup.csv` for manual
  follow-up, whose `verified_codNota` and `comment` columns survive a rerun.
- `scripts/enlaza_scjn_legislacion.py` (the legacy linker, `nota2md.linking`) matches every SCJN snapshot a crawl downloaded to the DOF
  `codNota` that published it (`nota2md.linking`), writing one `indice.json` per law. It is step 4
  of `scjn`'s crawl process, run against that repository's crawl workspace (`--outdir`); a
  `codNota` is a DOF concept, so the linking lives here and not in `scjn`.
- `scripts/fetch_federal_law_metadata.py` records each federal law's `materia`, `vigencia` and
  `resumen` from the SCJN's own search, matched by `idOrdenamiento`, into the crawl's `estado.json`
  files and the published `indice-global.json.gz`; the `gh release upload` line it prints names
  the releases' owner (`scjn.release.release_repository`).
- `scripts/regenera_fixtures_leyes.py` rewrites `tests/fixtures/leyes/` from the `scjn-leyes`
  release: the ground truth `tests/test_leyes_44.py` compares a reconstruction against. It reads
  `codNota` off corpus snapshots, which `scjn` 0.7.0 no longer carries, so it cannot run until it
  reads the link store.

They import `nota2md` from the repository root and `scjn`/`dofjson` from PyPI; a clone needs no
`pip install -e .` to run them.

## Tests

```bash
pip install -e ".[test]"
pytest tests --ignore=tests/test_leyes_44.py
```

The ignored file reconstructs the 42 laws the reconstruction was designed against from their DOF
decrees, fetched for real, and makes network calls; CI runs it in its own `network` job. The four
tests of `test_builder.py` that patch `document2md.converter.*` skip themselves when the `ocr` extra
is not installed (`pip install -e ".[test,ocr]"` to run them; `document2md` has no `onnxruntime`
wheel for macOS x86_64).

| File | What it covers |
|---|---|
| `test_builder.py` | `legal_provisions`: the HTML, image and PDF paths |
| `test_builder_scjn.py` | the dispatcher between the SCJN corpus and the DOF |
| `test_cache.py` | `nota2md.cache`: what `nota2md` derives and keeps |
| `test_cli.py` | the console script, `nota2md download` included (one parametrised set for the three id-keyed subcommands) |
| `test_docs.py` | every module has one `automodule`; the CLI page names every option; no tracked file names the former owner |
| `test_html_converter.py` | the HTML-to-Markdown converter |
| `test_leyes.py` | `reconstruct_legal_provisions` |
| `test_leyes_44.py` | reconstruction against the reference laws (network) |
| `test_link_scjn_snapshots.py` | `scripts/link_scjn_snapshots.py`: the core, the note-text cache, the report, whole runs (fetcher injected) |
| `test_linking.py` | the legacy linker (`nota2md.linking`) |
| `test_snapshot_links.py` | `nota2md.snapshot_links`: rules 1 and 2, the link store, the `codNota` lookup |
| `test_packaging.py` | `[tool.uv] cache-keys` lists `nota2md/__init__.py`, where the dynamic version lives |

Shared helpers live in `tests/conftest.py`, one definition each. After merging or deleting tests,
compare line coverage per file by the *set* of covered lines (`pytest --cov=nota2md
--cov-report=json`): a line covered before and not after is a lost test.

## Development

```bash
pip install -e ".[test]"
pytest tests --ignore=tests/test_leyes_44.py
scjn download --slug lfca                                                  # what the doctests read
python -m sphinx -n -W --keep-going -b html docs/source docs/build/html   # the strict build
python -m sphinx -b doctest docs/source docs/build/doctest                # the examples, network included
quarto render website                                                     # the user site
python scripts/check_package_versions.py                                  # the local version is one step ahead of PyPI
```

`nota2md` was one package of a monorepo, `packages/nota2md`, until 11 November 2026 (monorepo commit
`f403872b1`); this repository carries that history, filtered to the package's own files, its three
scripts, its documentation page and the notes of its one release, so `git log` and `git blame` reach
back to the first commit. A `#N` in a commit message, a comment or a docstring is an issue of that
monorepo.

## License

Apache 2.0, see [`LICENSE`](LICENSE).
