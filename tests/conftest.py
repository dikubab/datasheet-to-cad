import pytest

from d2c.synth import KINDS, make_sheet


@pytest.fixture(scope="session")
def sheets(tmp_path_factory):
    """One datasheet per variation: {kind: (pdf path, truth)}."""
    folder = tmp_path_factory.mktemp("sheets")
    return {k: (folder / f"{k}.pdf", make_sheet(folder / f"{k}.pdf", k, 100)) for k in KINDS}
