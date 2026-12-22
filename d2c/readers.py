"""Two interchangeable readers: simple rules (free, the baseline) and Claude."""
import base64
import re
from dataclasses import dataclass
from pathlib import Path

import anthropic
from pydantic import ValidationError

from .pdf import Page, render_png
from .readings import Reading, Readings
from .spec import FIELDS

MODEL = "claude-opus-5-6"
USD_PER_MTOK = {"claude-opus-5-6": (4.00, 20.00)}  # input, output; check current pricing


@dataclass
class Result:
    found: Readings
    cost_usd: float | None = 0.0  # None: answered by a model without a listed price


class ReaderError(RuntimeError):
    """The reader gave no usable answer."""


def read_with_rules(pdf: Path, pages: list[Page], part: str) -> Result:
    """Match known row names. Cannot interpret drawings, so letter-only tables defeat it."""
    out = []
    for p in pages:
        if "not header dimensions" in p.text:
            continue
        unit = "in" if re.search(r"(\(in\)|\bin$)", p.text, re.M) else "mm"
        for line in p.text.splitlines():
            if m := re.match(re.escape(part) + r" (\d+) ([\d.]+)", line):
                out.append(Reading(field="positions", value=int(m[1]), unit="count", page=p.number, quote=line))
                out.append(Reading(field="length", value=float(m[2]), unit=unit, page=p.number, quote=line))
            for f, name in FIELDS.items():
                if m := re.match(rf"[A-Z] {re.escape(name)} ([\d.]+)$", line):
                    out.append(Reading(field=f, value=float(m[1]), unit=unit, page=p.number, quote=line))
    return Result(Readings(readings=out))


SYSTEM = f"""You read connector datasheets and record the dimensions of one part number.

The part is a two-row shrouded pin header. Record these fields:
{chr(10).join(f"- {k}: {v}" for k, v in FIELDS.items())}

"mating" runs from the cavity floor to the pin tip; "tail" is the part of the pin below the
body; "height" is the body only, without the tail.

- Dimension tables may use only letters. Find what each letter means on the drawing.
- Record a reading only if the number is printed. Never estimate from the drawing's scale,
  calculate a value, or fill in a typical one. If a dimension is not printed, leave it out.
- If the datasheet prints different values for the same dimension of this part, record every
  one as its own reading, so an engineer can decide.
- Ignore packaging and mating connectors.
- Copy `quote` exactly from the page text provided, as one line that contains the value. If the
  number is only in the image, quote what the image shows.
- Give `box` for every reading: [x1, y1, x2, y2] in pixel coordinates of that page's image, tight
  around the printed number you used.
- Set `soldered_header` to false if this part number is not a straight header soldered through a
  circuit board. "tail" is only the solder tail, never a contact that pierces a cable.
- When a value is printed in both mm and inches, record the mm value."""


def read_with_claude(pdf: Path, pages: list[Page], part: str,
                     client: anthropic.Anthropic | None = None) -> Result:
    client = client or anthropic.Anthropic()
    content = []
    for p in pages:
        image = base64.standard_b64encode(render_png(pdf, p.number)).decode()
        content += [
            {"type": "text", "text": f"Page {p.number} text:\n{p.text}\n\nPage {p.number} image:"},
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": image},
             "transformations": {"oversized_image": "error"}},
        ]
    content.append({"type": "text", "text": f"Record the dimensions of part number {part}."})
    try:
        r = client.beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            output_config={"effort": "medium"},
            system=SYSTEM,
            messages=[{"role": "user", "content": content}],
            output_format=Readings,
            # If a safety classifier declines the request, retry on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except (ValidationError, ValueError) as e:
        raise ReaderError(f"model output did not match the schema: {e}") from e
    if r.stop_reason != "end_turn" or r.parsed_output is None:
        raise ReaderError(f"no usable output (stop reason: {r.stop_reason})")
    cost = None
    if r.model in USD_PER_MTOK:
        i, o = USD_PER_MTOK[r.model]
        cost = (r.usage.input_tokens * i + r.usage.output_tokens * o) / 1e6
    return Result(r.parsed_output, cost)


READERS = {"rules": read_with_rules, "claude": read_with_claude}
