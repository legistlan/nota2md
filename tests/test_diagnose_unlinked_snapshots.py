"""`scripts/diagnose_unlinked_snapshots.py`: the approximate matching, the causes,
the name variants, the options' reach, the two output files and the person's
columns surviving a rerun. On hand-written records: no cache, no network."""

import csv
import gzip
import importlib.util
import io
import json
import shutil
import socket
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nota2md import snapshot_links as sl

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "diagnose_unlinked_snapshots", ROOT / "scripts" / "diagnose_unlinked_snapshots.py"
)
dz = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(dz)


def rec(cod, titulo, texto="__absent__"):
    record = {"codNota": cod, "titulo": titulo}
    if texto != "__absent__":
        record["texto"] = texto
    return record


LGAMVLV = "LEY General de Acceso de las Mujeres a una Vida Libre de Violencias"
ISAN = "LEY Federal del Impuesto sobre Automóviles Nuevos"
LAPP = "LEY de Asociaciones Público Privadas"


class TestMatching(unittest.TestCase):
    def match(self, nombre, texto):
        tokens = dz.normalize_title(texto).split()
        return dz.best_window(dz.name_tokens(nombre), tokens, dz.index_tokens(tokens))

    def test_an_exact_citation_scores_one(self):
        score, start, end = self.match(ISAN, "se actualiza la Ley Federal del Impuesto sobre Automóviles Nuevos.")

        self.assertEqual(score, 1.0)

    def test_a_renamed_law_scores_high_and_the_phrase_is_what_the_note_says(self):
        tokens = dz.normalize_title(
            "Decreto por el que se expide la Ley General de Acceso de las Mujeres a una Vida Libre "
            "de Violencia.").split()
        score, start, end = dz.best_window(dz.name_tokens(LGAMVLV), tokens, dz.index_tokens(tokens))

        self.assertGreaterEqual(score, 0.9)
        self.assertEqual(dz.widen_phrase(tokens, start, end),
                         "ley general de acceso de las mujeres a una vida libre de violencia")

    def test_a_note_with_fewer_than_half_the_content_words_is_skipped(self):
        self.assertIsNone(self.match(LGAMVLV, "un aviso sobre otra cosa sin relacion"))
        self.assertIsNone(self.match("", "algo"))

    def test_the_phrase_is_widened_back_to_its_head_word(self):
        tokens = "se reforma la ley general de acceso de las mujeres".split()
        # a window that began after the head word ("ley") within two tokens
        self.assertEqual(dz.widen_phrase(tokens, 5, 9), "ley general de acceso de las")
        # the head word is more than two tokens back: the window is left as it is
        self.assertEqual(dz.widen_phrase(tokens, 6, 9), "acceso de las")
        # a window that began before it is trimmed to it
        self.assertEqual(dz.widen_phrase(tokens, 1, 10), "ley general de acceso de las mujeres")

    def test_acronyms(self):
        self.assertEqual(dz.acronym_of(ISAN), "isan")
        self.assertEqual(dz.acronym_of("LEY del Impuesto al Valor Agregado"), "iva")
        self.assertIsNone(dz.acronym_of("LEY Federal de Derechos"))   # under three letters

    def test_work_is_bounded_on_a_huge_note(self):
        # Ten million characters of the name's rarest word cannot stall the run:
        # only the first MAX_ANCHORS positions are windowed.
        tokens = (["automoviles"] * 400_000)
        index = dz.index_tokens(tokens)
        with patch.object(dz, "MAX_ANCHORS", 5):
            dz.best_window(dz.name_tokens(ISAN), tokens, index)


