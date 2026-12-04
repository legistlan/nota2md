"""`nota2md.snapshot_links`: title normalization, rule 1 and the ladder, the link
store, and the `codNota` -> snapshot lookup `legal_provisions` uses."""

import gzip
import io
import json
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scjn.release as release
from nota2md import snapshot_links as sl
from nota2md.snapshot_links import SnapshotLink


class TestNormalizeAndNamesInstrument(unittest.TestCase):
    def test_folds_accents_case_and_punctuation(self):
        self.assertEqual(sl.normalize_title("LEY de Cámara,  (Reformada)"), "ley de camara reformada")
        self.assertEqual(sl.normalize_title("Código Civil Federal."), "codigo civil federal")

    def test_empty_and_none_normalize_to_empty(self):
        self.assertEqual(sl.normalize_title(""), "")
        self.assertEqual(sl.normalize_title("  -- . "), "")

    def test_a_name_inside_a_title_matches_whatever_the_accents_and_case(self):
        self.assertTrue(sl.names_instrument(
            "CÓDIGO Civil Federal", "DECRETO por el que se reforma el Codigo civil federal,"
        ))

    def test_an_empty_name_never_matches(self):
        self.assertFalse(sl.names_instrument("", "cualquier titulo"))
        self.assertFalse(sl.names_instrument("  --  ", "cualquier titulo"))

    def test_the_match_is_on_word_boundaries(self):
        self.assertFalse(sl.names_instrument("LEY DE AGUA", "LEY DE AGUAS NACIONALES"))
        self.assertTrue(sl.names_instrument("LEY DE AGUA", "reforma a la LEY DE AGUA"))

    def test_known_limit_a_regulation_title_names_its_law(self):
        # Left in on purpose (the issue's Decisions): rule 1 does not guard
        # against a title that contains a law's name while publishing another
        # instrument. The linked sample of the report is where it shows.
        self.assertTrue(sl.names_instrument(
            "LEY DE AGUAS NACIONALES", "REGLAMENTO DE LA LEY DE AGUAS NACIONALES"
        ))


def _rec(cod, titulo):
    return {"codNota": cod, "titulo": titulo}


NOMBRE = "LEY Federal de Cine"


def _snap(fecha, archivo=None):
    return {"archivo": archivo or f"{fecha}.md", "fecha_publicacion": fecha}


