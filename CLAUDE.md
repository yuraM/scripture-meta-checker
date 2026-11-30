# CLAUDE.md

Guidance for Claude Code (and humans) working in this repository.

## Language rules

- The user communicates in **Russian** — reply in Russian.
- Everything written to the repo is in **English**: code, identifiers, comments,
  docstrings, CLI messages, log output, commit messages, and documentation.
- Ukrainian text appears only as *data* (Scripture text, word lists, test fixtures).
- Reports and check messages use **simple English**: many readers know little English (user decision,
  2026-10-30; no translated reports). Short common words, no jargon such as "unlisted" or "mid-sentence".

## Multilingual design (hard rule)

The checker must work for **any language / Paratext project**, not only Ukrainian (`urk/` is
just the current test project).
- All rules come from the project files (Settings.xml, SpellingStatus.xml, hyphenatedWords.txt)
  or from Unicode properties (categories, script names) — never hard-code letters of a language.
- The only place for language knowledge is `checker/languages.py` (`LanguageProfile`: vowels,
  `no_break_before`, `glides`), selected by Settings.xml `<LanguageIsoCode>` (`uk:::` -> `uk`)
  or `--language CODE`. Unknown language -> `GENERIC`: rules that need it are skipped.
- Ukrainian examples in comments/tests are fine; Ukrainian data in logic is not.
- Second test project: `us/` (English NIV, `en::US:`). Always re-run both projects after a change:
  `main.py` (urk) and `main.py us --checks ...`. Settings differ between
  projects — e.g. `us` writes `SentenceFinalPunctuation` space separated (`. ! ? : —`), has no
  `ValidPunctuation_NonText` (default `DEFAULT_WORD_MEDIAL_PUNCTUATION` = hyphens + apostrophes),
  has only ~1k SpellingStatus entries and a mostly unreviewed hyphenation list (no `*`).
  Never assume a list format from one project only.
- Third test project: `indonesian/` (`id:::`, idFAYH20). Specifics: clitics with
  divine capitals (`kuasa-Mu`, `Anak-Nya`), suffix after a closing quote (`‘apel’mu`),
  `ValidSentenceFinalPunctCapitalization` allows lowercase after `. ! ?` (so `capitalization` = 0),
  `\nd Tuhan\nd*` approved as `TUHAN`, USFM optional breaks `//`.
- Fourth test project: `tir/` (Tigrinya, `ti:::`). Specifics: Ethiopic script has no capitals
  (`capitalization`, `mixed-capitalization`, `name-case` = 0; book names `1ዜና` cannot be told from ordinals by
  case, so `ordinals` uses `\toc1-3`), and references use `፥ ፣ ፤`, `-|‑`, `–` — never `:`, except in link
  attributes (`12|GEN 4:12`), which are USFM and always use `:`.
- Do not add project folder names or language names to the repo (code, comments, this file): user rule, 2026-11-02.
- Measure and test only on the project folders inside this repository folder; do not read the Paratext projects
  folder (`C:/My Paratext 9 Projects`) without the user's permission: user rule, 2026-11-12.
- Report folder of a project: `<project folder>_report` (user decision, 2026-11-02).
- Known limit: words are split by Unicode letter categories, so scripts written without
  spaces (Thai, Chinese, ...) are not segmented into words.

## AI models for this repository

Claude Code models (Claude 5 family), by kind of work:

| Work | Model | Model ID |
|---|---|---|
| Writing and changing code, reviews | Opus 5.5 | `claude-opus-5-5` |
| Reading and analysis: reports, findings, source data, comparing projects | Sonnet 5.5 | `claude-sonnet-5-5` |
| Simple bulk reading: file search, finding where a word occurs | Haiku 5.5 | `claude-haiku-5-5` |

Use Fable 5.1 (`claude-fable-5-1`) only when the user asks for it: it is the most capable and costs more.
The checker itself uses no AI (standard library only).

Work is split into three slash commands (`.claude/commands/`), each with its own model:
`/chat` (Sonnet: questions about reports and data, read only), `/planning` (Opus: questions, measuring on the data,
agreeing a plan; no repo changes), `/do` (Opus: make the agreed changes, tests, re-run the projects).
A mode stays on until the user gives another mode command: a message without a command follows the rules of the
last mode used (user decision, 2026-11-02). Before the first mode command of a session, the normal rules apply.

## Project goal

Build a **validation (checker) script** for the Ukrainian Bible translation stored in `urk/`.

All check rules come from the project's own files: `Settings.xml` (characters,
punctuation, capitalization, abbreviations, numbers) and `SpellingStatus.xml` (word list).
New checks are agreed with the user first — see "Ideas / not implemented".

## Usage

The user runs `main.py` from PyCharm **without arguments**: the settings block at the top of
`main.py` (`PROJECT`, `CHECKS` — comment out unwanted lines, `BOOKS`, `LANGUAGE`, `REPORT_DIR`,
`UNIQUE`, `ERRORS_ONLY`) is turned into CLI arguments. Default: all checks, one report per check in a new run folder `<project>_report/YYYY-MM-DD_HH-MM/`,
a one-line-per-check summary in the console. When adding a check, add it to
`CHECKS` in `main.py` too. Command line arguments, if given, replace the settings block:

```
.venv/Scripts/python.exe main.py                      # settings block of main.py (with any argument, give PROJECT too)
.venv/Scripts/python.exe main.py PROJECT --books GEN MAT      # selected books (codes from \id)
.venv/Scripts/python.exe main.py PROJECT --checks punctuation spelling
.venv/Scripts/python.exe main.py PROJECT --unique     # each distinct problem once: count, one context, all locations ("MAT 27:46, 28:1 (2×); MRK 15:34")
.venv/Scripts/python.exe main.py PROJECT --errors-only --output report.txt
.venv/Scripts/python.exe main.py PROJECT --checks unused --output unused.txt   # list entries absent from text
.venv/Scripts/python.exe main.py PROJECT --checks all --report-dir PROJECT_report  # index.html + html/ + txt/ (one file per check)
.venv/Scripts/python.exe main.py PROJECT --stage 1 2 --report-dir PROJECT_report  # all checks of stages 1 and 2 (also with --checks)
.venv/Scripts/python.exe main.py PROJECT --checks hyphenation --language xx    # force generic (no language profile)
.venv/Scripts/python.exe main.py D:/Projects/OtherProject              # a Paratext project folder anywhere
.venv/Scripts/python.exe -m unittest                  # tests
```

Exit code: `1` if any `error` finding, else `0`.

**Window and exe** (user decision, 2026-11-02): `checker_app.py` opens a tkinter window (`checker/gui.py`): choose a
project (listed from the Paratext projects folder, found in the registry `Settings_Directory` or
`C:/My Paratext 9 Projects`; or Browse), choose books (like the Paratext Books dialog, added 2026-11-03: all books
of the folder at the start; a click on a book selects/clears it; a group button — Old/New Testament, Deuterocanon,
Extra material, groups in `checker/books.py` — selects only its group when all books are selected, adds it otherwise,
clears it when it is already selected; all selected = no `--books`), tick checks, Run (background thread, progress bar), the HTML report opens
in the browser.
Checks are shown by **stage**, titled "Unit N" in the window and reports (user decisions, 2026-11-05 and 2026-11-06; `checker/stages.py`, the order to fix problems: an earlier
stage causes false problems in later ones): 1 Global project checks (all books; renamed from "Project settings and lists" 2026-11-30, user decision), 2 File structure, 3 Characters and
punctuation, 4 Words, 5 References and terms, 6 Review lists. **Unit 1 = the whole project** (user decision 2026-11-17): its checks look at the lists of the project and always read all books, also when books are chosen (`stages.whole_project`, `WHOLE_PROJECT_STAGE`; `cli.run_checks` then fills a second `UsageCounter` with all books, so they are slower only when one of them is ticked); Units 2-6 report only the chosen books. Measured on one book before: 127k findings, none in that book (`unused` 106k, `terms` "found nowhere" 19.7k, `term-lists` verses of other books). So `hyphenation-list` (the rules of the list itself) was split from `hyphenation` (words of the text), "rendering found nowhere" moved from `terms` to `term-renderings`, and `unused` moved from Unit 6 to Unit 1. `history.compare` does not filter Unit 1 findings by book. **Groups inside a unit** (user decision 2026-11-12, `stages.GROUPS`: unit, title, checks in the order to fix them; the checks are also in `STAGES`): in the window a group is a folded list inside its unit, at the place of its first check, its checks numbered `1.` `2.`; `index.html` has a heading `Poetry: fix in this order` and the numbers. Planned groups (2026-11-12, from the guide *Translation Checks for Technical Managers*; each measured before it is added; messages only say what to change, the text is never changed): Unit 3 (done: digit systems, apostrophes, fractions, a number in digits at a sentence start; dropped: a quote closed at a paragraph end and opened again in the next one, 20-456 per project, nearly all dialogue), Unit 5 (done: `\x` to its own verse, `Jude 1:3` / `Jude 3`) and Unit 1 (done: renderings of more than 5 words), plus references in `\r \sr \mr \ior \rq`, line ends of lists and footnote quotes. Not taken from the guide: word break characters (scripts without spaces are not split into words), numbers in words (needs words of a language), pronouns as renderings (the same), the marker checklist against a model project (a second project), Mark Likely References (tried 2026-10-31), `\+nd` outside notes (a search aid of the guide, not an error: `\+nd` inside `\wj` is correct; `\+nd` with no outer marker is already a `usfm` warning), divided quotes, three `\q2` in a row, list lead-ins (style), Unit 6 "Poetry" (done, in this order): digits, missing full stop at a line end, two sentences in a long line, very long line, verse number inside a line, no `\b` at a chapter end. Tried and dropped (2026-11-12): lead-in punctuation before poetry (the rare endings were right: `…зробив це,` goes on in the poem) and `\q2` after a full stop (700-1100 per project: normal parallelism). Units stand as 6 columns in one row with All/None each (user decision 2026-11-12: the folded-units
layout was tried and rejected, more checks will come). Checks that belong together are a **folded group** at the place
of their first check (`gui._Fold`): `▸ Poetry (1/2)`, a click opens it, the box on the right selects or clears all its
checks and shows a dash when only some are selected. Groups now (2026-11-12, user: "put into categories all that can be"):
Unit 1 Wordlist and inventories, Biblical terms lists, Unused list entries; Unit 2 Markers and titles, Verse text, Invisible characters;
Unit 3 Characters, Punctuation, Quotes and brackets, Numbers and spaces; Unit 4 Spelling and word breaks,
Capital letters, Repeated words (`repeated-words`, `repeated-text`: moved from Unit 2 > Verse text 2026-11-20, user request); Unit 5 References, Footnotes, Parallel passages; Unit 6 Names, Word pairs, Divine name and styles,
Poetry and lists. A check without a partner is a group of one (user wish 2026-11-13: single check boxes looked out of place): Ordinal numbers, Biblical terms, Unused list entries; a group of one has no numbers and no "fix in this order". Colors (user decision 2026-11-30; only beta/admin see unreleased checks): a check not in `access.RELEASED_CHECKS` is red (its tooltip adds "Not released yet."), a group of only such checks red, a group with both kinds dark yellow (`gui.UNRELEASED_COLOR`, `MIXED_COLOR`). Select all / Clear all (under
the units, above Run; user wish); the progress bar is in the Run row, so the window is about 800 px high with a
project (user wish: fit small screens). Nothing is
selected when the window opens and Run is disabled until a check is ticked; the choice stays while the window is open
(not saved). Reports always list checks in stage order; `index.html` has a heading per stage and, when stage 1-2 has
errors and later stages were checked, a line "Fix them first". Measured on 9 projects to place the checks:
`lists` -> `spelling` (W/R contradictions), `spelling` -> `hyphenation` (3.6k missing words are also unapproved),
`spelling` -> `variants`/`parallel-changes`. Reports of a project inside the Paratext folder go to `Documents/Scripture checker reports/
<project>_report` (never write into the Paratext folder); other projects keep `<project folder>_report`.
**Version and update notice** (user decision, 2026-11-05): `checker/version.py` `VERSION` is shown in the window title; at start the window asks the GitHub API in the background for the latest release (`checker/updates.py`, public data only, 5 s timeout, any error = no notice) and, if its tag is newer, shows "A new version is ready" with a button. Nothing is downloaded by itself. **Update** (exe only, user decision 2026-11-12): downloads `checker.exe` of the release next to the exe as `checker.exe.new`, checks size and sha256 (GitHub asset `digest`), renames the running exe to `checker.old.exe` (Windows allows renaming a running exe, not overwriting it), puts the new file in its place, starts it and closes; the next start deletes `checker.old.exe`. Any error (no rights to write, network, damaged file): the exe is not changed, a message, and the release page opens. Started from Python the button is **Download** (opens the release page). Changes go to `CHANGELOG.md` under "Unreleased" as they are made (user decision, 2026-11-05); release steps: raise `VERSION`, rename "Unreleased" to the version, commit, rebuild the exe, `gh release create v<VERSION> dist/checker.exe --target main` with English notes.
**No AI attribution** (user rule, 2026-11-12): commit messages, pushes, release notes and PR texts never name Claude
or Claude Code — no `Co-Authored-By: Claude …` trailer, no "Generated with Claude Code" line. Commits are only in the
user's name.
`build_exe.bat` builds `dist/checker.exe` with PyInstaller (build-only dependency, approved 2026-11-02; `build/` and
`dist/` are build output).
**Keys, roles and statistics website** (user decisions 2026-11-23; in the program since 2026-11-23, `checker/access.py`):
`scripturechecker.org`, code in a separate private repository `C:\Biblica\scripturechecker-site` (Cloudflare Workers +
D1; its `CLAUDE.md` has all decisions). The contract between the program and the site is its **`API.md`**
(`POST /api/v1/role`, `POST /api/v1/runs`); change it only together with the site. The window does not start without a
key: a dialog asks for it (any non-empty key is accepted; Cancel closes the program; `main.py` needs none and sends
nothing). The key and the kept role are in `%APPDATA%/Scripture checker/key.json`; the menu bar **Key** (user wish 2026-11-23: a
menu as in other programs) shows the end of the key and the role, **Change key...** and a link to the site. Ctrl+V/C/X
work in the text fields with any keyboard layout (`gui.fix_clipboard_keys`: Tk binds them to Latin letters only). At start the kept role is used at once and the site is asked in the
background (5 s timeout, any error = no answer); `beta`/`admin` see all checks and are kept 30 days from the last
answer; `user` (also an unknown key, or no answer for 30 days) sees only `access.RELEASED_CHECKS` (the checks of v1.0.2,
with `hyphenation-list` and `term-renderings` that were parts of `hyphenation` and `terms` then; for each next release
the user says which checks are added). A new answer rebuilds the check list at once (ticks of checks that stay are
kept). After each run of the window a record (uuid, time, version, seconds, the project from Settings.xml: Guid, Name,
FullName, Language, LanguageIsoCode (user decision 2026-11-24; before, no project name was sent), the checked books
with chapters/verses (`cli.book_sizes`) and their sums, and per check ("not checked" left out) errors, warnings and,
split into errors and warnings, new/fixed since the previous run of the report folder (only when compared) and
accepted places; checks of single books also per book (`cli.book_numbers`, `CheckResult.books`)) goes to
`runs_queue.json` and the queue is sent in the background (also at start), at most 100 records and about 1 MB per
request, per key; `200` = forgotten, `400` = kept but the same body is not sent again, no answer/`429`/`5xx` = kept.
**Comparison key** (`history.stable_key`): check, book, place, severity, message, but without the line number of a
list file ("line 10002") and without whole-text counts in the message ("(1368 of 1396)", "(7441×)"): they change
when other places change (found 2026-11-24: lists +7675 -7676, name-case +241 -241 with one real change).

