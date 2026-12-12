"""The port set of the lab table: a registered port inside the range is not named a second time. On 2026-12-12 the file
of the moved host named 2201 beside 2200-2299 and the host check called it a difference that only the seal repairs."""
import json
import re
import subprocess
from pathlib import Path

SETUP = (Path(__file__).resolve().parents[1] / "seal" / "setup.sh").read_text(encoding="utf-8")


def test_a_registered_port_inside_the_range_is_not_named_twice(tmp_path):
    reg = tmp_path / "winlab.json"
    reg.write_text(json.dumps({"machines": {"a": {"port": 2201}, "b": {"port": 2300}, "c": {"port": 2299}}}))
    helper = re.search(r"^winlab_ports\(\) \{\n.*?^\}\n", SETUP, re.M | re.S).group(0)
    loop = re.search(r"^        for p in \$\(winlab_ports .*?^        done\n", SETUP, re.M | re.S).group(0)
    start = re.search(r"^WINLAB_PORTS=\S+", SETUP, re.M).group(0)
    script = '%s\n%s\nreg="$1"; ports="$WINLAB_PORTS"\n%s\necho "$ports"\n' % (start, helper, loop)
    out = subprocess.run(["bash", "-c", script, "x", str(reg)], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "2200-2299, 2300"
