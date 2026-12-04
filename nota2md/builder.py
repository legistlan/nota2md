"""Build the Markdown of a single legal provision, identified by its codNota.

Four sources feed the same output, and legal_provisions() picks between them:

* **SCJN** — the default, and the only one that is not the DOF's own text:
  when the `scjn-leyes` release (issue #128) covers this codNota, that is,
  when the `leyes` link file of `nota2md.snapshot_links` links a snapshot to
  it (no link file means no coverage, and no warning), the result is the SCJN's consolidated text of the *whole
  law* as it read right after this reform, instead of the reform decree the
  DOF published (issue #117). It is read from a per-law tarball — no SIDOF
  request at all — and written with its ``fuente: scjn`` header intact,
  because the SCJN is not an official source of legal text. ``source="dof"``
  turns this path off and goes to the original source.
* **HTML** — when the note carries digital text (``cadenaContenido``), it is
  converted directly with get_document(), the package's one note-to-Markdown
  step (itself html_converter.html_to_markdown()). This is the
  preferred path: clean, already scoped to the one note, and needs no OCR.
  A note SIDOF does not have at all (see dofjson.dofweb: whole days are
  missing from its dataset) is looked up on the DOF's website instead, which
  serves the same HTML — so the HTML path covers those notes too, and it is
  the only path that does: the OCR paths start from SIDOF metadata the lost
  notes have no record in.
* **Image** — the note's scanned page image(s) are downloaded
  (dofjson.download_nota_imagenes), OCR'd to Markdown (document2md).
* **PDF** — the note's own PDF (the edition PDF sliced to the note's pages, via
  dofjson.download_nota_pdf) is OCR'd to Markdown (document2md).

Both OCR paths then slice the result down to the single note with
document2md.cutter.cut_markdown_by_titles(), using the note's own title and the
next note's title from the per-day index as boundaries (a page/PDF usually
holds more than one note). They are available for every note — including
those that also have HTML — which is why dofjson downloads images/PDF
regardless of ``existeHtml``. document2md.cutter is only imported once an OCR path
actually runs (see _load_converter()), same as the rest of document2md — it is an
optional dependency, so the HTML-only path stays lightweight.

Issue #129 asked whether the SCJN corpus, now that it is the default source,
makes the OCR paths (and document2md with them) obsolete for laws predating the
DOF's HTML era. It does not: a codNota is what `legal_provisions` is asked
for, only the snapshots `nota2md.snapshot_links` links to one can be answered
from the corpus, and the SCJN has no text at all for the older reforms. For
those, and for every instrument outside `leyes` (reglamentos, tratados, NOMs,
and everything the SCJN does not catalogue at all), the image/PDF OCR path is
still the only way to get a Markdown at all. Kept. How many `leyes` snapshots
carry a link is what the report of `scripts/link_scjn_snapshots.py` measures,
and it changes with every rule added to the ladder, so no figure is kept here.

Passing `converter` (a document2md.BatchConverter already `__enter__`'d by the
caller) lets a batch of legal_provisions() calls share one already-warm
mineru-api server instead of each OCR path starting and stopping its own —
see BatchConverter's own docstring.
"""
import datetime as dt
import warnings
from pathlib import Path

import dofjson
import requests
from dofjson import fetch_daily_legal_provisions  # noqa: F401  (re-exported)
from dofjson.notas import notas_de_la_edicion

from nota2md import cache
from nota2md.cache import SIN_CACHE_DIR
from nota2md.html_converter import html_to_markdown
from nota2md.snapshot_links import localiza_codNota, snapshot_de_codNota
from scjn.release import AssetNotCached, markdown_de_snapshot


def titulo_siguiente(nota: dict, notas_del_dia) -> str | None:
    """The title of the note published right after `nota` (in codNota order),
    skipping title-less stub/twin entries. This is the boundary at which
    `nota` ends on its shared page — see cut_markdown_by_titles().

    Only the notes of `nota`'s own edition are in play: a page number restarts
    with each edition, so the morning note that follows in codNota order says
    nothing about where an evening note ends. That per-edition list is
    `dofjson.notas.notas_de_la_edicion` — the one place `EDICION_LISTAS` is
    looked up (issues #169/#180)."""
    ordenada = notas_de_la_edicion(nota, notas_del_dia)
    idx = next(
        (i for i, n in enumerate(ordenada) if n["codNota"] == nota["codNota"]), None
    )
    if idx is None:
        return None
    for siguiente in ordenada[idx + 1 :]:
        if siguiente.get("titulo"):
            return siguiente["titulo"]
    return None