class TestRuleUniqueSameDayTitle(unittest.TestCase):
    def link(self, records, snapshots=None, which=0, nombre=NOMBRE):
        snapshots = snapshots or [_snap("05-01-1999")]
        return sl.link_instrument(nombre, snapshots, {"05-01-1999": records})[which]

    def test_one_naming_title_links_with_rule_codnota_and_title(self):
        link = self.link([_rec(1, "DECRETO por el que se reforma la Ley Federal de Cine"),
                          _rec(2, "ACUERDO de otra cosa")])

        self.assertEqual(link.codNota, 1)
        self.assertEqual(link.rule, sl.RULE_UNIQUE_SAME_DAY_TITLE)
        self.assertEqual(link.reason, sl.REASON_LINKED)
        self.assertEqual(link.candidates, [1])
        self.assertEqual(link.titulo, "DECRETO por el que se reforma la Ley Federal de Cine")

    def test_no_title_names_it(self):
        link = self.link([_rec(2, "ACUERDO de otra cosa")])

        self.assertEqual(link.reason, sl.REASON_NO_TITLE_NAMES_IT)
        self.assertIsNone(link.codNota)
        self.assertIsNone(link.rule)
        self.assertIsNone(link.titulo)
        self.assertEqual(link.candidates, [])

    def test_several_titles_name_it_and_carry_their_candidates_sorted(self):
        link = self.link([_rec(9, "DECRETO que reforma la Ley Federal de Cine"),
                          _rec(3, "AVISO sobre la Ley Federal de Cine")])

        self.assertEqual(link.reason, sl.REASON_SEVERAL_TITLES_NAME_IT)
        self.assertIsNone(link.codNota)
        self.assertEqual(link.candidates, [3, 9])

    def test_a_date_absent_from_the_titles(self):
        link = sl.link_instrument(NOMBRE, [_snap("07-07-1999")], {"05-01-1999": []})[0]

        self.assertEqual(link.reason, sl.REASON_DATE_NOT_IN_TITLES)
        self.assertEqual(link.candidates, [])

    def test_two_snapshots_on_one_date_both_get_same_day_snapshots_with_candidates(self):
        links = sl.link_instrument(
            NOMBRE,
            [_snap("05-01-1999", "05-01-1999.md"), _snap("05-01-1999", "05-01-1999-2.md")],
            {"05-01-1999": [_rec(1, "DECRETO que reforma la Ley Federal de Cine")]},
        )

        self.assertEqual([l.reason for l in links], [sl.REASON_SAME_DAY_SNAPSHOTS] * 2)
        self.assertEqual([l.candidates for l in links], [[1], [1]])
        self.assertEqual([l.codNota for l in links], [None, None])

    def test_the_same_day_check_does_not_touch_other_dates(self):
        links = sl.link_instrument(
            NOMBRE,
            [_snap("05-01-1999"), _snap("06-01-1999")],
            {"05-01-1999": [_rec(1, "DECRETO que reforma la Ley Federal de Cine")],
             "06-01-1999": [_rec(2, "DECRETO que reforma la Ley Federal de Cine")]},
        )

        self.assertEqual([l.codNota for l in links], [1, 2])

    def test_a_decree_naming_two_instruments_links_both_to_the_same_codnota(self):
        records = [_rec(7, "DECRETO por el que se reforman la Ley Federal de Cine y la Ley del Libro")]
        cine = self.link(records, nombre="LEY Federal de Cine")
        libro = self.link(records, nombre="Ley del Libro")

        self.assertEqual((cine.codNota, libro.codNota), (7, 7))

    def test_a_note_listed_twice_is_one_candidate(self):
        link = self.link([_rec(1, "Ley Federal de Cine"), _rec(1, "Ley Federal de Cine")])

        self.assertEqual(link.reason, sl.REASON_LINKED)
        self.assertEqual(link.candidates, [1])

    def test_every_snapshot_gets_exactly_one_known_reason(self):
        links = sl.link_instrument(
            NOMBRE,
            [_snap("05-01-1999"), _snap("06-01-1999"), _snap("07-01-1999")],
            {"05-01-1999": [_rec(1, "Ley Federal de Cine")],
             "06-01-1999": [_rec(2, "otra cosa")]},
        )

        self.assertEqual(
            [l.reason for l in links],
            [sl.REASON_LINKED, sl.REASON_NO_TITLE_NAMES_IT, sl.REASON_DATE_NOT_IN_TITLES],
        )
        self.assertTrue(all(l.reason in sl.REASONS for l in links))

    def test_the_ladder_tries_the_next_rule_and_keeps_the_last_reason(self):
        def never(nombre, snapshot, records, dates, previous=None):
            return SnapshotLink(snapshot["archivo"], snapshot["fecha_publicacion"], reason="never")

        def always(nombre, snapshot, records, dates, previous=None):
            return SnapshotLink(snapshot["archivo"], snapshot["fecha_publicacion"],
                                codNota=5, rule="always", reason="linked")

        self.assertEqual(sl.link_instrument(NOMBRE, [_snap("05-01-1999")], {}, rules=(never,))[0].reason,
                         "never")
        self.assertEqual(sl.link_instrument(NOMBRE, [_snap("05-01-1999")], {}, rules=(never, always))[0].codNota, 5)
        self.assertEqual(sl.link_instrument(NOMBRE, [_snap("05-01-1999")], {}, rules=(always, never))[0].rule,
                         "always")

    def test_the_ladder_is_rule_one_the_gate_and_rules_two_and_three_in_order(self):
        self.assertEqual(
            sl.rule_names(),
            [sl.RULE_UNIQUE_SAME_DAY_TITLE, "before_digital_text",
             sl.RULE_UNIQUE_SAME_DAY_DECREE_TEXT, sl.RULE_UNIQUE_SAME_DAY_TEXT],
        )

    def test_a_rule_returning_none_leaves_the_previous_record_standing(self):
        def silent(nombre, snapshot, records, dates, previous=None):
            return None

        links = sl.link_instrument(
            NOMBRE, [_snap("05-01-1999")], {"05-01-1999": [_rec(2, "otra cosa")]},
            rules=(sl.unique_same_day_title, silent),
        )

        self.assertEqual(links[0].reason, sl.REASON_NO_TITLE_NAMES_IT)


def _txt(cod, titulo, texto):
    return {"codNota": cod, "titulo": titulo, "texto": texto}


