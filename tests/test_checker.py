import tempfile
from dataclasses import replace
import unittest
from pathlib import Path

from checker.checks import (
    BOOK_CHECKS, CHECKS, ERROR, PROJECT_CHECKS, SOURCE_CHECKS, WARNING, CheckContext, UsageCounter,
    check_hyphenation, check_lists, check_name_case, check_references, check_styled_words, check_unused,
    check_variants,
)
from checker.books import book_from_file_name, file_number
from checker.hyphenation import inconsistent_affixes, is_unhyphenated, load_hyphenation, rule_violations
from checker.languages import GENERIC, PROFILES, profile_for
from checker.parallels import PassageStatus
from checker.quotes import check_quotes
from checker.references import parse_reference
from checker.settings import ReferenceFormat, load_settings, split_list
from checker.spelling import SpellingEntry, SpellingList, load_spelling_status
from checker.tokens import Run, join_words, punctuation_pattern, split_runs
from checker.structure import index_book
from checker.usfm import parse_usfm

SETTINGS_XML = """﻿<ScriptureText>
  <Name>test</Name>
  <FileNamePostPart>test.SFM</FileNamePostPart>
  <ValidCharacters>  \n а б в г д е є і ї к л м н о п р с т у ш я А Б В Г Д К Л М Н О П Р С Т Ш Я . , ! ? : - « » ʼ   0 1 2 3 4 5 6 7 8 9</ValidCharacters>
  <InvalidCharacters>’ "</InvalidCharacters>
  <ValidPunctuation>._ ,_ !_ ?_ :_ - ʼ _« »_ »._ :_«</ValidPunctuation>
  <InvalidPunctuation>, _,_</InvalidPunctuation>
  <ValidPunctuation_NonText>- ʼ</ValidPunctuation_NonText>
  <Abbreviations>св. див.</Abbreviations>
  <ValidMixedCapitalization>Бет-Ель</ValidMixedCapitalization>
  <InvalidMixedCapitalization>аджеТи</InvalidMixedCapitalization>
  <SentenceFinalPunctuation>.?!:</SentenceFinalPunctuation>
  <ValidSentenceFinalPunctCapitalization>? : !\\0020–</ValidSentenceFinalPunctCapitalization>
  <ValidUncapitalizedStyles>q1</ValidUncapitalizedStyles>
  <InvalidUncapitalizedStyles>p</InvalidUncapitalizedStyles>
  <NumberDecimalPoint>,</NumberDecimalPoint>
  <NumberMedialPunctuation>-/–</NumberMedialPunctuation>
  <ChapterVerseSeparator>:</ChapterVerseSeparator>
  <NumberThousandsSeparator> </NumberThousandsSeparator>
  <Pairs>(/) [/]</Pairs>
  <RepeatableWords>так</RepeatableWords>
  <NonRepeatableWords>і</NonRepeatableWords>
  <ValidParagraphFinalPunctuationItems>p_. p_! q1_, q1 s1</ValidParagraphFinalPunctuationItems>
  <InvalidParagraphFinalPunctuationItems>q1_:</InvalidParagraphFinalPunctuationItems>
  <MarkersRequiringSentenceFinalPunctuation>p</MarkersRequiringSentenceFinalPunctuation>
  <NormalizationForm>NFC</NormalizationForm>
</ScriptureText>"""

SPELLING_XML = """<?xml version="1.0" encoding="utf-8"?>
<SpellingStatus>
  <Status Word="слово" State="R" />
  <Status Word="аарона" State="R"><SpecificCase>Аарона</SpecificCase></Status>
  <Status Word="господь" State="R"><SpecificCase>ГОСПОДЬ</SpecificCase></Status>
  <Status Word="ен-мішпату" State="R"><SpecificCase>Ен-Мішпату</SpecificCase></Status>
  <Status Word="помилка" State="W"><Correction>правильно</Correction></Status>
  <Status Word="дивіться" State="R" />
  <Status Word="Дивіться" State="W"><Correction>дивиться</Correction></Status>
</SpellingStatus>"""


class TempProjectMixin:
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "Settings.xml").write_text(SETTINGS_XML, encoding="utf-8")
        (self.root / "SpellingStatus.xml").write_text(SPELLING_XML, encoding="utf-8")
        self.settings = load_settings(self.root / "Settings.xml")
        self.spelling = load_spelling_status(self.root / "SpellingStatus.xml")
        self.ctx = CheckContext(self.settings, self.spelling)

    def tearDown(self):
        self._tmp.cleanup()

    def run_check(self, name, usfm):
        return [f for segment in parse_usfm(usfm, "TST") for f in CHECKS[name](self.ctx.analyse(segment), self.ctx)]


class ChosenBooksTest(TempProjectMixin, unittest.TestCase):
    def test_whole_project_checks_read_all_books(self):
        from checker.cli import run_checks
        (self.root / "08RUTtest.SFM").write_text("\\id RUT\n\\c 1\n\\p \\v 1 Слово помилка.\n", encoding="utf-8")
        (self.root / "45ROMtest.SFM").write_text("\\id ROM\n\\c 1\n\\p \\v 1 Аарона помилка.\n",
                                                 encoding="utf-8")
        findings = list(run_checks(self.root, ["spelling", "unused"], ["RUT"]))
        self.assertEqual({f.book for f in findings if f.check == "spelling"}, {"RUT"})  # only the chosen book
        unused = {f.item for f in findings if f.check == "unused"}
        self.assertNotIn("аарона", unused)  # used in ROM: Unit 1 reads all books
        self.assertIn("господь", unused)
        everything = list(run_checks(self.root, ["unused"], None))
        self.assertEqual(unused, {f.item for f in everything})


class SettingsTest(TempProjectMixin, unittest.TestCase):
    def test_split_list_keeps_unicode_spaces_and_decodes_escapes(self):
        self.assertEqual(split_list(" a \n  !\\0020– "), ("a", " ", "! –"))

    def test_load_settings(self):
        self.assertIn(" ", self.settings.valid_characters)
        self.assertIn("»._", self.settings.valid_punctuation)
        self.assertIn("! –", self.settings.valid_sentence_final_capitalization)
        self.assertEqual(self.settings.sentence_final_punctuation, frozenset(".?!:"))
        # NumberMedialPunctuation "-/–" is a set of characters, "/" included.
        self.assertEqual(self.settings.number_medial_punctuation, frozenset({",", "-", "/", "–", ":", " "}))
        self.assertEqual(self.settings.pairs, (("(", ")"), ("[", "]")))
        self.assertIn("ʼ", self.settings.punctuation_characters)
        self.assertNotIn("_", self.settings.punctuation_characters)

    def test_daughter_project_takes_the_versification_of_its_parent(self):
        for name, xml in (("Base", "<Versification>5</Versification><TranslationInfo>Standard::</TranslationInfo>"),
                          ("Child", "<TranslationInfo>Daughter:Base:93e0</TranslationInfo>"),
                          ("Orphan", "<TranslationInfo>Daughter:Missing:93e0</TranslationInfo>")):
            (self.root / name).mkdir()
            (self.root / name / "Settings.xml").write_text(f"<ScriptureText>{xml}</ScriptureText>", encoding="utf-8")
        self.assertEqual(load_settings(self.root / "Child" / "Settings.xml").versification, "5")
        self.assertEqual(load_settings(self.root / "Orphan" / "Settings.xml").versification, "")  # parent not here

    def test_settings_written_differently_in_other_projects(self):
        # e.g. the English project: space separated SentenceFinalPunctuation, no ValidPunctuation_NonText.
        path = self.root / "Other.xml"
        path.write_text("<ScriptureText><SentenceFinalPunctuation>. ! ? : —</SentenceFinalPunctuation>"
                        "</ScriptureText>", encoding="utf-8")
        other = load_settings(path)
        self.assertEqual(other.sentence_final_punctuation, frozenset(".!?:—"))
        self.assertIn("ʼ", other.word_medial_punctuation)
        self.assertIn("-", other.word_medial_punctuation)

    def test_load_spelling_status(self):
        self.assertEqual(self.spelling.lookup("Слово").state, "R")
        self.assertEqual(self.spelling.lookup("аарона").specific_cases, ("Аарона",))
        self.assertEqual(self.spelling.lookup("помилка").corrections, ("правильно",))
        self.assertIsNone(self.spelling.lookup("інше"))


class UsfmTest(unittest.TestCase):
    def test_segments_refs_and_notes(self):
        usfm = ("\\id TST - Test\r\n\\c 1\r\n\\p\r\n\\v 1 Перше\\f + \\fr 1:1 \\ft Примітка.\\f* слово.\r\n"
                "\\v 2 \\nd Господь\\nd* сказав.\r\n\\q1 Вірш \\xt 8-му|TST 1:8\\xt*.")
        main, note, poem = parse_usfm(usfm)
        self.assertEqual(main.text, "Перше слово. Господь сказав.")
        self.assertEqual(main.book, "TST")
        self.assertEqual(main.ref_at(0), "1:1")
        self.assertEqual(main.ref_at(main.text.index("Господь")), "1:2")
        self.assertEqual((note.text, note.in_note, note.ref_at(0)), ("Примітка.", True, "1:1"))
        self.assertEqual((poem.style, poem.text), ("q1", "Вірш 8-му."))

    def test_category_marker_is_skipped(self):
        (note,) = [s for s in parse_usfm("\\p Text\\f + \\cat dup\\cat*\\fr 1:1 \\ft Or sea\\f*") if s.in_note]
        self.assertEqual(note.text, "Or sea")


class TokensTest(unittest.TestCase):
    def test_runs_words_and_patterns(self):
        text = "«Кірʼят-Арбу», слово"
        runs = split_runs(text, lambda ch: ch.isalpha() and ch != "ʼ")
        words = join_words(runs, frozenset("-ʼ"))
        self.assertEqual([w.text for w in words], ["Кірʼят-Арбу", "слово"])
        self.assertEqual(punctuation_pattern(runs[0], len(text)), "_«")
        self.assertEqual(punctuation_pattern(Run("», ", 12, False), len(text)), "»,_")