class TestCauses(unittest.TestCase):
    def test_a_renamed_law_is_a_near_match_and_its_variant_is_listed(self):
        day = [rec(1, "Decreto por el que se expide la Ley General de Acceso de las Mujeres a una "
                      "Vida Libre de Violencia", "texto: la Ley General de Acceso de las Mujeres a "
                      "una Vida Libre de Violencia, reglamenta"),
               rec(2, "AVISO", "nada")]
        d = dz.diagnose_snapshot(LGAMVLV, day)
        item = dz.Item("leyes", "lgamvlv", LGAMVLV, "a.md", "01-02-2007", "no_text_cites_it", d)

        self.assertEqual(d.cause, dz.CAUSE_NEAR_MATCH)
        self.assertEqual(d.best.codNota, 1)
        self.assertGreaterEqual(d.best_score, dz.NEAR_MATCH)
        variants = dz.name_variants([item])
        self.assertIn("ley general de acceso de las mujeres a una vida libre de violencia",
                      variants[("leyes", "lgamvlv")])

    def test_a_day_whose_notes_all_lack_text_still_reports_the_best_title(self):
        day = [rec(1, "Decreto por el que se reforma el artículo 3o. de la Constitución Política "
                      "de los Estados Unidos Mexicanos", None),
               rec(2, "AVISO", ""),
               rec(3, "OTRO")]            # not in the cache
        d = dz.diagnose_snapshot("CONSTITUCIÓN Política de los Estados Unidos Mexicanos", day)

        self.assertEqual(d.cause, dz.CAUSE_DAY_WITHOUT_TEXT)
        self.assertEqual((d.notes_in_day, d.notes_without_text, d.notes_not_in_cache), (3, 2, 1))
        self.assertEqual(d.best_title.codNota, 1)
        self.assertEqual(d.text_candidates, [])

    def test_a_before_digital_text_snapshot_gets_that_cause_with_title_evidence(self):
        day = [rec(1, "Decreto por el que se reforma el Código Penal Federal"), rec(2, "AVISO")]
        d = dz.diagnose_snapshot("CÓDIGO Penal Federal", day, sl.REASON_BEFORE_DIGITAL_TEXT)

        self.assertEqual(d.cause, dz.CAUSE_BEFORE_DIGITAL_TEXT)
        self.assertEqual(d.best_title.codNota, 1)
        # without the reason the same day is a day without digital text (nothing is cached)
        self.assertEqual(dz.diagnose_snapshot("CÓDIGO Penal Federal", day).cause,
                         dz.CAUSE_DAY_WITHOUT_TEXT)

    def test_a_day_from_1973_whose_notes_all_lack_text_keeps_the_other_cause(self):
        d = dz.diagnose_snapshot(ISAN, [rec(1, "Aviso", None)], sl.REASON_NO_TEXT_CITES_IT)

        self.assertEqual(d.cause, dz.CAUSE_DAY_WITHOUT_TEXT)

    def test_an_acronym_alone_is_acronym_only(self):
        d = dz.diagnose_snapshot(ISAN, [rec(1, "Resolución", "se actualiza el monto del ISAN para 2014")])

        self.assertEqual(d.cause, dz.CAUSE_ACRONYM_ONLY)
        self.assertEqual(d.acronym, "isan")
        self.assertEqual(d.acronym_notes, [1])

    def test_a_different_law_with_a_similar_name_is_not_a_near_match(self):
        d = dz.diagnose_snapshot(LAPP, [rec(1, "Aviso", "la Ley de Asociaciones Religiosas y Culto Público")])

        self.assertNotEqual(d.cause, dz.CAUSE_NEAR_MATCH)
        self.assertLess(d.best_score, dz.NEAR_MATCH)

    def test_a_citation_scores_one_and_is_not_a_variant(self):
        d = dz.diagnose_snapshot(ISAN, [rec(1, "Aviso", "la Ley Federal del Impuesto sobre Automóviles Nuevos")])
        item = dz.Item("leyes", "lfisan", ISAN, "a.md", "01-01-2014", "no_text_cites_it", d)

        self.assertEqual(d.best_score, 1.0)
        self.assertEqual(dz.name_variants([item]), {})

    def test_a_generic_head_alone_is_not_a_variant(self):
        d = dz.diagnose_snapshot("LEY de Minería", [rec(1, "Aviso", "conforme a la ley de minas y otros")])
        item = dz.Item("leyes", "lmin", "LEY de Minería", "a.md", "01-01-2000", "no_text_cites_it", d)
        item.diagnosis.text_candidates = [dz.Candidate(1, "Aviso", 0.85, "ley de", "text")]

        self.assertEqual(dz.name_variants([item]), {})

    def test_a_note_with_texto_none_is_tolerated_among_others(self):
        d = dz.diagnose_snapshot(LGAMVLV, [rec(1, "Aviso", None),
                                           rec(2, "Resolución", "sobre una cosa distinta por completo")])

        self.assertEqual(d.cause, dz.CAUSE_NO_MATCH)
        self.assertEqual(d.notes_without_text, 1)

    def test_partial_match_sits_between_the_two_thresholds(self):
        d = dz.diagnose_snapshot(LAPP, [rec(1, "Aviso", "ley de asociaciones religiosas")])

        self.assertEqual(d.cause, dz.CAUSE_PARTIAL_MATCH)
        self.assertGreaterEqual(d.best_score, dz.PARTIAL_MATCH)

    def test_the_bands_count_notes_not_texts_alone(self):
        day = [rec(1, "Aviso", "la Ley General de Acceso de las Mujeres a una Vida Libre de Violencia"),
               rec(2, "Aviso dos", "la Ley General de Acceso de las Mujeres a una Vida Libre de Violencia"),
               rec(3, "Aviso tres", "nada que ver")]
        d = dz.diagnose_snapshot(LGAMVLV, day)

        self.assertEqual(d.notes_high, 2)

    def test_the_top_candidates_are_distinct_notes_by_text_score(self):
        day = [rec(i, f"Aviso {i}", "la Ley General de Acceso de las Mujeres a una Vida Libre de Violencia")
               for i in range(1, 6)]
        d = dz.diagnose_snapshot(LGAMVLV, day)

        self.assertEqual(len(d.text_candidates), dz.TOP_TEXT_CANDIDATES)
        self.assertEqual(len({c.codNota for c in d.text_candidates}), dz.TOP_TEXT_CANDIDATES)