def fetch_nota(cod_nota: int, fecha: dt.date | None = None) -> dict:
    """A note's get_nota() record, from SIDOF when it has it and from the DOF
    website when it does not — see dofjson.get_nota(), the package's unified
    entry point for both sources. A note found there says so in its
    `fuente`, and carries no codDiario/codEdicion/pagina: only the HTML path
    can build it (see the module docstring).

    `fecha` is forwarded to dofjson.get_nota() as-is, for the codigos
    (1999-2000) the website only resolves alongside their own date (issue
    #109/#111) — pass it when it is already known."""
    return dofjson.get_nota(cod_nota, fecha=fecha)


def get_document(cod_nota: int | None = None, fecha: dt.date | None = None,
                 *, nota: dict | None = None) -> dict:
    """The same record `dofjson.get_nota()` returns, but with
    `cadenaContenido` holding the note's **Markdown** instead of its DOF HTML.

    Every other key (`codNota`, `titulo`, `fecha`, `fuente`, `codDiario`, page
    numbers...) is passed through untouched, so a `get_document` record can go
    anywhere a `get_nota` one can — including as `legal_provisions`' own
    already-fetched `nota` argument. This is the single note-to-Markdown step
    of the package: nothing else pairs `cadenaContenido` with
    html_to_markdown() by hand (issue #170).

    Given `cod_nota`, the record is fetched with fetch_nota() — SIDOF, falling
    back to the DOF website, with `fecha` forwarded for the 1999-2000 codigos
    the website only resolves alongside their date (issue #109). Given a
    record already in hand (`nota=`), the call is pure and offline; the dict
    passed in is never mutated, a copy is returned.

    A note with no digital text (scanned: the DOF has digital text from 2 January
    1973, incomplete until 1998 and complete from 1999) comes back with
    `cadenaContenido` left as it was — None or empty, and no error. It is not
    silently OCR'd: OCR is document2md's heavy path, and legal_provisions() already
    owns the decision of when to take it.
    """
    if nota is None:
        if cod_nota is None:
            raise TypeError("get_document() necesita cod_nota o nota")
        nota = fetch_nota(cod_nota, fecha=fecha)
    documento = dict(nota)
    if documento.get("cadenaContenido"):
        documento["cadenaContenido"] = html_to_markdown(documento["cadenaContenido"])
    return documento


def _cache_dir_scjn(cache_dir):
    """`legal_provisions`'s own `cache_dir` (`nota2md.cache.SIN_CACHE_DIR`,
    an explicit path, or `None`), translated into what `scjn.release`'s
    readers understand: an explicit path is forwarded unchanged (so
    `legal_provisions(cache_dir=mypath)` keeps reading/writing under the same
    tree it always has), while `SIN_CACHE_DIR` and `None` both become `None`
    — "use `scjn.cache.CACHE_DIR`", never `nota2md`'s own default or its
    now-removed "no cache" mode (issue #209; `scjn.release` has no equivalent
    of `cache_dir=None` meaning "skip the cache")."""
    if cache_dir is SIN_CACHE_DIR or cache_dir is None:
        return None
    return cache_dir


def _links_dir(cache_dir):
    """Where the link store is read for a `legal_provisions` call: the
    explicit `cache_dir` the caller named (the store is the
    ``scjn-dof-links/`` folder of that same tree, like `md/`), otherwise
    `nota2md.cache.CACHE_DIR`. Not the `scjn` cache `_cache_dir_scjn` gives:
    the link files and the release assets are two separate directories."""
    return SIN_CACHE_DIR if cache_dir is None else cache_dir


def _snapshot_scjn(cod_nota, instrumento, cache_dir):
    """The SCJN's consolidated law text for `cod_nota`, or None when there is
    none to be had — including when it is simply not cached yet.

    The SCJN path is an improvement over reconstructing the law from the DOF,
    not a hard dependency of building a note: an asset not cached
    (`scjn.release.AssetNotCached`) must not turn a `legal_provisions` call
    that would otherwise have succeeded into a traceback. It falls back to
    the DOF path, but with `warnings.warn` so the fallback is never silent. A
    `ValueError` — the ambiguous codNota of issue #117's D4 — does propagate:
    that one is answerable, by passing `instrumento`, and guessing on the
    caller's behalf is exactly what it is there to prevent."""
    return _con_fallback_dof(
        cod_nota,
        lambda: snapshot_de_codNota(
            cod_nota, instrumento=instrumento, cache_dir=_cache_dir_scjn(cache_dir),
            links_dir=_links_dir(cache_dir),
        ),
    )