class ChecksTest(TempProjectMixin, unittest.TestCase):
    def test_characters(self):
        findings = self.run_check("characters", "\\p Слово’ й")
        self.assertEqual([(f.severity, f.item) for f in findings], [(ERROR, "’"), (WARNING, "й")])

    def test_punctuation(self):
        findings = self.run_check("punctuation", "\\p Слово , слово; слово 6,8.")
        self.assertEqual([(f.severity, f.item) for f in findings], [(ERROR, "_,_"), (WARNING, ";_")])

    def test_mixed_capitalization(self):
        # Бет-Ель is in ValidMixedCapitalization only, which is ignored; Ен-Мішпату is approved in SpellingStatus.
        findings = self.run_check("mixed-capitalization", "\\p Ен-Мішпату Бет-Ель аджеТи ен-Мішпату США.")
        self.assertEqual([(f.severity, f.item) for f in findings],
                         [(WARNING, "Бет-Ель"), (ERROR, "аджеТи"), (WARNING, "ен-Мішпату")])

    def test_capitalization(self):
        findings = self.run_check("capitalization", "\\p слово. слово св. слово? слово! – слово")
        self.assertEqual([f.item for f in findings], ["p", "."])
        self.assertEqual(self.run_check("capitalization", "\\q1 слово"), [])

    def test_spelling(self):
        findings = self.run_check("spelling", "\\p Слово помилка аарона інше 12 «Дивіться, дивіться \\nd Господь\\nd*")
        self.assertEqual([(f.severity, f.item) for f in findings],
                         [(ERROR, "помилка"), (WARNING, "аарона"), (WARNING, "інше"), (WARNING, "Дивіться")])
        self.assertIn("Wordlist disagrees with itself", findings[-1].message)

    def test_numbers(self):
        from checker.checks import UsageCounter, check_numbers
        self.ctx.settings = replace(self.settings, number_thousands_separator=".")
        usfm = ("\\id TST\n\\ip У 1446 році.\n\\c 1\n\\p "
                + " ".join(f"\\v {n} Було 4.000 воїнів." for n in range(1, 13))
                + " \\v 13 Було 4000 воїнів і 12.000 коней, H1234.")
        usage = UsageCounter()
        for segment in parse_usfm(usfm, "TST"):
            usage.add(self.ctx.analyse(segment), self.ctx)
        findings = list(check_numbers(usage, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in findings], [("1:13", "4000")])
        self.assertIn("12 of 13", findings[0].message)
        self.assertIn("4000", findings[0].context)

    def _poetry_usage(self, usfm: str):
        from checker.checks import UsageCounter
        usage = UsageCounter()
        for segment in parse_usfm(usfm, "TST"):
            usage.add(self.ctx.analyse(segment), self.ctx)
        return usage

    def test_poetry_numbers(self):
        from checker.poetry import check_poetry_numbers
        usage = self._poetry_usage(
            "\\id TST\n\\c 1\n\\p \\v 1 Їх було 30 у прозі.\n\\q1 \\v 2 Він узяв 30 срібняків,\n"
            "\\q2 як сказано в 40:8 і у віршах 7–8, \\xt 5:3\\xt*\n\\qr 12\n\\q1 ٣٠ динарів")
        findings = list(check_poetry_numbers(usage.poetry_lines, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in findings], [("1:2", "30"), ("1:2", "٣٠")])
        # Extra material uses \q for other things.
        extra = self._poetry_usage("\\id XXA\n\\c 1\n\\q1 \\v 1 Прочитайте 30 віршів.")
        self.assertEqual(extra.poetry_lines, [])

    def test_poetry_two_sentences(self):
        from checker import poetry
        short = "".join(f"\\q1 \\v {n} Короткий рядок поезії номер {n}.\n" for n in range(1, 120))
        long_line = "Довгий рядок поезії, у якому сказано багато. Друге речення теж тут у рядку."
        speaker = "Довгий рядок поезії, у якому сказано багато? — каже Господь Бог цього разу."
        two_short = "Слухайте, царі! Слухайте, князі!"
        usage = self._poetry_usage(f"\\id TST\n\\c 1\n{short}\\q1 \\v 120 {long_line}\n"
                                   f"\\q1 \\v 121 {speaker}\n\\q1 \\v 122 {two_short}")
        findings = list(poetry.check_poetry_two_sentences(usage.poetry_lines, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in findings], [("1:120", "сказано багато.")])
        self.assertIn("new line after 'сказано багато.'", findings[0].message)
        few = self._poetry_usage(f"\\id TST\n\\c 1\n\\q1 \\v 1 {long_line}")  # too few lines to know "long"
        self.assertEqual(list(poetry.check_poetry_two_sentences(few.poetry_lines, self.ctx)), [])

    def test_poetry_neighbour_checks(self):
        from checker import poetry
        usfm = ("\\id TST\n\\c 1\n\\p \\v 1 Тут слово, і там слово, і ще слово.\n"
                "\\q1 \\v 2 Перший рядок,\n\\q2 Слово з великої.\n"      # comma, then a word written small elsewhere
                "\\q1 Ще рядок,\n\\q2 Петро прийшов.\n"                   # a name: never written small
                "\\q1 Рядок перед віршем \\v 3 і далі.\n"                 # verse 3 inside the line
                "\\c 2\n\\q1 \\v 1 Друга глава без розриву.\n"           # no \b at the end of chapter 1
                "\\b\n\\c 3\n\\q1 \\v 1 Третя глава після розриву.\n")
        usage = self._poetry_usage(usfm)
        ends = list(poetry.check_line_ends(usage.flow, usage.case_refs, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in ends], [("1:2", "Слово")])
        inside = list(poetry.check_poetry_verse_inside(usage.poetry_lines, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in inside], [("1:3", "1:3")])
        breaks = list(poetry.check_poetry_chapter_break(usage.flow, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in breaks], [("2:1", "1-2")])
        self.assertIn("\\b (stanza break)", breaks[0].message)

    def test_line_ends_in_lists(self):
        from checker import poetry
        usfm = ("\\id TST\n\\c 1\n\\p \\v 1 Тут слово, слово, слово.\n"
                "\\li1 \\v 2 Перший пункт,\n\\li1 Слово другого пункту.\n")
        usage = self._poetry_usage(usfm)
        found = list(poetry.check_line_ends(usage.flow, usage.case_refs, self.ctx))
        self.assertEqual([(f.check, f.item) for f in found], [("line-ends", "Слово")])

    def test_poetry_line_ends_project_capitals(self):
        from checker import poetry
        # Every line after a comma starts with a capital: the project does it on purpose, only a note.
        usfm = "\\id TST\n\\c 1\n\\p \\v 1 Тут слово, слово, слово.\n" + "".join(
            f"\\q1 \\v {n} Рядок,\n\\q2 Слово далі.\n" for n in range(2, 25))
        usage = self._poetry_usage(usfm)
        self.assertEqual(list(poetry.check_line_ends(usage.flow, usage.case_refs, self.ctx)), [])
        self.assertIn("on purpose", self.ctx.notes["line-ends"])

    def test_poetry_long_lines(self):
        from checker import poetry
        usfm = "\\id TST\n\\c 1\n" + "".join(f"\\q1 \\v {n} Короткий рядок поезії номер {n},\n"
                                            for n in range(1, 150))
        usfm += "\\q1 \\v 150 " + "дуже довгий рядок без кінця речення " * 3 + "\n"
        usage = self._poetry_usage(usfm)
        found = list(poetry.check_poetry_long_lines(usage.poetry_lines, self.ctx))
        self.assertEqual([f.ref for f in found], ["1:150"])

    def test_rare_forms(self):
        from checker import forms
        many = " ".join(f"\\v {n} Було {n} людей, мірка 1⁄2 і 1⁄4, імʼя." for n in range(1, 25))
        usage = self._poetry_usage(
            f"\\id TST\n\\c 1\n\\p {many} \\v 25 Було ۲۷ людей і 1/2 мірки, ім'я. Copyright 1985 ©")
        digits = list(forms.check_digit_systems(usage.segments, self.ctx))
        self.assertEqual([(f.item, f.ref) for f in digits], [("۲۷", "1:25")])
        self.assertIn("write '27'", digits[0].message)
        fractions = list(forms.check_fractions(usage.segments, self.ctx))
        self.assertEqual([f.item for f in fractions], ["1/2"])
        apostrophes = list(forms.check_apostrophes(usage.segments, self.ctx))
        self.assertEqual([f.item for f in apostrophes], ["'"])
        self.assertIn("in 'ім'я'", apostrophes[0].message)
        # A project that writes its fractions with "/" is not told to change them.
        slash = self._poetry_usage("\\id TST\n\\c 1\n\\p \\v 1 1/2 і 1/3 і 1⁄4")
        self.assertEqual(list(forms.check_fractions(slash.segments, self.ctx)), [])

    def test_missing_last_verses_and_chapters(self):
        from checker.structure import check_structure
        usfm = "\\id TST\n\\c 1\n\\p \\v 1 а \\v 2 б\n\\c 2\n\\p \\v 1 в"
        counts = {1: 3, 2: 1, 3: 5, 4: 2}
        english = {1: 3, 2: 1, 3: 5}  # chapter 4 only in this versification (like Psalm 151): not reported
        found = [f for f in check_structure("TST", usfm, counts=counts, english=english)
                 if "versification" in f.message]
        self.assertEqual([(f.ref, f.item) for f in found], [("2:0", "\\c 3"), ("1:2", "1:3")])
        self.assertEqual([f for f in check_structure("TST", usfm) if "versification" in f.message], [])

    def test_untranslated_verses(self):
        from collections import Counter
        from checker.forms import check_untranslated
        texts = {("TST", 1, n): f"Слово {n} тут і там, і знову слово тут." for n in range(1, 20)}
        texts[("TST", 1, 20)] = "And the dragon stood on the shore of the sea."           # another alphabet
        texts[("TST", 1, 21)] = "Ми побачили сірих корабликів, ясних парусів, швидких веслярів."  # words found nowhere
        words = Counter(word for text in texts.values() for word in text.replace(",", " ").replace(".", " ").split())
        found = list(check_untranslated(texts, words, self.ctx))
        self.assertEqual([f.ref for f in found], ["1:20", "1:21"])
        self.assertIn("not Cyrillic", found[0].message)

    def test_missing_sources(self):
        from dataclasses import replace
        from checker.cli import missing_sources
        from checker.spelling import SpellingList
        self.ctx.settings = replace(self.settings, pairs=(), number_ordinals=frozenset(), normalization_form="")
        self.ctx.spelling = SpellingList({})
        reasons = missing_sources(self.ctx)
        self.assertTrue({"pairs", "ordinals", "normalization", "spelling", "hyphenation", "lists"} <= set(reasons))
        self.assertIn("Wordlist is empty", reasons["spelling"])

    def test_repeated_text(self):
        from checker.usfm import Segment
        from checker.verses import check_repeated_text
        texts = {("TST", 1, 1): "І сказав він до них слово своє.", ("TST", 1, 2): "І сказав він до них слово своє.",
                 ("TST", 1, 5): "Один текст для двох віршів тут.", ("TST", 1, 6): "Один текст для двох віршів тут."}
        segments = [
            Segment("TST", "p", False, "Він пішов до міста він пішов до міста вночі.", ((0, "1", "3"),)),
            Segment("TST", "p", False, "Наказ на наказ, наказ на наказ, де ти?", ((0, "1", "4"),)),  # a comma: listed
            Segment("TST", "p", False, "Мій батько тут! Мій батько тут! Іди.", ((0, "1", "7"),)),  # a sentence end
            Segment("TST", "f", True, "завіса в храмі: завіса в храмі відділяла святе", ((0, "1", "8"),)),
        ]
        found = list(check_repeated_text(texts, {("TST", 1, 5), ("TST", 1, 6)}, segments))
        self.assertEqual([(f.ref, f.item) for f in found],
                         [("1:2", "1:2"), ("1:3", "Він пішов до міста"), ("1:4", "Наказ на наказ"),
                          ("1:8", "завіса в храмі")])
        self.assertEqual(found[-1].message, "'завіса в храмі' is written twice in a row (in a note)")

    def test_verse_lengths(self):
        from unittest import mock
        from checker import verses
        base = {("TST", 1, n): 100 for n in range(1, 301)}
        texts = {key: "а" * 90 for key in base}
        texts[("TST", 1, 7)] = "а" * 20      # much shorter than 90% of the base
        texts[("TST", 1, 8)] = "а" * 400     # much longer
        with mock.patch.object(verses, "read_verse_lengths", return_value=base):
            found = list(verses.check_verse_lengths(texts, set(), lambda key: key, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in found], [("1:7", "much shorter"), ("1:8", "much longer")])

    def test_verse_numbers(self):
        from collections import Counter
        from unittest import mock
        from checker import verse_numbers
        from checker.footnotes import Note
        self.assertEqual([v for _, _, v in verse_numbers.numbers_of("1,51,450 і 6 720, 3:16, H12, 1⁄2, 1,260ን", ",",
                                                                   hindi_urdu=True)], [151450, 6720, 1260])
        self.assertEqual([v for _, _, v in verse_numbers.numbers_of("4,5 т і 12, 15", " ")], [4.5, 12, 15])
        base = verse_numbers.BaseNumbers()
        for verse in range(1, 30):
            base.text[("TST", 1, verse)] = Counter([10.0])
        base.text[("TST", 1, 2)] = Counter([365.0])
        base.text[("TST", 1, 3)] = Counter([245.0, 245.0])   # the base translation has it twice here …
        base.text[("TST", 1, 5)] = Counter([25000.0])
        base.notes[("TST", 1, 5)] = {2.7}                    # … a measure: own measures are not listed
        base.pairs[("TST", 1, 6)] = [("t", 25.0, 23.0)]
        base.pairs[("TST", 1, 7)] = [("f", 30.0, 9.0)]
        texts = {("TST", 1, verse): "10 днів" for verse in range(1, 30)}
        texts[("TST", 1, 2)] = "265 років"                   # typing error
        texts[("TST", 1, 3)] = "245 співаків"
        texts[("TST", 1, 4)] = "10 днів і 245 мулів"         # verses divided another way
        texts[("TST", 1, 5)] = "2,500 ліктів і 12 метрів"
        with mock.patch.object(verse_numbers, "read_verse_numbers", return_value=base):
            found = list(verse_numbers.check_numbers_in_verse(texts, set(), lambda key: key, self.ctx))
            self.assertEqual([(f.ref, f.item) for f in found], [("1:2", "265"), ("1:5", "2,500")])
            notes = [Note("TST", "1:6", (("ft", "Близько 25 т."),), ""), Note("TST", "1:7", (("ft", "30 футів"),), "")]
            notes += [Note("TST", f"1:{v}", (("ft", "23 т"),), "") for v in range(8, 12)]
            base.pairs.update({("TST", 1, v): [("t", 25.0, 23.0)] for v in range(8, 12)})
            found = list(verse_numbers.check_us_measures(notes, lambda key: key, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in found], [("1:6", "25")])   # feet: the project's choice
        base = verse_numbers.BaseNumbers()
        for verse in range(1, 8):
            base.text[("TST", 1, verse)] = Counter()
            base.notes[("TST", 1, verse)] = {1.8, 440000.0, 3.4, 1.0}
        notes = [Note("TST", "1:1", (("ft", "Близько 444 000 л."),), ""),          # one digit wrong
                 Note("TST", "1:2", (("ft", "1 метр 8 см завширшки."),), ""),     # 1.08, not 1.8
                 Note("TST", "1:3", (("ft", "1 метр 80 см; 3 400 кг."),), ""),    # the same numbers, other units
                 Note("TST", "1:4", (("ft", "Близько 1 л; також у вірші 7."),), ""),  # a verse of the chapter
                 Note("TST", "1:5", (("ft", "У 586 р. до н. е."),), "")]           # a year: listed
        verses = {"TST": {1: set(range(1, 30))}}
        with mock.patch.object(verse_numbers, "read_verse_numbers", return_value=base):
            found = list(verse_numbers.check_numbers_in_notes(notes, {}, verses, lambda key: key, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in found], [("1:1", "444 000"), ("1:2", "1 метр 8"), ("1:5", "586")])

    def test_glossary_and_figures(self):
        from checker.verses import check_figures, check_glossary_words
        sources = [("GLO", "\\id GLO\n\\p \\k Месія\\k* – Помазаник.\n\\p \\k Субота\\k* – день."),
                   ("MAT", "\\id MAT\n\\c 1\n\\p \\v 1 \\w Месії\\w* і \\w суботу|Субота\\w* і \\w Фарисей\\w*.\n"
                           "\\v 2 б \\fig Карта|src=\"map.jpg\" size=\"col\" ref=\"1:2\"\\fig*"
                           "\\fig Без файлу|src=\"\" ref=\"5:9\"\\fig*")]
        glossary = list(check_glossary_words(sources, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in glossary], [("1:1", "Фарисей")])
        figures = list(check_figures(sources, None, self.ctx))
        self.assertEqual([f.item for f in figures], ["no file", "5:9"])
        self.ctx.skipped = {}
        self.assertEqual(list(check_figures(sources[:1], None, self.ctx)), [])
        self.assertIn("no pictures", self.ctx.skipped["figures"])

    def test_dashes_ellipses_callers(self):
        from checker import forms
        many = " ".join(f"\\v {n} Слово – слово… і далі." for n in range(1, 25))
        usage = self._poetry_usage(f"\\id TST\n\\c 1\n\\p {many} \\v 25 Слово - слово... кінець.")
        self.assertEqual([f.item for f in forms.check_dashes(usage.segments, self.ctx)], ["-"])
        self.assertEqual([f.item for f in forms.check_ellipses(usage.segments, self.ctx)], ["..."])
        notes = "".join(f"\\v {n} а\\f + \\fr 1:{n} \\ft б\\f*" for n in range(1, 25))
        sources = [("TST", f"\\id TST\n\\c 1\n\\p {notes}\\v 25 в\\f a \\fr 1:25 \\ft г\\f*")]
        found = list(forms.check_note_callers(sources, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in found], [("1:25", "\\f a")])

    def test_all_caps(self):
        from checker import forms
        usfm = ("\\id TST\n\\c 1\n\\p \\v 1 " + " ".join("Господь сказав." for _ in range(12)) +
                " \\v 2 І сказав ГОСПОДЬ слово. \\nd ГОСПОДЬ\\nd* тут. Розділ II і IV.\n"
                "\\pc МЕНЕ, МЕНЕ, ТЕКЕЛ\n\\s1 ГОСПОДЬ ЦАР\n\\p \\v 3 мене, мене, мене.")
        usage = self._poetry_usage(usfm)
        found = list(forms.check_all_caps(usage.segments, self.ctx))
        # Capitals come only from markers: inscriptions (\pc) and headings typed in capitals count too;
        # \nd and Roman numerals do not.
        self.assertEqual([f.item for f in found], ["ГОСПОДЬ", "МЕНЕ", "МЕНЕ", "ТЕКЕЛ", "ГОСПОДЬ", "ЦАР"])
        self.assertIn("Elsewhere the project writes 'Господь'", found[0].message)
        self.assertIn("use a marker for capitals", found[3].message)
        self.assertNotIn("Elsewhere", found[3].message)  # ТЕКЕЛ is written nowhere else

    def test_sentence_numbers(self):
        from checker import forms
        usfm = ("\\id TST\n\\c 1\n"
                "\\p \\v 1 Вони жили там. 430 років минуло. Він сказав: «5 хлібів маємо». Було 12 кошиків.\n"
                "\\p \\v 2 Дивіться 3:16 і \\xt 4:5\\xt*. Ось вони: — 50 000 верблюдів.\n"
                "\\li1 \\v 3 337 500 овець;\n"
                "\\p 21 Слово Господа прийшло.\n"
                "\\p \\v 4 Сказано.\\f + \\fr 1:4 \\ft Інше. 7 рукописів.\\f*\n")
        found = list(forms.check_sentence_numbers(self._poetry_usage(usfm).segments, self.ctx))
        self.assertEqual([(f.item, f.ref) for f in found], [("430", "1:1"), ("5", "1:1"), ("21", "1:3")])
        self.assertIn("a sentence starts", found[0].message)
        self.assertIn("the words of a speaker start", found[1].message)
        self.assertIn("mark it with \\v", found[2].message)

    def test_typesetting(self):
        from checker import typesetting
        nnbsp = chr(0x202F)
        body = "".join(f"\\v {n} Сказав: «Він каже: „так“{nnbsp}». Вірші 1‑{n + 1}.\\f + \\fr 1:{n} \\ft Нотатка.\\f* і\n"
                       for n in range(1, 25))
        content = ("\\id TST\n\\io1 Початок (1:1–17)\n\\io1 Кінець (\\ior 2:1‑5\\ior*)\n\\c 1\n\\p\n" + body
                   + "\\v 25 «Він каже: „ні“ ». Вірші 3-4 і \\nd Господь \\nd* сказав\\f + \\fr 1:25 \\ft Інше. \\f*"
                     "так \\f + \\fr 1:25 \\ft Ще.\\f* і\n\\s1 Заголовок\n\\c 2\n\\p \\v 1 Текст.\n")
        sources = [("TST", content)]
        self.ctx.settings = replace(self.settings, quote_levels=(("«", "»"), ("„", "“")))

        def found(check):
            return [(f.ref, f.item) for f in getattr(typesetting, f"check_{check}")(sources, self.ctx)]

        self.assertEqual(found("quote_spaces"), [("1:25", "“ »")])
        self.assertEqual(found("digit_hyphens"), [("1:25", "3-4")])
        self.assertEqual(found("marker_spaces"), [("1:25", "\\nd*")])
        self.assertEqual(sorted(found("footnote_spaces")), [("1:25", "\\f"), ("1:25", "\\f*"), ("1:25", "\\f*")])
        self.assertEqual(found("outline_references"), [("0:0", "1:1–17")])
        self.assertEqual(found("chapter_end_headings"), [("1:25", "Заголовок")])
        sources = [("TST", "\\id TST\n\\c 1\n\\p \\v 1 Text\\f + \\fr 1:1 \\ft Or \\fq four \\fq hundred\\f* and"
                           "\\f + \\fr 1:1 \\ft Or \\fqa Cainan. \\fv 2\\fv* \\fqa And\\f* (right: \\fv between)"
                           "\\f + \\fr 1:1 \\ft see \\+xt 2:3\\+xt* \\ft also\\f* \\v 2 \\wj Words\\f + \\fr 1:2 \\fqa a"
                           "\\fqa* b\\f*\\wj* \\wj more\\wj*\\x - \\xo 1:2 \\xt 3:4\\xt*\\x*\n")]
        self.assertEqual([(ref, item.split()[0]) for ref, item in found("note_markers")],
                         [("1:1", "\\fq"), ("1:1", "\\ft"), ("1:2", "\\fqa*")])
        self.assertEqual(found("notes_in_spans"), [("1:2", "\\wj")])  # the \x after \wj* is outside
        sources = [("TST", "\\id TST\n\\c 1\n\\s1 Заголовок\n\\m \\v 1 Текст\\f + \\fr 1:1 \\ft Близько 2 л.\\f* і "
                           "\\v 2 ще\\f + \\fr 1:2 \\ft Близько 2 л.\\f* і\\f + \\cat dup\\cat*\\fr 1:2 \\ft Близько 2 л.\\f*\n"
                           "\\b\n\\m \\v 3 далі\\f + \\fr 1:3 \\ft Інше.\\f*\n")]
        self.assertEqual(found("m_after_heading"), [("1:0", "\\m")])  # before \v 1; \b before the next \m
        duplicates = list(typesetting.check_duplicate_footnotes(sources, self.ctx))
        self.assertEqual([f.ref for f in duplicates], ["1:2"])  # the third note has \cat dup already
        self.assertIn("at TST 1:1", duplicates[0].message)
        # \cat dup after \fr still counts (no finding), but note-markers asks to move it; a second \fr is listed.
        sources = [("TST", "\\id TST\n\\c 1\n\\p \\v 1 Текст\\f + \\fr 1:1 \\ft Селах.\\f* і "
                           "\\v 2 ще\\f + \\fr 1:2 \\cat dup\\cat*\\fr 1:2 \\ft Селах.\\f*\n")]
        self.assertEqual(found("duplicate_footnotes"), [])
        moved = list(typesetting.check_note_markers(sources, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in moved], [("1:2", "\\cat dup\\cat*"), ("1:2", "\\fr 1:2")])
        self.assertIn("('\\f + \\cat dup\\cat*\\fr …')", moved[0].message)
        self.assertIn("a second '\\fr' in one note", moved[1].message)
        # footnote-references: a note without \fr when 20 of 21 have it; a note with no text.
        body = "".join(f"\\v {n} Текст\\f + \\fr 1:{n} \\ft Нотатка.\\f*\n" for n in range(1, 21))
        content = ("\\id TST\n\\ip Вступ\\f + \\ft Без посилання.\\f*\n\\c 1\n\\p \\f + \\ft In Hebrew 1:1.\\f*\n"
                   + body + "\\v 21 Кінець\\f + \\fr 1:21 \\cat dup\\cat*\\f*\n")
        refs = list(typesetting.check_footnote_references([("TST", content)], self.ctx))
        self.assertEqual([(f.ref, f.item) for f in refs], [("1:21", "\\f + \\fr 1:21 \\cat dup\\cat*\\f*"),
                                                           ("1:0", "\\f +")])  # not the note of the introduction
        self.assertIn("a note with no text", refs[0].message)
        self.assertIn("add '\\fr 1:0 ' after the caller", refs[1].message)
        # '\fr 2 ' names only the chapter: a note before verse 1 is '\fr 2:0 '.
        content += "\\c 2\n\\p \\f + \\fr 2 \\ft Розділ.\\f*\n\\v 1 Текст\n"
        refs = list(typesetting.check_footnote_references([("TST", content)], self.ctx))
        self.assertEqual([(f.ref, f.item) for f in refs][1:], [("2:0", "\\fr 2"), ("1:0", "\\f +")])
        self.assertIn("change it to '\\fr 2:0'", refs[1].message)
        self.assertIn("add '\\fr 1:0 ' after the caller", refs[2].message)
        sources = [("TST", "\\id TST\n\\c 1\n"
                           "\\lh \\v 1 Сини:\n\\s2 Заголовок\n\\li1 Рувим\n\\li1 Симеон\n\\lf \\v 2 Це сини.\n"  # right
                           "\\q1 \\v 3 Пісня\n\\lf \\v 4 Сини Хама:\n\\b\n\\li1 Куш\n\\lh \\v 5 Це сини Хама.\n"  # swapped
                           "\\p \\v 6 Текст\n\\lh \\v 7 Сини Сима:\n\\lf \\v 8 Це сини Сима.\n"  # no list between
                           "\\lh \\v 9 Ось вони: \\zli1 Елам, \\zli1 Ашшур.\n\\p \\v 10 Текст\n"  # own list markers
                           "\\pmo \\v 11 Від царя\n\\p \\v 12 Текст\n"  # \pmo before \p: left alone
                           "\\pmc \\v 13 Привіт\n\\pm Лист\n\\pmo Бувайте\n\\p \\v 14 Текст\n"  # swapped
                           "\\li1 \\v 15 Сини Раами:\n\\q2 Шева й Дедан.\n"  # poetry inside a list
                           "\\li1 \\v 16 Міста:\n\\pi1 Хеврон\n\\li1 Лівна\n"  # a paragraph inside a list
                           "\\c 2\n\\lf \\v 1 Це міста.\n\\p \\v 2 Текст.\n")]  # \lf at the start of a chapter
        self.assertEqual([(f.ref, f.item, f.message[:20]) for f in typesetting.check_list_markers(sources, self.ctx)],
                         [("1:3", "\\lf", "change '\\lf' to '\\lh"), ("1:4", "\\lh", "change '\\lh' to '\\lf"),
                          ("1:6", "\\lh", "no list between \\lh "), ("1:12", "\\pmc", "change '\\pmc' to '\\p"),
                          ("1:13", "\\pmo", "change '\\pmo' to '\\p"), ("1:15", "\\q2", "a poetry line \\q2 ri"),
                          ("1:16", "\\pi1", "a paragraph \\pi1 bet"), ("2:0", "\\lf", "\\lf at the start of ")])

    def test_marker_capitals(self):
        from checker import forms
        usfm = ("\\id TST\n\\c 1\n\\p \\v 1 Написано:\n\\pc Вавилон великий,\n\\pc мати блудниць\n"
                "\\p \\v 2 Близько \\sc р. х.\\sc* і \\sc Господь\\sc*. \\sig павло\\sig*")
        usage = self._poetry_usage(usfm)
        found = list(forms.check_marker_capitals(usage.segments, self.ctx))
        # \pc lines and the text of \sig; not \sc (small capitals may hold an abbreviation written small).
        self.assertEqual([(f.item, f.message.split(": write ")[1]) for f in found],
                         [("мати", "'Мати'"), ("павло", "'Павло'")])

    def test_heading_case(self):
        from checker import forms
        words = "\\p \\v 1 " + " ".join("Тут слово, і там дім, і ще міст." for _ in range(3)) + "\n"
        heads = "".join(f"\\s1 Слово про дім і міст {n}\n\\p \\v {n} а\n" for n in range(2, 26))
        usage = self._poetry_usage(f"\\id TST\n\\c 1\n{words}{heads}\\s1 Слово Про Дім І Міст\n\\p \\v 30 а\n")
        found = list(forms.check_heading_case(usage.flow, usage.case_refs, self.ctx))
        self.assertEqual([f.item for f in found], ["Слово Про Дім І Міст"])

    def test_book_name_forms(self):
        from checker.checks import check_book_name_forms
        usage = UsageCounter()
        usage.add_source("LUK", "\\id LUK\n\\toc2 Лука\n\\toc3 Лк\n\\c 1\n\\p \\v 1 а", self.ctx)
        refs = "; ".join("Лк 1:1" for _ in range(20))
        usage.add_source("ACT", f"\\id ACT\n\\toc3 Дії\n\\c 1\n\\p \\v 1 а\\x - \\xt {refs}\\xt*\\x*"
                                "\\x - \\xt Лука 1:1\\xt*\\x*", self.ctx)
        found = list(check_book_name_forms(usage, self.ctx))
        self.assertEqual([f.item for f in found], ["Лука"])

    def test_term_rendering_words(self):
        from checker.terms import rendering_words
        self.assertEqual(rendering_words("земл*, де тече молоко і мед"), 6)
        self.assertEqual(rendering_words("Бог(у) ** Ізраїля"), 2)

    def test_spelling_leaves_mixed_case_to_its_check(self):
        text = "\\p Бет-Ель ен-Мішпату слово"
        self.assertEqual([f.item for f in self.run_check("spelling", text)], ["Бет-Ель", "ен-Мішпату"])
        # Both checks in one run: the word is shown once, by mixed-capitalization; the note says so.
        self.ctx.checks = frozenset({"spelling", "mixed-capitalization"})
        self.assertEqual(self.run_check("spelling", text), [])
        self.assertIn("mixed-capitalization", self.ctx.notes["spelling"])
        # A word marked wrong (W) stays a spelling error: it has a correction.
        self.ctx.spelling.entries["бет-ель"] = SpellingEntry("бет-ель", "W", (), ("Бет-Эль",))
        self.assertEqual([(f.severity, f.item) for f in self.run_check("spelling", text)], [(ERROR, "Бет-Ель")])

    def test_repeated_words(self):
        findings = self.run_check("repeated-words", "\\p слово слово, так так і і Слово слово. слово")
        self.assertEqual([(f.severity, f.item) for f in findings],
                         [(WARNING, "слово"), (ERROR, "і"), (WARNING, "слово")])

    def test_spacing(self):
        findings = self.run_check("spacing", "\\p Слово  слово 12000 і 10 000 і 10 000 і 1 00 і 3:12345")
        self.assertEqual([f.item for f in findings],
                         ["double space", "no thousands separator", "wrong thousands separator", "digit groups"])

    def test_spacing_split_number_and_hindi_urdu_grouping(self):
        settings = replace(self.settings, number_thousands_separator=",")
        ctx = CheckContext(settings, self.spelling)
        text = "\\p 1, 440,000 і 1, 2 і 5,000, 6,000 і 1,44,000 і 45, 000 і 53, 400 і 458, 445 і 41, 153, 176 і 119:9–21, 103"
        findings = list(CHECKS["spacing"](ctx.analyse(parse_usfm(text, "TST")[0]), ctx))
        self.assertEqual([(f.item, f.message.split("'")[1]) for f in findings],
                         [("space in number", "1, 440,000"), ("digit groups", "1,44,000"),
                          ("space in number", "45, 000"), ("space in number", "53, 400")])
        # "." is both the thousands separator and the SequenceIndicator: "38.41" in a reference is a list of verses.
        fmt = ReferenceFormat(chapter_verse=",", verse_ranges=("–",), verse_sequences=(".",),
                              chapter_ranges=("‒",), chapter_sequences=("; ",), book_sequences=("; ",))
        ctx = CheckContext(replace(self.settings, number_thousands_separator=".", reference_format=fmt), self.spelling)
        text = "\\p (Luka 6,37–38.41–42; Janez 18,12–14.19–24) Android 4.2 in 3.000 mož"
        findings = list(CHECKS["spacing"](ctx.analyse(parse_usfm(text, "TST")[0]), ctx))
        self.assertEqual([f.message.split("'")[1] for f in findings], ["4.2"])
        ctx = CheckContext(replace(settings, hindi_urdu_grouping=True), self.spelling)
        text = "\\p 1, 44,000 і 1,44,000 і 144,000 і 12,34,56,789"
        findings = list(CHECKS["spacing"](ctx.analyse(parse_usfm(text, "TST")[0]), ctx))
        self.assertEqual([(f.item, f.message.split("'")[1]) for f in findings],
                         [("space in number", "1, 44,000"), ("digit groups", "144,000")])

    def test_scripts(self):
        findings = self.run_check("scripts", "\\p cлово слово Word VІ")
        self.assertEqual([(f.severity, f.item) for f in findings], [(ERROR, "cлово"), (ERROR, "VІ")])
        self.assertIn("LATIN SMALL LETTER C", findings[0].message)
        self.assertIn("in a LATIN word", findings[1].message)

    def test_normalization(self):
        # "е́" has no precomposed form, so it is NFC; a decomposed "й" is not.
        findings = self.run_check("normalization", "\\p е́ й")
        self.assertEqual([f.item for f in findings], ["й"])

    def test_paragraph_final(self):
        findings = self.run_check("paragraph-final",
                                  "\\p Слово.\n\\p Слово,\n\\p (Слово!)\n\\q1 слово:\n\\q1 слово;\n\\s1 Слово")
        self.assertEqual([(f.severity, f.item) for f in findings], [(WARNING, "p_,"), (ERROR, "q1_:")])

    def test_pairs(self):
        usfm = "\\p (слово [слово) слово] слово)\n\\s1 (Заголовок\n\\p слово (далі\n\\p кінець)"
        analyses = [self.ctx.analyse(s) for s in parse_usfm(usfm, "TST")]
        findings = list(BOOK_CHECKS["pairs"](analyses, self.ctx))
        self.assertEqual([(f.severity, f.item) for f in findings],
                         [(ERROR, "["), (ERROR, "]"), (ERROR, ")"), (ERROR, "(")])

    def test_quote_marks_in_pairs_are_left_to_quotes_check(self):
        settings = replace(self.settings, pairs=(("(", ")"), ("“", "”")), quote_levels=(("“", "”"),))
        ctx = CheckContext(settings, self.spelling)
        analyses = [ctx.analyse(s) for s in parse_usfm("\\p “слово (далі", "TST")]
        self.assertEqual([f.item for f in BOOK_CHECKS["pairs"](analyses, ctx)], ["("])

    def test_removed_text_does_not_make_two_spaces(self):
        usfm = ("\\d один // два//три\n\\p а\\f + \\fr 1:1 \\ft б. \\+fv 2\\+fv* в \\fv 3\\fv*  г\\f* д "
                "\\fig x\\fig* е")
        # The two spaces after \fv* are really in the source, so they stay.
        self.assertEqual([s.text for s in parse_usfm(usfm, "TST")], ["один дватри", "а д е", "б. в  г"])

    def test_note_in_heading_may_name_next_verse(self):
        content = ("\\id TST\n\\c 1\n\\p \\v 1 а\n\\s1 б\\f + \\fr 1:2 \\ft в\\f*\n\\p \\v 2 г\n"
                   "\\s1 д\\f + \\fr 1:4 \\ft е\\f*\n\\p \\v 3 ж")
        findings = list(SOURCE_CHECKS["usfm"]("TST", content, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in findings], [("1:2", "\\fr")])

    def test_usfm_note_inside_note(self):
        content = ("\\id TST\n\\c 1\n\\p \\v 1 Слово.\\f + \\fr 1:1 \\f + \\cat dup\\cat* \\ft Селах.\\f* "
                   "\\v 2 Слово.\\f + \\fr 1:2 \\ft Інше \\f + \\fr 1:2 \\ft ще.\\f*\n")
        findings = list(SOURCE_CHECKS["usfm"]("TST", content, self.ctx))
        self.assertEqual([(f.ref, f.message) for f in findings], [
            ("1:1", "a new note '\\f' starts inside the note '\\f + \\fr 1:1', which has no text and no closing "
                    "\\f*: remove '\\f + \\fr 1:1'"),
            ("1:2", "a new note '\\f' starts inside the note '\\f + \\fr 1:2 \\ft Інше', which has no closing "
                    "\\f*: add '\\f*' before the new note"),
        ])

    def test_letter_mark_is_not_a_book_name(self):
        fmt = ReferenceFormat(chapter_verse=":", verse_ranges=("-",), verse_sequences=(",", " x "),
                              chapter_sequences=("; ", " x "), book_sequences=("; ",))
        parts, issues = parse_reference("36:1,9 x 37:2", fmt)
        self.assertEqual(issues, [])
        self.assertEqual([(p.name, p.chapter, p.verses) for p in parts],
                         [("", 36, [(1, 1), (9, 9)]), ("", 37, [(2, 2)])])

    def test_usfm_structure(self):
        content = ("\\id TST\n\\c 1\n\\p \\v 1 Слово \\nd Бог\\nd* \\add слово\n\\p \\v 2 \\f + \\fr 1:2 \\ft нота\n"
                   "\\p \\v 4 слово\\wj*\n\\v 3 слово \\v 5a слово \\v 5b слово \\v 6-7 \\v 8\n\\c 3\n\\p \\v 1 слово")
        findings = list(SOURCE_CHECKS["usfm"]("TST", content, self.ctx))
        self.assertEqual([(f.ref, f.severity, f.message) for f in findings], [
            ("1:1", ERROR, "\\add is not closed at the end of the paragraph"),
            ("1:2", ERROR, "note \\f has no closing \\f*"),
            ("1:2", WARNING, "verse 2 has no text"),  # only a note
            ("1:4", WARNING, "verse 3 is missing"),
            ("1:4", ERROR, "\\wj* has no opening \\wj"),
            ("1:3", ERROR, "wrong order: verse 3 comes after verse 4"),
            ("1:6-7", WARNING, "verse 6-7 has no text"),
            ("1:8", WARNING, "verse 8 has no text"),
            ("3:0", ERROR, "chapter 2 is missing"),
        ])

    def test_book_from_file_name(self):
        self.assertEqual([file_number(code) for code in ("GEN", "MAL", "MAT", "XXA", "FRT", "INT")],
                         ["01", "39", "41", "94", "A0", "A7"])
        self.assertEqual(book_from_file_name("091SAtest.SFM", "", "test.SFM", "41MAT"), "1SA")
        self.assertEqual(book_from_file_name("100XXGtest.SFM", "", "test.SFM", "41MAT"), "XXG")
        self.assertEqual(file_number("XXG"), "100")
        self.assertEqual(book_from_file_name("GEN.SFM", "", ".SFM", "MAT"), "GEN")
        self.assertEqual(book_from_file_name("pre41.sfm", "pre", ".SFM", "41"), "MAT")
        self.assertIsNone(book_from_file_name("notes.SFM", "", ".SFM", "41MAT"))
        self.assertIsNone(book_from_file_name("GEN.SFM", "", ".SFM", "unknown"))

    def test_usfm3_attributes_and_milestones_are_not_text(self):
        content = ('\\id FRT\n\\periph Title Page Full Bible |id="title"\n'
                   '\\mt1 Holy \\w Bible|lemma="b" strong="H1"\\w* and \\w grace|grace\\w*.\n'
                   '\\p \\qt-s |sid="q1" who="Me"\\*Text\\qt-e |eid="q1"\\*\\zgetperiph |id="intbible"\\*.\n'
                   '\\p \\fig |src="C: \\Users \\a.jpg" size="col"\\fig* end \\jmp Who|link-href="XXF 10:0"\\jmp*.\n'
                   '\\c 1\n\\p \\v 1 Word \\xt 8|GEN 2:8\\xt* and \\xt 9|link-href="GEN 2:9"\\xt*.')
        self.assertEqual([s.text for s in parse_usfm(content, "FRT")],
                         ["Holy Bible and grace.", "Text.", "end Who.", "Word 8 and 9."])
        self.assertEqual(list(SOURCE_CHECKS["usfm"]("FRT", content, self.ctx)), [])
        self.assertEqual([r.text for r in index_book("FRT", content).references], ["8|GEN 2:8", "9|GEN 2:9"])

    def test_book_titles(self):
        def messages(content):
            return [f.message for f in SOURCE_CHECKS["book-titles"]("TST", content, self.ctx)]

        good = ("\\id TST\n\\h Друге Самуїла\n\\toc1 Друга книга Самуїла\n\\toc2 Друге Самуїла\n"
                "\\mt2 Друга книга\n\\mt1 Самуїла\\f + \\ft нота\\f*\n\\c 1\n\\mt1 не заголовок")
        self.assertEqual(messages(good), [])
        # \mt1 before \mt2: the title is read in file order; the intro title \imt on the same line is not part of it.
        self.assertEqual(messages("\\toc1 Книга Самуїла перша\n\\mt1 Книга Самуїла \\mt2 перша \\imt Вступ\n"), [])
        # Three title lines: \mt2 + \mt1 + \mt3.
        self.assertEqual(messages("\\toc1 Друга книга Самуїла пророка\n\\mt2 Друга книга\n\\mt1 Самуїла\n"
                                  "\\mt3 пророка\n\\c 1\n"), [])
        self.assertEqual(messages("\\h Буття\n\\toc1 Книга Буття\n\\toc2 Бут.\n\\mt1 Буття\n"), [
            "the long book name \\toc1 'Книга Буття' is not the same as the main title 'Буття' (\\mt1)",
            "the short book name \\toc2 'Бут.' is not the same as the running header \\h 'Буття'",
        ])
        self.assertEqual(messages("\\toc1 Рут\n\\mt1\n"), ["the main title (\\mt1) is empty; the long book name "
                                                          "\\toc1 is 'Рут'"])

    def test_book_titles_number_forms(self):
        from checker.structure import NumberForms, check_book_titles

        def book(code, space, name, short):
            number = code[0]
            return (f"\\id {code}\n\\h {number}{space}{name}\n\\toc2 {number}{space}{name}\n"
                    f"\\toc3 {number}{short}\n\\c 1\n")

        books = [book("1SA", " ", "Самуїла", "Сам"), book("2SA", " ", "Самуїла", "Сам"),
                 book("1KI", " ", "Царів", "Цар")]
        odd = book("1TI", "", "Тимофія", "Тим")
        forms = NumberForms()
        for content in [*books, odd]:
            forms.add(content)
        # One book is enough: any other separator is an error.
        findings = list(check_book_titles("1TI", odd, forms))
        self.assertEqual([(f.severity, f.message) for f in findings], [
            (ERROR, "the book name \\h '1Тимофія' writes the number without a space, but 3 of 4 book names in \\h "
                    "write it with a space ('1 Царів', 1KI)"),
            (ERROR, "the book name \\toc2 '1Тимофія' writes the number without a space, but 3 of 4 book names in "
                    "\\toc2 write it with a space ('1 Царів', 1KI)"),
        ])
        # \toc3 is compared only with \toc3 (all without a space); the usual books give nothing.
        self.assertEqual(list(check_book_titles("1SA", books[0], forms)), [])
        # The same number of books each way: all of them are listed.
        tie = NumberForms()
        for content in (books[0], odd):
            tie.add(content)
        self.assertIn("write the number in 2 ways (1 with a space, 1 without a space)",
                      next(check_book_titles("1SA", books[0], tie)).message)

    def test_book_titles_number_with_ending(self):
        from checker.structure import NumberForms, check_book_titles

        def book(code, title):
            return f"\\id {code}\n\\toc2 {title}\n\\c 1\n"

        # The separator after an ordinal ending counts: "1ይ ሳሙኤል" is written with a space like "2 ቆሮንቶስ".
        books = [book("1SA", "1ይ ሳሙኤል"), book("2SA", "2ይ ሳሙኤል"), book("2CO", "2 ቆሮንቶስ")]
        odd = book("1CO", "1ቆሮንቶስ")
        forms = NumberForms()
        for content in [*books, odd]:
            forms.add(content)
        self.assertEqual([f.message for f in check_book_titles("1CO", odd, forms)], [
            "the book name \\toc2 '1ቆሮንቶስ' writes the number without a space, but 3 of 4 book names in \\toc2 "
            "write it with a space ('2 ቆሮንቶስ', 2CO)"])
        self.assertEqual(list(check_book_titles("1SA", books[0], forms)), [])

    def test_book_numbers(self):
        from checker.structure import NumberForms, check_book_numbers

        forms = NumberForms()
        for code, name, short in (("1SA", "Самуїла", "Сам."), ("1CO", "Коринтян", "Кор.")):
            forms.add(f"\\id {code}\n\\h 1 {name}\n\\toc3 1{short}\n\\c 1\n")
        text = ("\\c 1 \\p \\v 1 Див. 1Сам. 2:1; 2Сам. 3:1; 1Кор. 1:2 \\f + \\ft Див. 1 Кор. 5:1\\f* "
                "та 1 Самуїла і 2 Самуїла, 1~Коринтян. 1ий Самуїла 5 Кор.")
        findings = list(check_book_numbers(parse_usfm(text, "MAT"), forms))
        # Short names: 3 without a space, 1 with; long names: 2 with a space, 1 with '~'; "1ий" is an ordinal.
        self.assertEqual([(f.severity, f.item, f.message) for f in findings], [
            (ERROR, "1~Коринтян", "'1~Коринтян' writes the book number with '~', but 2 of 3 book names (as in \\h, "
                                 "\\toc1, \\toc2) in the text write it with a space ('1 Самуїла')"),
            (ERROR, "1 Кор.", "'1 Кор.' writes the book number with a space, but 3 of 4 short book names (as in "
                             "\\toc3) in the text write it without a space ('1Сам.')"),
        ])

    def test_intro_markers(self):
        from checker.typesetting import check_intro_markers

        def messages(content, book="GEN"):
            return [f.message for f in check_intro_markers([(book, content)], self.ctx)]

        good = "\\id GEN\n\\h Буття\n\\mt1 Буття\n\\iot Вступ\n\\ip Текст \\f + \\fr 1:1 \\ft нотатка\\f*\n\\ie\n\\c 1\n\\p \\v 1 Т\n"
        self.assertEqual(messages(good), [])
        self.assertEqual(messages("\\id GEN\n\\h Буття\n\\ie\n\\c 1\n\\p \\v 1 Т\n"), [])  # \ie alone: no intro
        self.assertEqual(messages("\\id GEN\n\\mt1 Буття\n\\c 1\n\\p \\v 1 Т\n"), [])  # no introduction at all
        self.assertEqual(messages("\\id GEN\n\\iot Вступ\n\\p Текст\n\\ili1 Пункт\n\\c 1\n\\p \\v 1 Т\n"), [
            "'\\p' is a marker of the Scripture text, but it stands in the introduction (before '\\c 1'): change it "
            "to '\\ip'",
            "the introduction does not end with '\\ie': add '\\ie' before '\\c 1'"])
        self.assertEqual(messages("\\id GEN\n\\iot Вступ\n\\ip Т\n\\ie\n\\ie\n\\c 1\n"), [
            "'\\ie' twice: remove this one (one '\\ie' ends the introduction)"])
        self.assertEqual(messages("\\id GEN\n\\iot Вступ\n\\ie\n\\ip Т\n\\c 1\n"), [
            "the introduction does not end with '\\ie': '\\ie' stands before other introduction lines: move it "
            "before '\\c 1'"])
        self.assertEqual(messages("\\id FRT\n\\p Текст\n\\c 1\n", "FRT"), [])  # front matter

    def test_rendering_pattern(self):
        from checker.terms import rendering_pattern

        def found(rendering, text):
            return bool(rendering_pattern(rendering).search(text.lower() + " "))

        self.assertTrue(found("Варавв", "відпустив Варавву."))         # the start of a word
        self.assertFalse(found("голошув", "проголошував"))             # not inside a word
        self.assertTrue(found("Єгип*т*", "до Єгипету"))                  # * = any letters
        self.assertTrue(found("тонк льон", "у тонкому льоні"))          # each word of a phrase is a start
        self.assertTrue(found("місц ** судді", "на місці для судді"))   # ** = any words
        self.assertTrue(found("Нааман", "крім Наамана-сирійця."))      # a hyphen ends the word
        self.assertIsNone(rendering_pattern("(a comment only)"))

    def test_terms_checks(self):
        from checker.terms import load_terms
        project = self.root / "terms"
        project.mkdir()
        (project / "ProjectBiblicalTerms.xml").write_text(
            "<BiblicalTermsList><Term Id=\"γῆ\"><Gloss>earth</Gloss><References>"
            + "".join(f"<Verse>040001{verse:03d}00</Verse>" for verse in range(1, 22))
            + "</References></Term></BiblicalTermsList>", encoding="utf-8")
        (project / "TermRenderings.xml").write_text(
            "<TermRenderingsList><TermRendering Id=\"γῆ\" Guess=\"false\"><Renderings>земл||cуш</Renderings>"
            "<Denials><Denial>40001021</Denial><Denial>40002001</Denial></Denials></TermRendering>"
            "<TermRendering Id=\"other list\" Guess=\"true\"><Renderings>x</Renderings></TermRendering>"
            "</TermRenderingsList>", encoding="utf-8")
        ctx = CheckContext(self.settings, self.spelling)
        ctx.terms, _ = load_terms(project, "Project:test:ProjectBiblicalTerms.xml")
        usage = UsageCounter()
        verses = {verse: "на землі" for verse in range(1, 21)}
        verses[7] = "у краю"        # missing in 1 of 20 verses: a clear case
        verses[21] = "на землі"     # marked OK without a rendering, but the rendering is there
        for verse, text in verses.items():
            usage.verse_texts[("MAT", 1, verse)] = text
        usage.words.update(["на", "землі", "у", "краю"])
        terms = list(PROJECT_CHECKS["terms"](usage, ctx))
        self.assertEqual([(f.ref, f.item) for f in terms], [("1:7", "γῆ")])
        renderings = list(PROJECT_CHECKS["term-renderings"](usage, ctx))
        self.assertEqual([(f.ref, f.item) for f in renderings], [("(renderings)", "cуш")])  # found nowhere
        self.assertIn("19 of its 20 verses", terms[0].message)
        lists = list(PROJECT_CHECKS["term-lists"](usage, ctx))
        # The guessed term is not in the project list: Paratext does not show it, so it is not reported.
        self.assertEqual([(f.ref, "is here now" in f.message) for f in lists], [("1:21", True), ("2:1", False)])
        ctx.terms = None
        self.assertEqual(list(PROJECT_CHECKS["terms"](usage, ctx)), [])
        self.assertIn("terms", ctx.skipped)

    def test_versification(self):
        from checker.versification import original_to_project, read_mappings
        self.assertEqual(read_mappings("PSA 51:0 = PSA 51:1-2  # title\nJOL 2:28-29 = JOL 3:1-2\n#X 1:1 = X 1:2"),
                         [(("PSA", 51, 0), ("PSA", 51, 1)), (("PSA", 51, 0), ("PSA", 51, 2)),
                          (("JOL", 2, 28), ("JOL", 3, 1)), (("JOL", 2, 29), ("JOL", 3, 2))])
        project = self.root / "vrs"
        project.mkdir()
        mapping = original_to_project(project)  # the English versification kept in the package
        self.assertEqual(mapping[("PSA", 51, 3)], ("PSA", 51, 1))
        self.assertEqual(mapping[("MAL", 3, 19)], ("MAL", 4, 1))
        (project / "custom.vrs").write_text("1SA 20:43 = 1SA 21:1\n", encoding="utf-8")
        self.assertEqual(original_to_project(project)[("1SA", 21, 1)], ("1SA", 20, 43))

    def test_reference_names_and_no_break_space(self):
        fmt = ReferenceFormat(chapter_verse=":", verse_ranges=("–",), verse_sequences=(", ",),
                              chapter_sequences=("; ", "; "), book_sequences=("; ",))
        parts, issues = parse_reference("см. 3~Цар. 7:23–26; 2~Пар. 4:6", fmt)  # ~ = no-break space
        self.assertEqual([(p.name, p.chapter) for p in parts], [("3 Цар.", 7), ("2 Пар.", 4)])
        self.assertEqual(issues, [])
        # The name stays over whole chapters, and a person is asked: chapters, or a ':' missing?
        parts, issues = parse_reference("Быт. 37; 39; 41:37–57", fmt)
        self.assertEqual([(p.name, p.chapter) for p in parts], [("Быт.", 41)])
        self.assertEqual([(i.item, i.is_question) for i in issues], [("Быт. 37; 39;", True)])
        # A full stop that is the project's SequenceIndicator is not a wrong chapter-verse mark; the number of a
        # book name before a whole chapter ("; 4 Mojzes 11") is not a verse without a chapter.
        dotted = ReferenceFormat(chapter_verse=",", verse_ranges=("–",), verse_sequences=(".",),
                                 chapter_ranges=("‒",), chapter_sequences=("; ",), book_sequences=("; ",))
        parts, issues = parse_reference("Luka 6,37–38.41–42; 2 Mojzes 16,4; 4 Mojzes 11", dotted)
        self.assertEqual([(p.name, p.chapter, p.verses) for p in parts],
                         [("Luka", 6, [(37, 38), (41, 42)]), ("2 Mojzes", 16, [(4, 4)])])
        self.assertEqual(issues, [])
        parts, issues = parse_reference("Luka 6,37.41 in 42", dotted)
        self.assertEqual(parts[0].verses, [(37, 37), (41, 41)])
        # Book names: words before the name are dropped, also words that are no abbreviations.
        usage = UsageCounter()
        usage.book_names.update({"исх": "EXO", "пс": "PSA", "1 цар": "1SA"})
        ctx = CheckContext(replace(self.settings, abbreviations=frozenset({"См.", "Исх."})), self.spelling)
        from checker.checks import _name_to_book
        self.assertEqual([_name_to_book(n, usage, ctx) for n in ("См. Исх.", "см. также Пс.", "1~Цар.", "См.",
                                                                 "см. сноску к")], ["EXO", "PSA", "1SA", "", None])

    def test_special_spaces(self):
        n = " "
        fmt = ReferenceFormat(chapter_verse=":", verse_sequences=(f",{n}", " и "), chapter_sequences=("; ",))
        settings = replace(self.settings, reference_format=fmt, number_thousands_separator=n,
                           quote_levels=(("«", "»"), ("„", "“")), abbreviations=frozenset({"н.~э.", "ст."}))
        ctx = CheckContext(settings, self.spelling)
        content = (f"\\id TST\n\\rem до н. э. «{n}x\n\\c 1\n\\p \\v 1 «Він сказав: „Так“{n}» і 50{n}000 людей "
                   f"\\wj „слово“\\wj*{n}»\\f + \\fr 1:1 \\ft \\fv 1{n}\\fv*\\fqa а \\fv 2\\fv* б ст.~8,{n}9 і ст.~7, 11 "
                   f"\\xt ст.~1, 2\\xt*\\f*\n\\v 2 до н.{n}э. і до н. э. та То{n}есть")
        found = [(f.ref, f.item) for f in SOURCE_CHECKS["special-spaces"]("TST", content, ctx)]
        self.assertEqual(found, [
            ("1:1", "\\fv"),            # "\fv 2\fv* б": no U+202F before \fv*, a space after it
            ("1:2", "н.~э."),           # a narrow no-break space in an abbreviation written with ~
            ("1:2", f"То{n}есть"),      # a narrow no-break space between two words
            ("1:2", "н.~э."),           # the abbreviation with a normal space
            ("1:1", "ст.~7, 11"),       # ", " is not a SequenceIndicator mark (the \xt is left to `references`)
        ])

    def test_naming_settings(self):
        path = self.root / "Naming.xml"
        path.write_text('<ScriptureText><Naming PrePart="x" PostPart="y.SFM" BookNameForm="MAT" /></ScriptureText>',
                        encoding="utf-8")
        settings = load_settings(path)
        self.assertEqual((settings.file_name_pre_part, settings.file_name_post_part, settings.file_name_book_form),
                         ("x", "y.SFM", "MAT"))

    def test_book_of_a_file(self):
        # A second \id (a draft of another book pasted into the file) does not change the book.
        content = "\\id XXB - notes \\id LUK - draft\n\\c 1\n\\p \\v 1 слово"
        self.assertEqual({s.book for s in parse_usfm(content, "95XXB")}, {"XXB"})
        ctx = CheckContext(replace(self.settings, file_name_book_form="41MAT"), self.spelling)
        findings = list(SOURCE_CHECKS["usfm"]("XXB", content, ctx, "95XXBtest.SFM"))
        self.assertEqual([f.item for f in findings], ["\\id LUK"])
        findings = list(SOURCE_CHECKS["usfm"]("XXB", content, ctx, "43LUKtest.SFM"))
        self.assertEqual([f.item for f in findings], ["\\id LUK", "LUK \\id XXB"])

    def test_note_reference_must_match_verse(self):
        content = ("\\id TST\n\\c 1\n\\p \\v 1 Слово\\f + \\fr 1:1 \\ft а\\f* \\v 2 слово\\f + \\fr 1:1–2 \\ft б\\f*"
                   " \\v 3 слово\\f + \\fr 1:4 \\ft в\\f*")
        findings = list(SOURCE_CHECKS["usfm"]("TST", content, self.ctx))
        self.assertEqual([(f.ref, f.message) for f in findings], [("1:3", "footnote reference \\fr 1:4 does not name this verse (chapter 1, verse 3)")])

    def test_ordinals(self):
        settings = replace(self.settings, number_ordinals=frozenset({"-й", "-го"}), number_ordinal_type="suffix")
        ctx = CheckContext(settings, self.spelling)
        segment = parse_usfm("\\p 5-й і 7-го, 8-ого, 1Sa 22:43б", "TST")[0]
        findings = list(CHECKS["ordinals"](ctx.analyse(segment), ctx))
        self.assertEqual([f.item for f in findings], ["-ого"])

    def test_heading_final_punctuation(self):
        findings = self.run_check("paragraph-final", "\\s1 Заголовок.\n\\s1 Чому?\n\\s1 Слово")
        self.assertEqual([f.message for f in findings], ["heading \\s1 ends with '.'"])

    def test_spelling_suggestion(self):
        findings = self.run_check("spelling", "\\p слвоо сліво")
        self.assertEqual([f.message for f in findings],
                         ["word is not approved in Wordlist: 'слвоо' (similar approved words: 'слово')",
                          "word is not approved in Wordlist: 'сліво' (similar approved words: 'слово')"])

    def test_name_case_and_styled_words(self):
        usage = UsageCounter()
        text = "\\p " + "і \\nd Господь\\nd* сказав, " * 40 + "і господь сказав, і Господь сказав."
        for segment in parse_usfm(text, "TST"):
            usage.add(self.ctx.analyse(segment), self.ctx)
        case = list(check_name_case(usage, self.ctx))
        self.assertEqual([f.message for f in case], ["'господь' in the middle of a sentence, usually written 'Господь' (41 of 42)"])
        styled = list(check_styled_words(usage, self.ctx))
        self.assertEqual([f.message for f in styled],
                         ["'господь' without \\nd, usually in \\nd (40 of 42)"] * 2)

    def test_references(self):
        usage = UsageCounter()
        usage.add_source("GEN", "\\id GEN\n\\toc3 Бут.\n\\c 1\n\\p \\v 1 а \\v 2 б\n\\c 2\n\\p \\v 1 в", self.ctx)
        usage.add_source("EXO", "\\id EXO\n\\toc3 Вих.\n\\c 1\n\\p \\v 1 а\\f + \\fr 1:1 \\ft \\xt Бут. 1:2; 2:1; "
                                "2:5; Вих. 3:1; Лев. 1:1; див. 1:1\\xt* \\xt тут|GEN 1:3\\xt*\\f*", self.ctx)
        findings = list(check_references(usage, self.ctx))
        self.assertEqual([(f.severity, f.item) for f in findings],
                         [(ERROR, "GEN 2:5"), (ERROR, "EXO 3:1"), (WARNING, "Лев."), (ERROR, "GEN 1:3")])

    def test_references_in_headings_and_outlines(self):
        usage = UsageCounter()
        usage.add_source("GEN", "\\id GEN\n\\toc3 Бут.\n\\c 1\n\\p \\v 1 а \\v 2 б", self.ctx)
        usage.add_source("EXO", "\\id EXO\n\\toc3 Вих.\n\\ip Огляд \\ior 1:1–1:2\\ior*\n\\c 1\n\\s1 Заголовок\n"
                                "\\r (Бут. 1:2; Бут. 1:7)\n\\p \\v 1 а \\v 2 б", self.ctx)
        findings = list(check_references(usage, self.ctx))
        self.assertEqual([(f.item, f.message.split(" in ")[-1]) for f in findings],
                         [("GEN 1:7", "\\r 'Бут. 1:2; Бут. 1:7'")])

    def test_self_references(self):
        from checker.checks import check_self_references
        usage = UsageCounter()
        usage.add_source("GEN", "\\id GEN\n\\toc3 Бут.\n\\c 1\n\\p \\v 1 а\n"
                                "\\v 2 б\\x - \\xo 1:2 \\xt Бут. 1:1-2\\xt*\\x*"            # a cross reference to itself
                                "\\f + \\fr 1:2 \\ft Деякі рукописи без \\xt 1:2\\xt*\\f*", self.ctx)  # a footnote may
        findings = list(check_self_references(usage, self.ctx))
        self.assertEqual([(f.ref, f.item) for f in findings], [("1:2", "Бут. 1:1-2")])

    def test_one_chapter_books(self):
        from checker.checks import check_one_chapter_books
        usage = UsageCounter()
        usage.add_source("JUD", "\\id JUD\n\\toc3 Юд.\n\\c 1\n\\p " + " ".join(f"\\v {n} а" for n in range(1, 15)),
                         self.ctx)
        usage.add_source("GEN", "\\id GEN\n\\toc3 Бут.\n\\c 1\n\\p \\v 1 а\\x - \\xt Юд. 3; Юд. 5; Юд. 8\\xt*\\x*"
                                "\\x - \\xt Юд. 1:9\\xt*\\x*", self.ctx)
        findings = list(check_one_chapter_books(usage, self.ctx))
        self.assertEqual([f.item for f in findings], ["Юд. 1:9"])
        self.assertIn("write 'Юд. 9'", findings[0].message)

    def test_reference_book_names_with_vowel_signs(self):
        # Devanagari writes vowels with combining marks (U+093E in "यशा"); they belong to the book name.
        usage = UsageCounter()
        usage.add_source("ISA", "\\id ISA\n\\toc3 यशा\n\\c 1\n\\p \\v 1 а \\v 2 б", self.ctx)
        usage.add_source("REV", "\\id REV\n\\toc3 प्रका\n\\c 1\n\\p \\v 1 а\\x - \\xt यशा 1:2; यशा 1:5\\xt*\\x*", self.ctx)
        findings = list(check_references(usage, self.ctx))
        self.assertEqual([(f.severity, f.item) for f in findings], [(ERROR, "ISA 1:5")])

    def _reference_findings(self, *sources, **marks):
        fmt = ReferenceFormat(**marks)
        ctx = CheckContext(replace(self.settings, reference_format=fmt, chapter_verse_separator=fmt.chapter_verse),
                           self.spelling)
        usage = UsageCounter()
        for book, content in sources:
            usage.add_source(book, content, ctx)
        return [(f.severity, f.item) for f in check_references(usage, ctx)]

    TIGRINYA_MARKS = {"chapter_verse": "፥", "verse_ranges": ("-", "‑"), "verse_sequences": ("፣",),
                      "chapter_ranges": ("–",), "chapter_sequences": ("፤ ",), "book_sequences": ("፤ ",)}

    def test_references_use_marks_from_settings(self):
        books = ("GEN", "\\id GEN\n\\toc3 ዘፍ\n\\c 1\n\\p \\v 1 а \\v 2 б \\v 3 в\n\\c 2\n\\p \\v 1 г")
        findings = self._reference_findings(books, ("EXO", (
            "\\id EXO\n\\toc3 ዘፀ\n\\c 1\n\\p \\v 1 а\\x - \\xt ዘፍ 1፥1‑2፣3፤ 2፥1\\xt*\\x*"  # correct
            "\\x - \\xt ዘፍ 1፥1፤ ዘፍ 2፥9\\xt*\\x*"       # second book part does not exist
            "\\x - \\xt ዘፍ 1፥1፣9\\xt*\\x*"              # verse after the sequence mark does not exist
            "\\x - \\xt ዘፍ 1፥1–9፥1\\xt*\\x*"            # end of a chapter range does not exist
            "\\x - \\xt 6|GEN 9:6\\xt*\\x*"              # a link always uses ":"
            "\\x - \\xt ዘፍ 1:1\\xt*\\x*"                 # wrong chapter-verse mark
            "\\x - \\xt ዘፍ 1፥1,2\\xt*\\x*"               # wrong sequence mark
            "\\x - \\xt ዘፍ 1፥1;2፥1\\xt*\\x*"             # wrong mark between references
            "\\x - \\xt ዘፍ 1፥1፤ 2\\xt*\\x*"))            # number without a chapter: a person decides
            , **self.TIGRINYA_MARKS)
        self.assertEqual(findings, [
            (ERROR, "GEN 2፥9"), (ERROR, "GEN 1፥9"), (ERROR, "GEN 9፥1"), (ERROR, "GEN 9፥6"),
            (ERROR, ":"), (ERROR, ","), (ERROR, ";"), (WARNING, "2"),
        ])

    def test_reference_text_and_link_must_agree(self):
        books = ("GEN", "\\id GEN\n\\toc3 Бут.\n\\c 1\n\\p \\v 1 а \\v 2 б\\x - \\xt 2|GEN 1:2\\xt*"
                        "\\xt 1 Сам. 1:2|GEN 1:2\\xt*\\xt 8|GEN 1:2\\xt*\\xt 2|GEN 1:2ን\\xt*\\x*")
        self.assertEqual(self._reference_findings(books), [(WARNING, "GEN 1:2"), (WARNING, "ን")])

    def test_note_reference_with_marks_from_settings(self):
        fmt = ReferenceFormat(**self.TIGRINYA_MARKS)
        ctx = CheckContext(replace(self.settings, reference_format=fmt), self.spelling)
        content = ("\\id TST\n\\c 11\n\\p \\v 12 а \\v 13 б\\f + \\fr 11፥12፣13 \\ft в\\f*"
                   " \\v 14 г\\f + \\fr 11፥12፣13 \\ft д\\f*")
        findings = list(SOURCE_CHECKS["usfm"]("TST", content, ctx))
        self.assertEqual([f.ref for f in findings if f.item == "\\fr"], ["11:14"])

    def test_sequence_mark_between_digits_is_not_punctuation(self):
        xml = SETTINGS_XML.replace("</ScriptureText>", "<SequenceIndicator>, |፣</SequenceIndicator></ScriptureText>")
        (self.root / "Settings.xml").write_text(xml, encoding="utf-8")
        self.assertLessEqual({",", "፣"}, load_settings(self.root / "Settings.xml").number_medial_punctuation)

    def test_reference_range_mark_only_in_references(self):
        # "‒" is a rejected mark but the range mark of Reference Format: allowed in references only.
        fmt = ReferenceFormat(chapter_verse=":", verse_ranges=("‒",), chapter_ranges=("‒",),
                              verse_sequences=(", ",), chapter_sequences=("; ",))
        settings = replace(self.settings, reference_format=fmt, invalid_punctuation=frozenset({"‒"}),
                           number_medial_punctuation=frozenset({":", ","}))
        ctx = CheckContext(settings, self.spelling)
        ctx.book_title_words = frozenset({"1 пар"})
        segment = parse_usfm("\\p (5:1‒3, 7‒9; 12:31б‒13:2; 1~Пар. 22‒26; 28‒29) слово‒слово 10‒12", "TST")[0]
        findings = [f for f in CHECKS["punctuation"](ctx.analyse(segment), ctx) if f.item == "‒"]
        self.assertEqual(len(findings), 2)  # "слово‒слово" and "10‒12": not references

    def test_ordinals_skip_book_names(self):
        settings = replace(self.settings, number_ordinals=frozenset({"ን"}), number_ordinal_type="suffix")
        ctx = CheckContext(settings, self.spelling)
        ctx.book_name_words = frozenset({"1ዜና"})
        segment = parse_usfm("\\p 1ዜና 5ን 7ይ", "TST")[0]
        self.assertEqual([f.item for f in CHECKS["ordinals"](ctx.analyse(segment), ctx)], ["ይ"])

    def test_approvals(self):
        from checker.approvals import suspicious_punctuation
        self.assertEqual(suspicious_punctuation("_,"), "it has a space before ','")
        self.assertEqual(suspicious_punctuation(",,_"), "',' is written two times")
        self.assertEqual(suspicious_punctuation("_..._"), "")  # an ellipsis is a deliberate run
        self.assertEqual(suspicious_punctuation("»._"), "")

        settings = replace(self.settings, valid_characters=self.settings.valid_characters | {""},
                           valid_punctuation=self.settings.valid_punctuation | {",,_"},
                           valid_paragraph_final=frozenset({"q1"}), invalid_paragraph_final=frozenset({"q1_,"}),
                           normalization_form="")
        spelling = SpellingList({
            "cлово": SpellingEntry("cлово", "R"),        # Latin "c"
            "ім’я": SpellingEntry("ім’я", "R"),           # "’" is marked wrong in the characters
            "слово": SpellingEntry("слово", "R"),
        })
        ctx = CheckContext(settings, spelling)
        usage = UsageCounter()
        text = "\\p Слово,, слово.\n" + "\\q1 Слово,\n" * 20 + "\\q1 Слово\n"
        for segment in parse_usfm(text, "TST"):
            usage.add(ctx.analyse(segment), ctx)
        findings = {f.item: f.message for f in PROJECT_CHECKS["approvals"](usage, ctx)}
        self.assertIn("private use character", findings[""])
        self.assertIn("',' is written two times (used once)", findings[",,_"])
        self.assertIn("20 of 21 \\q1 paragraphs end like this", findings["q1_,"])
        self.assertIn("CYRILLIC + LATIN", findings["cлово"])
        self.assertIn("1 word with it is marked right in Wordlist", findings["’"])
        self.assertIn("NormalizationForm", findings)
        self.assertIn("': ?' alone are marked correct", findings[": ?"])  # "! –" is a sequence, not alone
        self.assertNotIn("слово", findings)

    def test_reports_name_paratext_places(self):
        from checker.cli import CHECK_DESCRIPTIONS
        keys = ("ValidCharacters", "ValidPunctuation", "SpellingStatus", "NumberOrdinals", "NonRepeatableWords",
                "RangeIndicator", "ParallelPassageStatus", "InvalidMixedCapitalization")
        for check, text in CHECK_DESCRIPTIONS.items():
            self.assertFalse([key for key in keys if key in text], check)
        self.assertIn("Tools > Checking inventories > Markers missing final punctuation inventory",
                      CHECK_DESCRIPTIONS["paragraph-final"])
        findings = self.run_check("repeated-words", "\\p і і")
        self.assertEqual([f.message for f in findings],
                         ["word is written twice: 'і і' (marked wrong in Repeated words inventory)"])

    def test_lists(self):
        # "Дивіться" W next to "дивіться" R: the Wordlist window does not show it, so `unused` lists it, not `lists`.
        usage = UsageCounter()
        usage.words["Дивіться"] += 1
        self.assertFalse([f for f in check_lists(usage, self.ctx) if f.item == "Дивіться"])
        hidden = [f for f in check_unused(usage, self.ctx) if f.item == "Дивіться"]
        self.assertEqual([(f.book, f.ref, f.message) for f in hidden],
                         [("Wordlist", "(wrong, W)", "'Дивіться' is in the list, but the Wordlist window does not "
                                                     "show it; the list also has 'дивіться' (right, R)")])

    def test_lists_hyphenated_wrong_word(self):
        # "-" is in every hyphenation list: not a word, even when the Wordlist marks it wrong.
        self.ctx.spelling.entries["-"] = SpellingEntry("-", "W")
        path = self.root / "hyphenatedWords.txt"
        path.write_text('HardHyphen = "-"\nSoftHyphen = "="\n*-\n*по=мил=ка\n*сло=во\n', encoding="utf-8")
        self.ctx.hyphenation = load_hyphenation(path)
        usage = UsageCounter()
        self.assertFalse([f for f in check_lists(usage, self.ctx) if "is hyphenated" in f.message])  # not in the text
        usage.words.update(["-", "Помилка"])
        findings = [f for f in check_lists(usage, self.ctx) if "is hyphenated" in f.message]
        self.assertEqual([f.item for f in findings], ["по=мил=ка"])

    def _parallel_usage(self) -> UsageCounter:
        usage = UsageCounter()
        for content in ("\\id GEN\n\\c 1\n\\p \\v 1 alpha beta gamma delta \\v 2 one two three four five.\n"
                        "\\s1 Heading\n\\p \\v 3 eps zeta eta theta \\v 4 p q r s t \\v 5 k l m n o",
                        "\\id EXO\n\\c 1\n\\p \\v 1 one two, three four five six"):
            for segment in parse_usfm(content, "TST"):
                usage.add(self.ctx.analyse(segment), self.ctx)
        return usage

    def test_parallel_changes(self):
        group = ("GEN 1:1", "GEN 1:2")
        self.ctx.parallel_passages = [
            PassageStatus("GEN 1:1", group, "F", "alpha beta, gamma delta"),   # only punctuation differs
            PassageStatus("GEN 1:1", ("GEN 1:1",), "F", "omega beta gamma delta"),  # older entry of an old group
            PassageStatus("GEN 1:2", group, "F", "one two six four five"),     # changed
            PassageStatus("GEN 1:2", ("GEN 1:2",), "F", "one two six four five"),  # same entry in another group
            PassageStatus("GEN 1:2", group, "U", "zzz"),                       # not approved
            PassageStatus("GEN 1:5", group, "F", "eps zeta eta theta"),        # other verse numbers: found in 1:3
            PassageStatus("GEN 1:4", group, "F", "u v w x y"),                 # very different
            PassageStatus("GEN 1:1-2", group, "F", "alpha beta gamma delta one two three four nine"),  # a range
            PassageStatus("GEN 1:6-8,9", group, "F", "x"),                     # a list: not compared
        ]
        findings = list(PROJECT_CHECKS["parallel-changes"](self._parallel_usage(), self.ctx))
        self.assertEqual([(f.ref, f.message) for f in findings], [
            ("1:1-2", "'nine' was changed to 'five' after the parallel passage was approved"),
            ("1:2", "'six' was changed to 'three' after the parallel passage was approved"),
            ("1:4", "this verse was changed very much after the parallel passage was approved "
                    "(or its verse number is different there)"),
        ])

    def test_parallel_differences(self):
        group = ("GEN 1:2", "EXO 1:1", "GEN 1:1", "LEV 1:1-2", "EXO 1:1-2")  # LEV is not checked, EXO 1:2 is missing
        self.ctx.parallel_passages = [PassageStatus("GEN 1:2", group, "F", ""), PassageStatus("EXO 1:1", group, "F", "")]
        findings = list(PROJECT_CHECKS["parallel-differences"](self._parallel_usage(), self.ctx))
        self.assertEqual([(f.ref, f.message) for f in findings],
                         [("1:2", "the parallel verse EXO 1:1 is a little different: here nothing, there 'six'")])

    def test_parallel_checks_without_file(self):
        self.assertEqual(list(PROJECT_CHECKS["parallel-changes"](UsageCounter(), self.ctx)), [])
        self.assertIn("ParallelPassageStatus.xml", self.ctx.skipped["parallel-changes"])
        self.assertIn("Parallel Passages", self.ctx.skipped["parallel-changes"])

    def test_variants(self):
        usage = UsageCounter()
        text = "\\p " + "Петро Ізраїля " * 10 + "Петор Ізраїле"
        for segment in parse_usfm(text, "TST"):
            usage.add(self.ctx.analyse(segment))
        findings = list(check_variants(usage, self.ctx))
        self.assertEqual([(f.item, f.ref) for f in findings], [("петор", "0:0")])
        self.assertIn("two letters are swapped", findings[0].message)

    def test_phrase_variants(self):
        usage = UsageCounter()
        # A comma between the words and a heading do not count.
        text = ("\\p " + "іншим богам. " * 12 + "богам. " * 20 + "кадять іншими богам. "
                + "іншими, богам. " + "\\s1 іншими богам\n\\p слово")
        for segment in parse_usfm(text, "TST"):
            usage.add(self.ctx.analyse(segment))
        findings = list(PROJECT_CHECKS["phrase-variants"](usage, self.ctx))
        self.assertEqual([f.item for f in findings], ["іншими богам"])
        self.assertIn("'іншими богам' (1×) is rare; usually 'іншим богам' (12×)", findings[0].message)

    def test_phrase_variants_not_when_the_pair_is_loose(self):
        usage = UsageCounter()
        # "богам" stands after "іншим" in only 12 of 120 places: not a fixed pair.
        for segment in parse_usfm("\\p " + "іншим богам. " * 12 + "богам. " * 108 + "іншими богам.", "TST"):
            usage.add(self.ctx.analyse(segment))
        self.assertEqual(list(PROJECT_CHECKS["phrase-variants"](usage, self.ctx)), [])
        # Written 4 times (7% of the pairs): another word on purpose, not listed.
        usage = UsageCounter()
        for segment in parse_usfm("\\p " + "іншим богам. " * 50 + "іншими богам. " * 4, "TST"):
            usage.add(self.ctx.analyse(segment))
        self.assertEqual(list(PROJECT_CHECKS["phrase-variants"](usage, self.ctx)), [])

    def test_variants_in_script_without_capitals(self):
        usage = UsageCounter()
        for segment in parse_usfm("\\p " + "ኣብራሃም " * 10 + "ኣብርሃም ብኣብራሃም", "TST"):
            usage.add(self.ctx.analyse(segment))
        self.assertEqual([f.item for f in check_variants(usage, self.ctx)], ["ኣብርሃም"])

    def test_unused(self):
        usage = UsageCounter()
        for segment in parse_usfm("\\p Слово помилка, Бет-Ель!", "TST"):
            usage.add(self.ctx.analyse(segment))
        # Locations name the Paratext window and the status there, not Settings.xml keys.
        unused = {(f.book, f.ref, f.item) for f in check_unused(usage, self.ctx)}
        self.assertNotIn("ValidMixedCapitalization", {ref for _, ref, _ in unused})
        self.assertIn(("Mixed capitalization inventory", "(marked wrong)", "аджеТи"), unused)
        self.assertIn(("Settings.xml", "Abbreviations", "св."), unused)
        self.assertIn(("Punctuation inventory", "(marked correct)", "»._"), unused)
        self.assertNotIn(("Punctuation inventory", "(marked correct)", ",_"), unused)
        self.assertIn(("Wordlist", "(right, R)", "аарона"), unused)
        self.assertNotIn(("Wordlist", "(right, R)", "слово"), unused)
        self.assertNotIn(("Wordlist", "(wrong, W)", "помилка"), unused)