class TestOptions(unittest.TestCase):
    def test_the_reach_of_each_option_is_computed_from_the_items(self):
        def item(key, nombre, day):
            return dz.Item("leyes", key, nombre, "a.md", "01-01-2000", "no_text_cites_it",
                           dz.diagnose_snapshot(nombre, day))
        renamed = item("lgamvlv", LGAMVLV, [rec(1, "Aviso", "la Ley General de Acceso de las Mujeres a una Vida Libre de Violencia")])
        acronym = item("lfisan", ISAN, [rec(1, "Resolución", "monto del ISAN")])
        old = item("cpeum", "CONSTITUCIÓN Política", [rec(1, "Aviso", None)])
        nothing = item("zzz", "LEY de Cosas Inventadas Sin Sentido", [rec(1, "Aviso", "otra cosa")])
        before = dz.Item("leyes", "ccf", "CÓDIGO Civil Federal", "a.md", "01-01-1960",
                         sl.REASON_BEFORE_DIGITAL_TEXT,
                         dz.diagnose_snapshot("CÓDIGO Civil Federal", [rec(1, "Aviso")],
                                              sl.REASON_BEFORE_DIGITAL_TEXT))
        reach = dz.option_reach([renamed, acronym, old, nothing, before])

        # option C reaches the pre-1973 snapshot too
        self.assertEqual((reach.a, reach.b, reach.c, reach.d, reach.total), (2, 1, 2, 1, 5))
        text = dz.options_section([renamed, acronym, old, nothing, before])
        for letter in ("**A.", "**B.", "**C.", "**D."):
            self.assertIn(letter, text)
        self.assertIn("No option is implemented", text)


