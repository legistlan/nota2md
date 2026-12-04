:mod:`nota2md`
===============

.. image:: https://github.com/legistlan/nota2md/actions/workflows/test.yml/badge.svg
        :target: https://github.com/legistlan/nota2md/actions/workflows/test.yml

.. image:: https://badge.fury.io/py/nota2md.svg
        :target: https://badge.fury.io/py/nota2md

.. py:module:: nota2md

Version |nota2md_version|. ``nota2md`` is one package of the Legistlan project
(the ``legistlan`` organization on GitHub), extracted from a monorepo in
November 2026 with its history. The developer references of the packages it
builds on are `legistlan.github.io/dofjson/dev
<https://legistlan.github.io/dofjson/dev/>`_, `legistlan.github.io/scjn/dev
<https://legistlan.github.io/scjn/dev/>`_ and `legistlan.github.io/document2md/dev
<https://legistlan.github.io/document2md/dev/>`_; every cross-reference below
to a name of theirs resolves there.

.. note::

   This page is the developer reference. Using the package is documented on
   the user site, `legistlan.github.io/nota2md <https://legistlan.github.io/nota2md/>`_.

:py:mod:`nota2md` is the entry point of the project for anyone who wants a
DOF note or a consolidated federal law as Markdown, and its largest package
— roughly 130
top-level functions and classes across :py:mod:`nota2md.builder`,
:py:mod:`nota2md.leyes`, :py:mod:`nota2md.snapshot_links`, :py:mod:`nota2md.linking`,
:py:mod:`nota2md.cache`, :py:mod:`nota2md.html_converter` and :py:mod:`nota2md.cli` — and the one
whose behaviour needs the most prose: :py:func:`~nota2md.builder.legal_provisions`
answers from the SCJN's consolidated text of the whole law by default and
only falls back to the DOF's own source; its release assets are cached in
**nota2md's own directory**, deliberately not :py:mod:`dofjson`'s (two
releases, two lifecycles); and a law's reform history *is* the
``scjn-leyes`` release itself, not a dataset of its own.

The SCOW JSON API client and the ``scjn-leyes`` release's own readers moved
to their own package, `scjn <https://legistlan.github.io/scjn/dev/>`__, in issues #206/#207/#209 —
``nota2md.scjn``/``nota2md.scjn_api`` no longer exist. What
``fuente: scjn`` means and what "reform N" now counts, plus the transport
and the readers themselves, are explained there; this page only keeps the
four reader names below because they are still re-exported off
:py:mod:`nota2md` (unchanged for a caller) and covers the one thing that is
genuinely this package's own: matching an SCJN snapshot to the DOF
``codNota`` that produced it (:py:mod:`nota2md.snapshot_links`), the seam between
the two sides that has to sit here rather than in :py:mod:`scjn`, since a
``codNota`` is a DOF concept. No ``scjn`` reader returns one (``scjn`` 0.7.0
holds SCJN data only).

