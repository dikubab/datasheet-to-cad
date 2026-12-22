# Datasheet-to-CAD

Reads a connector datasheet (PDF), finds the dimensions of one part number, and builds a checked
3D part (STEP). Every dimension keeps its page number and the printed line it came from. If a
dimension is missing or the datasheet contradicts itself, nothing is built and an engineer is asked.

![Review page: the datasheet prints two body widths, and an engineer has to choose](docs/review.png)

A prototype for one connector type: two-row shrouded pin headers soldered through a circuit board.
The pictures show a synthetic datasheet made for testing.

## How it works

1. **Find pages** (`retrieve.py`): keyword ranking (BM25) keeps the few pages that matter.
2. **Read** (`readers.py`): Claude reads page text and images with structured outputs. A simple
   rule-based reader does the same job for free and is the baseline to beat.
3. **Check** (`readings.py`): the quoted line must exist on the cited page and contain the value.
   If the number is only in a drawing, a separate OCR engine (`ocr.py`), which is not told the
   expected value, must see it where Claude pointed. Missing and conflicting dimensions stop the
   build. There are no default values.
4. **Build** (`cad.py`): CadQuery makes the housing and pins.
5. **Measure** (`measure.py`): the saved STEP file is measured and compared with the datasheet.
6. **Review** (`review.py`): when the tool stops, an engineer sees each number marked on the
   drawing, settles conflicts, fills gaps with a stated reason (calculations such as `2.54*17+7.62`
   are accepted), and approves. The approval records who decided what; the AI's report is kept as is.

## Try it (free, no account needed)

```bash
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m d2c review examples examples              # then open http://localhost:8765
```

This opens two saved results from Claude. In the first, two pages disagree about the body width:
choose one, enter a name and approve, and the part is built and measured.

![The approved part, with its measured dimensions](docs/approved.png)

Other free commands:

```bash
.venv/bin/python -m d2c demo                                  # make sample datasheets in data/
.venv/bin/python -m d2c read data/named-00.pdf SBH381-34T     # rule-based reader; part names are printed by demo
.venv/bin/python -m pytest
.venv/bin/python -m evals.run                                 # score the rule-based reader
```

The Claude reader needs an API sign-in and costs about $0.02 to $0.08 per datasheet:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
.venv/bin/python -m d2c read FILE.pdf PART --reader claude
.venv/bin/python -m evals.run --reader claude --per-kind 1 --yes
```

## Results so far

Rule-based baseline, 20 synthetic datasheets (4 per variation):

| Variation | Dimensions right | Right decision | Wrong part built |
|---|---|---|---|
| Table names each dimension | 100% | 4 of 4 | 0 |
| Table has letters only, explained by the drawing | 18% | 0 of 4 | 0 |
| Inches only | 100% | 4 of 4 | 0 |
| One dimension left out | 100% | 4 of 4 | 0 |
| Two pages disagree | 100% | 0 of 4 | 4 |

The baseline cannot read drawings and does not notice the contradicting page.

First run with Claude (`claude-opus-5-6`, medium effort), 1 datasheet per variation, compared with
the baseline on the same 5:

| Reader | Dimensions right | Right decision | Wrong part built | Cost |
|---|---|---|---|---|
| Rules | 84% | 3 of 5 | 1 | free |
| Claude | 100% | 5 of 5 | 0 | $0.21 total, about $0.04 each |

Claude used the drawing to interpret the letter-only table, and reported both body widths when two
pages disagreed. Five clean synthetic datasheets are too few to state an accuracy.

### Four real datasheets

Würth, Adam Tech (54-page catalog), econ connect and Chufon; sources and hand-read answers are in
`evals/real_truth.json`. None prints every dimension this version needs, so the right decision was
to stop on all four, and it did, in both runs ($0.19 each).

| | First run | With the OCR check |
|---|---|---|
| Printed dimensions Claude read correctly | 26 of 26 | 26 of 26 |
| Correct readings lost by our own check | 9 | 0 |
| Wrong readings accepted | 1 | 0 |

- The wrong reading took a cable-piercing contact for a solder tail. OCR cannot catch that, because
  the number really is printed there. The reader now also says whether the part is a board-soldered
  header, and other parts are never built.
- 4 of the 26 are reported as conflicts, because the datasheets print sizes with and without
  standoffs. An engineer has to choose.
- Lengths given as formulas are left out.
- With one digit changed, 4 of 877 altered values still passed the OCR check. All were pin counts in
  tables, where the next row's number is within the 3 mm search margin.

The changes were made after seeing these four datasheets, so the second column is not an
independent test. The answers were read by an AI assistant and need an engineer's check.

## Limits

- The review page is for one person on their own computer: it has no sign-in, and the reviewer's
  name is whatever they type.
- The model is a simplified part: standoffs, ribs, chamfers and tolerances are not built.
- The rules were written for these synthetic datasheets, so the baseline's 100% scores say nothing
  about real ones. Only four real datasheets have been tried, and none could be built
  without an engineer filling in missing sizes.
- Finding pages is easy in the synthetic datasheets (7 or 8 pages) and was tried on one long catalog.
- PDFs with no text on any page are refused. Tolerances are not read.
- The value check proves a number is printed where the reader says, not that it means what the
  reader says. An engineer still has to review the part.