def _localiza_scjn(cod_nota, instrumento, cache_dir):
    """Where the SCJN keeps `cod_nota`'s consolidated text, as
    ``(slug, archivo)``, or None — `_snapshot_scjn` without reading the
    tarball, for the `outdir=None` path that only needs the file name to know
    whether it already has that snapshot on disk. Same fallback rules."""
    return _con_fallback_dof(
        cod_nota,
        lambda: localiza_codNota(
            cod_nota, instrumento=instrumento, cache_dir=_cache_dir_scjn(cache_dir),
            links_dir=_links_dir(cache_dir),
        ),
    )


def _con_fallback_dof(cod_nota, consulta):
    """Run `consulta` against the link store and the `scjn-leyes` release,
    turning "not cached yet" (`AssetNotCached`, or the `KeyError` of a link
    that names a file its tarball does not hold) and "release unreachable"
    into None (fall back to the DOF) with a warning — see `_snapshot_scjn`.
    A missing link file is not one of those: `consulta` answers None for it,
    the normal state until a `scjn-dof-links` release exists, and the DOF is
    used silently."""
    try:
        return consulta()
    except (KeyError, AssetNotCached) as exc:
        warnings.warn(
            f"el corpus de la SCJN no tiene en cache lo necesario para el "
            f"codNota {cod_nota} ({exc}); se usa el DOF como fuente",
            stacklevel=3,
        )
    except requests.RequestException as exc:
        warnings.warn(
            f"no se pudo leer el corpus de la SCJN para el codNota {cod_nota} "
            f"({exc}); se usa el DOF como fuente",
            stacklevel=3,
        )
    return None