def _tgz(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, content in files.items():
            data = content.encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class TestRun(unittest.TestCase):
    """The whole script over a fabricated link file, notes cache and titles."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp))
        self.out, self.dof = self.tmp / "out", self.tmp / "dof"
        (self.out / "notes").mkdir(parents=True)
        self.dof.mkdir()
        link = lambda archivo, reason: {
            "archivo": archivo, "fecha_publicacion": archivo[:10], "codNota": None, "rule": None,
            "reason": reason, "candidates": [], "titulo": None}
        links = {"generado": "g", "coleccion": "leyes", "rules": [], "instrumentos": {
            "lgamvlv": {"nombre": LGAMVLV, "snapshots": [
                link("01-02-2007.md", "no_text_cites_it"), link("02-02-2008.md", "linked")]},
            "lfisan": {"nombre": ISAN, "snapshots": [link("03-03-2009.md", "no_text_cites_it")]},
            "other": {"nombre": "LEY Otra", "snapshots": [link("04-04-2010.md", "several_texts_cite_it")]},
        }}
        (self.out / "leyes.json.gz").write_bytes(gzip.compress(json.dumps(links).encode()))
        days = {
            "01-02-2007": [("4961209", "Decreto por el que se expide la Ley General de Acceso de las Mujeres a una Vida Libre de Violencia", "la Ley General de Acceso de las Mujeres a una Vida Libre de Violencia")],
            "03-03-2009": [("5", "Resolución", "monto del ISAN")],
            "04-04-2010": [("6", "Aviso", "nada")],
        }
        by_file = {}
        for day, notes in days.items():
            d, m, y = day.split("-")
            by_file[f"{d}{m}{y}-notas.json"] = json.dumps({"NotasMatutinas": [
                {"codNota": c, "titulo": t, "fecha": day} for c, t, _ in notes]})
            for c, _, text in notes:
                (self.out / "notes" / f"{c}.md").write_text(text, encoding="utf-8")
        (self.dof / "notas-2007.tgz").write_bytes(_tgz(by_file))

    def args(self, *extra):
        return dz.parse_args(["--outdir", str(self.out), "--dof-cache-dir", str(self.dof), *extra])

    def run_dz(self, *extra):
        def no_socket(*a, **k):
            raise AssertionError("the diagnostic must never open a socket")
        with patch.object(socket.socket, "connect", no_socket), \
                patch("requests.get", side_effect=AssertionError("network")):
            return dz.run(self.args(*extra), log=lambda m: None)

    def test_only_the_default_reason_is_diagnosed_and_both_files_are_written(self):
        items = self.run_dz()

        self.assertEqual(sorted((i.instrumento, i.diagnosis.cause) for i in items),
                         [("lfisan", dz.CAUSE_ACRONYM_ONLY), ("lgamvlv", dz.CAUSE_NEAR_MATCH)])
        followup = (self.out / "FOLLOWUP.md").read_text()
        for part in ("## (a) Counts by cause", "## (b) Name variants found",
                     "## (c) Options to link these snapshots", "## (d) Every snapshot, per instrument"):
            self.assertIn(part, followup)
        rows = list(csv.DictReader(open(self.out / "followup.csv", encoding="utf-8")))
        self.assertEqual(len(rows), 2)
        self.assertEqual(list(rows[0]), list(dz.CSV_FIELDS))

    def test_the_default_reasons_are_no_text_cites_it_and_before_digital_text(self):
        self.assertEqual(dz.DEFAULT_REASONS, ("no_text_cites_it", "before_digital_text"))
        links = json.loads(gzip.decompress((self.out / "leyes.json.gz").read_bytes()))
        links["instrumentos"]["other"]["snapshots"][0]["reason"] = "before_digital_text"
        links["instrumentos"]["other"]["snapshots"][0]["fecha_publicacion"] = "04-04-1960"
        links["instrumentos"]["other"]["snapshots"][0]["archivo"] = "04-04-1960.md"
        (self.out / "leyes.json.gz").write_bytes(gzip.compress(json.dumps(links).encode()))
        by_file = {"04041960-notas.json": json.dumps({"NotasMatutinas": [
            {"codNota": "9", "titulo": "Aviso de LEY Otra", "fecha": "04-04-1960"}]})}
        (self.dof / "notas-1960.tgz").write_bytes(_tgz(by_file))

        items = self.run_dz()

        self.assertEqual(sorted((i.instrumento, i.diagnosis.cause) for i in items),
                         [("lfisan", dz.CAUSE_ACRONYM_ONLY), ("lgamvlv", dz.CAUSE_NEAR_MATCH),
                          ("other", dz.CAUSE_BEFORE_DIGITAL_TEXT)])

    def test_reason_and_instrument_narrow_the_run(self):
        self.assertEqual([i.instrumento for i in self.run_dz("--instrument", "lfisan")], ["lfisan"])
        self.assertEqual([i.instrumento for i in self.run_dz("--reason", "several_texts_cite_it")], ["other"])
        self.assertEqual(len(self.run_dz("--reason", "no_text_cites_it", "--reason", "several_texts_cite_it")), 3)

    def test_the_persons_columns_survive_a_rerun_and_unlinked_rows_are_kept_and_marked(self):
        self.run_dz()
        path = self.out / "followup.csv"
        rows = list(csv.DictReader(open(path, encoding="utf-8")))
        for row in rows:
            if row["instrumento"] == "lgamvlv":
                row["verified_codNota"], row["comment"] = "4961209", "confirmado a mano"
        dz.write_csv(path, rows)

        # lfisan's snapshot is linked now: its row stays, at the end, marked.
        links = json.loads(gzip.decompress((self.out / "leyes.json.gz").read_bytes()))
        links["instrumentos"]["lfisan"]["snapshots"][0]["reason"] = "linked"
        (self.out / "leyes.json.gz").write_bytes(gzip.compress(json.dumps(links).encode()))
        self.run_dz()
        rows = list(csv.DictReader(open(path, encoding="utf-8")))

        self.assertEqual([r["instrumento"] for r in rows], ["lgamvlv", "lfisan"])
        self.assertEqual((rows[0]["verified_codNota"], rows[0]["comment"]), ("4961209", "confirmado a mano"))
        self.assertEqual(rows[1]["cause"], dz.CAUSE_NO_LONGER_UNLINKED)

    def test_a_narrowed_run_leaves_rows_out_of_its_scope_unchanged(self):
        self.run_dz()
        self.run_dz("--instrument", "lgamvlv")
        rows = list(csv.DictReader(open(self.out / "followup.csv", encoding="utf-8")))

        self.assertEqual(sorted(r["instrumento"] for r in rows), ["lfisan", "lgamvlv"])
        self.assertEqual({r["cause"] for r in rows if r["instrumento"] == "lfisan"},
                         {dz.CAUSE_ACRONYM_ONLY})

    def test_a_missing_link_file_ends_with_status_2(self):
        (self.out / "leyes.json.gz").unlink()
        with patch("sys.stderr", new_callable=io.StringIO) as err:
            status = dz.main(["--outdir", str(self.out), "--dof-cache-dir", str(self.dof)])

        self.assertEqual(status, 2)
        self.assertIn("link_scjn_snapshots.py", err.getvalue())

    def test_the_script_has_no_way_to_fetch(self):
        source = (ROOT / "scripts" / "diagnose_unlinked_snapshots.py").read_text()

        for forbidden in ("default_fetcher", "get_document", "requests", "urllib", "socket"):
            self.assertNotIn(f"import {forbidden}", source)
            self.assertNotIn(f"{forbidden}(", source.replace("def default_fetcher", ""))
