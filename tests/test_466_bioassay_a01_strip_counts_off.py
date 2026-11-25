"""Card 466_bioassay_a01_strip_counts_off: A01 panel strip titles can be drawn without "(N isolates)".

The owner's standing rule puts no numbers on a plot, panel titles included (Integrator review, 13 Nov: Ch3 Fig. 6A
"(119 isolates)", Ch4 Fig. 5A "(14 isolates)"). BIOASSAY_A01_STRIP_COUNTS=off drops the count; the default is unchanged.
The strip expression is taken from the R source and evaluated with a stub sp_md, with and without the switch.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "tools" / "bioassay_a01.R").read_text()


def test_switch_is_in_the_source():
    assert 'STRIP_N <- !identical(Sys.getenv("BIOASSAY_A01_STRIP_COUNTS"), "off")' in SRC
    assert 'if (STRIP_N) paste0("\\n(",nt$n," isolates)") else ""' in SRC


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="Rscript not available")
@pytest.mark.parametrize("env,expect", [(None, True), ("off", False)])
def test_strip_titles_with_and_without_counts(tmp_path, env, expect):
    line = re.search(r"^STRIP_N <- .*$", SRC, re.M).group(0)
    expr = re.search(r"sp_md\(paste0\(sub\(.*?isolates\)\"\) else \"\"\)\)", SRC).group(0)
    script = tmp_path / "s.R"
    script.write_text("sp_md <- function(x) x\nnt <- data.frame(target=c('MRSA','Candida albicans'), n=c(150L, 119L))\n"
                      + line + "\ncat(" + expr + ", sep='|')\n")
    e = dict(os.environ)
    e.pop("BIOASSAY_A01_STRIP_COUNTS", None)
    if env:
        e["BIOASSAY_A01_STRIP_COUNTS"] = env
    r = subprocess.run(["Rscript", str(script)], capture_output=True, text=True, timeout=120, env=e)
    assert r.returncode == 0, r.stderr
    assert ("(150 isolates)" in r.stdout) is expect and ("(119 isolates)" in r.stdout) is expect