def legal_provisions(
    cod_nota: int,
    outdir: str | Path | None = None,
    source: str = "auto",
    *,
    fecha: dt.date | None = None,
    nota: dict | None = None,
    notas_del_dia: dict | list[dict] | None = None,
    min_confidence: float = 0.6,
    keep_pages: bool = False,
    keep_mineru_output: bool = False,
    converter=None,
    instrumento: str | None = None,
    cache_dir=SIN_CACHE_DIR,
    refrescar: bool = False,
) -> Path:
    """Build the Markdown for `cod_nota` and write it into `outdir`; return
    that path.

    `outdir` is optional: left out, the note is written into `nota2md`'s own
    cache and its path returned (issue #165) — the caller asked *where this
    legal provision is*, and with the SCJN corpus already cached on disk there
    is no directory left for them to have to choose:

        >>> import nota2md
        >>> nota2md.legal_provisions(5788357)
        PosixPath('.../scjn-leyes/md/lfca-22-05-2026.md')

    `source` picks where the Markdown comes from:

    * "auto"  — the SCJN's consolidated text of the whole law as it read right
      after this reform, when the `scjn-leyes` release covers `cod_nota` with a
      link we are certain of (issue #117); otherwise the DOF: HTML when the
      note has it (``cadenaContenido``), else the scanned-image OCR path.
    * "dof"   — skip the SCJN entirely and build from the original source (the
      DOF/SIDOF), picking HTML-or-image the way "auto" used to.
    * "html"  — force the HTML path (a DOF path, so the SCJN is skipped too).
    * "image" — force OCR of the note's scanned page image(s).
    * "pdf"   — force OCR of the note's own PDF (the edition PDF sliced to the
      note's pages, via dofjson.download_nota_pdf).

    A note built from the SCJN is written as ``outdir/{slug}-{fecha}.md``,
    with its ``fuente: scjn`` provenance header intact — the SCJN is not an
    official source of legal text, and whoever reads the result has to be able
    to tell that from the file alone. Every DOF path keeps writing
    ``outdir/nota-{cod_nota}.md``, unchanged.

    With no `outdir`, those two destinations become
    ``<CACHE_DIR>/scjn-leyes/md/{slug}-{fecha}.md`` and
    ``<CACHE_DIR>/dof/nota-{cod_nota}.md`` (see `nota2md.cache`). The SCJN one
    is a cache proper — a file already there is returned without opening the
    tarball or touching the network — while the DOF one is rebuilt on every
    call, since ``nota-{cod_nota}.md`` carries no version and the HTML/OCR it
    is built from can change. ``cache_dir=None`` ("no cache") together with no
    `outdir` leaves nowhere to write, and raises `ValueError`.

    `instrumento` (a law's slug) picks which law is meant when one decree
    reformed several at once; without it that case raises `ValueError` listing
    the candidates. `cache_dir` names where the SCJN path reads/writes: an
    explicit path is used for both the `scjn-leyes` assets and this
    function's own `md/` output, exactly as before; left at its default or
    passed `None`, the release assets come from `scjn.cache.CACHE_DIR` (a
    separate directory from `nota2md`'s own — issue #209) while `md/` still
    lands under `nota2md.cache.CACHE_DIR`. Since #209, the SCJN path never
    downloads on demand — `scjn download`/`nota2md download federal-laws`
    populate `scjn.cache.CACHE_DIR` ahead of time, and a `codNota` that is not
    cached there falls back to the DOF (see below) rather than fetching it.
    `refrescar=True` only re-extracts an already-cached snapshot into this
    function's own `md/` output; it no longer re-downloads anything. All of
    `cache_dir`/`refrescar`/`instrumento` are ignored by the DOF paths.

    "image" and "pdf" both OCR with document2md and then slice the result to the one
    note; "auto" never selects "pdf" — it is opt-in. Pass `nota` to reuse an
    already-fetched get_nota() note, and `notas_del_dia` to supply the per-day
    index (e.g. a saved notas JSON) instead of fetching it — the OCR paths need
    it to find the next note's title (the cut boundary). Either day shape does:
    `get_notas()`'s per-edition dict, or the flat list
    `fetch_daily_legal_provisions()` returns (issue #180). `fecha` is forwarded
    to fetch_nota() when `nota` is not already given — needed for the
    codigos (1999-2000) the DOF website only resolves alongside their own
    date (issue #109/#111). `keep_pages` also
    writes the uncut, full OCR output next to the result as
    ``nota-{cod_nota}.full.md``. `keep_mineru_output` (OCR paths only) keeps
    mineru's own raw output — otherwise thrown away with its temp dir — under
    ``nota-{cod_nota}_mineru/``, for inspecting an OCR result that looks wrong.

    Pass an already-`__enter__`'d `document2md.BatchConverter` as `converter` (OCR
    paths only) to have this call reuse its already-warm mineru-api server
    instead of starting/stopping its own — the way to build a batch of notes
    without paying the OCR server's startup cost once per note:

        with document2md.BatchConverter() as ins:
            for cod_nota in codigos_sin_html:
                legal_provisions(cod_nota, outdir, source="image", converter=ins)

    Left as None (the default), a call still works exactly as before —
    document2md's own convert_images_to_markdown()/convert_to_markdown() manage
    whatever server they individually need.
    """
    if source not in ("auto", "dof", "html", "image", "pdf"):
        raise ValueError(
            f"source must be 'auto', 'dof', 'html', 'image' or 'pdf', got {source!r}"
        )

    if outdir is not None:
        outdir = Path(outdir)
        outdir.mkdir(parents=True, exist_ok=True)
    else:
        # Fails here, before any request, when there is no cache to write to.
        cache.directorio_de_salida(cache_dir)

    if source == "auto":
        destino = (
            _scjn_a_directorio(cod_nota, instrumento, cache_dir, outdir)
            if outdir is not None
            else _scjn_a_cache(cod_nota, instrumento, cache_dir, refrescar)
        )
        if destino is not None:
            return destino

    # Every remaining path is the DOF's own. "dof" only ever meant "not the
    # SCJN": from here on it picks HTML-or-image exactly as "auto" does.
    if source == "dof":
        source = "auto"

    if outdir is None:
        # Every DOF path — including the auxiliary artifacts of the OCR ones —
        # lands in the cache's own `dof/` directory, a sibling of the SCJN
        # corpus rather than a subdirectory of it (see `nota2md.cache`).
        outdir = cache.directorio_de_salida(cache_dir, *cache.SUBDIR_DOF)

    md_path = outdir / f"nota-{cod_nota}.md"

    if nota is None:
        nota = fetch_nota(cod_nota, fecha=fecha)

    if source == "html" or (source == "auto" and nota.get("cadenaContenido")):
        if not nota.get("cadenaContenido"):
            raise ValueError(
                f"nota {cod_nota} has no cadenaContenido; use source='image' or "
                f"'pdf' to OCR its scanned page(s) instead"
            )
        documento = get_document(nota=nota)
        md_path.write_text(documento["cadenaContenido"] + "\n", encoding="utf-8")
        return md_path

    if nota.get("fuente") == dofjson.FUENTE_WEB:
        raise ValueError(
            f"nota {cod_nota} was recovered from {dofjson.FUENTE_WEB} because SIDOF "
            f"does not have it; the {source!r} path needs SIDOF's codDiario and "
            f"page numbers, so only source='html' can build this note"
        )

    if source == "pdf":
        path_or_paths = dofjson.download_nota_pdf(cod_nota, outdir, nota=nota)
    else:
        path_or_paths = dofjson.download_nota_imagenes(cod_nota, outdir, nota=nota)

    if notas_del_dia is None:
        fecha = dt.datetime.strptime(nota["fecha"], "%d-%m-%Y").date()
        notas_del_dia = dofjson.get_notas(fecha)
    titulo = nota.get("titulo", "")
    titulo_sig = titulo_siguiente(nota, notas_del_dia)

    if converter is not None:
        # The caller already __enter__'d this BatchConverter — its mineru-api
        # server (if any) is already up; reuse it as-is, no new one to manage.
        return converter(
            path_or_paths, outdir, md_path.name, titulo, titulo_sig,
            min_confidence=min_confidence, keep_pages=keep_pages,
            keep_mineru_output=keep_mineru_output,
        )

    # No shared converter given: behave exactly as before BatchConverter
    # existed — convert_images_to_markdown()/convert_to_markdown() manage
    # whatever server a single call individually needs (none, for a single
    # PDF or page; their own short-lived one for a multi-page note), instead
    # of this call starting a BatchConverter's server for just itself.
    convert = _load_converter(
        "convert_to_markdown" if source == "pdf" else "convert_images_to_markdown"
    )
    convert(path_or_paths, md_path, keep_mineru_output=keep_mineru_output)
    return _cut_and_write(md_path, outdir, titulo, titulo_sig, min_confidence, keep_pages, cod_nota)