def quote_settings(xml_body):
    """Settings with only the quote tags (the rest default)."""
    tmp = tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8")
    with tmp:
        tmp.write(f"<ScriptureText>{xml_body}</ScriptureText>")
    try:
        return load_settings(Path(tmp.name))
    finally:
        Path(tmp.name).unlink()


UK_QUOTES = ("<Quotes>« »</Quotes><InnerQuotes>„ “</InnerQuotes><InnerInnerQuotes>« »</InnerInnerQuotes>"
             "<ContinueQuotes>No</ContinueQuotes>")
EN_QUOTES = ("<Quotes>“ ”</Quotes><InnerQuotes>‘ ’</InnerQuotes><InnerInnerQuotes>“ ”</InnerInnerQuotes>"
             "<ContinueQuotes>Yes</ContinueQuotes><Continuer>“</Continuer><InnerContinuer>‘</InnerContinuer>"
             "<ContinueAt>p</ContinueAt>")


class QuotesTest(unittest.TestCase):
    def run_quotes(self, settings_xml, usfm):
        settings = quote_settings(settings_xml)
        ctx = CheckContext(settings, SpellingList({}))
        return [(f.severity, f.message) for f in check_quotes([ctx.analyse(s) for s in parse_usfm(usfm, "TST")], ctx)]

    def test_correct_nesting_across_paragraphs(self):
        usfm = "\\c 1\\p\\v 1 Він сказав: «Слово „інше «третє» ще“ кінець\\p\\v 2 далі».\\s1 Заголовок «так»"
        self.assertEqual(self.run_quotes(UK_QUOTES, usfm), [])

    def test_missing_close_then_new_open(self):
        findings = self.run_quotes(UK_QUOTES, "\\c 1\\p\\v 1 «Перше. \\v 2 «Друге».")
        self.assertEqual(len(findings), 1)
        self.assertIn("'«' opens a new quote, but '«' from TST 1:1 is still open", findings[0][1])

    def test_wrong_level_and_mismatch(self):
        findings = self.run_quotes(UK_QUOTES, "\\c 1\\p\\v 1 „Слово“ і «слово „ще» кінець“")
        messages = [message for _, message in findings]
        self.assertIn("wrong mark for quote level 1: '„', it should be '«'", messages[0])
        self.assertIn("'»' closes '«' from TST 1:1 but '„' from TST 1:1 is still open", messages[1])
        self.assertIn("'“' closes a quote, but no quote is open", messages[2])

    def test_never_closed_and_notes_are_lenient(self):
        findings = self.run_quotes(UK_QUOTES, "\\c 1\\p\\v 1 «Слово\\f + \\fr 1:1 \\ft Або: …його».\\f*")
        self.assertEqual(findings, [
            (WARNING, "'»' closes a quote, but no quote is open (in a footnote)"),
            (ERROR, "quote mark '«' is opened but never closed"),
        ])

    def test_continuers(self):
        ok = "\\c 1\\p\\v 1 “First ‘inner\\p\\v 2 “ ‘still inner’ end.”\\q1 “Poem line,”"
        self.assertEqual(self.run_quotes(EN_QUOTES, ok), [])
        missing = self.run_quotes(EN_QUOTES, "\\c 1\\p\\v 1 “First\\p\\v 2 Second\\p\\v 3 Third.”")
        self.assertEqual(len(missing), 1)  # reported once per open quote
        self.assertIn("must start with '“'", missing[0][1])

    def test_apostrophe_is_not_a_quote(self):
        self.assertEqual(self.run_quotes(EN_QUOTES, "\\c 1\\p\\v 1 “Don’t go,” he said."), [])

    def test_closing_mark_followed_by_suffix(self):
        # Indonesian: a suffix may follow the closing mark ("‘apel’mu").
        self.assertEqual(self.run_quotes(EN_QUOTES, "\\c 1\\p\\v 1 “Makan ‘kismis’mu dan ‘apel’mu.”"), [])

    def test_optional_line_break_is_removed(self):
        (segment,) = parse_usfm("\\c 1\\p\\v 1 Libni //Simei")
        self.assertEqual(segment.text, "Libni Simei")


