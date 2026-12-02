"""`scripts/link_scjn_snapshots.py`: the core on in-memory data, the report's
four parts, `--instrument`, a tarball that is not cached, determinism under
`--seed`, and a whole run over fabricated caches (no network anywhere)."""

import gzip
import importlib.util
import io
import json
import shutil
import tarfile
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nota2md import snapshot_links as sl

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "link_scjn_snapshots", ROOT / "scripts" / "link_scjn_snapshots.py"
)
script = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(script)


def snap(fecha, archivo=None):
    return {"archivo": archivo or f"{fecha}.md", "fecha_publicacion": fecha}


#: Two collections: leyes (keyed by slug) and reglamentos (keyed by id).
INDEX_LEYES = {"instrumentos": {
    "lfca": {"nombre": "LEY Federal de Cine", "snapshots": 3},
    "llib": {"nombre": "LEY del Libro", "snapshots": 1},
    "vacia": {"nombre": "LEY Sin Snapshots", "snapshots": 0},
}}
INDEX_REGLAMENTOS = {"instrumentos": {
    "10": {"nombre": "REGLAMENTO de la Ley de Cine", "snapshots": 1},
    "9": {"nombre": "REGLAMENTO de Otra Cosa", "snapshots": 1},
}}
SNAPSHOTS_LEYES = {
    "lfca": [snap("01-01-2000"), snap("02-01-2000"), snap("05-05-2005")],
    "llib": [snap("01-01-2000")],
}
SNAPSHOTS_REGLAMENTOS = {"10": [snap("03-03-2003")], "9": [snap("04-04-2004")]}
TITLES = {
    "01-01-2000": [
        {"codNota": "1", "titulo": "DECRETO por el que se reforman la Ley Federal de Cine y la Ley del Libro"},
    ],
    "02-01-2000": [
        {"codNota": "2", "titulo": "Ley Federal de Cine, nota uno"},
        {"codNota": "3", "titulo": "Ley Federal de Cine, nota dos"},
    ],
    "03-03-2003": [{"codNota": "4", "titulo": "REGLAMENTO de la Ley de Cine"}],
    "04-04-2004": [{"codNota": "5", "titulo": "otra cosa"}],
}


def run_core(keys=None, snapshots_leyes=SNAPSHOTS_LEYES):
    return {
        "leyes": script.link_collection("leyes", INDEX_LEYES, snapshots_leyes, TITLES, keys=keys),
        "reglamentos": script.link_collection(
            "reglamentos", INDEX_REGLAMENTOS, SNAPSHOTS_REGLAMENTOS, TITLES, keys=keys
        ),
    }


class TestCore(unittest.TestCase):
    def test_every_snapshot_gets_a_reason_per_collection(self):
        results = run_core()

        counts = script.reason_counts(results["leyes"])
        self.assertEqual(counts[sl.REASON_LINKED], 2)  # lfca 01-01-2000 and llib: both named by note 1
        self.assertEqual(counts[sl.REASON_SEVERAL_TITLES_NAME_IT], 1)
        self.assertEqual(counts[sl.REASON_DATE_NOT_IN_TITLES], 1)
        self.assertEqual(script.snapshot_total(results["leyes"]), 4)
        counts = script.reason_counts(results["reglamentos"])
        self.assertEqual(counts[sl.REASON_LINKED], 1)
        self.assertEqual(counts[sl.REASON_NO_TITLE_NAMES_IT], 1)

    def test_instruments_without_snapshots_are_skipped(self):
        self.assertNotIn("vacia", run_core()["leyes"].instrumentos)

    def test_a_decree_names_two_instruments_and_links_both(self):
        leyes = run_core()["leyes"].instrumentos
        self.assertEqual(leyes["lfca"]["snapshots"][0].codNota, 1)
        self.assertEqual(leyes["llib"]["snapshots"][0].codNota, 1)

    def test_instrument_narrows_the_run(self):
        leyes = run_core(keys=["llib"])["leyes"]

        self.assertEqual(list(leyes.instrumentos), ["llib"])

    def test_an_instrument_whose_tarball_is_not_cached_is_counted_not_fatal(self):
        leyes = run_core(snapshots_leyes={"lfca": None, "llib": SNAPSHOTS_LEYES["llib"]})["leyes"]

        self.assertEqual(leyes.not_cached, ["lfca"])
        self.assertEqual(list(leyes.instrumentos), ["llib"])
        self.assertTrue(script.summary_table({"leyes": leyes}).splitlines()[2].endswith("| 1 |"))

    def test_keys_are_ordered_numerically_for_ids_and_as_text_for_slugs(self):
        reglamentos = run_core()["reglamentos"]

        self.assertEqual(list(reglamentos.instrumentos), ["9", "10"])