def _scjn_a_directorio(cod_nota, instrumento, cache_dir, outdir):
    """The SCJN's text for `cod_nota` written into `outdir`, or None when the
    corpus does not cover it."""
    snapshot = _snapshot_scjn(cod_nota, instrumento, cache_dir)
    if snapshot is None:
        return None
    slug, archivo, markdown = snapshot
    # `archivo` already carries issue #113's `-N` suffix for a law reformed
    # twice on one date, so `<slug>-<fecha>.md` is unique.
    destino = outdir / f"{slug}-{archivo}"
    destino.write_text(markdown, encoding="utf-8")
    return destino


def _scjn_a_cache(cod_nota, instrumento, cache_dir, refrescar):
    """The same, into ``<CACHE_DIR>/scjn-leyes/md/`` — the no-`outdir` path.

    Named exactly as the `outdir` one names it, and a hit by file name: a
    snapshot already materialized is returned without opening the tarball,
    the same rule the rest of the cache follows. `refrescar` re-extracts it
    from the (already on-disk) tarball even when a materialized copy already
    exists — since issue #209, it no longer means "re-download the release
    asset": no reader does that any more, only `download_scjn_leyes_assets`
    does."""
    ubicacion = _localiza_scjn(cod_nota, instrumento, cache_dir)
    if ubicacion is None:
        return None
    slug, archivo = ubicacion
    destino = cache.directorio_de_salida(cache_dir, *cache.SUBDIR_MD_SCJN) / f"{slug}-{archivo}"
    if destino.exists() and not refrescar:
        return destino
    markdown = markdown_de_snapshot(
        slug, archivo, cache_dir=_cache_dir_scjn(cache_dir), outline=False
    )
    return cache.escribe_texto(destino, markdown)


def _load_converter(name: str):
    # document2md (and mineru) are only needed for the OCR paths — import lazily so
    # the HTML path works without them installed.
    try:
        from document2md import converter
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RuntimeError(
            "the image/pdf path needs document2md (and mineru) installed; "
            "pip install document2md (or nota2md[ocr]), or use source='html'"
        ) from exc
    return getattr(converter, name)


def _cut_and_write(md_path, outdir, titulo, titulo_sig, min_confidence, keep_pages, cod_nota):
    """Shared tail of the OCR paths (no shared `converter`): read the full
    OCR Markdown at `md_path`, optionally keep it, then slice it down to
    just this note and overwrite."""
    from document2md.cutter import cut_markdown_by_titles

    full_markdown = md_path.read_text(encoding="utf-8")
    if keep_pages:
        (outdir / f"nota-{cod_nota}.full.md").write_text(full_markdown, encoding="utf-8")

    cut = cut_markdown_by_titles(
        full_markdown, titulo, titulo_sig, min_confidence=min_confidence
    )
    md_path.write_text(cut + "\n", encoding="utf-8")
    return md_path