HYPHENATION_TXT ="""﻿#Hyphenated Word List v2.0
SoftHyphen = "="
*ба=чи=ти=муть
*би=ти=муть
*хо=ди=ти=муть
*жи=ти=муть
*пи=ти=муть
*спо=куша=тимуть
*ав=то=ри=тет=них
*ав=то=ри=тету
*ав=то=ри=те=там
*ав=то=ри=те=тів
*ав=то=ри=тети
*авто=рите=том
*вві=йти
*кл=ючи
*а=мінь
*двад=цят=ьох
*бо=йо=вий
*розповідати
*авель-бет-мааха
*слово
*плем=ʼя
*ac=cu=racy
*а́=дам
*вiд=ведіть
*ви=йдуть
*при=йми
*ви=ко=на=йте
*сла=йди
нові=слово
"""


class HyphenationTest(TempProjectMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        (self.root / "hyphenatedWords.txt").write_text(HYPHENATION_TXT, encoding="utf-8")
        self.hyphenation = load_hyphenation(self.root / "hyphenatedWords.txt")

    def test_load(self):
        entry = self.hyphenation.by_word["бачитимуть"]
        self.assertEqual((entry.breaks, entry.locked, entry.segments), ((2, 4, 6), True, ["ба", "чи", "ти", "муть"]))
        self.assertFalse(self.hyphenation.by_word["новіслово"].locked)

    def problems(self, profile):
        return {e.word: list(rule_violations(e, profile, frozenset("ʼ"))) for e in self.hyphenation.words}

    def test_rules_with_language_profile(self):
        problems = self.problems(PROFILES["uk"])
        self.assertEqual(problems["ввійти"], [])  # prefix + root "йти": § 63, point 5
        self.assertEqual(problems["ключи"], ["part 'кл' has no vowel"])
        self.assertEqual(problems["амінь"], ["one letter stays alone at the end or start of a line"])
        self.assertEqual(problems["двадцятьох"], ["a line must not break before 'ь'"])
        self.assertEqual(problems["племʼя"], ["a line must not break before 'ʼ'"])
        self.assertEqual(problems["бойовий"], [])
        self.assertEqual(problems["accuracy"], [])  # other script: vowel rules are skipped
        self.assertEqual(problems["а́дам"], ["one letter stays alone at the end or start of a line"])  # stress mark ignored
        self.assertEqual(problems["вiдведіть"], ["has letters from different alphabets: CYRILLIC + LATIN (letters that look the same?)"])
        # "й" may start a root after a prefix ("ви=йдуть"), not an ending or the middle of a root.
        self.assertEqual((problems["вийдуть"], problems["прийми"]), ([], []))
        self.assertEqual(problems["виконайте"], ["'й' must stay with the vowel before it"])
        self.assertEqual(problems["слайди"], ["'й' must stay with the vowel before it"])

    def test_generic_rules_only_without_profile(self):
        problems = self.problems(GENERIC)
        self.assertEqual(problems["ввійти"], [])
        self.assertEqual(problems["ключи"], [])
        self.assertEqual(problems["двадцятьох"], [])
        self.assertEqual(problems["амінь"], ["one letter stays alone at the end or start of a line"])
        self.assertEqual(problems["племʼя"], ["a line must not break before 'ʼ'"])

    def test_language_profile_from_settings_code(self):
        self.assertIs(profile_for("uk:::"), PROFILES["uk"])
        self.assertIs(profile_for("xyz"), GENERIC)
        self.assertIs(CheckContext(self.settings, self.spelling).language, GENERIC)  # no LanguageIsoCode

    def test_unhyphenated(self):
        flagged = {e.word for e in self.hyphenation.words if is_unhyphenated(e, PROFILES["uk"])}
        self.assertEqual(flagged, {"розповідати"})

    def test_affix_consistency(self):
        issues = list(inconsistent_affixes(self.hyphenation.words))
        self.assertEqual([(i.side, i.entry.text, i.actual, i.expected) for i in issues],
                         [("prefix", "авто=рите=том", "авто=ри", "ав=то=ри"),
                          ("suffix", "спо=куша=тимуть", "тимуть", "ти=муть")])

    def test_check_reports_missing_and_unused(self):
        ctx = CheckContext(self.settings, self.spelling, self.hyphenation)
        usage = UsageCounter()
        for segment in parse_usfm("\\c 1 \\p \\v 1 Слово розповідати інше амінь", "TST"):
            usage.add(ctx.analyse(segment))
        findings = list(check_hyphenation(usage, ctx))
        self.assertIn(("missing", "інше"), {(f.ref, f.item) for f in findings})
        self.assertIn("'розповідати' is a long word with no places to break it", {f.message for f in findings})
        self.assertEqual({f.check for f in findings}, {"hyphenation"})  # the rules of the list are hyphenation-list
        from checker.checks import check_hyphenation_list
        rules = list(check_hyphenation_list(usage, ctx))
        self.assertTrue(rules and {f.check for f in rules} == {"hyphenation-list"})
        self.assertFalse({f.ref for f in rules} & {"missing"})
        # Only words of the text, with the place where Paratext shows them; the others are in `unused`.
        self.assertEqual({f.item.replace("=", "").lower() for f in rules} - {"unreviewed"}, {"амінь"})
        self.assertIn("(in the text: TST 1:1, 1×)", rules[0].message)
        unused = {f.message for f in check_unused(usage, ctx) if f.book == "hyphenatedWords.txt"}
        self.assertTrue([m for m in unused if m.startswith("'вiд=") and "is in hyphenatedWords.txt, but the word is "
                         "not in any book of the project (also: has letters from different alphabets" in m])
        self.assertFalse([m for m in unused if m.startswith("'сло=во'")])


class ReportTest(unittest.TestCase):
    def report(self, findings, checks, unique):
        import io
        from checker.cli import write_report
        out = io.StringIO()
        write_report(findings, checks, unique, out)
        return out.getvalue()

    def test_unique_report_lists_all_locations(self):
        from checker.model import Finding
        findings = [Finding(book, ref, WARNING, "spelling", "x", "word 'x'", "ctx")
                    for book, ref in [("MAT", "27:46"), ("MAT", "28:1"), ("MAT", "28:1"), ("MRK", "15:34")]]
        self.assertIn("1. word 'x'\n   Found: 4 times\n   Text:  ctx\n   Where: MAT 27:46, 28:1 (2×); MRK 15:34",
                      self.report(findings, ["spelling"], unique=True))

    def test_unique_report_shows_errors_first(self):
        from checker.model import Finding
        findings = [Finding("MAT", "1:1", WARNING, "spelling", "x", "warning text", ""),
                    Finding("MAT", "1:2", ERROR, "spelling", "y", "error text", "")]
        text = self.report(findings, ["spelling"], unique=True)
        self.assertIn("CHECK: spelling", text)
        self.assertLess(text.index("1. error text"), text.index("2. warning text"))

    def test_line_report_and_empty_check(self):
        from checker.model import Finding
        findings = [Finding("MAT", "1:1", ERROR, "spelling", "x", "word 'x'", "ctx")]
        text = self.report(findings, ["spelling", "pairs"], unique=False)
        self.assertIn("MAT 1:1  error  spelling  word 'x'  [ctx]", text)
        self.assertIn("CHECK: pairs", text)
        self.assertIn("all checks", text)

    def test_every_check_has_a_description(self):
        from checker.checks import PROJECT_CHECKS
        from checker.cli import CHECK_DESCRIPTIONS
        self.assertEqual(set(CHECK_DESCRIPTIONS), {*CHECKS, *BOOK_CHECKS, *SOURCE_CHECKS, *PROJECT_CHECKS})

    def test_every_check_is_in_one_stage(self):
        from checker.checks import PROJECT_CHECKS
        from checker.stages import STAGES, in_stage_order, stage_checks
        staged = [name for _, names in STAGES for name in names]
        self.assertEqual(sorted(staged), sorted({*CHECKS, *BOOK_CHECKS, *SOURCE_CHECKS, *PROJECT_CHECKS}))
        self.assertEqual(in_stage_order(["variants", "spelling", "lists", "spelling"]),
                         ["lists", "spelling", "variants"])
        from checker.stages import whole_project
        self.assertEqual([n for n in staged if whole_project(n)], list(STAGES[0][1]))
        self.assertTrue(whole_project("unused") and whole_project("hyphenation-list"))
        self.assertEqual(stage_checks([2]), list(STAGES[1][1]))
        from checker.stages import GROUPS, group_of
        for unit, title, names in GROUPS:  # a group's checks are in its unit, in the same order
            self.assertEqual([n for n in STAGES[unit - 1][1] if n in names], list(names))
            self.assertEqual({group_of(n) for n in names}, {title})

    def test_stage_option(self):
        from checker.cli import build_parser
        args = build_parser().parse_args(["X", "--stage", "1", "--checks", "pairs"])
        self.assertEqual((args.stage, args.checks), ([1], ["pairs"]))

    def test_index_by_stage(self):
        from checker.html_report import CheckResult, write_index
        results = [CheckResult("usfm", "", errors=3), CheckResult("spelling", "", warnings=1)]
        with tempfile.TemporaryDirectory() as folder:
            index = write_index(Path(folder), "TST", results, "").read_text(encoding="utf-8")
            self.assertLess(index.index("Unit 2. File structure"), index.index("Unit 4. Words"))
            self.assertIn("Fix them first", index)
            # Only early stages checked: nothing later to warn about.
            index = write_index(Path(folder), "TST", results[:1], "").read_text(encoding="utf-8")
            self.assertNotIn("Fix them first", index)

    def test_html_report(self):
        import json
        import re
        from checker.cli import write_reports
        from checker.model import Finding
        findings = [Finding("MAT", "1:1", ERROR, "spelling", "x", "word '<x>'", "a </script> b"),
                    Finding("MAT", "1:2", ERROR, "spelling", "x", "word '<x>'", "")]
        with tempfile.TemporaryDirectory() as folder:
            from checker.cli import latest_run, new_run_folder
            report_dir = Path(folder) / "TST_report"
            (report_dir / "txt").mkdir(parents=True)
            (report_dir / "spelling.txt").write_text("old report", encoding="utf-8")  # layouts of older versions
            (report_dir / "txt" / "spelling.txt").write_text("old report", encoding="utf-8")
            (report_dir / "notes.txt").write_text("a file of the user", encoding="utf-8")
            first = new_run_folder(report_dir)
            write_reports(Path(folder) / "TST", findings, ["spelling"], first, True, {})
            run = new_run_folder(report_dir)  # the same minute: "<date>_<time>_2"
            results = write_reports(Path(folder) / "TST", findings, ["spelling", "pairs"], run, True,
                                    {"pairs": "Not checked: test."})
            self.assertEqual(latest_run(report_dir), run)
            self.assertTrue(run.name.startswith(first.name) and run.name.endswith("_2"))
            index = (run / "index.html").read_text(encoding="utf-8")
            page = (run / "html" / "spelling.html").read_text(encoding="utf-8")
            self.assertTrue((run / "txt" / "spelling.txt").exists())
            self.assertEqual(sorted(p.name for p in report_dir.iterdir()), sorted([first.name, run.name, "notes.txt"]))
            self.assertEqual(sorted(p.name for p in run.iterdir()), ["findings.json", "html", "index.html", "txt"])
        self.assertEqual([(r.name, r.errors, len(r.problems)) for r in results], [("spelling", 2, 1), ("pairs", 0, 0)])
        self.assertIn('href="html/spelling.html"', index)
        self.assertIn('href="txt/spelling.txt"', index)
        self.assertIn('href="txt/"', index)
        self.assertIn('href="../index.html"', page)
        self.assertIn('href="../txt/spelling.txt"', page)
        self.assertIn('<span class="e">!</span> <span class="z">Not checked: test</span>', index)
        # The text of the problems is data: "</script>" inside it must not end the script element.
        data = re.search(r'id="data">(.*?)</script>', page, re.S).group(1)
        self.assertEqual(json.loads(data)[0]["where"], "MAT 1:1, 1:2")
        self.assertEqual(json.loads(data)[0]["context"], "a </script> b")


class FootnotesTest(unittest.TestCase):
    FINAL = frozenset(".!?")

    def test_footnote_quotes(self):
        from checker.footnotes import check_footnote_quotes, read_notes
        usfm = ("\\id TST\n\\c 1\n"
                "\\v 1 а\\f + \\fr 1:1 \\fq Зацвіте мигдаль \\ft – старість.\\f*\n"   # other ending: found
                "\\v 2 б\\f + \\fr 1:2 \\fq стане коник \\ft …\\f*\n"                 # "коник" is not in the verse
                "\\v 4 в\\f + \\fr 1:2–4 \\fq мати \\ft тут.\\f*\n")                  # verse 2 of the \fr range
        verses = {("TST", 1, 1): "Зацвітуть мигдалі.", ("TST", 1, 2): "Мати стане сараною.", ("TST", 1, 4): "Кінець."}
        found = check_footnote_quotes(read_notes("TST", usfm), verses)
        self.assertEqual([(f.ref, f.item) for f in found], [("1:2", "коник")])
        self.assertIn("(\\fq)", found[0].message)

    def run_notes(self, bodies, verse_texts=None):
        from checker.footnotes import check_footnotes, read_notes
        usfm = "\\id TST\n\\c 1\n" + "\n".join(f"\\v {n} Текст.\\f + \\fr 1:{n} \\ft {body}\\f*"
                                             for n, body in enumerate(bodies, start=1))
        notes = read_notes("TST", usfm)
        return [(f.ref, f.severity, f.message) for f in check_footnotes(notes, self.FINAL, verse_texts or {})]

    def test_read_notes(self):
        from checker.footnotes import read_notes
        note, = read_notes("TST", "\\c 3\n\\v 5 Слово\\f + \\fr 3:5 \\ft Букв.: \\fqa сини\\fqa* Бога.\\f*")
        self.assertEqual((note.ref, note.formula, note.text), ("3:5", ("Букв.:", "fqa"), "Букв.: сини Бога."))

    def test_typo_in_formula(self):
        bodies = ["Букв.: \\fqa слово."] * 20 + ["Букв: \\fqa слово."]
        self.assertEqual(self.run_notes(bodies), [("1:21", "error", "note starts 'Букв: \\fqa', but 20 notes start "
                                                                       "'Букв.: \\fqa': a typing mistake?")])

    def test_quote_marker(self):
        bodies = ["Букв.: \\fqa слово."] * 12 + ["Букв.: \\fq слово."] + ["Букв.: слово."]
        found = self.run_notes(bodies)
        self.assertEqual([(ref, "has no \\fqa" in message, "has \\fq," in message) for ref, _, message in found],
                         [("1:14", True, False), ("1:13", False, True)])

    def test_end_mark(self):
        bodies = [f"Пояснення {n}." for n in range(120)] + ["Близько 2,9 кг"]
        self.assertEqual([ref for ref, _, _ in self.run_notes(bodies)], ["1:121"])

    def test_alternative_reading_in_the_verse(self):
        bodies = ["Деякі рукописи не містять слів \\fq інше слово."] * 12 + ["Деякі рукописи не містять слів \\fqa "
                                                                            "та у вашому дусі."]
        found = self.run_notes(bodies, {("TST", 1, 13): "Прославте Бога в тілі та у вашому дусі."})
        self.assertEqual([ref for ref, _, _ in found], ["1:13"])
        self.assertIn("should it be \\fq?", found[0][2])


class ParatextLinkTest(unittest.TestCase):
    def test_link_round_trip(self):
        from checker.paratext_link import make_link, parse_link
        link = make_link("ab c", "1JN 5:8", "4")
        self.assertEqual(link, "scripturechecker:ab%20c/1JN%205:8?vrs=4")
        self.assertEqual(parse_link(link), ("ab c", "1JN 5:8", "4"))
        # Browsers may add a slash; the JavaScript of the page encodes the same way.
        self.assertEqual(parse_link("scripturechecker://P/MAT%205:3/"), ("P", "MAT 5:3", ""))
        self.assertIsNone(parse_link("scripturechecker:P/hyphenatedWords.txt"))
        self.assertIsNone(parse_link("https://example.org"))

    def test_window_title(self):
        from checker.paratext_link import shows, window_reference
        self.assertEqual(window_reference("abc: 1JN 5:8 (Standard Translation)"), ("abc", "1JN 5:8"))
        self.assertIsNone(window_reference("Paratext 9.5"))
        self.assertTrue(shows("MAT 5:1", "MAT 5:0"))
        self.assertFalse(shows("MAT 5:2", "MAT 5:3"))

    def test_to_english(self):
        from checker.versification import to_english
        self.assertEqual(to_english(("PSA", 50, 3), "5"), ("PSA", 51, 1))  # Septuagint psalm numbers
        self.assertEqual(to_english(("PSA", 113, 9), "5"), ("PSA", 115, 1))  # a verse of text, not the title
        self.assertEqual(to_english(("NUM", 30, 1), "5"), ("NUM", 29, 40))
        self.assertEqual(to_english(("PSA", 51, 3), "1"), ("PSA", 51, 1))
        self.assertEqual(to_english(("MAT", 5, 3), "4"), ("MAT", 5, 3))
        self.assertIsNone(to_english(("MAT", 5, 3), "9"))

    def test_next_try_for_another_versification(self):
        from checker.paratext_link import next_try
        # Wanted PSA 50:3 of the project; sending it showed PSA 49:3, so the next try is one chapter on.
        self.assertEqual(next_try("PSA 50:3", "PSA 50:3", "PSA 49:3"), "PSA 51:3")
        self.assertEqual(next_try("PSA 51:3", "PSA 50:3", "PSA 50:5"), "PSA 51:1")
        self.assertIsNone(next_try("PSA 51:1", "PSA 50:3", "MAT 1:1"))  # another book: no guess
        self.assertIsNone(next_try("PSA 1:1", "PSA 1:1", "PSA 2:1"))  # chapter 0

    def test_links_in_the_page(self):
        from checker.html_report import CheckResult, Problem, write_check_page
        result = CheckResult("spelling", "", 1, 0, "", [Problem("error", "m", 1, "", "MAT 5:3", "x")])
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "html").mkdir()
            page = write_check_page(Path(folder), "P", result, "", {"project": "Abc", "vrs": "4"})
            text = page.read_text(encoding="utf-8")
        self.assertIn('const LINK = {"protocol": "scripturechecker", "project": "Abc", "vrs": "4", "run": ', text)
        self.assertIn('const CHECK = "spelling";', text)