class TestBeforeDigitalText(unittest.TestCase):
    """Review fix-5: the DOF has digital text from 02-01-1973, so a snapshot
    before that date that no title names is final, whatever texts say."""

    NOMBRE = "CÓDIGO Penal Federal"

    def link(self, fecha, records, nombre=None):
        return sl.link_instrument(nombre or self.NOMBRE, [_snap(fecha)], {fecha: records})[0]

    def test_the_start_is_the_measured_date(self):
        self.assertEqual(sl.DIGITAL_TEXT_START.isoformat(), "1973-01-02")

    def test_01_01_1973_ends_before_digital_text_with_or_without_texto(self):
        for records in (
            [_rec(1, "Aviso")],
            [_txt(1, "Aviso", "nada"), _txt(2, "OTRO", None)],
        ):
            link = self.link("01-01-1973", records)
            self.assertEqual(link.reason, sl.REASON_BEFORE_DIGITAL_TEXT)
            self.assertIsNone(link.codNota)
            self.assertIsNone(link.rule)

    def test_it_is_final_even_when_a_text_cites_the_instrument(self):
        link = self.link("01-01-1973", [
            _txt(1, "DECRETO por el que se reforma algo", "reforma el Código Penal Federal"),
            _txt(2, "Resolución", "cita el Código Penal Federal"),
        ])

        self.assertEqual(link.reason, sl.REASON_BEFORE_DIGITAL_TEXT)
        self.assertIsNone(link.codNota)

    def test_02_01_1973_goes_through_rules_two_and_three_as_before(self):
        decree = self.link("02-01-1973", [
            _txt(1, "DECRETO por el que se reforma algo", "reforma el Código Penal Federal")])
        text = self.link("02-01-1973", [_txt(1, "Resolución", "cita el Código Penal Federal")])
        none = self.link("02-01-1973", [_txt(1, "Resolución", "nada")])

        self.assertEqual((decree.codNota, decree.rule), (1, sl.RULE_UNIQUE_SAME_DAY_DECREE_TEXT))
        self.assertEqual((text.codNota, text.rule), (1, sl.RULE_UNIQUE_SAME_DAY_TEXT))
        self.assertEqual(none.reason, sl.REASON_NO_TEXT_CITES_IT)

    def test_a_snapshot_before_1973_that_a_title_names_is_still_linked_by_rule_one(self):
        link = self.link("15-06-1960", [_rec(7, "DECRETO que reforma el Código Penal Federal")])

        self.assertEqual((link.codNota, link.rule), (7, sl.RULE_UNIQUE_SAME_DAY_TITLE))

    def test_the_other_rule_one_reasons_are_untouched_before_1973(self):
        several = self.link("15-06-1960", [_rec(1, "Aviso del Código Penal Federal"),
                                            _rec(2, "Nota del Código Penal Federal")])
        absent = sl.link_instrument(self.NOMBRE, [_snap("15-06-1960")], {})[0]
        same_day = sl.link_instrument(
            self.NOMBRE, [_snap("15-06-1960", "a.md"), _snap("15-06-1960", "b.md")],
            {"15-06-1960": [_rec(1, "Resolución")]})[0]

        self.assertEqual(several.reason, sl.REASON_SEVERAL_TITLES_NAME_IT)
        self.assertEqual(absent.reason, sl.REASON_DATE_NOT_IN_TITLES)
        self.assertEqual(same_day.reason, sl.REASON_SAME_DAY_SNAPSHOTS)

    def test_the_gate_is_not_a_linking_rule_and_returns_none_for_other_records(self):
        record = SnapshotLink("a.md", "15-06-1960", reason=sl.REASON_NO_TEXT_CITES_IT)
        self.assertIsNone(sl.before_digital_text(self.NOMBRE, _snap("15-06-1960"), [], [], record))
        self.assertIsNone(sl.before_digital_text(self.NOMBRE, _snap("15-06-1960"), [], [], None))
        self.assertIsNone(sl.before_digital_text(
            self.NOMBRE, {"archivo": "x.md", "fecha_publicacion": "no-date"}, [], [],
            SnapshotLink("x.md", "no-date", reason=sl.REASON_NO_TITLE_NAMES_IT)))