## Repository layout

```
wordlist/
├── CLAUDE.md            # this file — rules and project context
├── CHANGELOG.md         # What's new / Fixed per release; "Unreleased" = not released yet
├── main.py              # entry point -> checker.cli.main
├── checker_app.py       # window entry point -> checker.gui.main (also of checker.exe)
├── build_exe.bat        # PyInstaller build of dist/checker.exe
├── checker/
│   ├── settings.py      # Settings.xml -> ProjectSettings
│   ├── spelling.py      # SpellingStatus.xml -> SpellingList
│   ├── hyphenation.py   # hyphenatedWords.txt -> HyphenationList + hyphenation rules
│   ├── languages.py     # LanguageProfile per ISO code — the ONLY language-specific data
│   ├── usfm.py          # *.SFM -> text Segments (markers stripped, refs as anchors)
│   ├── books.py         # Paratext book numbers; book code from a file name (Settings.xml Naming)
│   ├── tokens.py        # word runs / punctuation runs / joined words / graphemes
│   ├── model.py         # Finding, Analysis, CheckContext, ERROR/WARNING
│   ├── stages.py        # STAGES: the checks in the order to fix their problems (window, reports, --stage)
│   ├── checks.py        # the checks; registries CHECKS / BOOK_CHECKS / SOURCE_CHECKS / PROJECT_CHECKS
│   ├── quotes.py        # quotation mark check (book level)
│   ├── pairs.py         # matched pairs ( ) [ ] check (book level)
│   ├── references.py    # reads Scripture references with the marks from Settings.xml
│   ├── parallels.py     # ParallelPassageStatus.xml: parallel-changes, parallel-differences
│   ├── terms.py         # Biblical Terms (terms list + TermRenderings.xml): terms, term-lists
│   ├── versification.py # .vrs mappings: Original verse numbers -> English (eng.vrs + custom.vrs of the project)
│   ├── eng.vrs          # Paratext English versification (data; Paratext keeps it inside the program)
│   ├── lxx/vul/rsc/rso.vrs # the other standard versifications (report links convert verses to English)
│   ├── eng.vrs.LICENSE  # MIT license of eng.vrs (UBS ICAP)
│   ├── structure.py     # USFM structure: markers, notes, chapter/verse numbers (raw file)
│   ├── places.py        # names of Paratext windows/menus used in report texts
│   ├── approvals.py     # approvals check: approved list entries that look wrong
│   ├── footnotes.py     # footnotes check: notes built differently from similar ones (raw \f … \f*)
│   ├── forms.py         # the rare form of the project: apostrophes, digits, fractions, dashes, ellipses, headings, callers
│   ├── verses.py        # repeated-text, verse-lengths, glossary-words, figures
│   ├── verse_lengths.txt # letters per verse of an English base translation (Original numbers); numbers only
│   ├── verse_numbers.py # numbers-in-verse, numbers-in-notes, us-measures: numbers compared with a base translation
│   ├── verse_numbers.txt # numbers per verse (text, notes, US/metric pairs) of an English base translation; numbers only
│   ├── phrases.py       # phrase-variants: a rare word form next to a word it nearly always stands with
│   ├── poetry.py        # the Unit 6 group Poetry: numbers, line ends, two sentences, long lines, verses, chapters
│   ├── divine_name.py   # divine-name check: the divine name without \nd in verses of nd_verses.txt
│   ├── nd_verses.txt    # verses (Original numbers) where a base translation has LORD in \nd; numbers only
│   ├── typesetting.py   # quote-spaces, digit-hyphens, marker-spaces, footnote-spaces, outline-references, chapter-end-headings (raw files)
│   ├── spaces.py        # special-spaces check: U+202F, \fv … \fv*, abbreviations with ~ (raw file)
│   ├── html_report.py   # HTML report: index.html + one page per check (static, inline CSS/JS)
│   ├── gui.py           # tkinter window: choose project and checks, run, open the report
│   ├── version.py       # VERSION (window title, compared with the newest GitHub release)
│   ├── updates.py       # is there a newer release on GitHub? (notice in the window; Update button swaps the exe)
│   ├── access.py        # key, role (user/beta/admin) and run records for scripturechecker.org (API.md of the site)
│   ├── paratext_link.py # report links (scripturechecker:...) -> Paratext shows the verse; URL protocol registration
│   ├── history.py       # findings.json per run: new / fixed since the last run; accepted.json (Accept links)
│   ├── icon.ico         # window and exe icon (16-256 px, transparent corners), made from `Open Book Icon.png` in the root
│   └── cli.py           # argparse, report writer, summary
├── tests/test_checker.py
├── .venv/               # local virtualenv (Python 3.14), not part of the source
├── .idea/               # PyCharm settings, do not edit
└── urk/                 # Paratext project "ukrNPUv1" — SOURCE DATA, READ-ONLY
    ├── NNBBBukrNPUv1.SFM   # 66 books in USFM (e.g. 01GENukrNPUv1.SFM, 41MATukrNPUv1.SFM)
    ├── Settings.xml        # Paratext project settings
    ├── SpellingStatus.xml  # Paratext spelling list (approved / wrong words)
    └── hyphenatedWords.txt # Publishing Assistant hyphenation list
```

**Never modify files in `urk/`.** The checker only reads them and reports findings.

## Source data facts

### Paratext project (`urk/Settings.xml`)
- Name `ukrNPUv1`, "New Ukrainian Translation ver.1", © 2022 Biblica, Inc.
- Language: Ukrainian (`uk`), encoding UTF-8 (65001), normalization **NFC**.
- Stylesheet `usfm.sty`, versification 4 (English), chapter:verse separator `:`.
- File names: `<2-digit number><3-letter book code>ukrNPUv1.SFM`. Note that numbered
  books shorten the code in the file name (e.g. `091SA` = 1SA, `471CO` = 1CO), so
  read the book code from the `\id` line, not from the file name. Numbering skips 40.

### USFM files (`urk/*.SFM`)
- UTF-8 (may start with a BOM — open with `encoding="utf-8-sig"`), CRLF line endings,
  very long lines.
- First lines: `\id <BOOK> - New Ukrainian Translation ver.1`, `\rem`, `\h`,
  `\toc1-3`, `\mt1`, then an introduction (`\iot`, `\ip`, `\ie`), then chapters.
- Most frequent markers: `\v \c \p \q1 \q2 \b \s1 \s2 \li1-3 \m \d \pm`;
  character markers (paired with `*`): `\nd \add \wj \xt \qs \tl`;
  footnotes: `\f ... \fr \ft \fq \fqa \fl ... \f*`.
- Text uses typographic punctuation: `«»`, en dash `–`, em dash `—`, apostrophe `ʼ` (U+02BC).

### Spelling list (`urk/SpellingStatus.xml`)
- ~53.8k entries: `<Status Word="..." State="R|W">`.
  - `R` = approved (right), `W` = wrong (~59 entries).
  - Optional children: `<SpecificCase>` (required capitalization, e.g. `Аарона`),
    `<Correction>` (suggested replacement for a `W` word).
- `Word` is usually lowercase; some entries contain spaces/punctuation (e.g. `"- аж"`).

### Settings.xml list format (important parsing details)
- Lists are separated by ASCII whitespace only; items may themselves be Unicode spaces
  (U+2009, U+202F, U+2006) or invisible chars (ZWNJ U+200C, ZWJ U+200D) — never `str.split()`.