class HistoryTest(unittest.TestCase):
    """What is new since the last run; accepted problems."""

    @staticmethod
    def finding(ref: str, message: str = "word 'x'", check: str = "spelling", book: str = "MAT",
                severity: str = ERROR):
        from checker.model import Finding
        return Finding(book, ref, severity, check, "x", message, "some text")

    def test_compare(self):
        from checker.history import RunData, compare
        old = RunData(["spelling", "pairs", "quotes"], None, False, ["quotes"],
                      [("spelling", "MAT", "1:1", "error", "a"), ("spelling", "MAT", "1:2", "error", "a"),
                       ("pairs", "MRK", "2:1", "error", "b"), ("spelling", "LUK", "3:1", "error", "a")])
        new = RunData(["spelling", "quotes", "usfm"], ["MAT", "MRK"], False, [],
                      [("spelling", "MAT", "1:1", "error", "a"), ("spelling", "MAT", "1:5", "error", "a"),
                       ("usfm", "MAT", "1:1", "error", "c")])
        changes = compare(old, new)
        # pairs and usfm are not in both runs, quotes could not run in the old one; LUK was not checked now.
        self.assertEqual(set(changes), {"spelling"})
        self.assertEqual(changes["spelling"].new, {("spelling", "MAT", "1:5", "error", "a")})
        self.assertEqual((changes["spelling"].fixed, changes["spelling"].fixed_errors), (1, 1))
        # A run with errors only: warnings of the other run are not compared.
        # A check of the whole project reads all books in both runs: its findings are compared in every book.
        lists = RunData(["term-lists"], ["MAT"], False, [], [("term-lists", "ROM", "1:1", "warning", "t")])
        listed = compare(lists, RunData(["term-lists"], ["MRK"], False, [], []))["term-lists"]
        self.assertEqual((listed.fixed, listed.fixed_errors), (1, 0))  # a warning
        # A line added to a list file moves the lines below it: the same entry is not new and fixed.
        from checker.history import stable_key
        moved = RunData(["lists"], None, False, [], [stable_key(("lists", "hyphenatedWords.txt", "line 11", "warning", "x"))])
        before = RunData(["lists"], None, False, [], [stable_key(("lists", "hyphenatedWords.txt", "line 10", "warning", "x"))])
        self.assertEqual((len(compare(before, moved)["lists"].new), compare(before, moved)["lists"].fixed), (0, 0))
        self.assertEqual(stable_key(("lists", "Settings.xml", "line of x", "warning", "m"))[2], "line of x")
        # Counts over the whole text change when another place changes: not a new problem.
        from checker.history import stable_message
        self.assertEqual(stable_message("usually 'Бог' (1368 of 1396)"), stable_message("usually 'Бог' (1356 of 1384)"))
        self.assertEqual(stable_message("small everywhere else (7441×)"), stable_message("small everywhere else (7386×)"))
        self.assertNotEqual(stable_message("'а' (1×)"), stable_message("'б' (1×)"))
        warn = RunData(["spelling"], None, False, [], [("spelling", "MAT", "1:1", "warning", "w")])
        self.assertEqual(compare(warn, RunData(["spelling"], None, True, [], []))["spelling"].fixed, 0)

    def test_reports_mark_new_and_hide_accepted(self):
        import json
        import re
        from checker.cli import new_run_folder, write_reports
        from checker.history import accept, accepted_counts, clear_accepted, read_accepted
        with tempfile.TemporaryDirectory() as folder:
            report_dir = Path(folder) / "TST_report"
            first = new_run_folder(report_dir)
            write_reports(Path(folder) / "TST", [self.finding("1:1"), self.finding("1:2", "other")], ["spelling"],
                          first, True, {})
            run = new_run_folder(report_dir)
            findings = [self.finding("1:1"), self.finding("1:3"), self.finding("2:1", "third", severity=WARNING)]
            results = write_reports(Path(folder) / "TST", findings, ["spelling"], run, True, {})
            self.assertEqual((results[0].new, results[0].fixed), (2, 1))
            self.assertEqual((results[0].new_errors, results[0].fixed_errors), (1, 1))
            page = (run / "html" / "spelling.html").read_text(encoding="utf-8")
            data = json.loads(re.search(r'id="data">(.*?)</script>', page, re.S).group(1))
            self.assertEqual([(p["message"], p["count"], p["new"]) for p in data],
                             [("word 'x'", 2, 1), ("third", 1, 1)])
            self.assertIn('id="new-only"', page)
            index = (run / "index.html").read_text(encoding="utf-8")
            self.assertIn('<span class="new">+2</span>', index)
            self.assertIn("(new in 1 places)", (run / "txt" / "spelling.txt").read_text(encoding="utf-8"))

            # Accept a problem (all its places), as the link of the page does.
            from urllib.parse import quote
            link = (f"scripturechecker:accept?run={quote(str(run))}&check=spelling&severity=error"
                    f"&message={quote(chr(119) + 'ord ' + chr(39) + 'x' + chr(39))}")
            self.assertEqual(accept(link), "")
            self.assertEqual(len(read_accepted(report_dir)), 2)
            self.assertEqual(accept(link.replace("check=spelling", "check=pairs")),
                             "This problem is not in the report of " + run.name + ".")
            # A folder that is not a run of this program is never written to.
            self.assertIn("not found", accept(f"scripturechecker:accept?run={quote(folder)}&check=spelling"))
            # The next run leaves the accepted places out; they are not new and do not count.
            third = new_run_folder(report_dir)
            results = write_reports(Path(folder) / "TST", findings, ["spelling"], third, True, {})
            self.assertEqual((results[0].errors, results[0].warnings, results[0].accepted), (0, 1, 2))
            self.assertEqual(results[0].accepted_errors, 2)
            self.assertIn("2 places you accepted earlier are hidden", results[0].note)
            self.assertIn("+2 accepted</span>", (third / "index.html").read_text(encoding="utf-8"))
            self.assertIn('id="count-warning">1<', (third / "html" / "spelling.html").read_text(encoding="utf-8"))
            self.assertEqual(results[0].new, 0)
            # Undo, then clear one check / all.
            self.assertEqual(accept(link + "&undo=1"), "")
            self.assertEqual(read_accepted(report_dir), set())
            accept(link)
            accept(f"scripturechecker:accept?run={quote(str(run))}&check=spelling&severity=warning&message=third")
            self.assertEqual(accepted_counts(report_dir), {"spelling": 3})
            clear_accepted(report_dir, "pairs")
            self.assertEqual(accepted_counts(report_dir), {"spelling": 3})
            clear_accepted(report_dir)
            self.assertFalse((report_dir / "accepted.json").exists())
            # "Undo all Accept" of index.html: one link clears the whole list.
            accept(link)
            self.assertEqual(accept(f"scripturechecker:accept?run={quote(str(run))}&clear=all"), "")
            self.assertFalse((report_dir / "accepted.json").exists())
            self.assertIn('id="undo-all"', (third / "index.html").read_text(encoding="utf-8"))