class TestRuleUniqueSameDayDecreeText(unittest.TestCase):
    """Rule 2: a snapshot no title names is linked to the one DECRETO or LEY
    note of the day whose full text cites the instrument."""

    NOMBRE = "LEY de la Industria"

    def link(self, records, snapshots=None, which=0):
        return sl.link_instrument(
            self.NOMBRE, snapshots or [_snap("08-06-2016")], {"08-06-2016": records}
        )[which]

    def test_exactly_one_citing_decree_links(self):
        link = self.link([
            _txt(1, "Decreto por el que se reforman diversas Leyes Federales",
                 "se reforma la Ley de la Industria"),
            _txt(2, "Decreto por el que se reforma otra cosa", "nada"),
            _txt(3, "AVISO", "cita la Ley de la Industria"),  # not a decree: not read by rule 2
        ])

        self.assertEqual(link.codNota, 1)
        self.assertEqual(link.rule, sl.RULE_UNIQUE_SAME_DAY_DECREE_TEXT)
        self.assertEqual(link.reason, sl.REASON_LINKED)
        self.assertEqual(link.candidates, [1])
        self.assertTrue(link.titulo.startswith("Decreto por el que se reforman diversas"))

    def test_the_decree_is_linked_even_when_non_decree_notes_cite_it_too(self):
        # An omnibus decree plus three other notes citing the law: rule 3
        # never sees it.
        link = self.link([
            _txt(1, "DECRETO por el que se reforman varias leyes", "Ley de la Industria"),
            _txt(2, "Aviso uno", "Ley de la Industria"),
            _txt(3, "Aviso dos", "Ley de la Industria"),
            _txt(4, "Aviso tres", "Ley de la Industria"),
        ])

        self.assertEqual((link.codNota, link.rule), (1, sl.RULE_UNIQUE_SAME_DAY_DECREE_TEXT))

    def test_two_citing_decrees_are_final(self):
        link = self.link([
            _txt(1, "DECRETO uno", "Ley de la Industria"),
            _txt(2, "LEY que reforma", "la Ley de la Industria"),
            _txt(3, "Resolución", "Ley de la Industria"),  # rule 3 must not rescue it
        ])

        self.assertEqual(link.reason, sl.REASON_SEVERAL_DECREE_TEXTS_CITE_IT)
        self.assertEqual(link.candidates, [1, 2])
        self.assertIsNone(link.codNota)
        self.assertIsNone(link.rule)

    def test_no_citing_decree_goes_on_to_rule_three(self):
        # The decree does not cite it, exactly one other note does.
        link = self.link([
            _txt(1, "DECRETO por el que se reforma algo", "nada"),
            _txt(2, "Resolución", "conforme a la Ley de la Industria"),
        ])

        self.assertEqual((link.codNota, link.rule), (2, sl.RULE_UNIQUE_SAME_DAY_TEXT))

    def test_no_citing_decree_and_texts_not_all_at_hand_keeps_rule_two_s_reason(self):
        link = self.link([
            _txt(1, "DECRETO por el que se reforma algo", "nada"),
            {"codNota": 2, "titulo": "Resolución"},   # full texts not fetched
        ])

        self.assertEqual(link.reason, sl.REASON_NO_DECREE_TEXT_CITES_IT)
        self.assertIsNone(link.codNota)

    def test_no_citing_text_at_all_ends_no_text_cites_it(self):
        link = self.link([_txt(1, "DECRETO uno", "nada"), _txt(2, "Resolución", "tampoco")])

        self.assertEqual(link.reason, sl.REASON_NO_TEXT_CITES_IT)

    def test_no_decree_note_that_day_means_rule_two_does_not_apply(self):
        # Only decree texts need a "texto": here there is no decree, so the
        # rule returns None and rule 1's reason stands (no rule 3 texts either).
        link = self.link([{"codNota": 1, "titulo": "Resolución"}])
        self.assertEqual(link.reason, sl.REASON_NO_TITLE_NAMES_IT)
        self.assertIsNone(sl.unique_same_day_decree_text(
            self.NOMBRE, _snap("08-06-2016"), [_txt(1, "Resolución", "Ley de la Industria")],
            [], SnapshotLink("a.md", "08-06-2016", reason=sl.REASON_NO_TITLE_NAMES_IT)))

    def test_a_decree_note_without_texto_means_the_texts_are_not_at_hand(self):
        link = self.link([
            {"codNota": 1, "titulo": "DECRETO uno"},
            _txt(2, "Resolución", "Ley de la Industria"),
        ])

        self.assertEqual(link.reason, sl.REASON_NO_TITLE_NAMES_IT)

    def test_a_non_decree_note_without_texto_does_not_stop_it(self):
        link = self.link([
            _txt(1, "DECRETO uno", "reforma la Ley de la Industria"),
            {"codNota": 2, "titulo": "Resolución"},
        ])

        self.assertEqual((link.codNota, link.rule), (1, sl.RULE_UNIQUE_SAME_DAY_DECREE_TEXT))

    def test_a_decree_with_no_digital_text_is_tolerated(self):
        link = self.link([_txt(1, "DECRETO uno", None), _txt(2, "LEY dos", "Ley de la Industria")])

        self.assertEqual(link.codNota, 2)

    def test_rule_one_results_are_never_touched(self):
        texto = "Ley de la Industria"
        by_title = self.link([_txt(1, "DECRETO que reforma la Ley de la Industria", "nada"),
                              _txt(2, "DECRETO", texto)])
        self.assertEqual((by_title.codNota, by_title.rule), (1, sl.RULE_UNIQUE_SAME_DAY_TITLE))
        same_day = self.link([_txt(2, "DECRETO", texto)],
                             snapshots=[_snap("08-06-2016", "a.md"), _snap("08-06-2016", "b.md")])
        self.assertEqual(same_day.reason, sl.REASON_SAME_DAY_SNAPSHOTS)

    def test_a_day_without_decrees_behaves_as_before_review_fix_3(self):
        records = [_txt(1, "Resolución uno", "Ley de la Industria"), _txt(2, "AVISO", "nada")]
        with_three = self.link(records)
        only_text_rule = sl.link_instrument(
            self.NOMBRE, [_snap("08-06-2016")], {"08-06-2016": records},
            rules=(sl.unique_same_day_title, sl.unique_same_day_text),
        )[0]

        self.assertEqual(with_three.to_dict(), only_text_rule.to_dict())
        self.assertEqual(with_three.codNota, 1)


