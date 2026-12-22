# Datasheet-to-CAD

**Give it a connector datasheet (PDF) and a part number. It returns a 3D model in which every
dimension traces back to a printed page or an engineer's recorded decision, or a list of what still needs settling.**

Engineers often need a 3D model of a part when all they have is a PDF. AI can read the PDF, but one
confident wrong number gives a part that looks perfect and doesn't fit. Here the AI only reads.
Separate checks decide whether each number can be trusted, and ordinary code draws the part.

This is a prototype for one connector type: two-row shrouded pin headers soldered through a circuit board.

## Architecture

![Architecture: the datasheet's pages are found by keyword, Claude reads the numbers, and each number is checked against the page. If all 11 dimensions agree, the part is built. If not, an engineer settles it first. The finished file is then measured. In the example, two pages disagree about the body width, so the tool stops.](docs/architecture.svg)

The example is a synthetic datasheet made for testing. It prints two different body widths, 0.4 mm apart.
A simple rule-based reader missed the conflict and built the wrong part. With Claude and the checks, the
tool stopped and asked.

### Why each number can be trusted

| Question | How it is checked | If it fails |
|---|---|---|
| Is the number really printed there? | The quoted line must be in the page text and contain the number. If the number is only in a drawing, a separate text-recognition (OCR) engine must see it within about 3 mm of where Claude pointed. It is never told what to expect. | The reading is rejected |
| Is there one clear answer? | All 11 dimensions need a supported value, and repeated values must agree within 0.02 mm. | An engineer decides |
| Is this a part it can build? | Claude must identify a straight, board-soldered header, and the shape must be possible (for example, pins can't touch). | Nothing is built |
| Did the right part come out? | The saved STEP file is reopened and measured, without using the numbers it was built from. | It is not marked as built |

These checks prove that a number is printed on the page, not that it means what Claude says it means.
An engineer still has to review the part.

### Where each step lives

| Step | File | Uses |
|---|---|---|
| 1. Find the pages | `d2c/retrieve.py` | BM25 keyword ranking |
| 2. Read the numbers | `d2c/readers.py` | Claude with structured outputs, or a free rule-based reader for comparison |
| 3. Check the evidence | `d2c/readings.py`, `d2c/ocr.py` | Text matching, RapidOCR |
| 4. Decide | `d2c/pipeline.py`, `d2c/spec.py` | Pydantic rules, no default values |
| 5. Engineer review | `d2c/review.py`, `d2c/review.html` | Local web page |
| 6. Build | `d2c/cad.py` | CadQuery |
| 7. Measure | `d2c/measure.py` | CadQuery, separate from the drawing code |

## The review page

![Review page: the datasheet prints two body widths, and an engineer has to choose](docs/review.png)

When the tool stops, an engineer sees each number marked on the page, settles conflicts and fills gaps with
a stated reason (calculations such as `2.54*17+7.62` are accepted). The approval records who decided what,
and the AI's original report is kept unchanged.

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

- **Synthetic datasheets:** Claude with the checks made the right decision on 5 of 5. The rule-based
  reader got 3 of 5 and built one wrong part.
- **Real datasheets:** Claude read 26 of 26 printed dimensions correctly across four of them. The tool
  stopped on all four, correctly, because none prints every dimension it needs.
- **Cost:** about $0.05 per real datasheet.

These samples are small, and the checks were improved after seeing the real datasheets. The results show that
the approach can work, not how accurate it is.

<details>
<summary><b>Full results and method</b></summary>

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

#### Four real datasheets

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

</details>

## Limits

- The review page is for one person on their own computer: it has no sign-in, and the reviewer's
  name is whatever they type.
- The model is a simplified part: standoffs, ribs, chamfers and tolerances are not built.
- The rules were written for these synthetic datasheets, so the baseline's 100% scores say nothing
  about real ones. Only four real datasheets have been tried, and none could be built
  without an engineer filling in missing sizes.
- Finding pages is easy in the synthetic datasheets (7 or 8 pages) and was tried on one long catalog.
- PDFs with no text on any page are refused. Tolerances are not read.

## License

MIT. See `LICENSE`.