class DivineNameTest(unittest.TestCase):
    def test_map_is_bundled(self):
        from checker.divine_name import nd_verses
        verses = nd_verses()
        self.assertEqual(verses[("GEN", 2, 4)].nd, 1)  # "the LORD God made the earth"
        self.assertEqual(verses[("GEN", 3, 8)].nd, 2)  # "the LORD God … the LORD God"
        self.assertEqual(verses[("EXO", 4, 10)].lord, 1)  # "said to the LORD, Pardon your servant, Lord"
        self.assertEqual(verses[("PSA", 18, 1)].nd, 3)  # the psalm title is verse 1 in Original numbers
        self.assertNotIn(("GEN", 1, 1), verses)  # "God created"
        self.assertGreater(len(verses), 5000)

    def test_fewer_nd_than_the_map(self):
        from checker.divine_name import VerseNd, check_divine_name
        inside = [("GEN", f"{chapter}:1") for chapter in range(30, 55)]
        style_refs = {("nd", "господь"): (inside, [("GEN", "2:4")])}
        places = {
            ("GEN", "2:4"): VerseNd(0, ["Господь"]),  # map 1, here 0
            ("GEN", "1:1"): VerseNd(0, ["Господь"]),  # not in the map
            ("GEN", "3:8"): VerseNd(1, ["Господь"]),  # map 2, here 1
            ("GEN", "3:9"): VerseNd(1, ["Господь"]),  # map 1, here 1
            ("GEN", "3:13"): VerseNd(0, ["Він"]),     # "he" where the base translation says "the LORD"
            ("EXO", "4:10"): VerseNd(0, ["Господи"]),  # map 1 \nd + 1 "Lord": one word for both is fine
        }
        found = list(check_divine_name(style_refs | {("nd", "господи"): (inside, [])}, places, {},
                                       lambda verse: verse))
        self.assertEqual([f.ref for f in found], ["2:4", "3:8"])

    def test_project_versification_with_custom_vrs(self):
        from checker.versification import project_to_original
        with tempfile.TemporaryDirectory() as folder:
            convert = project_to_original(Path(folder), "4")
            self.assertEqual(convert(("PSA", 13, 6)), ("PSA", 13, 6))  # not 13:5, as English -> Original -> English
            self.assertEqual(convert(("PSA", 3, 1)), ("PSA", 3, 2))    # eng.vrs: PSA 3:0-8 = PSA 3:1-9
            (Path(folder) / "custom.vrs").write_text("ISA 64:1 = ISA 63:19\n", encoding="utf-8")
            self.assertEqual(project_to_original(Path(folder), "")(("ISA", 64, 1)), ("ISA", 63, 19))
            self.assertIsNone(project_to_original(Path(folder), "9"))