class TestRuleUniqueSameDayText(unittest.TestCase):
    """Rule 3: a snapshot still unlinked is linked to the one note of the day
    whose full text cites the instrument, on every day."""

    NOMBRE = "CÓDIGO Fiscal de la Federación"

    def link(self, records, nombre=None, snapshots=None, which=0):
        snapshots = snapshots or [_snap("28-12-2025")]
        return sl.link_instrument(
            nombre or self.NOMBRE, snapshots, {"28-12-2025": records}
        )[which]

    def test_exactly_one_citing_text_links(self):
        link = self.link([
            _txt(5777218, "Resolución Miscelánea Fiscal para 2026", "sin citas"),
            _txt(5777219, "Anexos 4, 5, 6, 8, 15 y 25 de la Resolución Miscelánea Fiscal para 2026",
                 "... conforme al Código Fiscal de la Federación ..."),
            _txt(5777220, "AVISO de otra cosa", "nada"),
        ])

        self.assertEqual(link.codNota, 5777219)
        self.assertEqual(link.rule, sl.RULE_UNIQUE_SAME_DAY_TEXT)
        self.assertEqual(link.reason, sl.REASON_LINKED)
        self.assertEqual(link.candidates, [5777219])
        self.assertTrue(link.titulo.startswith("Anexos 4, 5, 6"))

    def test_several_citing_texts_are_not_linked_and_all_are_candidates(self):
        # A day shaped like cff 03-01-2014: four notes cite the law, and the
        # right one cites it least. Never pick by citation count.
        link = self.link([
            _txt(1, "Resolución uno", "Código Fiscal de la Federación " * 5),
            _txt(2, "Resolución dos", "el Código Fiscal de la Federación"),
            _txt(3, "Resolución tres", "Código Fiscal de la Federación " * 3),
            _txt(4, "Resolución cuatro", "Código Fiscal de la Federación"),
            _txt(5, "Resolución cinco", "nada"),
        ])

        self.assertIsNone(link.codNota)
        self.assertIsNone(link.rule)
        self.assertEqual(link.reason, sl.REASON_SEVERAL_TEXTS_CITE_IT)
        self.assertEqual(link.candidates, [1, 2, 3, 4])

    def test_no_citing_text(self):
        link = self.link([_txt(1, "Resolución uno", "nada"), _txt(2, "Resolución dos", "tampoco")])

        self.assertEqual(link.reason, sl.REASON_NO_TEXT_CITES_IT)
        self.assertEqual(link.candidates, [])
        self.assertIsNone(link.codNota)

    def test_a_day_with_a_decree_is_no_longer_excluded(self):
        # Before review fix-3 the rule did not apply on a day with a DECRETO or
        # LEY title. Now it works on every day: here the decree does not cite
        # the law (rule 2 says so) and exactly one other note does.
        link = self.link([
            _txt(1, "DECRETO por el que se reforma algo", "sin la ley"),
            _txt(2, "Resolución", "conforme al Código Fiscal de la Federación"),
        ])

        self.assertEqual(link.codNota, 2)
        self.assertEqual(link.rule, sl.RULE_UNIQUE_SAME_DAY_TEXT)

    def test_only_the_first_word_of_the_title_counts_as_opening_with_decreto_or_ley(self):
        self.assertTrue(sl.opens_with_decreto_or_ley("  DECRETO por el que..."))
        self.assertTrue(sl.opens_with_decreto_or_ley("Ley Federal de Cine"))
        self.assertFalse(sl.opens_with_decreto_or_ley("Resolución sobre el decreto"))
        self.assertFalse(sl.opens_with_decreto_or_ley("LEYENDA de algo"))
        self.assertFalse(sl.opens_with_decreto_or_ley(""))

    def test_a_record_without_the_texto_key_means_the_texts_are_not_at_hand(self):
        link = self.link([
            _txt(1, "Resolución uno", "cita al Código Fiscal de la Federación"),
            {"codNota": 2, "titulo": "Resolución dos"},
        ])

        self.assertEqual(link.reason, sl.REASON_NO_TITLE_NAMES_IT)
        self.assertIsNone(link.codNota)

    def test_a_note_with_no_digital_text_is_tolerated(self):
        link = self.link([
            _txt(1, "Resolución uno", None),
            _txt(2, "Resolución dos", ""),
            _txt(3, "Resolución tres", "Código Fiscal de la Federación"),
        ])

        self.assertEqual(link.codNota, 3)

    def test_the_text_match_is_the_title_match_word_boundaries_included(self):
        link = self.link(
            [_txt(1, "Resolución", "la Ley de Aguas Nacionales")], nombre="LEY de Agua"
        )

        self.assertEqual(link.reason, sl.REASON_NO_TEXT_CITES_IT)

    def test_rule_one_results_are_never_touched(self):
        # Linked by title, several titles, same-day snapshots, a date absent
        # from the titles: texts present on the records change none of them.
        texto = "cita al Código Fiscal de la Federación"
        records = [
            _txt(1, "DECRETO que reforma el Código Fiscal de la Federación", texto),
            _txt(2, "Resolución", texto),
        ]
        linked = self.link(records)
        self.assertEqual((linked.codNota, linked.rule), (1, sl.RULE_UNIQUE_SAME_DAY_TITLE))

        several = self.link([
            _txt(1, "Aviso sobre el Código Fiscal de la Federación", texto),
            _txt(2, "Nota sobre el Código Fiscal de la Federación", texto),
        ])
        self.assertEqual(several.reason, sl.REASON_SEVERAL_TITLES_NAME_IT)

        same_day = self.link(
            [_txt(1, "Resolución", texto)],
            snapshots=[_snap("28-12-2025", "a.md"), _snap("28-12-2025", "b.md")],
        )
        self.assertEqual(same_day.reason, sl.REASON_SAME_DAY_SNAPSHOTS)

        absent = sl.link_instrument(self.NOMBRE, [_snap("29-12-2025")], {"28-12-2025": records})[0]
        self.assertEqual(absent.reason, sl.REASON_DATE_NOT_IN_TITLES)

    def test_it_does_not_apply_to_other_reasons_nor_to_a_day_without_notes(self):
        # Rule 1's other reasons are never touched, whatever the texts say.
        texto = "Código Fiscal de la Federación"
        several = self.link([_txt(1, "Aviso sobre el Código Fiscal de la Federación", texto),
                             _txt(2, "Nota sobre el Código Fiscal de la Federación", texto)])
        self.assertEqual(several.reason, sl.REASON_SEVERAL_TITLES_NAME_IT)
        record = SnapshotLink("a.md", "28-12-2025", reason=sl.REASON_SAME_DAY_SNAPSHOTS)
        self.assertIsNone(sl.unique_same_day_text(self.NOMBRE, _snap("28-12-2025"), [], [], record))
        self.assertIsNone(sl.unique_same_day_text(self.NOMBRE, _snap("28-12-2025"), [], [], None))

    def test_without_texts_the_ladder_gives_rule_one_s_answer(self):
        records = [_rec(1, "Resolución"), _rec(2, "AVISO")]
        both = sl.link_instrument(self.NOMBRE, [_snap("28-12-2025")], {"28-12-2025": records})  # all three rules
        first_only = sl.link_instrument(
            self.NOMBRE, [_snap("28-12-2025")], {"28-12-2025": records},
            rules=(sl.unique_same_day_title,),
        )

        self.assertEqual([l.to_dict() for l in both], [l.to_dict() for l in first_only])