class TestReport(unittest.TestCase):
    def report(self, **kwargs):
        args = dict(sample=2, seed=0, generado="2026-11-24T00:00:00+00:00")
        args.update(kwargs)
        return script.build_report(run_core(), TITLES, **args)

    def test_the_four_parts_are_present(self):
        report = self.report()

        self.assertIn("## (a) Summary", report)
        self.assertIn("### (b) Instruments with the most unlinked snapshots", report)
        self.assertIn("### (c) 2 linked snapshots, to check by eye", report)
        for reason in sl.REASONS[1:]:
            if reason == sl.REASON_SEVERAL_TEXTS_CITE_IT:
                continue  # every such snapshot is listed in part (f)
            self.assertIn(f"### (d) 2 snapshots with reason `{reason}`", report)
        self.assertIn("## (e) Every link made by `unique_same_day_text`", report)
        self.assertIn("## (f) Every snapshot with reason `several_texts_cite_it`", report)
        self.assertIn("Note texts (rule 2): 0 days needed them", report)
        self.assertEqual(report.count("### (b)"), 2)  # one per collection

    def test_summary_has_a_row_per_collection_and_a_total_with_percentages(self):
        table = script.summary_table(run_core())
        lines = table.splitlines()

        self.assertIn("| leyes | 2 | 4 | 2 (50.0%) |", lines[2])
        self.assertIn("| reglamentos | 2 | 2 | 1 (50.0%) |", lines[3])
        self.assertTrue(lines[4].startswith("| **total** | 4 | 6 | 3 (50.0%) |"))

    def test_the_linked_sample_shows_the_dof_title_and_the_unlinked_one_the_candidates(self):
        report = self.report()

        self.assertIn("| lfca | LEY Federal de Cine | 01-01-2000.md | 1 | DECRETO por el que se reforman", report)
        self.assertIn("2: Ley Federal de Cine, nota uno; 3: Ley Federal de Cine, nota dos", report)

    def test_the_most_unlinked_instrument_comes_first(self):
        leyes = run_core()["leyes"]
        table = script.top_unlinked_table(leyes)

        self.assertTrue(table.splitlines()[2].startswith("| lfca |"))

    def test_the_same_seed_gives_the_same_report_and_samples_are_bounded(self):
        many = {"instrumentos": {"x": {"nombre": "LEY X", "snapshots": 30}}}
        dates = [f"{d:02d}-01-2000" for d in range(1, 29)]
        titles = {d: [{"codNota": str(i), "titulo": "LEY X"}] for i, d in enumerate(dates)}
        result = script.link_collection("leyes", many, {"x": [snap(d) for d in dates]}, titles)
        a = script.linked_sample_table(result, 5, seed=7)
        b = script.linked_sample_table(result, 5, seed=7)
        c = script.linked_sample_table(result, 5, seed=8)

        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(len(a.splitlines()), 2 + 5)


def _tgz(files: dict) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, content in files.items():
            data = content if isinstance(content, bytes) else content.encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class TestRunOverFabricatedCaches(unittest.TestCase):
    """The whole script, offline, over a tiny `scjn` cache and a tiny
    `notas-archivo` cache."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp))
        self.scjn = self.tmp / "scjn"
        self.dof = self.tmp / "dof"
        self.out = self.tmp / "out"
        (self.scjn / "scjn-leyes").mkdir(parents=True)
        self.dof.mkdir()
        index = {"generado": "g", "coleccion": "leyes", "instrumentos": {
            "lfca": {"nombre": "LEY Federal de Cine", "asset": "lfca.tgz", "snapshots": 2},
            "llib": {"nombre": "LEY del Libro", "asset": "llib.tgz", "snapshots": 1},
        }}
        (self.scjn / "scjn-leyes" / "indice-global.json.gz").write_bytes(
            gzip.compress(json.dumps(index).encode())
        )
        (self.scjn / "scjn-leyes" / "lfca.tgz").write_bytes(
            _tgz({"lfca/01-01-2000.md": "texto uno", "lfca/02-01-2000.md": "texto dos"})
        )
        # llib's tarball is deliberately not cached.
        day = lambda cod, titulo, fecha: {"codNota": cod, "titulo": titulo, "fecha": fecha}
        self.dof_notes = _tgz({
            "01012000-notas.json": json.dumps({"NotasMatutinas": [
                day("1", "DECRETO por el que se reforma la Ley Federal de Cine", "01-01-2000")]}),
            "02012000-notas.json": json.dumps({"NotasMatutinas": [
                day("2", "AVISO sobre otra cosa", "02-01-2000")]}),
        })
        (self.dof / "notas-2000.tgz").write_bytes(self.dof_notes)

    def args(self, *extra):
        # --no-fetch: the fabricated day 02-01-2000 needs a note text, and no
        # test may touch the network; the tests that fetch inject a fetcher.
        return script.parse_args([
            "--outdir", str(self.out), "--collection", "laws", "--no-fetch",
            "--scjn-cache-dir", str(self.scjn), "--dof-cache-dir", str(self.dof), *extra,
        ])

    def test_a_run_writes_one_file_per_collection_and_the_report(self):
        with patch("requests.get", side_effect=AssertionError("network")) as mock_get:
            results, titles, table = script.run(self.args(), log=lambda m: None)

        mock_get.assert_not_called()
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["REPORT.md", "leyes.json.gz"])
        leyes = results["leyes"]
        self.assertEqual(leyes.not_cached, ["llib"])
        self.assertEqual([l.reason for l in leyes.instrumentos["lfca"]["snapshots"]],
                         [sl.REASON_LINKED, sl.REASON_NO_TITLE_NAMES_IT])
        written = json.loads(gzip.decompress((self.out / "leyes.json.gz").read_bytes()))
        self.assertEqual(written["rules"], ["unique_same_day_title", "unique_same_day_text"])
        self.assertEqual(written["instrumentos"]["lfca"]["snapshots"][0]["codNota"], 1)
        self.assertIn("| leyes | 1 | 2 | 1 (50.0%) |", table)

    def test_only_the_dates_of_snapshots_are_kept_from_the_titles(self):
        titles = script.read_titles(self.dof, {"01-01-2000"})

        self.assertEqual(list(titles), ["01-01-2000"])

    def test_the_same_inputs_and_seed_write_the_same_files_apart_from_generado(self):
        script.run(self.args("--seed", "3"), log=lambda m: None)
        first = (self.out / "leyes.json.gz").read_bytes(), (self.out / "REPORT.md").read_text()
        out2 = self.tmp / "out2"
        argv = ["--outdir", str(out2), "--collection", "laws", "--seed", "3", "--no-fetch",
                "--scjn-cache-dir", str(self.scjn), "--dof-cache-dir", str(self.dof)]
        script.run(script.parse_args(argv), log=lambda m: None)

        def without_generado(raw):
            data = json.loads(gzip.decompress(raw))
            data.pop("generado")
            return data

        self.assertEqual(without_generado(first[0]),
                         without_generado((out2 / "leyes.json.gz").read_bytes()))
        strip = lambda text: [l for l in text.splitlines() if not l.startswith("Generated ")]
        self.assertEqual(strip(first[1]), strip((out2 / "REPORT.md").read_text()))

    def test_instrument_narrows_a_whole_run(self):
        results, _, _ = script.run(self.args("--instrument", "lfca"), log=lambda m: None)

        self.assertEqual(list(results["leyes"].instrumentos), ["lfca"])
        self.assertEqual(results["leyes"].not_cached, [])

    def test_a_missing_index_ends_with_status_2_naming_the_command(self):
        (self.scjn / "scjn-leyes" / "indice-global.json.gz").unlink()
        with patch("sys.stderr", new_callable=io.StringIO) as err:
            status = script.main(["--outdir", str(self.out), "--collection", "laws", "--no-fetch",
                                  "--scjn-cache-dir", str(self.scjn),
                                  "--dof-cache-dir", str(self.dof)])

        self.assertEqual(status, 2)
        self.assertIn("scjn download --all", err.getvalue())

    def test_an_empty_titles_cache_ends_with_status_2_naming_the_command(self):
        (self.dof / "notas-2000.tgz").unlink()
        with patch("sys.stderr", new_callable=io.StringIO) as err:
            status = script.main(["--outdir", str(self.out), "--collection", "laws", "--no-fetch",
                                  "--scjn-cache-dir", str(self.scjn),
                                  "--dof-cache-dir", str(self.dof)])

        self.assertEqual(status, 2)
        self.assertIn("nota2md download gazette-metadata", err.getvalue())

    def test_install_copies_the_files_into_the_link_store(self):
        from nota2md import cache
        store_root = self.tmp / "n2md"
        with patch.object(cache, "CACHE_DIR", store_root):
            script.run(self.args("--install"), log=lambda m: None)
            self.assertIsNotNone(sl.read_links("leyes"))

        self.assertTrue((store_root / "scjn-dof-links" / "leyes.json.gz").is_file())

    def test_install_with_instrument_is_refused(self):
        with patch("sys.stderr", new_callable=io.StringIO):
            status = script.main(["--install", "--instrument", "lfca",
                                  "--outdir", str(self.out)])

        self.assertEqual(status, 2)


# --- rule 2: the texts of the days that need them ---------------------------


def _rec(cod, titulo):
    return {"codNota": str(cod), "titulo": titulo}


#: A cff-shaped law with a snapshot on a day of Miscelanea notes (no DECRETO or
#: LEY title), a snapshot on a day with a DECRETO title, one with a title that
#: names it, and a snapshot of another collection on a Miscelanea day.
CFF_INDEX = {"instrumentos": {"cff": {"nombre": "CÓDIGO Fiscal de la Federación", "snapshots": 3}}}
CFF_SNAPSHOTS = {"cff": [snap("28-12-2025"), snap("03-01-2014"), snap("05-05-2005")]}
CFF_TITLES = {
    "28-12-2025": [_rec(5777218, "Resolución Miscelánea Fiscal para 2026"),
                   _rec(5777219, "Anexos 4, 5, 6, 8, 15 y 25 de la Resolución Miscelánea Fiscal para 2026"),
                   _rec(5777220, "AVISO de otra cosa")],
    "03-01-2014": [_rec(1, "DECRETO por el que se reforma algo"), _rec(2, "Resolución")],
    "05-05-2005": [_rec(9, "REFORMA al Código Fiscal de la Federación")],
}
TEXTS = {
    5777218: "sin citas",
    5777219: "conforme al Código Fiscal de la Federación",
    5777220: None,
}
REG_INDEX = {"instrumentos": {"7": {"nombre": "Código Fiscal de la Federación", "snapshots": 1}}}
REG_SNAPSHOTS = {"7": [snap("28-12-2025")]}


class FakeFetcher:
    def __init__(self, texts=None, fail=()):
        self.texts = TEXTS if texts is None else texts
        self.fail = set(fail)
        self.calls = []

    def __call__(self, cod_nota, fecha):
        self.calls.append((cod_nota, fecha))
        if cod_nota in self.fail:
            raise OSError("boom")
        return self.texts[cod_nota]


def link_cff(titles=CFF_TITLES):
    return {
        "leyes": script.link_collection("leyes", CFF_INDEX, CFF_SNAPSHOTS, titles),
        "reglamentos": script.link_collection("reglamentos", REG_INDEX, REG_SNAPSHOTS, titles),
    }


class TestDaySelection(unittest.TestCase):
    def test_only_no_title_names_it_days_without_a_decreto_or_ley_title(self):
        results = link_cff()

        self.assertEqual(script.needed_days(results, CFF_TITLES, ["leyes"]), ["28-12-2025"])

    def test_only_the_text_collections_count(self):
        results = link_cff()

        self.assertEqual(script.needed_days(results, CFF_TITLES, ["reglamentos"]), ["28-12-2025"])
        self.assertEqual(script.needed_days(results, CFF_TITLES, []), [])
        self.assertEqual(script.needed_days({"leyes": results["leyes"]}, CFF_TITLES, ["tratados"]), [])

    def test_days_come_out_oldest_first(self):
        index = {"instrumentos": {"x": {"nombre": "LEY X", "snapshots": 2}}}
        titles = {"01-01-2010": [_rec(1, "Aviso")], "31-12-2001": [_rec(2, "Aviso")]}
        result = script.link_collection(
            "leyes", index, {"x": [snap("01-01-2010"), snap("31-12-2001")]}, titles
        )

        self.assertEqual(script.needed_days({"leyes": result}, titles, ["leyes"]),
                         ["31-12-2001", "01-01-2010"])


class TestLoadTexts(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp))
        self.notes = self.tmp / "notes"

    def load(self, fetcher, **kwargs):
        return script.load_texts(["28-12-2025"], CFF_TITLES, self.notes, fetcher, **kwargs)

    def test_fetches_every_note_of_the_day_and_caches_them(self):
        fetcher = FakeFetcher()
        texts, stats = self.load(fetcher)

        self.assertEqual(texts, TEXTS)
        self.assertEqual(sorted(c for c, _ in fetcher.calls), [5777218, 5777219, 5777220])
        self.assertEqual((stats.fetched, stats.cached, stats.no_text, stats.failed), (3, 0, 1, 0))
        self.assertEqual((stats.needed_days, stats.complete_days, stats.pending_days), (1, 1, 0))
        self.assertEqual((self.notes / "5777219.md").read_text(), TEXTS[5777219])
        # "fetched, no digital text" is a distinct, empty marker file
        self.assertTrue((self.notes / "5777220.empty").is_file())
        self.assertFalse((self.notes / "5777220.md").exists())

    def test_the_date_goes_to_the_fetcher(self):
        fetcher = FakeFetcher()
        self.load(fetcher)

        self.assertEqual({d for _, d in fetcher.calls}, {dt.date(2025, 12, 28)})

    def test_a_second_run_hits_the_cache_including_the_no_text_marker(self):
        self.load(FakeFetcher())
        fetcher = FakeFetcher()
        texts, stats = self.load(fetcher)

        self.assertEqual(fetcher.calls, [])
        self.assertEqual(texts, TEXTS)
        self.assertEqual((stats.fetched, stats.cached, stats.no_text), (0, 3, 1))

    def test_a_failed_fetch_is_counted_not_cached_and_leaves_the_day_incomplete(self):
        fetcher = FakeFetcher(fail={5777219})
        texts, stats = self.load(fetcher)

        self.assertNotIn(5777219, texts)
        self.assertEqual((stats.failed, stats.fetched, stats.complete_days, stats.pending_days),
                         (1, 2, 0, 1))
        self.assertFalse((self.notes / "5777219.md").exists())
        self.assertFalse((self.notes / "5777219.empty").exists())

        # Resumable: only the missing note is fetched on the rerun.
        retry = FakeFetcher()
        texts, stats = self.load(retry)
        self.assertEqual([c for c, _ in retry.calls], [5777219])
        self.assertEqual(stats.complete_days, 1)

    def test_no_fetch_reads_only_the_cache(self):
        fetcher = FakeFetcher()
        texts, stats = self.load(fetcher, fetch=False)

        self.assertEqual(fetcher.calls, [])
        self.assertEqual(texts, {})
        self.assertEqual((stats.complete_days, stats.pending_days), (0, 1))
        self.assertFalse(self.notes.exists())

    def test_max_seconds_stops_cleanly_with_a_fake_clock(self):
        ticks = iter([0, 0, 5, 20, 20, 20, 20])  # start, then one reading per fetch attempt
        fetcher = FakeFetcher()
        texts, stats = self.load(fetcher, clock=lambda: next(ticks), max_seconds=10)

        self.assertEqual(len(fetcher.calls), 2)  # the third attempt saw 20 >= 10
        self.assertTrue(stats.stopped)
        self.assertEqual((stats.fetched, stats.complete_days, stats.pending_days), (2, 0, 1))

    def test_progress_is_reported_every_hundred_notes(self):
        titles = {"28-12-2025": [_rec(i, "Aviso") for i in range(1, 251)]}
        messages = []
        script.load_texts(["28-12-2025"], titles, self.notes,
                          lambda c, f: "t", log=messages.append)

        self.assertEqual(len(messages), 2)
        self.assertIn("100 notes", messages[0])

    def test_add_texts_marks_only_notes_with_a_result_and_does_not_mutate(self):
        out = script.add_texts(CFF_TITLES, ["28-12-2025"], {5777219: "t"})

        by_cod = {r["codNota"]: r for r in out["28-12-2025"]}
        self.assertEqual(by_cod["5777219"]["texto"], "t")
        self.assertNotIn("texto", by_cod["5777218"])
        self.assertNotIn("texto", CFF_TITLES["28-12-2025"][1])
        self.assertIs(out["03-01-2014"], CFF_TITLES["03-01-2014"])


class TestRuleTwoInARun(unittest.TestCase):
    """The whole script with an injected fetcher over fabricated caches."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp))
        self.scjn, self.dof, self.out = self.tmp / "scjn", self.tmp / "dof", self.tmp / "out"
        (self.scjn / "scjn-leyes").mkdir(parents=True)
        (self.scjn / "scjn-reglamentos").mkdir(parents=True)
        self.dof.mkdir()
        for folder, name, key, index, files in (
            ("scjn-leyes", "leyes", "cff", CFF_INDEX, {"cff": CFF_SNAPSHOTS["cff"]}),
            ("scjn-reglamentos", "reglamentos", "7", REG_INDEX, {"7": REG_SNAPSHOTS["7"]}),
        ):
            entry = dict(index["instrumentos"][key], asset=f"{key}.tgz")
            payload = {"generado": "g", "coleccion": name, "instrumentos": {key: entry}}
            (self.scjn / folder / "indice-global.json.gz").write_bytes(
                gzip.compress(json.dumps(payload).encode()))
            (self.scjn / folder / f"{key}.tgz").write_bytes(_tgz(
                {f"{key}/{s['archivo']}": "texto" for s in files[key]}))
        by_day = {}
        for day, records in CFF_TITLES.items():
            d, m, y = day.split("-")
            by_day[f"{d}{m}{y}-notas.json"] = json.dumps({"NotasMatutinas": [
                {"codNota": r["codNota"], "titulo": r["titulo"], "fecha": day} for r in records]})
        (self.dof / "notas-2025.tgz").write_bytes(_tgz(by_day))

    def args(self, *extra):
        return script.parse_args([
            "--outdir", str(self.out), "--collection", "laws", "--collection", "regulations",
            "--scjn-cache-dir", str(self.scjn), "--dof-cache-dir", str(self.dof), *extra,
        ])

    def run_script(self, *extra, fetcher=None, **kwargs):
        with patch("requests.get", side_effect=AssertionError("network")):
            return script.run(self.args(*extra), log=lambda m: None, fetcher=fetcher or FakeFetcher(),
                              **kwargs)

    def test_laws_only_by_default_and_the_link_is_made_by_rule_two(self):
        fetcher = FakeFetcher()
        results, _, _ = self.run_script(fetcher=fetcher)

        cff = results["leyes"].instrumentos["cff"]["snapshots"]
        by_date = {s.fecha_publicacion: s for s in cff}
        self.assertEqual(by_date["28-12-2025"].codNota, 5777219)
        self.assertEqual(by_date["28-12-2025"].rule, sl.RULE_UNIQUE_SAME_DAY_TEXT)
        self.assertEqual(by_date["03-01-2014"].reason, sl.REASON_NO_TITLE_NAMES_IT)
        self.assertEqual(by_date["05-05-2005"].rule, sl.RULE_UNIQUE_SAME_DAY_TITLE)
        # the regulation of the same day is not linked: texts are for laws only
        reg = results["reglamentos"].instrumentos["7"]["snapshots"][0]
        self.assertEqual(reg.reason, sl.REASON_NO_TITLE_NAMES_IT)
        self.assertEqual(len(fetcher.calls), 3)
        self.assertEqual(sorted(p.name for p in (self.out / "notes").iterdir()),
                         ["5777218.md", "5777219.md", "5777220.empty"])

    def test_text_collection_adds_regulations(self):
        results, _, _ = self.run_script("--text-collection", "laws", "--text-collection", "regulations")

        reg = results["reglamentos"].instrumentos["7"]["snapshots"][0]
        self.assertEqual(reg.codNota, 5777219)

    def test_no_fetch_with_an_empty_cache_changes_no_reason(self):
        fetcher = FakeFetcher()
        no_fetch, _, _ = self.run_script("--no-fetch", fetcher=fetcher)
        self.assertEqual(fetcher.calls, [])
        self.assertFalse((self.out / "notes").exists())
        with_rule_one_only = {
            "leyes": script.link_collection("leyes", CFF_INDEX, CFF_SNAPSHOTS, CFF_TITLES),
        }
        got = sorted((s.archivo, s.reason, s.codNota, s.rule)
                     for s in no_fetch["leyes"].instrumentos["cff"]["snapshots"])
        rule_one = sorted((s.archivo, s.reason, s.codNota, s.rule)
                          for s in with_rule_one_only["leyes"].instrumentos["cff"]["snapshots"])
        self.assertEqual(got, rule_one)
        self.assertEqual(
            {s.reason for s in no_fetch["leyes"].instrumentos["cff"]["snapshots"]},
            {sl.REASON_LINKED, sl.REASON_NO_TITLE_NAMES_IT},
        )

    def test_max_fetch_seconds_links_with_what_is_complete_and_reports_pending(self):
        ticks = iter([0] + [100] * 50)
        self.run_script("--max-fetch-seconds", "10", clock=lambda: next(ticks))
        report = (self.out / "REPORT.md").read_text()

        self.assertIn("1 days needed them, 0 are complete (1 pending)", report)
        self.assertIn("Fetching stopped at --max-fetch-seconds.", report)

    def test_the_report_lists_every_rule_two_link_and_every_several_texts_snapshot(self):
        self.run_script()
        report = (self.out / "REPORT.md").read_text()

        part_e = report.split("## (e)")[1].split("## (f)")[0]
        self.assertIn("| leyes | cff | CÓDIGO Fiscal de la Federación | 28-12-2025.md | 5777219 | Anexos 4, 5, 6", part_e)
        self.assertIn("1 days needed them, 1 are complete (0 pending); 3 notes in those days, "
                      "3 fetched, 0 read from the cache, 1 with no digital text, 0 fetches failed.", report)

    def test_a_second_run_fetches_nothing(self):
        self.run_script()
        fetcher = FakeFetcher()
        self.run_script(fetcher=fetcher)

        self.assertEqual(fetcher.calls, [])

    def test_several_texts_are_listed_with_their_candidates(self):
        texts = {5777218: "Código Fiscal de la Federación", 5777219: "Código Fiscal de la Federación",
                 5777220: None}
        self.run_script(fetcher=FakeFetcher(texts))
        report = (self.out / "REPORT.md").read_text()

        part_f = report.split("## (f)")[1].split("\n## leyes")[0]
        self.assertIn("| leyes | cff | CÓDIGO Fiscal de la Federación | 28-12-2025.md | "
                      "5777218: Resolución Miscelánea Fiscal para 2026; 5777219: Anexos", part_f)
        written = json.loads(gzip.decompress((self.out / "leyes.json.gz").read_bytes()))
        snap_ = next(s for s in written["instrumentos"]["cff"]["snapshots"]
                     if s["fecha_publicacion"] == "28-12-2025")
        self.assertEqual(snap_["reason"], sl.REASON_SEVERAL_TEXTS_CITE_IT)
        self.assertEqual(snap_["candidates"], [5777218, 5777219])
        self.assertEqual(written["rules"], ["unique_same_day_title", "unique_same_day_text"])


class TestDefaultFetcher(unittest.TestCase):
    """Review fix-2: a SIDOF record with no `cadenaContenido` key (the large
    Miscelanea notes, which carry `existeDoc`/`existePdf` only) is a note with no
    digital text, not a failed fetch."""

    RECORD_WITHOUT_TEXT = {"codNota": "5466840", "titulo": "Resolución Miscelánea Fiscal",
                           "existeDoc": "S", "existePdf": "S", "existeImagen": "S",
                           "tamanioContenido": "11"}

    def fetch(self, record):
        with patch("nota2md.builder.get_document", return_value=record) as mock_get:
            return script.default_fetcher(5466840, dt.date(2016, 12, 23)), mock_get

    def test_a_record_without_the_key_is_no_digital_text(self):
        text, mock_get = self.fetch(dict(self.RECORD_WITHOUT_TEXT))

        self.assertIsNone(text)
        mock_get.assert_called_once_with(5466840, fecha=dt.date(2016, 12, 23))

    def test_none_and_empty_are_no_digital_text_and_a_text_is_returned(self):
        self.assertIsNone(self.fetch({"cadenaContenido": None})[0])
        self.assertIsNone(self.fetch({"cadenaContenido": ""})[0])
        self.assertEqual(self.fetch({"cadenaContenido": "Texto"})[0], "Texto")

    def test_a_real_failure_still_raises(self):
        with patch("nota2md.builder.get_document", side_effect=OSError("timeout")):
            with self.assertRaises(OSError):
                script.default_fetcher(1, dt.date(2016, 12, 23))

    def test_through_load_texts_the_note_is_cached_as_no_text_and_the_day_completes(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(tmp))
        titles = {"23-12-2016": [_rec(5466839, "AVISO"), _rec(5466840, "Resolución Miscelánea Fiscal")]}

        def get_document(cod_nota, fecha=None):
            if cod_nota == 5466840:
                return dict(self.RECORD_WITHOUT_TEXT)
            return {"codNota": str(cod_nota), "cadenaContenido": "texto"}

        with patch("nota2md.builder.get_document", side_effect=get_document) as mock_get:
            texts, stats = script.load_texts(
                ["23-12-2016"], titles, tmp / "notes", script.default_fetcher)
            self.assertEqual(texts, {5466839: "texto", 5466840: None})
            self.assertEqual((stats.failed, stats.no_text, stats.fetched), (0, 1, 2))
            self.assertEqual((stats.complete_days, stats.pending_days), (1, 0))
            self.assertTrue((tmp / "notes" / "5466840.empty").is_file())

            mock_get.reset_mock()
            texts, stats = script.load_texts(
                ["23-12-2016"], titles, tmp / "notes", script.default_fetcher)
            mock_get.assert_not_called()
            self.assertEqual((stats.cached, stats.fetched, stats.no_text, stats.complete_days),
                             (2, 0, 1, 1))