class UpdateTest(unittest.TestCase):
    def test_versions(self):
        from checker.updates import is_newer
        self.assertTrue(is_newer("v1.10", "1.9"))
        self.assertTrue(is_newer("v2.0", "1.12"))
        self.assertFalse(is_newer("v1.1", "1.1"))
        self.assertFalse(is_newer("v1.0", "1.1"))
        self.assertFalse(is_newer("", "1.1"))  # no answer from GitHub

    def test_no_internet_is_no_update(self):
        from unittest import mock
        from checker import updates
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertIsNone(updates.newer_release("1.0"))

    def test_release_asset(self):
        from checker.updates import release_from_json
        release = release_from_json({"tag_name": "v1.2", "html_url": "page", "assets": [
            {"name": "other.zip"},
            {"name": "checker.exe", "size": 3, "digest": "sha256:ABC", "browser_download_url": "url"}]})
        self.assertEqual((release.tag, release.url, release.size, release.sha256), ("v1.2", "url", 3, "abc"))
        self.assertEqual(release_from_json({"tag_name": "v1.2"}).url, "")  # no exe: the page is opened

    def test_update_swaps_the_files_and_checks_the_download(self):
        import hashlib
        import io
        from unittest import mock
        from checker import updates
        content = b"new program"
        good = updates.Release("v9", "page", "https://example.org/checker.exe", len(content), hashlib.sha256(content).hexdigest())

        def answer(*args, **kwargs):
            response = io.BytesIO(content)
            response.headers = {}
            return response
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "checker.exe"
            exe.write_bytes(b"old program")
            with mock.patch("urllib.request.urlopen", side_effect=answer):
                with self.assertRaises(updates.UpdateError):  # damaged download: nothing changes
                    updates.update(updates.Release("v9", "page", "https://example.org/checker.exe", len(content), "0" * 64), exe)
                self.assertEqual(exe.read_bytes(), b"old program")
                self.assertFalse(updates.new_exe(exe).exists())
                updates.update(good, exe)
            self.assertEqual(exe.read_bytes(), content)
            self.assertEqual(updates.old_exe(exe).read_bytes(), b"old program")
            updates.remove_old(exe)
            self.assertFalse(updates.old_exe(exe).exists())


class WindowTest(unittest.TestCase):
    def test_report_folder_is_not_inside_the_paratext_folder(self):
        from checker.gui import default_report_dir, find_projects
        with tempfile.TemporaryDirectory() as folder:
            paratext = Path(folder) / "Paratext"
            (paratext / "ABC").mkdir(parents=True)
            (paratext / "ABC" / "Settings.xml").write_text("<ScriptureText/>", encoding="utf-8")
            (paratext / "_Backups").mkdir()
            self.assertEqual(list(find_projects(paratext)), ["ABC"])
            self.assertNotIn(paratext.resolve(), default_report_dir(paratext / "ABC", paratext).resolve().parents)
            other = Path(folder) / "copy" / "ABC"
            self.assertEqual(default_report_dir(other, paratext), Path(folder) / "copy" / "ABC_report")

    def test_nothing_selected_at_start(self):
        from tkinter import TclError, Tk
        from checker.gui import CheckerWindow
        try:
            root = Tk()
        except TclError:
            self.skipTest("no display")
        try:
            root.withdraw()
            window = CheckerWindow(root)
            self.assertFalse(any(var.get() for var in window.selected.values()))
            self.assertEqual(str(window.run_button.cget("state")), "disabled")
            window.selected["spelling"].set(True)
            self.assertEqual(str(window.run_button.cget("state")), "normal")
            window.selected["spelling"].set(False)
            self.assertEqual(str(window.run_button.cget("state")), "disabled")
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()


class AccessTest(unittest.TestCase):
    """Key, role and run records of the window (checker/access.py); the site is replaced by a fake post."""

    def setUp(self):
        from datetime import datetime, timezone
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.now = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.temp.cleanup()

    def test_keys_compare_without_case_spaces_dashes(self):
        from checker import access
        self.assertTrue(access.same_key("sck 7k2m 9qxd", "SCK-7K2M-9QXD"))
        self.assertFalse(access.same_key("SCK-1", "SCK-2"))
        self.assertEqual(access.clean_key("  sck  7k2m "), "sck 7k2m")

    def test_role_kept_30_days(self):
        from datetime import timedelta
        from checker import access
        access.save_key("K-1", self.folder)
        self.assertEqual(access.kept_role(access.load_key_state(self.folder), self.now), "user")
        access.save_role("k1", "beta", self.now, self.folder)  # the same key, other spelling
        state = access.load_key_state(self.folder)
        self.assertEqual(access.kept_role(state, self.now + timedelta(days=29)), "beta")
        self.assertEqual(access.kept_role(state, self.now + timedelta(days=31)), "user")
        # A lowered role takes effect at once.
        answer = lambda path, body: (200, {"role": "user"})  # noqa: E731
        self.assertEqual(access.refresh_role("1.0", self.folder, answer, self.now), "user")
        self.assertEqual(access.kept_role(access.load_key_state(self.folder), self.now), "user")
        # No answer: the kept role stays.
        access.save_role("K-1", "admin", self.now, self.folder)
        self.assertIsNone(access.refresh_role("1.0", self.folder, lambda p, b: (0, None), self.now))
        self.assertEqual(access.kept_role(access.load_key_state(self.folder), self.now), "admin")
        # A new key does not keep the role of the old one.
        access.save_key("K-2", self.folder)
        self.assertEqual(access.kept_role(access.load_key_state(self.folder), self.now), "user")
        # An answer for the old key (changed meanwhile) is not kept.
        self.assertFalse(access.save_role("K-1", "admin", self.now, self.folder))

    def test_visible_checks(self):
        from checker import access
        from checker.stages import STAGES
        every = [name for _, names in STAGES for name in names]
        self.assertEqual(access.visible_checks("beta", every), every)
        user = access.visible_checks("user", every)
        self.assertIn("spelling", user)
        self.assertNotIn("footnote-references", user)
        self.assertTrue(access.RELEASED_CHECKS <= set(every))  # no released check was renamed

    def test_records_queue(self):
        from checker import access
        from checker.html_report import CheckResult
        results = [CheckResult("spelling", "", 3, 120), CheckResult("terms", "", skipped="no list")]
        record = access.run_record(results, "1.0.2", 42.46, self.now)
        self.assertEqual(record["checks"], {"spelling": {"errors": 3, "warnings": 120,
                                                         "accepted_errors": 0, "accepted_warnings": 0}})
        self.assertNotIn("project", record)
        self.assertEqual(record["time"], "2026-11-23T12:00:00Z")
        self.assertEqual(record["seconds"], 42.5)
        for _ in range(150):
            access.add_record("K-1", access.run_record(results, "1.0.2", 1, self.now), self.folder)
        sent = []

        def offline(path, body):
            sent.append(len(body["runs"]))
            return 0, None
        self.assertEqual(access.send_queue(self.folder, offline, self.now), 0)
        self.assertEqual(access.queued(self.folder), 150)  # kept without internet

        def bad(path, body):
            sent.append(len(body["runs"]))
            return 400, {"error": "x"}
        sent.clear()
        access.send_queue(self.folder, bad, self.now)
        self.assertEqual(sent, [100, 50])
        sent.clear()
        access.send_queue(self.folder, bad, self.now)
        self.assertEqual(sent, [])  # the same bodies are not sent again
        self.assertEqual(access.queued(self.folder), 150)

        def ok(path, body):
            sent.append(len(body["runs"]))
            return 200, {"saved": len(body["runs"]), "duplicates": 0, "rejected": 0}
        access.add_record("K-1", access.run_record(results, "1.0.2", 1, self.now), self.folder)
        sent.clear()
        # The first 100 got 400 and are unchanged: kept, not sent; the changed second part goes.
        self.assertEqual(access.send_queue(self.folder, ok, self.now), 51)
        self.assertEqual(sent, [51])
        self.assertEqual(access.queued(self.folder), 100)

    def test_record_project_and_changes(self):
        from checker import access
        from checker.html_report import CheckResult
        (self.folder / "Settings.xml").write_text(
            "<ScriptureText><Name>amNASV24</Name><FullName> New  Amharic </FullName>"
            "<Guid>64211ac8a2f1</Guid></ScriptureText>", encoding="utf-8")
        project = access.project_info(self.folder)
        self.assertEqual(project, {"guid": "64211ac8a2f1", "name": "amNASV24", "full_name": "New Amharic"})
        self.assertIsNone(access.project_info(self.folder / "none"))
        result = CheckResult("spelling", "", 3, 10, new=4, fixed=7, accepted=5, new_errors=1, fixed_errors=2,
                             accepted_errors=3)
        record = access.run_record([result], "1.0.3", 1, self.now, project)
        self.assertEqual(record["project"]["name"], "amNASV24")
        self.assertEqual(record["checks"]["spelling"], {
            "errors": 3, "warnings": 10, "new_errors": 1, "new_warnings": 3, "fixed_errors": 2, "fixed_warnings": 5,
            "accepted_errors": 3, "accepted_warnings": 2})

    def test_record_books(self):
        from checker import access
        from checker.cli import book_numbers, book_sizes
        from checker.history import Change, finding_key
        from checker.html_report import CheckResult
        from checker.model import Finding
        project = self.folder / "TST"
        project.mkdir()
        (project / "Settings.xml").write_text(
            "<ScriptureText><Name>TST</Name><Naming PrePart=\"\" PostPart=\"TST.SFM\" BookNameForm=\"41MAT\"/>"
            "</ScriptureText>", encoding="utf-8")
        (project / "41MATTST.SFM").write_text("\\id MAT\n\\c 1\n\\v 1 a\n\\v 2-3 b\n\\c 2\n\\v 1 c\n", encoding="utf-8")
        (project / "42MRKTST.SFM").write_text("\\id MRK\n\\c 1\n\\v 1 a\n", encoding="utf-8")
        self.assertEqual(book_sizes(project), {"MAT": (2, 3), "MRK": (1, 1)})
        self.assertEqual(book_sizes(project, ["mrk"]), {"MRK": (1, 1)})

        def finding(book, severity="error", message="m"):
            return Finding(book, "1:1", severity, "spelling", "x", message, "")
        accepted = {finding_key(finding("MAT", "warning", "ok"))}
        findings = [finding("MAT"), finding("MAT", "warning", "ok"), finding("MRK", "warning")]
        gone = finding_key(finding("MAT", "warning", "old"))
        change = Change(new={finding_key(finding("MAT"))}, fixed=1, gone={gone}, books=frozenset({"MAT"}))
        numbers = book_numbers(findings, accepted, {"spelling": change}, ["spelling", "lists", "quotes"],
                               {"quotes": "not checked"})
        # lists is a check of the whole project, quotes was not checked; MRK was not in the previous run.
        self.assertEqual(numbers, {"spelling": {"MAT": [1, 0, 0, 1, 1, 0, 0, 1], "MRK": [0, 1, 0, 0, None, None, None, None]}})

        result = CheckResult("spelling", "", 1, 1, new=1, fixed=1, accepted=1, new_errors=1, fixed_errors=0,
                             per_book=True, books=numbers["spelling"])
        record = access.run_record([result, CheckResult("lists", "", 0, 2)], "1.0.3", 1, self.now,
                                   sizes=book_sizes(project))
        self.assertEqual(record["checks"]["spelling"]["books"], {"MAT": [1, 0, 0, 1], "MRK": [0, 1, 0, 0]})
        self.assertNotIn("books", record["checks"]["lists"])
        self.assertEqual(record["books"]["MAT"], {"chapters": 2, "verses": 3, "errors": 1, "warnings": 0,
                                                  "accepted_errors": 0, "accepted_warnings": 1, "new_errors": 1,
                                                  "new_warnings": 0, "fixed_errors": 0, "fixed_warnings": 1})
        self.assertEqual(record["books"]["MRK"], {"chapters": 1, "verses": 1, "errors": 0, "warnings": 1,
                                                  "accepted_errors": 0, "accepted_warnings": 0})

    def test_queue_parts_by_size(self):
        from checker import access
        small = {"run": {"id": "a"}}
        big = {"run": {"id": "b", "pad": "x" * access.MAX_BODY_BYTES}}  # larger than a body: alone
        parts = access._parts([small, small, big, small] + [small] * 150)
        self.assertEqual([len(part) for part in parts], [2, 1, 100, 51])