class TestLinkStore(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp))
        sl.clear_links_memo()
        self.addCleanup(sl.clear_links_memo)

    def _instrumentos(self, cod=5):
        link = SnapshotLink("05-01-1999.md", "05-01-1999", codNota=cod,
                            rule=sl.RULE_UNIQUE_SAME_DAY_TITLE, reason="linked",
                            candidates=[cod], titulo="LEY Federal de Cine")
        return {"lfca": {"nombre": "LEY Federal de Cine", "snapshots": [link]}}

    def test_write_then_read_round_trips(self):
        directorio = self.tmp / "scjn-dof-links"
        destino = sl.write_links(directorio, "leyes", self._instrumentos(), "2026-11-24T00:00:00+00:00")

        self.assertEqual(destino, directorio / "leyes.json.gz")
        datos = sl.read_links("leyes", cache_dir=self.tmp)
        self.assertEqual(datos["coleccion"], "leyes")
        self.assertEqual(datos["generado"], "2026-11-24T00:00:00+00:00")
        self.assertEqual(
            datos["rules"],
            ["unique_same_day_title", "before_digital_text", "unique_same_day_decree_text", "unique_same_day_text"])
        entry = datos["instrumentos"]["lfca"]
        self.assertEqual(entry["nombre"], "LEY Federal de Cine")
        self.assertEqual(SnapshotLink.from_dict(entry["snapshots"][0]),
                         self._instrumentos()["lfca"]["snapshots"][0])

    def test_a_missing_file_reads_as_none(self):
        self.assertIsNone(sl.read_links("leyes", cache_dir=self.tmp))
        self.assertIsNone(sl.read_links("leyes", cache_dir=None))

    def test_a_collection_outside_the_five_is_refused(self):
        with self.assertRaises(ValueError):
            sl.write_links(self.tmp, "normas", {}, "x")

    def test_the_memo_is_per_directory_and_only_keeps_what_was_found(self):
        otro = self.tmp / "otro"
        sl.write_links(self.tmp / "scjn-dof-links", "leyes", self._instrumentos(5), "g")
        self.assertIsNone(sl.read_links("leyes", cache_dir=otro))

        sl.write_links(otro / "scjn-dof-links", "leyes", self._instrumentos(6), "g")
        # The None above was not memoized: the file installed later is seen.
        self.assertEqual(sl.read_links("leyes", cache_dir=otro)["instrumentos"]["lfca"]
                         ["snapshots"][0]["codNota"], 6)
        self.assertEqual(sl.read_links("leyes", cache_dir=self.tmp)["instrumentos"]["lfca"]
                         ["snapshots"][0]["codNota"], 5)

        # Rewriting the file does not show through the memo until it is cleared.
        sl.write_links(self.tmp / "scjn-dof-links", "leyes", self._instrumentos(99), "g")
        self.assertEqual(sl.read_links("leyes", cache_dir=self.tmp)["instrumentos"]["lfca"]
                         ["snapshots"][0]["codNota"], 5)
        sl.clear_links_memo()
        self.assertEqual(sl.read_links("leyes", cache_dir=self.tmp)["instrumentos"]["lfca"]
                         ["snapshots"][0]["codNota"], 99)

    def test_the_default_directory_is_the_nota2md_cache(self):
        from nota2md import cache
        with patch.object(cache, "CACHE_DIR", self.tmp):
            sl.write_links(sl.links_directory(), "leyes", self._instrumentos(), "g")
            self.assertTrue((self.tmp / "scjn-dof-links" / "leyes.json.gz").is_file())
            self.assertIsNotNone(sl.read_links("leyes"))

    def test_the_same_input_writes_the_same_bytes(self):
        a = sl.write_links(self.tmp / "a", "leyes", self._instrumentos(), "g")
        b = sl.write_links(self.tmp / "b", "leyes", self._instrumentos(), "g")

        self.assertEqual(a.read_bytes(), b.read_bytes())


def _hacer_tgz(archivos: dict) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for nombre, contenido in archivos.items():
            data = contenido if isinstance(contenido, bytes) else contenido.encode("utf-8")
            info = tarfile.TarInfo(name=nombre)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _link(archivo, cod):
    return SnapshotLink(archivo, archivo[:10], codNota=cod,
                        rule=sl.RULE_UNIQUE_SAME_DAY_TITLE if cod else None,
                        reason="linked" if cod else sl.REASON_NO_TITLE_NAMES_IT)


class TestLocalizaYSnapshotDeCodNota(unittest.TestCase):
    """The nine cases `nota2md.linking` used to carry (issue #209), rebuilt on
    a link file in one temporary directory and a fake `<slug>.tgz` in another:
    the link store and the `scjn` cache are two separate arguments. No network
    in sight, since every reader underneath is disk-only."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp))
        self.links = self.tmp / "nota2md-cache"
        self.scjn = self.tmp / "scjn-cache"
        (self.scjn / "scjn-leyes").mkdir(parents=True)
        sl.clear_links_memo()
        self.addCleanup(sl.clear_links_memo)

    def _publica(self, enlaces: dict, nombres: dict | None = None, **tarballs):
        """`enlaces`: slug -> list of (archivo, codNota)."""
        instrumentos = {
            slug: {"nombre": (nombres or {}).get(slug, slug.upper()),
                   "snapshots": [_link(a, c) for a, c in pares]}
            for slug, pares in enlaces.items()
        }
        sl.write_links(self.links / "scjn-dof-links", "leyes", instrumentos, "g")
        for slug, archivos in tarballs.items():
            (self.scjn / "scjn-leyes" / f"{slug}.tgz").write_bytes(_hacer_tgz(archivos))

    def _snapshot(self, cod, **kwargs):
        return sl.snapshot_de_codNota(cod, cache_dir=self.scjn, links_dir=self.links, **kwargs)

    def _localiza(self, cod, **kwargs):
        return sl.localiza_codNota(cod, cache_dir=self.scjn, links_dir=self.links, **kwargs)

    def test_regresa_el_markdown_del_snapshot_de_esa_reforma(self):
        self._publica({"lfca": [("05-01-1999.md", 4967917)]},
                      lfca={"lfca/05-01-1999.md": "fuente: scjn\n\n**TEXTO ORIGINAL.**"})

        slug, archivo, markdown = self._snapshot(4967917)

        self.assertEqual((slug, archivo), ("lfca", "05-01-1999.md"))
        self.assertIn("fuente: scjn", markdown)

    def test_the_outline_markers_are_taken_out(self):
        from scjn.outline import strip_markers
        crudo = "fuente: scjn\n\n**TEXTO ORIGINAL.**\n"
        self._publica({"lfca": [("05-01-1999.md", 1)]}, lfca={"lfca/05-01-1999.md": crudo})

        self.assertEqual(self._snapshot(1)[2], strip_markers(crudo))

    def test_localiza_codnota_regresa_solo_la_ubicacion(self):
        self._publica({"lfca": [("05-01-1999.md", 4967917)]})

        self.assertEqual(self._localiza(4967917), ("lfca", "05-01-1999.md"))

    def test_regresa_none_cuando_el_codnota_no_esta_enlazado(self):
        self._publica({"lfca": [("05-01-1999.md", 1), ("06-01-1999.md", None)]})

        self.assertIsNone(self._snapshot(999))

    def test_sin_archivo_de_enlaces_regresa_none(self):
        self.assertIsNone(self._snapshot(4967917))
        self.assertIsNone(self._localiza(4967917))

    def test_lanza_value_error_cuando_el_decreto_esta_enlazado_a_varias_leyes(self):
        self._publica({"lft": [("a.md", 500)], "lss": [("b.md", 500)]},
                      {"lft": "Ley Federal del Trabajo", "lss": "Ley del Seguro Social"})

        with self.assertRaises(ValueError) as ctx:
            self._snapshot(500)

        self.assertIn("lft", str(ctx.exception))
        self.assertIn("Ley del Seguro Social", str(ctx.exception))

    def test_instrumento_desempata_entre_varias_leyes(self):
        self._publica({"lft": [("a.md", 500)], "lss": [("b.md", 500)]},
                      lss={"lss/b.md": "TEXTO DE LA LSS"})

        slug, _, markdown = self._snapshot(500, instrumento="lss")

        self.assertEqual(slug, "lss")
        self.assertEqual(markdown, "TEXTO DE LA LSS")

    def test_instrumento_al_que_no_esta_enlazado_es_un_error_no_un_none(self):
        self._publica({"lft": [("a.md", 500)]})

        with self.assertRaises(ValueError):
            self._snapshot(500, instrumento="lss")

    def test_acepta_un_codnota_en_texto_igual_que_en_entero(self):
        self._publica({"lft": [("a.md", 7)]}, lft={"lft/a.md": "TEXTO"})

        self.assertIsNotNone(self._snapshot("7"))

    def test_the_store_directory_is_not_the_scjn_directory(self):
        # The link file sits under `links`, the tarball under `scjn`: pointing
        # the link store at the scjn cache finds no links at all.
        self._publica({"lfca": [("05-01-1999.md", 1)]}, lfca={"lfca/05-01-1999.md": "T"})

        self.assertIsNone(sl.snapshot_de_codNota(1, cache_dir=self.scjn, links_dir=self.scjn))

    def test_tarball_no_cacheado_lanza_assetnotcached(self):
        self._publica({"lfca": [("05-01-1999.md", 4967917)]})

        with self.assertRaises(release.AssetNotCached):
            self._snapshot(4967917)

    @patch("requests.get", side_effect=ConnectionError("network unreachable"))
    def test_no_toca_la_red(self, mock_get):
        self._publica({"lfca": [("05-01-1999.md", 4967917)]},
                      lfca={"lfca/05-01-1999.md": "**TEXTO.**"})

        self._snapshot(4967917)

        mock_get.assert_not_called()