- `\XXXX` inside an item is an escaped code point (`!\0020–` = `! –`).
- `ValidCharacters` items are grapheme clusters (base + combining marks, e.g. `а́`);
  multi-letter items like `дж` are irrelevant to the character check.
- Punctuation patterns describe the *whole* non-word run between two words; `_` means
  whitespace or the paragraph edge: `»,_–_`, `_«`, `-` (word-medial).
- `ValidPunctuation_NonText` (`- ʼ ZWNJ ZWJ`) = word-medial punctuation; used to join
  words like `Кірʼят-Арбу`. `ʼ` (U+02BC) is a letter in Unicode but punctuation here.
- `NumberThousandsSeparator` is U+202F; `NumberMedialPunctuation` is `/`-separated.

### Hyphenation list (`urk/hyphenatedWords.txt`)
- UTF-8 with BOM, CRLF. "#" comments, header lines `Name = "value"` (`SoftHyphen = "="`,
  `HardHyphen = "-"`, `HyphenatedMarkers = "p m q1 ..."`), then one entry per line.
- Entry = lowercase word with `=` at allowed break points (`хо=ди=ти=муть`); a leading `*`
  means reviewed/locked by hand. ~53.5k entries, 14 without `*` (new, unreviewed), 19 phrases
  with spaces (skipped by checks), some with stress marks (`ада́м`).
- Letters are compared after NFC + dropping leftover combining marks (stress accents);
  NFC first so precomposed letters (`й`, `ї`, `é`) survive.
- Script detection uses only categories Lu/Ll/Lt/Lo: `ʼ` (U+02BC) is Lm "MODIFIER LETTER".
- Vowel rules are skipped for words with mixed scripts or none of the profile's vowels
  (the Ukrainian list also contains English words).

## Implemented checks

| check-id | source | error | warning |
|---|---|---|---|
| `characters` | ValidCharacters / InvalidCharacters | char (or its base) is invalid | not in valid list |
| `punctuation` | ValidPunctuation / InvalidPunctuation | pattern is invalid | pattern not listed |
| `mixed-capitalization` | SpellingStatus.xml + InvalidMixedCapitalization | word in InvalidMixedCapitalization | mixed-case form not approved in SpellingStatus (R entry with this exact key or `SpecificCase`) |
| `capitalization` | SentenceFinalPunctuation, ValidSentenceFinalPunctCapitalization, Abbreviations, InvalidUncapitalizedStyles | — | lowercase after sentence end (unless the sequence is allowed or the previous word is an abbreviation); `\p` starting lowercase |
| `spelling` | SpellingStatus.xml | word has `State="W"` (shows `<Correction>`) | word not in list (with up to 3 approved words one edit away: `(similar approved words: слово)`); case differs from `<SpecificCase>`; capitalized words of `\toc1-3` book names are skipped (named in the report note) |
| `quotes` | Quotes / InnerQuotes / InnerInnerQuotes, ContinueQuotes, Continuer…, ContinueAt, QuoteClosesAllQuoteLevels | new quote opened while the same mark is open (forgot to close); mark of the wrong level; closing mark that closes an outer quote while an inner one is open; closing mark without opening; quote never closed | paragraph that should continue an open quote (ContinueAt) lacks the continuer; any of the error cases inside a note |
| `pairs` | Pairs (`(/) [/] {/}`), UnmatchedPairingCharacters | closing without opening; inner pair not closed before the outer closer; never closed (book-level stack like `quotes`) | the same for characters listed in UnmatchedPairingCharacters |
| `repeated-words` | RepeatableWords / NonRepeatableWords | repeated word listed in NonRepeatableWords | same word twice separated by whitespace only (case-insensitive), not in RepeatableWords |
| `spacing` | NumberThousandsSeparator, HindiUrduNumberGrouping, NumberMedialPunctuation | — | double whitespace; number with ≥5 digits without separator; groups after the separator ≠ 3 digits (HindiUrduNumberGrouping `T`: `1,44,000`, groups of 2 before the last 3); `10 000` with another space than the separator; space after the separator (`1, 44,000`, `45, 000`, `53, 400`; added 2026-11-10: a second part of only 3 digits needs 1-2 digits before it and no note, and no list or range mark (Pd dash, chapter-verse mark, NumberMedialPunctuation, the separator) on either side, because `605, 597, 586` and `119:9–21, 103–105` are lists; measured on 45 projects: 3 findings, all real) |
| `numbers` (opt-in) | text + NumberThousandsSeparator | — | 4-digit number written the rare way of the project: `4000` where ≥10 others and ≥90% have the separator (`4.000`), or the reverse; introductions (`0:…`, years) and numbers joined to letters (`H1234`) are not counted (added 2026-11-05, user decision; measured on 10 projects: 3 findings, one of them a year in a note) |
| `scripts` | Unicode script names | word mixes scripts (`cлово`, `VІ` with Cyrillic `І`) | — |
| `normalization` | NormalizationForm | text run not in NFC/NFD/... | — |
| `paragraph-final` | Valid/InvalidParagraphFinalPunctuationItems, MarkersRequiringSentenceFinalPunctuation | item (`<style>_<punct>` or `<style>` = ends with a word) is invalid | required marker without sentence-final punct; item not listed although the style has listed items (poetry/list styles `q* li* lh lf lim*` excepted); heading `\s#`/`\ms#` ending with a full stop / comma / colon (by Unicode name; `?` `!` allowed) unless listed |
| `usfm` | raw *.SFM + Naming | second `\id` in a file; file name of another book than `\id`; book in two files; closing marker without opening; marker / note not closed (a note started inside a note says so, and whether the first one has no text: `\f + \fr 21:2 \f + \cat dup\cat* \ft …`); chapter out of order or missing; verse out of order or duplicated; `\fr`/`\xo` reference (`14:5–6`, `11:12,13`) does not include the verse the note is in | verse numbers missing (versification may omit verses); last verses of a chapter or last chapters of a book missing by the versification of the project + its custom.vrs (`versification.verse_counts`; only verses and chapters that eng.vrs has too, so Septuagint additions are not reported; Original = not checked, org.vrs is not bundled; added 2026-11-12: repo projects 0 except REV 12:18 of a project that numbers it in 13:1 without a custom.vrs); verse without text (only a note / `\vp`; headings do not count, `\d` does) |
| `book-titles` | `\toc1`, `\toc2`, `\h`, `\mt#` before `\c 1` | book number written with another separator than in the other books whose name starts with a number (`1Kings` vs 16× `1 Kings`; per marker `\h` `\toc1-3`, because `\toc3` is often `1Ki`; all books are counted, also outside `--books`). User rule 2026-11-30: any other separator is an error, with no share or count limit (before: a warning, the rare form ≤10% and the usual ≥5 books, which missed `1ቆሮንቶስ` among 6 `1ይ ሳሙኤል` + 10 `1 ጴጥሮስ`). An ordinal ending is not compared, only the separator after it (`1ይ ሳሙኤል` = with a space). The example named is a book of the same series if possible (`2 ቆሮንቶስ`, 2CO). As many books one way as the other: all are listed. Repo projects: 0-2 | `\toc1` is not all `\mt#` lines joined in file order (`\mt2 Друга книга` + `\mt1 Самуїла`; some projects put `\mt1` first); main title empty; `\toc2` is not `\h` |
| `special-spaces` | raw *.SFM + Quotes, NumberThousandsSeparator, SequenceIndicator (and other reference marks), Abbreviations | `\fv` not written `\fv 13<U+202F>\fv*Text` (narrow no-break space before `\fv*`, nothing after it); U+202F anywhere else except between two quotation marks (markers and notes between them do not count), between digits when it is the thousands separator, in a reference mark before a number; abbreviation listed with `~` (`н.~э.`) written with an ordinary space (or with U+202F: the message gives the `~` form); list of numbers after an abbreviation (`ст.~8, 9`) with a mark that is not in SequenceIndicator (outside `\xt`) | — |
| `lists` (opt-in) | SpellingStatus.xml, Settings.xml, hyphenatedWords.txt | correction of a W word is itself W | SpecificCase with other letters; R entry with a correction; InvalidMixedCapitalization word approved in SpellingStatus; hyphenated word marked W, only for words of the text (entries without letters, such as `-` that Publishing Assistant puts into every list, are skipped); W word that is a word of a book name (`\toc1-3`). User decision 2026-11-25: report only what can be found in Paratext (the Wordlist window shows only words of the text, one line per word in small letters; people do not edit the files), so `Дивіться` W vs `дивіться` R and hyphenated W words not in the text went to `unused`; one project 9 470 -> 2 warnings, the 12 repo projects 5 012 -> 191 |
| `approvals` (opt-in) | Settings.xml, SpellingStatus.xml, hyphenatedWords.txt, ParallelPassageStatus.xml + text counts | — | approved character that is private use / control / not Unicode; approved punctuation with a space before `, . ; : ? !` (by Unicode name) or one mark written twice (`,,`), only if used; rejected paragraph ending used ≥20× and in ≥10% of the paragraphs of its marker (`q2_,` 1742 of 12433); rejected punctuation or character used ≥20×; bare marks in ValidSentenceFinalPunctCapitalization (text with capitals only); no NormalizationForm; R word mixing scripts or with a special character; one line per character marked wrong but in R words; hyphenation entry with `*` breaking a rule; ≥99% of ≥100 parallel passages approved |
| `variants` (opt-in) | text frequencies | — | name (never lowercase in text, ≥5 letters; in scripts without capitals every word) occurring ≤3× one edit (substitution, insertion, transposition) away from one ≥10× more frequent; edits in the last 2 letters are skipped (inflection), without capitals also edits in the first letter (prefixes) |
| `ordinals` | NumberOrdinals, NumberOrdinalType, `\toc1-3` | — | number + affix not in NumberOrdinals (`8-ого`); uppercase affixes (`1Sa`), words of book names (`1ዜና`) and verse parts after a reference (`22:43б`) are skipped |
| `phrase-variants` (opt-in, Unit 6 > Word pairs) | text paragraphs (`UsageCounter.text_words`: no notes, headings, introductions, front/back matter) | — | two words with only spaces between them (no digits) where one word has a form one edit away (endings count) from a fixed pair: the fixed pair ≥10×, the shared word (≥3 letters) stands in it in ≥15% of its places, the rare pair ≤10% of rare + fixed and ≤3× (user decision 2026-11-30: on all repo projects pairs written more often were right, `aos teus` 33×, `उत्तर दिशा` 40×; places per project 19-189 instead of 19-300); changed words ≥4 letters; the most frequent fixed pair is named. Added 2026-11-30 (user decision on the thresholds, measured on one project: 81 pairs, 3 real errors `з їхнім родинами`, `кадять іншими богам`, `для Божому дому`, 2 doubtful; the rest right forms: vocative `Господи Воїнств`, `після його`/`після того`). A looser threshold (197 pairs) found no more errors |
| `name-case` (opt-in) | text frequencies | — | word capitalized mid-sentence in ≤5% of ≥10 occurrences (or lowercase in ≤5%); sentence starts, words after quotes/brackets, headings and all-caps words are not counted |
| `styled-words` (opt-in) | text + `\nd` spans | — | word in `\nd` in ≤5% of ≥10 occurrences, or without `\nd` in ≤5%; notes are not counted |
| `divine-name` (opt-in) | `checker/nd_verses.txt` + text `\nd` spans + versification | — | a word the project puts in `\nd` ≥20× and in ≥80% of its places is without `\nd` (and not written small) in a verse that has fewer `\nd` (also none) than an English base translation has LORD in `\nd` there (the map) |
| `repeated-text` (opt-in, Unit 4 > Repeated words) | verse texts (`UsageCounter.verse_ranges`: `\v 6-7` share a text) + all segments (verses, notes, headings; not front/back matter) + SentenceFinalPunctuation (marks named FULL STOP / EXCLAMATION / QUESTION / DANDA) | — | a verse with the same words (≥5) as the verse before; 3+ words written twice in a row with only spaces and marks that do not end a sentence between them, every place of a paragraph or note (user decision 2026-11-20, from a note `\fq X\ft : X oz. …`: commas count too, so "precept upon precept, precept upon precept" ISA 28:10 and JER 7:4 are listed and left to a person; "My father! My father!" is not). Repo projects: 0-16, in notes 0-4 |
| `verse-lengths` (opt-in, Unit 2 > Verse text) | verse texts + `checker/verse_lengths.txt` (letters per verse of an English base translation, Original numbers, numbers only; made by `local_tools/make_verse_lengths.py <base project>`, bundled into the exe) | — | letters / base letters 3× below or above the project's median ratio (≥200 verses to compare, base verse ≥40 letters, ranges skipped). Repo projects: 0-24 (numbering differences, a paraphrase that shortens genealogies) |
| `glossary-words` (opt-in, Unit 2 > Markers and titles) | raw `\w … \w*` (text or `lemma`) + `\k` of the book GLO | — | no entry with the same word or stem (all but the last 3 letters); "!" when there are no `\w` or no GLO entries (one repo project marks 1059 `\w` and has no GLO) |
| `figures` (opt-in, Unit 2 > Markers and titles) | raw `\fig` (USFM 3 `src=` `ref=` or USFM 2 fields) | — | no file name; `ref` of another chapter or more than 2 verses away; file not in a `figures` folder of the project (only when the folder exists); "!" without `\fig` (no repo project has pictures) |
| `dashes` (opt-in, Unit 3 > Punctuation) | text (not front/back matter) | — | a dash between two spaces that is not the one used in ≥90% of ≥20 such places; a sign used ≥20 times elsewhere (a dialogue dash `―` at line starts) has another role and is not listed |
| `ellipses` (opt-in, Unit 3 > Punctuation) | text (not front/back matter: `OTH` has program strings) | — | `…` / `...` / `. . .` not the usual one (≥90% of ≥20) |
| `heading-case` (opt-in, Unit 4 > Capital letters) | `\s#`/`\ms#` + case statistics | — | per style: headings with ≥2 capitals on words written small everywhere else (Title Case) among Sentence case headings, or the reverse; words after `:` or a dash do not count. Repo projects: 0-2 |
| `all-caps` (opt-in, Unit 4 > Capital letters) | all segments (not front/back matter) | — | a word of ≥2 cased letters typed all in capitals. **Capitals are made only by markers** (`\nd`, `\sc`, `\sls`; user rule 2026-11-12), so titles, headings and inscriptions (`\pc` MENE, MENE, TEKEL) typed in capitals count too. Not counted: words inside those markers, Roman numerals (Latin and the Cyrillic look-alikes І Х), front/back matter. The message gives the form used elsewhere, if any. Repo projects: 0-28 (YHWH / ЙГВГ in notes, `SENHOR`, `TUHAN` without `\nd`, abbreviations such as BC) |
| `marker-capitals` (opt-in, Unit 4 > Capital letters) | paragraph markers in `forms.CAPITAL_FIRST_PARAGRAPHS` (`\pc`: every line of an inscription) and the text of character markers in `forms.CAPITAL_FIRST_SPANS` (`\sig`, the signature of a letter: user decision 2026-11-13, used as `\v 21 \sig Salam dariku…\sig*`), all books, not notes | — | the first word starts with a small letter. Not `\sc` (small capitals may hold an abbreviation written small). Scripts without capitals give nothing. Repo projects: 0-3 (`mene, mene, tekel` in DAN 5:25, the next `\pc` lines of REV 17:5) |
| `book-numbers` (opt-in, Unit 5 > References) | all segments of the checked books (verses, notes, headings, references, front/back matter; not `\h \toc1-3` themselves) + the names after the number of the numbered books in `\h \toc1-3` (`structure.NumberForms`) | a number 1-4 + separator + such a name (`1 Кор.`, `1Cr`, `1~Thessalonians`) written with another separator than the usual one of the text; short names (`\toc3`) and long names (`\h \toc1 \toc2`) each on their own; an ordinal ending (`1ይ ሳሙኤል`) is not a reference and not counted; as many one way as the other: all listed. User rule 2026-11-30: any other separator is an error. Repo projects: 0-3 (`1~Thessalonians` among 168 `1 Chron.`, `2 ዜና` among 47 `1ዜና`) | — |
| `note-callers` (opt-in, Unit 5 > Footnotes) | raw `\f \fe \x \ex` callers | — | per note marker: `+`, `-` or a letter that is not the usual one (≥90% of ≥20); repo projects: 0 |
| `book-name-forms` (opt-in, Unit 5 > References) | `\xt` parts (leading words such as "see" dropped) | — | one book named two ways: the rare name when the usual one is used ≥20× and ≥10× more; forms of one name (`Psalm`/`Psalms`) and front/back matter are skipped. Repo projects: 0-2 (`Luk` among 1345 `Lk`) |
| `untranslated-verses` (opt-in, Unit 2 > Verse text) | verse texts (not front/back matter: tables with English names) | — | ≥50% of ≥20 letters in another script than the project's main one, or ≥70% of ≥5 small-letter words occur only in this verse (names are capitalized). Repo projects: 0-1, both lists of rare words (LEV 11:30 lizards, 2TI 3:3 vices): a safety net |
| `apostrophes` (opt-in, Unit 3 > Characters) | text (not `XXA…`: often another language) | — | a sign between two letters (`' ’ ʼ ʻ`) that is not the one used in ≥90% of ≥20 such places (`ng'ombe` among `ʼ`); measured on the repo projects: 0 (the cases were in extra material) |
| `digit-systems` (opt-in, Unit 3 > Numbers and spaces) | all segments, all books | — | digits of another system than ≥90% of ≥20 numbers (`۲۷` among `27`); numbers with letters of the digits' own script within 30 characters (`Copyright 1985` in a Myanmar text) are skipped; repo projects: 0 |
| `sentence-numbers` (opt-in, Unit 3 > Numbers and spaces) | text paragraphs (`p m pi# q# qm# pc …`; not lists `\li \lim \lf`, tables, headings, notes, front/back matter) + SentenceFinalPunctuation (marks named FULL STOP / EXCLAMATION / QUESTION / DANDA), quotation marks, Abbreviations | — | a number in digits starts a sentence (`…थियो। 430 वर्ष`), the words of a speaker (after an opening quote: `‘3,000 लीटर`) or a paragraph (`\p 21 Ndipo`: a verse number without `\v`?); not after a dash (`— 50 000 верблюдов` is a list in a sentence), not after an abbreviation, not a reference (`3:16`, `\xt`). Added 2026-11-13 (user request); measured on the 10 repo projects: 0-2, 6 in all, all real |
| `numbers-in-verse` (opt-in, Unit 3 > Numbers and spaces) | verse texts + `checker/verse_numbers.txt` (numbers of the text and of the notes of an English base translation per verse, Original numbers, digits and number words read by `local_tools/make_verse_numbers.py <base project>`; numbers only, bundled into the exe) | — | a number in digits in a verse text that the base verse does not have (text or notes): `265` years for 365, `590,300` for 59,300. Not listed: a number the next/previous base verse has more often than the project's verse there (verses divided another way, NEH 7:67-68); in a verse whose base notes give numbers (measures) only numbers ≥100 one digit away from a base number (`2,500` for 25,000), because projects give their own measures (litres). Numbers with a letter before them are skipped, a suffix after them is not (`1,269ን`). "!" with <20 numbers in digits (numbers written with words are not read: tried 2026-11-16 by learning number words from the alignment, mostly noise: hours, measures, `eleven hundred` = `тисяча сто`). Repo projects: 0-6, nearly all real (GEN 5:23, NUM 1:23, 1:29, EXO 6:20, REV 12:6); noise: own measures (JHN 2:6), REV 9:16 (`200 million`) |
| `numbers-in-notes` (opt-in, Unit 3 > Numbers and spaces) | notes + `verse_numbers.txt` | — | a number of a note that the base notes and text of that verse (and the verses next to it) and the project's verse text do not have; only verses where both the project and the base translation have a note with numbers. Not listed: integers below 10, a verse number of the chapter ("also in verse 21"), the same number in another unit (×10^k: 3,400 kg = 3.4 t), one number in two parts (`1 m 80 cm` = 1.8; `1 m 8 cm` where the base has 1.8 = 1.08: listed). Years and the project's own measures are listed on purpose (user decision 2026-11-16: people check each place once; no rounding, so `444,000` for 440,000 is listed). Repo projects: 0-103 (the most in projects that give their own measures: `Shekeli 400 = kilo 4.5`); real: `1 m 8 cm`, `2 m 3 cm`, `3 kg 2 g` for 1.8 / 2.3 / 3.2, `444,000` |
| `us-measures` (opt-in, Unit 3 > Numbers and spaces) | notes + the pairs `about 25 tons or about 23 metric tons` of the base notes (`verse_numbers.txt`) | — | a note of the verse has the US number and not the metric one. Tons always (a US ton is 907 kg, so `4.5 тонн` is wrong); feet, pounds … only when the project gives the metric number in ≥5 notes and the US one in ≤20% (one project gives feet on purpose). "!" when <5 notes match a pair. Repo projects: 0 or 13-17 (three projects mix US and metric tons: `tani 3.75` for 100 talents, `tani 34` for 1,000) |
| `quote-spaces` (opt-in, Unit 3 > Quotes and brackets) | raw files + Quotes / InnerQuotes / InnerInnerQuotes | — | two marks of different levels both opening or both closing (`” ’`, `»“`) with another space between them than ≥90% of ≥20 such places (usually U+202F; markers between do not count); a project that never puts one (none in all places) is left alone. Repo projects: 0-2 (`” ’` with a space, U+2006 in XXA) |
| `digit-hyphens` (opt-in, Unit 3 > Numbers and spaces) | raw files (not `\v \c \vp \fr \xo`, link attributes, front/back matter) | — | hyphen-minus between two digits (`11:1-9`) when ≤10% of the digit-dash-digit places use it and ≥20 use another sign; the message gives the most used sign (`‑` U+2011 or `–`). A project that writes `-` (5 828×) is left alone. Repo projects: 0-2 |
| `marker-spaces` (opt-in, Unit 2 > Markers and titles) | raw files | — | a space before the end of a character marker (`\nd Lord \nd*`, `\+xt 6‑14 \+xt*`): "change 'Lord \nd*' to 'Lord\nd* '"; not `\f* \x* \fe*` and not `\fv*` (special-spaces). Repo projects: 0-6 |
| `note-markers` (opt-in, Unit 2 > Markers and titles) | raw notes `\f \fe \x \ef \ex` | — | a self-closing note marker (`fr ft fq fqa fk fl fw fp xo xk xq xta xop xot xnt`; not `\xt`, `\fv`, `\fdc`, `\xdc`, `\fm`) again while it is still open: `\fq four \fq hundred`, `\ft Atau \ft`, `\fqa X and \fqa Y` ("remove the second one, or should the words between them be '\ft'?"). Only a marker without `+` closes the one before it, so `\ft \+xt …\+xt* \ft` and `\fqa … \+fv 13\+fv*\fqa` are listed, `\fqa … \fv 13\fv* \fqa` is right (user decisions 2026-11-19). Also such a marker closed by hand (`\fqa …\fqa*`; USFM allows it, the user's rule does not): 0 in the repo projects. Also (added 2026-11-19, user request: "unify") `\cat` that is not right after the caller (`\f + \fr 8:5 \cat dup\cat*` -> `\f + \cat dup\cat*\fr 8:5 `; one project 21, another 1, the rest 0) and a second `\fr`/`\xo` in one note (`\fr 8:5 \cat dup\cat*\fr 8:5`: 12 in one project). Repo projects: 0-32, one project 38 |
| `notes-in-spans` (opt-in, Unit 2 > Markers and titles) | raw files | — | a footnote or cross reference inside any open character style of the text (`\wj … \f + …\f* … \wj*`, also `\sig`, `\fm`, nested `\+…`): close the style before the note and open it again after it. Not `\fig \cat \vp \fv \rb`; a paragraph marker ends the open styles. Repo projects: 0-8 (tir 8 in `\wj`, a `\sig`, a `\fm` around a note) |
| `chapter-end-headings` (opt-in, Unit 2 > Markers and titles) | raw files (not front/back matter) | — | `\s#`/`\ms#` (with its `\r \mr \sr \sp`) as the last paragraph before `\c` or the end of the book. Repo projects: 0 (a safety net) |
| `footnote-spaces` (opt-in, Unit 5 > Footnotes) | raw `\f`/`\fe` | — | a space at the end of a note (before `\f*`, also after an empty `\ft`); a space between a word and `\f` when ≥90% of ≥20 notes stand right after the word (not after a marker or `\v N`); a letter right after `\f*` when ≤10% of the notes are followed by a letter (scripts without spaces glue them). Repo projects: 0-4 |
| `outline-references` (opt-in, Unit 5 > References) | raw `\io#` lines + ChapterVerseSeparator | — | `chapter:verse` (with its range) in an outline line outside `\ior … \ior*`. Repo projects: 0-7 (one project marks no outline; a broken `\ ior*` was found) |
| `m-after-heading` (opt-in, Unit 2 > Markers and titles) | raw paragraph markers | — | `\m` right after `\s# \ms# \mr \r \d`: "change '\m' to '\p'" (user decision 2026-11-13, from the user menu). Repo projects: 0-5 (`\s1 The Beatitudes \m He said:`, `\s1 … \m \v 1`) |
| `list-markers` (opt-in, Unit 2 > Markers and titles) | raw paragraph markers | — | `\lh` (the line before a list) with the list before it and none after: "change '\lh' to '\lf'?", `\lf` the other way; `\lh` and `\lf` with no list item between ("did the list lines lose their markers?"); no list next to `\lh`/`\lf`; `\pmo` with `\pm…` before it and none after, `\pmc` the other way. Between `\lh` and its list `\b`, headings and more `\lh` are allowed. Not listed (user decisions 2026-11-17): `\lf` of a list without `\lh` (the English base translation has 13 such lists, GEN 22:23, NUM 3:20, 1CH 1:3: 12-14 per project, all from it), `\pmo` followed by `\p` (the base translation has it in EZR 4:9), lines with an own list marker inside (`\zli1`). A list does not go over `\c` (added 2026-11-17: another project had `\lf` at a chapter start): `\lf` at the start of a chapter, `\lh` at its end. Also (added 2026-11-17, user request from a found `\li1 … \q2 …`): a poetry line `\q#` right after a list line ("change '\q2' to '\li2'?"; one message for a run of such lines, and the line counts as a list line for `\lf`/`\lh`, so tir GEN 10:7 gives 1 finding, not 2), a list line right after a poetry line, a plain paragraph `\p \m \pi#` between two list lines (measured: 1 + 1 in the 10 repo projects; headings, `\lh`, `\lf` inside lists are normal). Repo projects: 0-12 (`\lf` after poetry before a list, JOS 18-19 lists without `\li`, GEN 10:7 `\q2` in a list) |
| `intro-markers` (opt-in, Unit 2 > Markers and titles) | raw files before the first `\c` (notes and character markers skipped; not front/back matter) | — | a paragraph marker that is not an identification, title or introduction marker (`\p` -> "change it to '\ip'", `\q1` -> `\iq1`, `\b` -> `\ib`); a second `\ie`; an introduction (any of `\imt \is \ip \im \iq \ib \ili \iot \io \iex`; `\ie` alone is not one: a project puts only `\ie` in every book) whose last marker is not `\ie` ("add '\ie'", or "move it" when `\ie` stands earlier). Added 2026-11-30 (user request). Repo projects: 0-3 (two `\ie` in a row, PSA with only `\imt`, OBA ending with `\ili1`); text markers in introductions: 0 |
| `duplicate-footnotes` (opt-in, Unit 5 > Footnotes) | raw `\f … \f*` | — | a note with the same text (after `\fr`, spaces joined) as a note ≤7000 characters before it in the file (about a page, the window of the user menu) and no `dup` in its `\cat`: add `\cat dup\cat*` after the caller; typesetting removes the second note when both are on one page and gives its place the caller of the first (user decision 2026-11-13). Repo projects: 0-56; the project that marks `\cat dup` already gives 0. `\cat dup` anywhere in the note counts and `\cat`/`\fr` are not part of the compared text (fixed 2026-11-19: `\fr 83:8 \cat dup\cat*` was not seen, 3 false findings) |
| `footnote-references` (opt-in, Unit 5 > Footnotes, first of the group) | raw `\f \fe \ef \x \ex` (not front/back matter; notes of introductions `0:…` not counted; a note with a note started inside it is left to `usfm`) | — | a note without `\fr` (`\xo` for `\x \ex`) when ≥90% of ≥20 notes of that marker have it: "add '\fr 8:3 ' after the caller" (number from the place, ChapterVerseSeparator; before verse 1 `8:0`); `\fr 8 ` / `\xo 8 ` with the chapter alone: "change it to '\fr 8:0'" (user rule 2026-11-19: `\fr 8` is wrong, `\fr 8:0` is right; measured 0-116 per project, all chapter notes of NIV-based projects such as `\c 8 \p \f + \fr 8 \ft In Hebrew texts …`); a note with no text besides caller, `\fr`/`\xo`, `\cat` (`structure.note_has_text`). Added 2026-11-19 (user request). Repo projects: 0, one 1 (SNG 2:1 `\sp She\f + \ft Or \fqa He\f*`), one 38 (chapter notes `\c 8 \p \f + \ft In Hebrew texts 8:1-4 is numbered …`) |
| `fractions` (opt-in, Unit 3 > Numbers and spaces) | all segments, all books (`BAK` tables) | — | `1/2` when more fractions use `⁄` (U+2044); only first number < second (`587/6` is a year); a project that writes `/` is left alone; repo projects: 1 (`1/10` in BAK among 12 `⁄`) |
| `footnote-quotes` (opt-in, Unit 5 > Footnotes) | raw `\f … \f*` (`\fq`) + verse texts | — | a word of `\fq` is not in the verse, the verses next to it or the verses of its `\fr` range; a word counts as found with another ending (the first letters but the last 3, at least 3) or inside a longer word (Ethiopic prefixes). Repo projects: 0-9 (`\fq` used for added text that is not in the verse, changed verses) |
| `self-references` (opt-in, Unit 5 > References) | `\xt` inside `\x`/`\ex` (`XtReference.note`) | — | the cross reference includes its own verse (footnotes may: \"some manuscripts do not have verse 28\"); repo projects: 0-4 |
| `one-chapter-books` (opt-in, Unit 5 > References) | `\xt` + names of books with only chapter 1 | — | `Jude 1:3` and `Jude 3` in one project: the rare way (≤ half of the usual, ≥3 references) is listed with the other form; repo projects: 0-3, all real |
| `term-renderings` (opt-in, Unit 1 > Biblical terms lists) | TermRenderings.xml (terms of the list) | — | rendering found nowhere in the text of all books (`cлов` with Latin `c`; moved from `terms` 2026-11-17); rendering of more than 5 words (comments and `**` not counted); repo projects: 0-24 long ones |
| `poetry-numbers` (opt-in, Unit 6 > Poetry 1) | text of `\q`, `\q#`, `\qm#`, `\qc` (not `\qr \qa \qd`, not front/back matter or `XXA…`) | — | number written with digits (any script) in a poetry line; references (`40:8`), verse ranges (`7–8`) and `\xt` are skipped (added 2026-11-12, user request; measured on 50 projects: 0 in most, real ones like `40,000` in JDG 5:8, `77 veces`; a project that writes all numbers in digits gets ~30) |
| `poetry-two-sentences` (opt-in, Poetry 3) | the same lines + SentenceFinalPunctuation | — | poetry line longer than 95% of the project's poetry lines (≥100 lines, at least 40 characters) with a sentence end inside (only marks named FULL STOP / EXCLAMATION / QUESTION / DANDA), ≥20 characters on each side; not when a dash or a small letter follows (speaker words: `…Меня? — возвещает`), not after an abbreviation (added 2026-11-12, from a regex of a checking guide; measured on 50 projects: 0-17, a simplified-English project 66) |
| `line-ends` (opt-in, Poetry and lists 2) | poetry lines and list items `\li#`/`\lim#` in file order (`UsageCounter.flow`) + case statistics | — | (renamed from poetry-line-ends 2026-11-12 when lists were added, as the guide says "poetry and lists") line ends with a mark named COMMA / SEMICOLON, the next line (no `\b` between) starts with a capital, and that word is never capitalized mid-sentence and written small ≥3× (a full stop missing?); not listed at all when >10% of ≥20 such line starts have a capital (the project capitalizes lines; `ctx.notes` says so). Measured on the 10 repo projects: 0-7 (divine pronouns `Я`, `Він` are capitalized mid-sentence, so they are not listed) |
| `poetry-long-lines` (opt-in, Poetry 4) | poetry lines | — | longer than 99% of the poetry lines and 2.5× the median; lines that `poetry-two-sentences` lists are left to it. Measured: 0-10 per repo project |
| `poetry-verse-inside` (opt-in, Poetry 5) | poetry lines + verse anchors | — | a verse number after ≥2 letters of a poetry line. Measured: 0-8 (many from the base translation, e.g. NUM 21:15, JDG 5:11) |
| `poetry-chapter-break` (opt-in, Poetry 6) | `UsageCounter.flow` + `Segment.previous_style` | — | poetry goes on into the next chapter with no `\b` before `\c` and no heading (a run-on chapter). Measured: 0-8 (JOB 17, PRO 26 in NIV-based projects: often on purpose, so the message asks) |
| `references` (opt-in) | `\xt`, `\fr`, `\xo`, and since 2026-11-12 `\r`, `\sr`, `\mr`, `\ior`, `\rq` (brackets removed; `XtReference.marker` names the marker in the message; thousands collected in the repo projects, 2 findings) + `\toc1-3` of all books + ChapterVerseSeparator, RangeIndicator, SequenceIndicator, ChapterRangeSeparator, ChapterNumberSeparator, BookSequenceSeparator | `\xt` points to a chapter/verse that does not exist (every part, verses after the sequence mark, range ends, link targets); wrong mark in `\xt`/`\fr`/`\xo`; range that goes backwards | book name not found in any `\toc1-3`; link target book not in the project; text and link show different numbers (`8|JER 22:28`); non-ASCII letter in a link; number with no chapter after the chapter mark (`13፥2፤ 12`: verse or chapter? a person decides) |
| `terms` (opt-in) | terms list (BiblicalTermsListSetting: project folder or Paratext program folder; ProjectBiblicalTerms.xml) + TermRenderings.xml + eng.vrs/custom.vrs | — | clear cases only: none of the renderings of a term is in a verse of the term, while the term is rendered in all other verses (missing in ≤2 verses and ≤5%); only verses of the chosen books. The hidden rest is counted in the report note |
| `term-lists` (opt-in) | the same files | — | verse marked OK without a rendering (Denial) where the rendering is there now, or which is not a verse of the term; rendering guessed by Paratext (only terms of the project list) |
| `footnotes` (opt-in) | raw `\f … \f*` + SentenceFinalPunctuation + verse texts | formula (fixed text before the first marker, numbers as `N`, + that marker: `Букв.: \fqa`) one character or only punctuation away from one used ≥20× and ≥10× more with the same marker (`Outros dizem \fqa` vs 49× `Outros dizem: \fqa`); for a note without a marker only punctuation inside counts; note without an end mark when ≥99% of ≥100 notes have one | `\fq`/`\fqa` swapped or missing in ≤10% of ≥12 notes with the formula; `\fqa` of ≥3 words word for word in the verse where the formula usually has `\fq`; formula with one other word than one used ≥5× and ≥3× more, same first word and marker (only formulas with a marker; a changed word of ≤2 letters = unit, skipped) |
| `unused` (opt-in, Unit 1) | all of the above lists + hyphenatedWords.txt | — | list entry occurs 0 times in the text of all books; a capitalized Wordlist entry next to a small-letter entry of another state (`Дивіться` W, `дивіться` R: the Wordlist window does not show it; 0-11 per repo project) |
| `parallel-changes` (opt-in) | ParallelPassageStatus.xml | — | words of an approved verse are different now (`'a' was changed to 'b'`); verse changed very much |
| `parallel-differences` (opt-in) | ParallelPassageStatus.xml | — | two verses (or verse ranges) of one parallel group, from different books, differ in 1–3 words |
| `hyphenation` (opt-in, Unit 4) | words of the checked text + hyphenatedWords.txt | — | long word in text without break points; text word missing from the list |
| `hyphenation-list` (opt-in, Unit 1; split from `hyphenation` 2026-11-17) | hyphenatedWords.txt (+ language profile) | generic: word mixes scripts (`cлово` with Latin `c`); single letter at line edge; break before word-medial punctuation (`ʼ`, from ValidPunctuation_NonText). Profile only: part without vowel; break before `no_break_before` (`ь`); glide torn from its vowel before a consonant (`сла=йди`), not when a root starting with the glide follows a prefix (`glide_prefixes`, `glide_roots`: `ви=йти`, `при=йми`; Ukrainian spelling rules 2019 § 63 points 4-5; user decision 2026-11-25: 176 of 179 findings were such roots). Only entries of words of the text (2026-11-25); the others are in `unused` with their problem | suffix inconsistency; entry without `*` |

Hyphenation consistency (`inconsistent_affixes`): entries are grouped by their first 6 letters
(prefix) and, separately, by their last 6 letters (suffix); inside that part the break pattern
used by ≤20% of the group (majority ≥3 words) is reported with the majority form, e.g.
`авто=рите=том` vs 8× `ав=то=ри`, `спо=куша=тимуть` vs 227× `ти=муть`. For prefixes the
last position is ignored (a break there depends on the next letters: `свя=ще=ник` / `свя=щен=на`). "No break
points" = a part between hard hyphens has ≥7 letters and ≥3 vowels, and the word occurs in text.
Tunables are constants at the top of `checker/hyphenation.py`.

`quotes` is a book-level check (`BOOK_CHECKS`, `checker/quotes.py`): it gets all segments of a
book in order, because a quote may span paragraphs and chapters. Design:
- One stack of open marks for the scripture flow of a book; headings, titles, intro (`i*`)
  and notes are checked one segment at a time.
- Level of depth d = Quotes, InnerQuotes, InnerInnerQuotes, then the last two alternate.
- Opening mark equal to the open top mark (`«…«`) = "forgot to close": reported once and the
  top is replaced, so one missing mark does not cascade. Closing mark matching a deeper level
  pops to it (one error).
- A mark between two letters is an apostrophe, not a quote (`Don’t`). If one mark both opens
  and closes, direction is decided by surrounding spaces.
- Continuers (`ContinueQuotes=Yes`, e.g. English `“ ‘` at a new paragraph) are accepted at any
  paragraph start, also after `(`; ContinueAt (`p`, `b/m` = previous/current style, via
  `Segment.previous_style`) only says where a missing continuer is reported — once per open quote.
  If only some levels are repeated and the last mark can open the next level, it is an opener.
- Notes quote fragments of the text (`Or “I have been given … to`): no level check, all findings
  are warnings marked "(in a footnote)".

`unused`, `hyphenation`, `hyphenation-list`, `lists`, `approvals`, `variants`, `phrase-variants`, `name-case`, `styled-words`, `divine-name`, `numbers`, `footnotes`, `references`, `untranslated-verses`, `repeated-text`, `verse-lengths`, `glossary-words`, `figures`, `dashes`, `ellipses`,
`heading-case`, `all-caps`, `marker-capitals`, `note-callers`, `book-name-forms`, `book-numbers`, `apostrophes`, `digit-systems`, `fractions`, `sentence-numbers`, `numbers-in-verse`, `numbers-in-notes`, `us-measures`, `quote-spaces`, `digit-hyphens`, `marker-spaces`, `note-markers`, `notes-in-spans`, `chapter-end-headings`, `footnote-spaces`, `outline-references`, `m-after-heading`, `list-markers`, `intro-markers`, `duplicate-footnotes`, `footnote-references`, `self-references`, `one-chapter-books`, `term-renderings`,
`poetry-numbers`, `line-ends`, `poetry-two-sentences`, `poetry-long-lines`, `poetry-verse-inside`,
`poetry-chapter-break`, `parallel-changes`,
`parallel-differences`, `terms` and `term-lists` are project-level checks (`PROJECT_CHECKS`): they run once after
all books, using `UsageCounter`. They are not in the default run (`unused` ≈22k findings,
mostly SpellingStatus `R` words and hyphenation entries) and must be requested with
`--checks unused hyphenation` or `--checks all`. Its findings have no verse: the
location is `<window> <status>` (e.g. `Characters inventory (marked correct)`, `Wordlist (right, R)`).
With `--books` the checks of Unit 1 (`unused` too) still count all books; the others only those books. Skipped text (`\rem`, `\id`, `\fr`, ...) is not counted;
multi-grapheme ValidCharacters items (`дж`) are ignored.

Design decisions:
- Separators between two digits (`6,8`, `1⁄16`, `12:5`) are skipped by `punctuation`
  (from NumberDecimalPoint / NumberMedialPunctuation / NumberThousandsSeparator / ChapterVerseSeparator).
- A mark of Reference Format (RangeIndicator, ChapterRangeSeparator, ...) is not punctuation **in a reference** only
  (added 2026-11-05, user request: a project rejects `–` as punctuation but uses it for verse ranges): after
  `chapter:verse` (`5:1‒3`, `5:1, 7‒9`, `12:31б‒13:2`) or after a book name of `\toc1-3` and a number (`Пар. 22‒26; 28‒29`,
  `Psalms 1–41`). Elsewhere (`слово‒слово`, `10‒12 лет`) the punctuation lists decide. Measured on 40 projects: e.g.
  541 -> 86 and 1174 -> 17 warnings; what stays is mostly `гл. 1‒9`, `vv. 28‑29` (no chapter, no book name).
- USFM attributes (`\xt 8-му|GEN 2:8\xt*`) are removed before checking (`usfm.remove_attributes`), also named
  attributes after any marker (`\periph Title|id="title"`, `\w Bible|lemma="b"`, `\zrule |cat="x"`; values may hold
  `\`) and milestones (`\qt-s |sid="q1"\*`, `\ts\*`). For `references` a `link-href="GEN 2:9"` is kept as `|GEN 2:9`.
  The title after `\periph` is a name for the software, not printed text: not checked.
- Not checked as text: `\id`, `\rem`, `\c`/`\v` numbers, note callers, `\fr`, `\xo`, `\fv`, `\fig`,
  `\cat ...\cat*` (USFM 3 category, e.g. `dup`).
- Words containing digits (`1Sa`, `2Ki`) are skipped by `spelling` and `mixed-capitalization`.
- `spelling` skips words of book names (added 2026-11-03): `ctx.book_title_words` = capitalized words of all
  `\toc1-3` (`structure.book_name_words(names_only=True)`; `Roma`, not `di`; scripts without capitals: every word;
  `~` is a space). The project sets them itself; a W mark on one is reported once by `lists`. The skipped words are
  named in `ctx.notes["spelling"]`.
- `spelling` leaves a word that `mixed-capitalization` reports to that check when both run (`ctx.checks`, added
  2026-11-05, user decision): 80% of the mixed-capitalization findings were the same word in the same verse in
  spelling. A W word stays a spelling error (it has a correction). The count is named in `ctx.notes["spelling"]`.
- `special-spaces` (`checker/spaces.py`, `SOURCE_CHECKS`, added 2026-11-03) works on the raw file, because `\fv` and
  the markers between two quotes are needed. The `\fv` form comes from the updated typesetting documentation (user
  decision). All findings are errors. `\id`/`\rem` lines are skipped; lists inside `\xt` are left to `references`.
- Messages put what was found in single quotes (`'слово'`, renderings `'a' || 'b'`): the HTML report shows each
  quoted part as a chip (dark background, copied on click) and marks `Problem.item` (= `Finding.item`) in the
  text. Invisible spaces (no-break, narrow, zero width) are highlighted, with their code point as a tooltip.
  `CONTEXT_WIDTH` (`checker/model.py`) = 50 characters on each side.
- `//` (USFM optional line break) is removed before parsing; ` // ` leaves one space. Removed text (`\fv 6\fv*`, `\fig`)
  does not join the spaces around it, so `spacing` reports only double spaces that are really in the file.
- Quote marks listed in `Pairs` (`“/”`) are left to the `quotes` check: `pairs` knows no continuers or apostrophes.
- A note in a heading (`\s1`, `\sp`) may name the next verse in `\fr`: the heading stands before that verse.
- A reference mark made of letters (a word in SequenceIndicator or ChapterNumberSeparator) is not a book name.
- Regexes that match letters use `tokens.LETTER` (letters + combining marks), not `[^\W\d_]`: Python's `\w` has no
  marks, so a book name with a vowel sign (`यशा` ends with U+093E) was cut and not found.
- An all-caps `SpecificCase` (`TUHAN`) also accepts the word in any case whose uppercase matches
  (small-caps styles like `\nd` render it in capitals; markers are stripped from segments).
- Quote mark between letters = apostrophe, unless it is the closer of the open top quote
  (Indonesian `‘apel’mu`): then it closes the quote.
- Unreviewed hyphenation entries are listed one by one only up to `MAX_LISTED_UNREVIEWED` (100);
  above that one summary line is reported.
- Footnotes/cross references are separate segments, reported after their paragraph.
- `SpecificCase` is only the approved spelling form (often just a sentence-initial
  capital, e.g. `Невдовзі`), so a case mismatch is a warning, not an error.
- Spelling lookup: exact word first, then lowercase. Words with digits are skipped.
- The list has 12 capitalized keys, all `W`; 6 of them contradict an approved lowercase key
  (`Дивіться` W vs `дивіться` R, also `Лицеміри`, `Населені`, `Вифлеєма`, `Істино`, `Воаза`).
  Their corrections look wrong too (`Дивіться` -> `дивиться`). Such a hit is a **warning**
  "the spelling list disagrees with itself", not an error (user decision, 2026-10-29).
- Mixed case = uppercase letter after the first character and the word is not all caps.
- `ValidMixedCapitalization` in Settings.xml is **ignored** (user decision, 2026-10-29):
  it is outdated (e.g. still has `Ейн-Мішпату` while the text has `Ен-Мішпату`), and all
  mixed-case words in the text are approved in SpellingStatus.xml. Not reported by `unused` either.

Notes on the checks added 2026-10-29 (all eight proposed ideas were accepted):
- `Segment.spans` holds character style spans `(start, end, marker)`; `styles_at(offset)`.
- `UsageCounter.add(analysis, ctx)` also collects case and `\nd` statistics (needs ctx);
  `add_source(book, content, ctx)` indexes every book (verses, `\toc1-3` names, `\xt`), also books outside
  `--books`, so references into them resolve; `\xt` references are collected only for checked books.
- `references` (`checker/references.py`): all marks come from `ProjectSettings.reference_format`; a setting may
  list choices with `|` and they keep their spaces (`, |,`, `–|—| and `). A wrong mark is reported but the reference
  is still read: a dash (Unicode category Pd) as a range, anything else as a list. Any colon or full stop between
  numbers (by Unicode name) counts as a wrong chapter-verse mark, unless the project uses it as another mark of
  Reference Format (added 2026-11-19: a project with `,` between chapter and verse and `.` as SequenceIndicator,
  `Luka 6,37–38.41–42`, had 65 false errors). After a mark between references, a number followed by a word and a
  number is the number of a book name before a whole chapter (`16,4; 4 Mojzes 11`, `; 2~Пар. 26‒32`), not a verse
  without a chapter. `spacing` does not check the digit groups of a number in a reference when the thousands
  separator is also a mark of Reference Format (`18,12–14.19–24` with `.` for thousands too). `usfm` uses the same reader for `\fr`/`\xo`.
  A part without a book name keeps the previous book (start: the current book, but nothing in front/back matter and
  notes books `PERIPHERAL_BOOKS`: their introductions cite many books without names); after an unknown name it is
  skipped. Leading words are dropped one by one until the rest is a book name (`див. Мт.`, `см. также Пс.`,
  `lihat Ibrani`; `Євр.` and `См. Исх.` are book names and also in Abbreviations); only Abbreviations words = no
  name. `~` (USFM no-break space) is U+00A0 in references, in the reference marks of Settings.xml (`;~`, `~и~`)
  and in `\toc` names (`1~Цар.`) — added 2026-11-03 for a project with `~` there. A name stays over whole chapters
  (`Быт. 37; 39; 41:37`, `Нав. 2; 6:22`): warning (question) "whole chapters, or is ':' missing?", because the same
  form is a typo elsewhere (`Mwa 19; 22; 32:25` = 19:22) and the settings cannot tell them apart. A link attribute (`8-му|GEN 2:8`) is used instead of the text for the target, and always uses `:`.
  Verse 0 (psalm title, introduction) is valid. Parts without `chapter:verse` (`9—9`, `30-й вірш`) are skipped.
- `approvals` (`checker/approvals.py`, added 2026-11-02): signs that lists were approved without looking. The files have no dates or users (`<History>` is empty), so only entries that are wrong by themselves are reported. Punctuation counts skip separators between two digits (`12:5`), like `punctuation`.
- `name-case` / `styled-words` mostly list deliberate distinctions (divine pronouns `Той`, pagan `бог`,
  NT `Господь` without `\nd`, Indonesian `Engkau`/`engkau`), so they are review lists, opt-in.
- The book of a file is its **first** `\id`, as in Paratext (added 2026-11-03: a draft file had `\id XXB … \id LUK …` on one
  line and replaced the real book in the reference index). The file name is read with Settings.xml `Naming` /
  `FileNamePrePart`, `FileNamePostPart`, `FileNameBookNameForm` (`41MAT`, `MAT`, `41`; `checker/books.py`, numbers
  `01`-`39`, `41`-`99`, then `A0` = FRT); an unknown form or a name that does not fit = no comparison.
- `usfm` (`checker/structure.py`, `SOURCE_CHECKS`) gets the raw file content. Any marker closed
  somewhere in the file (`\litl*`) counts as a character marker, so unknown USFM 3 markers work.
  Inside notes a new character marker closes the previous one (`\fr … \ft … \fq`). Peripheral
  books (`FRT BAK INT XXA…`) have no chapter/verse numbering check. Verse parts `5a 5b` and ranges `6-7` are allowed.
- `paragraph-final`: closing quotes and pair closers are skipped before taking the last character.
  `us` lists `q2_,` as invalid → ~1.7k errors there; that is the project setting, not a bug.
- `NumberMedialPunctuation` is a **character set** (`-/–—:‑⁄`), not a `/`-separated list. SequenceIndicator marks
  are added to it, so `3፥35፣36` is not a `punctuation` finding.
- Space before `, . ; :` is already reported by `punctuation` (`_,` is an unknown pattern).
- `NumberSpacing` (`bothRequired`) is not used: its meaning is unclear.

Notes on `terms` / `term-lists` (`checker/terms.py`, added 2026-11-03):
- Which list (`terms._find_list`): the one chosen in Settings.xml `BiblicalTermsListSetting` — in the project folder,
  or for `Major::BiblicalTerms.xml` / `All::AllBiblicalTerms.xml` in the Paratext program folder (registry
  `Paratext9_Full_Release_AppPath`, else `C:/Program Files/Paratext 9`, `Terms/Lists/`); else `ProjectBiblicalTerms.xml`
  of the project folder (in most projects only a few own terms). The report note names the list used. Without
  TermRenderings.xml or a list: "not checked". So in the exe the Major list needs Paratext on that computer.
- Verse numbers (`checker/versification.py`, added 2026-11-03): program lists have no `<Versification>` and count
  verses as Original; a project list says it (`English-…`, `Original-…`). Original -> English uses `checker/eng.vrs`
  (Paratext's English versification; the same file is published by UBS ICAP, github.com/ubsicap/versification_json,
  MIT, license in `checker/eng.vrs.LICENSE`, also bundled; kept in the package because Paratext has it inside the
  program, bundled into the exe by build_exe.bat) plus the project's `custom.vrs`, whose lines replace eng.vrs lines
  about the same verse on either side. Other pairs of versifications: "not checked". Denials are in the project
  numbering (measured: hindi 40 vs 4, ptm 110 vs 4). Verse 1 is searched together with the `\d` title (verse 0):
  in Hebrew a title is often part of verse 1 and eng.vrs does not always move it (PSA 90:1).
  Verse = `BBBCCCVVV` + 2 (project list) or 5 (program list) digits.
- More than `MAX_LISTED_GUESSES` (100) guessed renderings: one line (one project had 732).
- A rendering is the start of a word (Paratext 9.5; old `*` at the end were removed by the team in 2026); `*` = any
  letters, `**` = any words, `(…)` = comment; words of a phrase may be joined by any non-letter (`Наамана-сирійця`).
- Measured on the first project (user decision 2026-11-03: list clear cases only, say what is hidden): 168 604
  term verses, 4 273 without a rendering. Listed: 220 (term rendered in all other verses, missing in ≤2 and ≤5%:
  `осуду` vs `суд`, `проголошував` vs `голошув`, `звичайною` vs the typo `вичайн`). Hidden and counted in
  `ctx.notes` (shown under the counts): 4 053 verses of 663 terms — common words translated in many ways
  (`עוֹלָם` 202, `πιστεύω` 106). All 851 names (PN / domain 9.7) were rendered everywhere.
- TermRenderings.xml also keeps terms of other lists (24k entries vs 8.9k terms, 291 guesses): only terms of the
  project list are checked, as Paratext shows only those.
- `ctx.notes` (check -> text) is a general way to say what a check did not list; txt and HTML show it.
- **"!" instead of 0** (user decision 2026-11-12): a check with nothing to check with is not run and is marked
  "not checked" with the reason (`ctx.skipped`). `cli.missing_sources` decides before the run: empty Wordlist
  (spelling, mixed-capitalization), no hyphenatedWords.txt (hyphenation), both (lists), nothing marked in the
  Characters / Punctuation inventory, no quotation marks, no Pairs, empty Ordinal list, no NormalizationForm. Some
  checks decide themselves: terms files, ParallelPassageStatus.xml, divine-name (no word nearly always in `
d`),
  poetry-two-sentences / poetry-long-lines (fewer than 100 poetry lines). index.html shows a red `!` and the first
  sentence of the reason (the whole reason as a tooltip), the console `!  not checked: …`, the txt the reason.

Notes on `divine-name` (`checker/divine_name.py`, added 2026-11-05, user request: keep the map in the program so no
base project is needed):
- `nd_verses.txt` = 5 861 verses (784 chapter lines `GEN 3:1,8*2,9`; `*2` = two `\nd` in the verse; 6 842 `\nd` in
  all) where an English base translation has `\nd` (scripture text and psalm titles `\d`, which are verse 0 there and
  verse 1 in Original; no notes, no headings; a verse range counts in its first verse), made once from that project;
  it holds verse numbers and counts only, no text. `/1` = the verse also has one "Lord" without `\nd` (Adonai, 49
  verses: `EXO 4:10/1` "said to the LORD, Pardon your servant, Lord"): that many `\nd` may be missing, because a
  translation may write both with one word (`Ya Tuhan`, `Señor Todopoderoso`). Measured: all 12 findings in such verses
  were noise; none of the real ones were lost.
  Numbers are **Original** (the base translation's versification + its custom.vrs: `NEH 7:68`, `ISA 64:1` are numbered
  differently there). Bundled into the exe by build_exe.bat.
- A project verse goes to Original with `versification.project_to_original` (its versification + its custom.vrs, whose
  lines replace the standard lines about the same verse; `ctx.to_original`, set in `cli.run_checks`). A daughter
  project (`<TranslationInfo>Daughter:<parent>:…`) has no `<Versification>`: like Paratext, `settings.project_versification`
  takes the parent's from the projects folder (found 2026-11-05: a daughter of a Russian-numbered project was read as
  English, psalm verses were one off, 5 false findings); parent not on the computer = English; another value =
  "not checked". Not English: going
  English -> Original -> English is not exact (eng.vrs `PSA 13:0-5 = PSA 13:1-6` turns 13:6 into 13:5). custom.vrs
  matters: one project says Original in Settings.xml but numbers like English through custom.vrs (2 false findings
  without it). `to_english` (report links) still has no custom.vrs: a link knows only the project name.
- The plain comparison "map has `\nd`, project verse has none" is mostly noise: the base translation writes "the LORD"
  where others write "he" (45 of 45 in one project, >1000 in a paraphrase). So only a word the project itself keeps in
  `\nd` (≥20×, ≥80%; from `UsageCounter.style_refs`) and writes not small (`tu señor` = a man) is reported. The share
  counts the Old Testament only: the New Testament uses the same word for Jesus without `\nd` (`Господи` was 400 of
  401 in the OT but below 80% in the whole Bible; +10 findings on 11 projects, all real: `Господи, подивись`, PSA 9:13).
- Counts (added 2026-11-05, user request): a verse is reported when it has **fewer** `\nd` than the map (also 0) and such
  a word stands without `\nd` (`\nd Herren\nd* … ’Så säger Herren.’`, map 2). `UsageCounter.nd_places`: per verse of
  scripture text (no notes, no headings) the `\nd` count and the words without `\nd` that are not written small.
  **More** `\nd` than the map is not reported: translations repeat the name where the base translation has "he"
  (`Abram believed the LORD, and he credited` vs `\nd Господь\nd* зарахував`): 33-323 verses per project, noise.
- Measured on 10 projects with `\nd`: 270 findings (280 with the OT share below), mostly real (`Herren sa`, `እግዚኣብሄር` without `\nd`; 216 before
  counts, +64 with counts, -10 with the Adonai rule, +titles). Known noise left:
  a paraphrase that says the verse differently (`Tuhan Allah` for "the Sovereign LORD" twice), a word for Adonai that
  the base translation renders otherwise. Projects without `\nd` give 0.

Notes on `parallel-changes` / `parallel-differences` (`checker/parallels.py`, added 2026-11-02):
- Source: the project's **own** `ParallelPassageStatus.xml` (Paratext parallel passages tool), never a shared list or
  another project's file (user decision). Without the file both checks are "not checked": `ctx.skipped` -> the report
  and the console summary say so, instead of showing 0 findings.
- Entry = `passageKey` "<verse>;<all verses of the group>", `status` (F = approved), `<Content>` = verse text when it
  was approved. The file has no dates; `<History>` is empty in every project seen.
- Verse text comes from `UsageCounter.verse_texts` (scripture paragraphs and `\d`, no notes or headings; `6-7` fills
  both verses). Words use the normal word rules; punctuation is ignored. A range key (`MRK 1:7-8`) is compared as the
  text of all its verses (its `<Content>` is the whole range); lists (`LUK 6:27-28,35`, 1-2 per project) are skipped.
- `parallel-changes`: one verse may have several entries (Paratext changed the groups later; old entries keep old
  text). Only the approved text most like the verse now is used. Below 60% equal words the nearby verses (shifted by ±3, the key
  may use another versification) are tried; if none fits, one finding "changed very much". Each changed place is its
  own finding with the message "'a' was changed to 'b'", so `--unique` groups one replacement over many verses.
- `parallel-differences`: pairs of verses or verse ranges of one group from **different books** only (same-book pairs are mostly
  formulas, laws and their fulfilment, refrains), at least 70% equal words and at most 3 words different.
  The original texts differ too (Kings / Chronicles), so it is a review list.
- Findings are sorted in book order (order of the files), then chapter and verse.

## Ideas / not implemented

- **Open language files and low-resource languages** (measured 2026-11-25 on the repo projects, user decision: not
  added). LibreOffice hyphenation patterns (`hyph_uk_UA.dic`): 2.5% of the reviewed entries break where the patterns
  do not, about half real (`до=год=жати`, `пом=руть`), half stricter than the spelling rules; TeX `hyph-uk` 15%, too
  strict. Hunspell `uk_UA`: the Wordlist already has nearly all text words (31 missing); 988 approved words unknown to
  it, mostly Bible words. CLDR letters: nothing new beyond `characters`/`scripts`. Letter pairs found in no other
  word: ~2 real of 570 (compounds, loanwords, names). Vowels found from the text (Sukhotin): core vowels right, but
  consonants at the end of the list and syllabic consonants (`aka=m=cha`, `brz=da=jo`) make "a part without a vowel"
  noise. Not measured yet: hyphenation patterns learned from the project's own reviewed entries; Ukrainian § 63
  point 2 (`дж`/`дз` not split, 239 reviewed entries) — both declined for now.

- **A Paratext user menu of regular expressions** (`userMenu*.txt` in the repo folder, ignored by git; read 2026-11-13,
  user request: "even replacements are warnings: change X to Y"). Taken (`checker/typesetting.py`): space between two
  quotation marks, hyphen-minus between digits, space before an end marker, spaces around notes, `\ior` in outlines,
  heading at a chapter end, `\m` after a heading and repeated notes without `\cat dup` (both added on the user's request after the first measure). Already covered: `\fv` form (special-spaces), references in notes (usfm), "Or" without
  `\fqa` (footnotes), `\x` to one-chapter books (one-chapter-books), `\toc` from `\mt` (book-titles), dashes,
  suspect close quotes (tried and dropped 2026-11-12). Measured and left out: `\b` next to a heading (12-33 per
  project, a style choice), `\b` inside a list (~220: genealogies), markers without a number (`\q` = `\q1` in
  USFM). Not checks: conversions (USFM 2 to 3, tables, RTL,
  Thai word breaks), counts, extracting lists.

- Indonesian `ValidSentenceFinalPunctCapitalization` contains bare `. ! ?`, which disables the
  `capitalization` check completely (0 findings); without them it finds 13 real cases
  (`umum. dan`, `negerinya. kemudian`). Decided 2026-11-05 (user): keep it, the project chose this setting;
  `approvals` warns that bare marks turn the check off.
- References inside normal sentences (not `\xt`/`\fr`/`\xo`; 444 in `tir`) are not checked. Tried and removed
  (2026-10-31): nearly all findings were false. Notes use Hebrew verse numbers (`32፥1`), and common words equal book
  abbreviations (Ukrainian `як` = James, Tigrinya `ኣብ` = Obadiah).
- **Links to Paratext** (done 2026-11-05, `checker/paratext_link.py`): each `chapter:verse` in `Where:` of the HTML
  pages is a link `scripturechecker:<Settings.xml Name>/MAT%205:3?vrs=<Versification>` (built in the page script;
  places without a book stay text; `0:0`, the introduction, opens `1:0`: Paratext keeps the introduction there and
  ignores chapter 0). Windows runs `checker.exe "<link>"` (or `pythonw checker_app.py`):
  no window; it writes the reference to `HKCU\Software\SantaFe\Focus\ScriptureReference` (default value), posts
  `RegisterWindowMessage("SantaFeFocus")` with wParam 1 to HWND_BROADCAST (Paratext moves the windows of scroll group
  A), brings Paratext to the front and reads the child window titles (`<project>: MAT 5:3 (Standard Translation)`) to
  see that a window of the project moved; else a message box: Paratext not open / project not open / window in
  another scroll group. The URL protocol is registered under `HKCU\Software\Classes\scripturechecker` (no admin
  rights) every time the window starts, so a moved exe keeps working. Measured 2026-11-05: Paratext reads the sent
  reference in the **English** versification and shows it in each project's own (English PSA 51:1 -> PSA 50:3 in a
  Russian Protestant project). So the verse is first converted to English (`versification.to_english`: project
  versification -> Original -> English, with `lxx/vul/rsc/rso.vrs` from the same UBS repository as eng.vrs, MIT,
  bundled; a text verse maps to verse 1, not to a title `:0`); custom.vrs is not known in the link, so if the window
  does not land, up to 4 tries add the difference between wanted and shown verse (`next_try`). Tested on a Russian
  Protestant project: PSA 113:9 (= English 115:1), NUM 30:1 (= 29:40), PSA 9:22 and others land at once.
  The exe sets `PYINSTALLER_RESET_ENVIRONMENT=1` at start: a browser opened by "Open report" inherits the variables
  of the onefile exe (`_PYI_APPLICATION_HOME_DIR` = its temporary `_MEI…` folder), and a link opened later started
  checker.exe as a part of that old run, whose folder was gone: "Failed to load Python DLL" (found 2026-11-05).

## Coding conventions

- Python 3 standard library only unless the user approves a dependency. Approved: PyInstaller, only to build the exe.
- Use `pathlib`, type hints, small pure functions; the CLI entry point uses `argparse`.
- A new check = a function `(Analysis, CheckContext) -> Iterator[Finding]` registered in
  `CHECKS`, plus a test in `tests/test_checker.py`, plus a row in the table above, plus a place in one stage of
  `checker/stages.py` (a test fails otherwise).
- The project folder is a required CLI argument, with no default; `main.py` gives it from its `PROJECT` setting.
- Report format: `CHECK: <id>`, a simple description of the check (`CHECK_DESCRIPTIONS` in `checker/cli.py`,
  add one for a new check) and the counts. With `--unique` then numbered blocks, errors first, most frequent
  first (`N. <message>`, `Found:`, `Text:`, `Where:`); without it one finding per line as
  `BOOK C:V  <severity>  <check-id>  <message>  [context]`. Several checks in one file end with a total.
- Report texts name the **Paratext place** where a setting is changed, not the file or XML key (user decision,
  2026-11-02; readers work in Paratext 9.5): constants in `checker/places.py`, e.g. `Settings.xml
  InvalidParagraphFinalPunctuationItems` -> `Tools > Checking inventories > Markers missing final punctuation
  inventory`, `SpellingStatus.xml` -> `Wordlist`, `NumberOrdinals` -> Ordinal list in `Project settings > Number
  settings`, reference marks -> `Project settings > Scripture reference settings > Reference Format`. Descriptions
  give the full menu path, messages and `Where:` the short window name with the status (`(marked correct)`,
  `(right, R)`). No place known yet (keep the Settings.xml key): `Pairs`, `NormalizationForm`,
  `SentenceFinalPunctuation`, `Abbreviations`. `hyphenatedWords.txt` keeps its file name (line numbers point into it).
- Always read text as UTF-8 (`utf-8-sig`) and write output as UTF-8.
- `--report-dir` writes `index.html` (one row per check, links to the `txt/` and `html/` folders), `html/<check>.html`
  (the grouped problems as embedded JSON, 200 blocks per page, search, errors-only filter, link to its txt) and
  `txt/<check>.txt` (user decision, 2026-11-03: html and txt in separate folders), all inside a new run folder
  `<report dir>/YYYY-MM-DD_HH-MM/` (`cli.new_run_folder`; `_2`, `_3` for two runs in one minute), so earlier runs are
  kept. Reports of the earlier layouts lying directly in the report dir (`<check>.txt/.html`, `index.html`, `txt/`,
  `html/`) are deleted; other files there are kept. The pages need no server and no internet; `</` in the JSON is
  escaped so problem text cannot end the script. The window has an "Open report" button (next to Run) and the menu Reports
  (Open report, Open txt folder, Accepted problems; user wish 2026-11-23) for the newest run in the Reports folder (`cli.latest_run`, also a run made earlier).
- **New since the last run and accepted problems** (user decisions 2026-11-13, `checker/history.py`): each run
  folder gets `findings.json` (checks, `--books`, errors-only, checks not run, all findings). A finding is the same
  when check, book, chapter:verse, severity and message are equal (not the context: it changes with nearby edits; a
  verse that moves counts as new + fixed, accepted by the user). It is compared with the newest earlier run folder
  that has `findings.json`, only checks of both runs (not "!") and books of both runs; errors-only in one run = errors
  only. Shown: index columns New / Fixed, a `NEW` mark and an "Only new" box on the check page, `(new)` / `NEW` in
  txt, `+N new, -N fixed` in the console and the window status. **Accept** (also errors: user decision, "things
  happen"): a button on each problem of the HTML page opens `scripturechecker:accept?run=…&check=…&severity=…&message=…`
  (`&undo=1` = Undo); `checker_app.py` hands it to `history.handle`, which writes all places of that problem to
  `<report dir>/accepted.json` (one place per line; a lock file for two quick clicks). Only a run folder with
  `findings.json` and a problem that is in it are written, so a link from another page cannot write elsewhere. A
  problem found later in a new place is shown again. Accepted places are left out of the next reports and the exit
  code (the note says how many). The page remembers its clicks in localStorage only for the look. The window menu
  **Reports > Accepted problems (N)** opens a list per check with **Clear** and **Clear all** (with a question; user wish: someone may
  accept too much). `index.html` has a button **Undo all Accept** (user wish 2026-11-13): after a question it opens `…accept?run=…&clear=all`, which empties `accepted.json` (only for a real run folder), and forgets the page marks.

## Environment notes (Windows)

- Interpreter: `.venv/Scripts/python.exe`.
- The Windows console defaults to cp1252. `checker.cli` reconfigures stdout to UTF-8;
  for ad-hoc scripts run Python with `-X utf8` (`PYTHONIOENCODING` is ignored in
  isolated `-I` mode), otherwise printing Ukrainian text raises `UnicodeEncodeError`.