The sections below are ordered the way a note's Markdown actually gets
built: :py:mod:`nota2md.builder` (the entry points, :py:func:`~nota2md.builder.legal_provisions`
and :py:func:`~nota2md.builder.get_document`), the four ``scjn`` readers re-exported
here, :py:mod:`nota2md.snapshot_links` (the ``codNota`` link: a ladder of named
rules, the link store and the lookup) and :py:mod:`nota2md.linking` (the first,
legacy linker), :py:mod:`nota2md.leyes`
(:py:func:`~nota2md.leyes.reconstruct_legal_provisions`, built on the DOF alone),
:py:mod:`nota2md.cache` (the on-disk cache this package's own output uses),
:py:mod:`nota2md.html_converter` (the one note-to-Markdown conversion step),
:py:mod:`nota2md.cli`. Every class and function is documented, including
private/internal helpers (leading-underscore names) — useful when extending
or debugging the package, though they are not part of its public API and can
change without notice. Tests are never documented here, including the
network test files excluded from the routine ``pytest`` run.

Every example below that touches the ``scjn-leyes`` corpus picks one law by
slug — ``lfca`` (LEY Federal de Cine y el Audiovisual), the same small law
(one snapshot as of this writing) ``scjn``'s own ``tests/test_release_red.py``
already uses, chosen there because it is small and because it is one of the
two laws the SCJN does not index at all (its snapshot was built by hand from
the DOF). The whole release is ~380 MB; a corpus example that walked all of
it would make the doctest job unaffordable.

``nota2md.builder`` — the entry points
------------------------------------------

>>> import datetime as dt
>>> import tempfile
>>> from pathlib import Path
>>> import nota2md
>>>
>>> outdir = Path(tempfile.mkdtemp())

:py:func:`~nota2md.builder.legal_provisions` answers from the SCJN only for a
``codNota`` the ``leyes`` link file of :py:mod:`nota2md.snapshot_links` links
to a snapshot; with no link file it goes to the DOF, silently. The examples
below need that file, so they write a one-entry one into a scratch ``nota2md``
cache directory first (``scripts/link_scjn_snapshots.py --install`` writes the real
ones), linking ``codNota`` 5788357 — the reform that published ``lfca``'s
only snapshot so far — to it. The ``scjn`` assets stay where ``scjn download``
put them:

>>> from nota2md import cache, snapshot_links
>>> cache.CACHE_DIR = Path(tempfile.mkdtemp()) / "nota2md"
>>> snapshot_links.clear_links_memo()
>>> _ = snapshot_links.write_links(
...     snapshot_links.links_directory(), "leyes",
...     {"lfca": {"nombre": "LEY Federal de Cine y el Audiovisual", "snapshots": [
...         snapshot_links.SnapshotLink(
...             "22-05-2026.md", "22-05-2026", codNota=5788357,
...             rule=snapshot_links.RULE_UNIQUE_SAME_DAY_TITLE, reason="linked")]}},
...     "2026-11-24T00:00:00+00:00")

With that, ``codNota`` 5788357 is answered from the SCJN by default, writing
``{slug}-{fecha}.md`` (the DOF path below writes ``nota-{codNota}.md``
instead):

>>> nota2md.legal_provisions(5788357, outdir).name
'lfca-22-05-2026.md'

With no ``outdir`` at all, the same call writes into ``nota2md``'s own
cache (:py:data:`nota2md.cache.CACHE_DIR` — **not** ``dofjson``'s) and
returns that path instead of raising for "nowhere to write":

>>> nota2md.legal_provisions(5788357)
PosixPath('.../scjn-leyes/md/lfca-22-05-2026.md')

``source="dof"`` skips the SCJN corpus entirely, even for a ``codNota`` it
covers, and builds from the original DOF source instead — HTML here, since
this note (an ordinary permit decree, not a codified law) has digital text:

>>> dest = nota2md.legal_provisions(4648702, outdir, source="dof")
>>> dest.name
'nota-4648702.md'
>>> dest.read_text(encoding="utf-8").startswith("DECRETO por el que se concede")
True

:py:func:`~nota2md.builder.get_document` is the one note-to-Markdown step
underneath the HTML path above — the same record :py:func:`dofjson.api.get_nota`
returns, with ``cadenaContenido`` converted to Markdown and every other key
passed through untouched:

>>> documento = nota2md.get_document(4648702)
>>> documento["fuente"]
'sidof'
>>> documento["cadenaContenido"].startswith("DECRETO por el que se concede")
True

:py:func:`~dofjson.api.fetch_daily_legal_provisions` and
:py:func:`~dofjson.titulos.legal_provisions_titles` are re-exported straight off
:py:mod:`dofjson` (``dofjson.api``/``dofjson.titulos``) rather than built
here — :py:mod:`nota2md` names them because a caller reaching for "this
package's nine entry points" should not have to know that two of them
live one package down:

>>> for provision in nota2md.fetch_daily_legal_provisions(dt.date(2024, 9, 15), cache_dir=None):
...     provision["edicion"], provision["codNota"]
('VES', 5738985)

>>> import itertools
>>> primeros = list(itertools.islice(nota2md.legal_provisions_titles(log=lambda *a: None), 2))
>>> primeros[0]["codNota"]
4430696

.. automodule:: nota2md.builder
   :members:
   :private-members:
   :undoc-members:

``scjn``'s readers, re-exported here
---------------------------------------

Four of :py:mod:`scjn`'s own entry points are still re-exported off
:py:mod:`nota2md` unchanged — the readers :py:func:`~nota2md.builder.legal_provisions`
itself calls into for the SCJN path above. See the `scjn developer docs
<https://legistlan.github.io/scjn/dev/>`__ for the full
explanation (what ``fuente: scjn`` means, what "reform N" counts, the
transport underneath, and every other reader :py:mod:`scjn.release`
publishes); this is only enough to confirm they still work the same from
here.

:py:func:`~scjn.release.download_scjn_leyes_index` reads the release's index —
one entry per law with its name, tarball, snapshot count and SCJN
classification — a few hundred KB against the corpus' 380 MB. It carries no
``codNota``: the link from a snapshot to the DOF note that published it is
:py:mod:`nota2md.snapshot_links`'s, below.

>>> indice = nota2md.download_scjn_leyes_index()
>>> sorted(indice.keys())
['coleccion', 'generado', 'instrumentos']
>>> indice["coleccion"]
'leyes'
>>> indice["instrumentos"]["lfca"]["nombre"], indice["instrumentos"]["lfca"]["snapshots"]
('LEY Federal de Cine y el Audiovisual', 1)

:py:func:`~scjn.release.download_scjn_leyes_corpus` reads one law's own tarball
whole — every snapshot with its file name, its ``fecha_publicacion`` and its
Markdown, oldest first:

>>> corpus = nota2md.download_scjn_leyes_corpus("lfca")
>>> corpus["slug"]
'lfca'
>>> [(s["archivo"], s["fecha_publicacion"]) for s in corpus["snapshots"]]
[('22-05-2026.md', '22-05-2026')]

:py:func:`~scjn.release.iter_current_federal_laws` yields the *current* text of
every federal law the release publishes — one tarball opened, its newest
snapshot read, and its bytes dropped before the next law, so walking the
whole corpus never holds more than one law in memory. ``slugs=["lfca"]``
bounds this example to the one law, the same way a real caller would
narrow it with ``--slug``:

>>> laws = list(nota2md.iter_current_federal_laws(slugs=["lfca"]))
>>> len(laws)
1
>>> laws[0]["nombre"]
'LEY Federal de Cine y el Audiovisual'
>>> laws[0]["fecha_publicacion"]
'22-05-2026'

Each law carries its own ``materia``/``vigencia``/``resumen`` too — the
SCJN's subject classification, in-force status and one-paragraph abstract,
one value per law rather than per snapshot (issue #215); see
the `scjn developer docs <https://legistlan.github.io/scjn/dev/>`__, where the
readers themselves live:

>>> laws[0]["materia"], laws[0]["vigencia"]
('ADMINISTRATIVO', 'VIGENTE')

:py:func:`~scjn.release.download_scjn_leyes_catalog` reads the federal-law
catalogue the release already publishes — the seed the Cámara de Diputados
used to be scraped for (issue #184). ``freshness=False`` skips every law's
own tarball (the default reads all ~315 of them, ~380 MB, for the
``actualizado`` freshness date) and answers off the index alone:

>>> catalogo = nota2md.download_scjn_leyes_catalog(freshness=False)
>>> len(catalogo) > 100
True
>>> next(e for e in catalogo if e["abrev"] == "lfca")
{'abrev': 'lfca', 'nombre': 'LEY Federal de Cine y el Audiovisual', 'categoria_ordenamiento': 'LEY', 'ambito': 'FEDERAL', 'pais': 'MÉXICO', 'materia': 'ADMINISTRATIVO', 'vigencia': 'VIGENTE'}

``resumen`` is missing from that entry rather than null: the SCJN publishes
no abstract for ``lfca``, and absent is how this catalogue says "no value"
(issue #215).

``nota2md.snapshot_links`` — the ``codNota`` link
------------------------------------------------------

The one SCJN-adjacent concern that legitimately needs both sides — SCJN
snapshots on one hand, DOF titles on the other — so it lives here rather
than in :py:mod:`scjn` (which holds SCJN data only): a ``codNota`` is a DOF
concept. A snapshot is linked by a ladder of named rules, one rule per issue,
each link records the rule that made it and the note's title, and every
snapshot is kept with the reason it was or was not linked. There are three rules
today: rule 1, the strictest, reads titles only; rule 2 reads the full text of
the day's DECRETO and LEY notes; rule 3 reads the full text of every note of the
day. Between rule 1 and rule 2 a gate, ``before_digital_text``, ends a snapshot
dated before ``DIGITAL_TEXT_START`` (2 January 1973, when the DOF starts to have
digital text) that no title names: final, and no rule that reads text is tried on
it.
``scripts/link_scjn_snapshots.py`` runs them over the five SCJN collections
(offline with ``--no-fetch``; otherwise it fetches note texts, for ``laws``, the
DECRETO and LEY notes first) and
writes the link files and a report a person reviews before the next rule is
planned. The files live under
:py:data:`nota2md.cache.CACHE_DIR` ``/scjn-dof-links/`` and are read back by
:py:func:`~nota2md.snapshot_links.localiza_codNota`, the lookup
:py:func:`~nota2md.builder.legal_provisions` makes on every ``source="auto"``
call; with no link file it answers from the DOF. Not part of
:py:mod:`nota2md`'s ``__all__``.

Rule 1 on a hand-written day of three DOF titles needs no cache. The
instrument below is named by exactly one of them, so its snapshot is linked;
the second instrument is named by two, so it is not (and a note that names no
instrument links nothing):

>>> from nota2md.snapshot_links import link_instrument
>>> day = {"05-01-1999": [
...     {"codNota": 10, "titulo": "DECRETO por el que se reforma la Ley Federal de Cine"},
...     {"codNota": 11, "titulo": "DECRETO por el que se reforma la Ley del Libro"},
...     {"codNota": 12, "titulo": "ACUERDO sobre la Ley del Libro"},
... ]}
>>> snapshot = {"archivo": "05-01-1999.md", "fecha_publicacion": "05-01-1999"}
>>> link = link_instrument("LEY Federal de Cine", [snapshot], day)[0]
>>> link.codNota, link.rule, link.reason
(10, 'unique_same_day_title', 'linked')
>>> link.titulo
'DECRETO por el que se reforma la Ley Federal de Cine'
>>> link = link_instrument("Ley del Libro", [snapshot], day)[0]
>>> link.codNota, link.rule, link.reason, link.candidates
(None, None, 'several_titles_name_it', [11, 12])

Rules 2 and 3 read the text of the day's notes, which travels on the records as
a ``"texto"`` key (``None`` for a note with no digital text). Rule 2: *A snapshot that no title names is linked to a DOF note of that day whose title opens with DECRETO or LEY when the full text of every such note is at hand and exactly one of those texts contains the instrument's name.*
On an omnibus-decree day, the one decree whose text cites the instrument is the
link, even when other notes cite it too; two citing decrees are final
(``several_decree_texts_cite_it``) and rule 3 never rescues them:

>>> day = {"08-06-2016": [
...     {"codNota": 1, "titulo": "Decreto por el que se reforman diversas Leyes Federales",
...      "texto": "se reforma la Ley de la Industria"},
...     {"codNota": 2, "titulo": "Decreto por el que se reforma otra cosa", "texto": "nada"},
...     {"codNota": 3, "titulo": "AVISO", "texto": "también cita la Ley de la Industria"},
... ]}
>>> snapshot = {"archivo": "08-06-2016.md", "fecha_publicacion": "08-06-2016"}
>>> link = link_instrument("LEY de la Industria", [snapshot], day)[0]
>>> link.codNota, link.rule, link.reason
(1, 'unique_same_day_decree_text', 'linked')
>>> day["08-06-2016"][1]["texto"] = "también la Ley de la Industria"
>>> link = link_instrument("LEY de la Industria", [snapshot], day)[0]
>>> link.codNota, link.reason, link.candidates
(None, 'several_decree_texts_cite_it', [1, 2])

Rule 3: *A snapshot still unlinked, because no title names it and no DECRETO or LEY note cites it, is linked to a DOF note when the full text of every note of that day is at hand and exactly one of those texts contains the instrument's name.* It works on every day, on a day shaped like a Miscelánea
publication (no decree) and on one with decrees that do not cite the law. The one
note whose text cites the instrument is the link, whatever its title; two citing
notes are not linked, and none is not linked either. A day whose records lack a
``"texto"`` keeps the reason the earlier rules left:

>>> day = {"28-12-2025": [
...     {"codNota": 1, "titulo": "Resolución Miscelánea Fiscal para 2026", "texto": "sin citas"},
...     {"codNota": 2, "titulo": "Anexos 4, 5 y 6 de la Resolución Miscelánea Fiscal",
...      "texto": "conforme al Código Fiscal de la Federación"},
...     {"codNota": 3, "titulo": "AVISO", "texto": None},
... ]}
>>> snapshot = {"archivo": "28-12-2025.md", "fecha_publicacion": "28-12-2025"}
>>> link = link_instrument("CÓDIGO Fiscal de la Federación", [snapshot], day)[0]
>>> link.codNota, link.rule, link.reason, link.titulo
(2, 'unique_same_day_text', 'linked', 'Anexos 4, 5 y 6 de la Resolución Miscelánea Fiscal')
>>> day["28-12-2025"][0]["texto"] = "también cita el Código Fiscal de la Federación"
>>> link = link_instrument("CÓDIGO Fiscal de la Federación", [snapshot], day)[0]
>>> link.codNota, link.reason, link.candidates
(None, 'several_texts_cite_it', [1, 2])
>>> day["28-12-2025"][0]["texto"] = day["28-12-2025"][1]["texto"] = "nada"
>>> link_instrument("CÓDIGO Fiscal de la Federación", [snapshot], day)[0].reason
'no_text_cites_it'
>>> del day["28-12-2025"][0]["texto"]
>>> link_instrument("CÓDIGO Fiscal de la Federación", [snapshot], day)[0].reason
'no_title_names_it'

A snapshot dated before 2 January 1973 that no title names ends
``before_digital_text``, whatever the texts say, and rules 2 and 3 never see it:

>>> from nota2md.snapshot_links import DIGITAL_TEXT_START
>>> DIGITAL_TEXT_START.isoformat()
'1973-01-02'
>>> day = {"01-01-1973": [{"codNota": 1, "titulo": "AVISO", "texto": "cita el Código Fiscal de la Federación"}]}
>>> snapshot = {"archivo": "01-01-1973.md", "fecha_publicacion": "01-01-1973"}
>>> link_instrument("CÓDIGO Fiscal de la Federación", [snapshot], day)[0].reason
'before_digital_text'

.. automodule:: nota2md.snapshot_links
   :members:
   :private-members:
   :undoc-members:

``nota2md.linking`` — the first linker (legacy)
------------------------------------------------------

The first linker: title candidates, a DECRETO/LEY fallback, a content diff and
a promotion step, driven by ``scripts/enlaza_scjn_legislacion.py``. It was hard
to explain and is being replaced by the ladder of
:py:mod:`nota2md.snapshot_links`, one rule per issue; it stays untouched until
that ladder covers what it covered, as the reference the later rules are
compared against. Not part of :py:mod:`nota2md`'s ``__all__``, so it is
documented here without a standalone example.

.. automodule:: nota2md.linking
   :members:
   :private-members:
   :undoc-members:

``nota2md.leyes`` — reconstructing a law from the DOF alone
------------------------------------------------------------------

:py:func:`~nota2md.leyes.reconstruct_legal_provisions` never reads the SCJN's
consolidated text (that comparison is exactly what
``tests/test_leyes_44.py`` measures, against the SCJN as ground truth):
it replays a law's own reform decrees, oldest first, on top of its original
publication, article by article. ``LEY de Amnistía`` — the module's own
example law, and one of the simplest real histories in the corpus (just the
original decree and one reform) — has ``cod_notas`` ``[5592105, 5730586]``:

>>> leyes_outdir = Path(tempfile.mkdtemp())
>>> dest = nota2md.reconstruct_legal_provisions(
...     [5592105, 5730586], leyes_outdir, nombre_ley="LEY de Amnistía",
... )
>>> dest.name
'ley-5592105.md'
>>> texto = dest.read_text(encoding="utf-8")
>>> "Se expide la Ley de Amnistía" in texto
True
>>> texto.count("Artículo") >= 9
True

``nombre_ley`` scopes every note to this one instrument among the several a
single decree may touch — every note in ``cod_notas`` here is fetched
through :py:func:`~nota2md.builder.legal_provisions` into ``leyes_outdir`` too, as
``nota-{codNota}.md``, so a second law sharing the same ``outdir`` would
not re-fetch what this one already has.

.. automodule:: nota2md.leyes
   :members:
   :private-members:
   :undoc-members:

``nota2md.cache`` — what this package itself derives
------------------------------------------------------------

Deliberately the same idea :py:mod:`dofjson.titulos` already uses for the
``notas-archivo`` release — a ``platformdirs``-backed ``CACHE_DIR``, a
``SIN_CACHE_DIR`` sentinel — but its own directory, not ``dofjson``'s or
:py:mod:`scjn`'s: since issue #209 the ``scjn-leyes`` release's own assets
(the ``.tgz`` files) live in :py:data:`scjn.cache.CACHE_DIR` instead, a
separate lifecycle this module knows nothing about. What is left here is
only what :py:mod:`nota2md` itself derives — the one snapshot
:py:func:`~nota2md.builder.legal_provisions`' no-``outdir`` form extracted out of a
``scjn`` tarball and cached as plain text, deletable and re-derivable at any
time:

>>> import nota2md.cache as cache
>>> cache.CACHE_DIR
PosixPath('.../nota2md')
>>> (cache.CACHE_DIR / "scjn-leyes" / "md" / "lfca-22-05-2026.md").exists()
True

.. automodule:: nota2md.cache
   :members:
   :private-members:
   :undoc-members:

``nota2md.html_converter`` — the one note-to-Markdown step
------------------------------------------------------------------

:py:func:`~nota2md.builder.get_document` above is the only caller of
``html_to_markdown()`` — DOF note HTML is regular enough (block structure
from CSS classes, not tag names; emphasis from inline ``font-weight``/
``font-style`` CSS on ``<span>`` runs) that this one function is enough for
every note, no matter which organ published it:

>>> from nota2md.html_converter import html_to_markdown
>>> html_to_markdown('<div class="Titulo_1">DECRETO</div><div class="Texto">Cuerpo.</div>')
'# DECRETO\n\nCuerpo.'

.. automodule:: nota2md.html_converter
   :members:
   :private-members:
   :undoc-members:

``nota2md.cli`` — command-line entry point
------------------------------------------------

Two verbs, one of them implicit. A bare ``codNota`` is the build form this
CLI had before ``download`` existed, and takes no verb at all:

.. code-block:: console

   $ nota2md 5788357
   Saved to: /home/user/.cache/nota2md/scjn-leyes/md/lfca-22-05-2026.md

``download federal-laws`` puts the ``scjn-leyes`` release on disk —
**into the ``scjn`` package's own cache directory, not nota2md's** (issue
#209; the two packages keep separate caches, migrating an existing
pre-#209 ``~/.cache/nota2md/scjn-leyes/`` there automatically, once) —
``--slug`` (repeatable) limits it to one or more laws instead of all ~315:

.. code-block:: console

   $ nota2md download federal-laws --slug lfca
   [1/2] indice-global.json.gz: downloaded
   [2/2] lfca.tgz: downloaded
   scjn-leyes: 2 assets in /home/user/.cache/scjn/scjn-leyes (2 downloaded, 0 already cached)

``download federal-regulations``, ``download federal-guidelines`` and
``download international-treaties`` are the same shape for the
``scjn-reglamentos``/``scjn-lineamientos``/``scjn-tratados`` releases (issues
#225, #277) — also into **the ``scjn`` package's own cache**, alongside
``scjn-leyes``. No such collection has an ``abrev`` (the SCJN reissues an
instrument as a brand-new id rather than reforming the previous one), so
these three take ``--id`` (repeatable), never ``--slug``:

.. code-block:: console

   $ nota2md download federal-regulations --id 4570340
   [1/2] indice-global.json.gz: downloaded
   [2/2] 4570340.tgz: downloaded
   scjn-reglamentos: 2 assets in /home/user/.cache/scjn/scjn-reglamentos (2 downloaded, 0 already cached)

   $ nota2md download international-treaties --id 1012
   [1/2] indice-global.json.gz: downloaded
   [2/2] 1012.tgz: downloaded
   scjn-tratados: 2 assets in /home/user/.cache/scjn/scjn-tratados (2 downloaded, 0 already cached)

``download gazette-metadata`` puts the ``notas-archivo`` release on disk —
**into dofjson's own cache directory, not nota2md's** (the two releases
share no directory, on purpose; see ``nota2md.cache``'s module docstring):

.. code-block:: console

   $ nota2md download gazette-metadata
   [1/117] notas-1917.tgz: downloaded
   [...]
   [117/117] notas-2026-08.tgz: downloaded
   notas-archivo: 117 assets in /home/user/.cache/dofjson (117 downloaded, 0 already cached)

``download all`` runs all five, each into its own cache directory — a
shorthand for the five invocations above, not a merge of the caches.
``--slug`` narrows the ``scjn-leyes`` half only; the three id-keyed collections
have no ``--id`` on ``all`` (an id could not say which of the three it names —
use ``download federal-regulations``/``federal-guidelines``/
``international-treaties`` directly to narrow those):

.. code-block:: console

   $ nota2md download all --slug lfca
   [1/2] indice-global.json.gz: already cached
   [2/2] lfca.tgz: already cached
   scjn-leyes: 2 assets in /home/user/.cache/scjn/scjn-leyes (0 downloaded, 2 already cached)
   [1/1083] indice-global.json.gz: already cached
   [...]
   [1083/1083] 4570340.tgz: already cached
   scjn-reglamentos: 1083 assets in /home/user/.cache/scjn/scjn-reglamentos (0 downloaded, 1083 already cached) (2 partes)
   [1/127] indice-global.json.gz: already cached
   [...]
   [127/127] 4570340.tgz: already cached
   scjn-lineamientos: 127 assets in /home/user/.cache/scjn/scjn-lineamientos (0 downloaded, 127 already cached)
   [1/1453] indice-global.json.gz: already cached
   [...]
   [1453/1453] 1012.tgz: already cached
   scjn-tratados: 1453 assets in /home/user/.cache/scjn/scjn-tratados (0 downloaded, 1453 already cached) (2 partes)
   [1/117] notas-1917.tgz: already cached
   [...]
   [117/117] notas-2026-08.tgz: already cached
   notas-archivo: 117 assets in /home/user/.cache/dofjson (0 downloaded, 117 already cached)

.. automodule:: nota2md.cli
   :members:
   :private-members:
   :undoc-members:
