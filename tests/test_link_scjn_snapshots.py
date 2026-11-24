"""`scripts/link_scjn_snapshots.py`: the core on in-memory data, the report's
four parts, `--instrument`, a tarball that is not cached, determinism under
`--seed`, and a whole run over fabricated caches (no network anywhere)."""

import gzip
import importlib.util
import io
import json
import shutil
import tarfile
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
            self.assertIn(f"### (d) 2 snapshots with reason `{reason}`", report)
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
        return script.parse_args([
            "--outdir", str(self.out), "--collection", "laws",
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
        self.assertEqual(written["rules"], ["unique_same_day_title"])
        self.assertEqual(written["instrumentos"]["lfca"]["snapshots"][0]["codNota"], 1)
        self.assertIn("| leyes | 1 | 2 | 1 (50.0%) |", table)

    def test_only_the_dates_of_snapshots_are_kept_from_the_titles(self):
        titles = script.read_titles(self.dof, {"01-01-2000"})

        self.assertEqual(list(titles), ["01-01-2000"])

    def test_the_same_inputs_and_seed_write_the_same_files_apart_from_generado(self):
        script.run(self.args("--seed", "3"), log=lambda m: None)
        first = (self.out / "leyes.json.gz").read_bytes(), (self.out / "REPORT.md").read_text()
        out2 = self.tmp / "out2"
        argv = ["--outdir", str(out2), "--collection", "laws", "--seed", "3",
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
            status = script.main(["--outdir", str(self.out), "--collection", "laws",
                                  "--scjn-cache-dir", str(self.scjn),
                                  "--dof-cache-dir", str(self.dof)])

        self.assertEqual(status, 2)
        self.assertIn("scjn download --all", err.getvalue())

    def test_an_empty_titles_cache_ends_with_status_2_naming_the_command(self):
        (self.dof / "notas-2000.tgz").unlink()
        with patch("sys.stderr", new_callable=io.StringIO) as err:
            status = script.main(["--outdir", str(self.out), "--collection", "laws",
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
