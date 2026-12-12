"""The whole suite by hand, the way the build runner's suite unit runs it (Q-0013): one pytest per test file, eight at
a time, a HOME and a TMPDIR per worker, the alone runs first, then each failed test once more on its own (A7).

    .venv/bin/python tools/suite.py [--workers N] [--keep DIR]

The tree is a copy of the tracked and the new untracked files of this checkout, so uncommitted work is tested too.
The host's pytest lock (build_units.PYTEST_LOCK) is held for the whole run, so a build suite and this one never run
side by side. The last lines say what failed, what passed when run again alone (a load flake) and what failed twice.
A single process over the whole suite took about 54 minutes on 2026-12-11; this is the run to use before a deploy.
"""
import argparse
import fcntl
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from awb import build_unit_side as side  # noqa: E402
from awb import build_units  # noqa: E402


def copy_tree(dst: Path) -> None:
    files = subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard"], cwd=ROOT, check=True,
                           capture_output=True).stdout.split(b"\0")
    for raw in files:
        if not raw:
            continue
        rel = raw.decode()
        src = ROOT / rel
        if not src.is_file() or src.is_symlink():
            continue
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst / rel)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workers", type=int, default=side.SUITE_WORKERS)
    ap.add_argument("--keep", help="copy the merged log and junit here")
    a = ap.parse_args(argv)
    python = str(ROOT / ".venv" / "bin" / "python")
    lock = os.open(str(build_units.PYTEST_LOCK), os.O_RDONLY | os.O_CREAT, 0o666)
    print("waiting for the host's pytest lock ...", flush=True)
    fcntl.flock(lock, fcntl.LOCK_EX)
    tmp = Path(tempfile.mkdtemp(prefix="awb-suite-"))
    try:
        tree = tmp / "tree"
        tree.mkdir()
        copy_tree(tree)
        (tmp / "home").mkdir()
        env = {"HOME": str(tmp / "home"), "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8",
               "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(tmp)}
        log, xml = tmp / "suite.log", tmp / "suite.xml"
        t0 = time.monotonic()
        rc = side._suite_parallel(python, tree, tmp, env, log, xml, None, a.workers)
        took = time.monotonic() - t0
        tail = [line for line in log.read_text(errors="replace").splitlines()
                if line.startswith(("=== the whole suite", "FAILED "))]
        print("\n".join(tail))
        nodes = side.failed_nodes(side.outcomes(xml.read_bytes()) if xml.is_file() else None)
        # a file that failed with no failed test in the junit (a collection error, a crash, the clock) runs again whole
        bad_files = [line.split()[1] for line in tail if line.startswith("FAILED ") and "(exit " in line]
        nodes += [f for f in bad_files if not any(n.split("::")[0] == f for n in nodes)]
        flakes, red = [], []
        for node in nodes:
            r = subprocess.run([python, "-I", "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q", node], cwd=tree,
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            (flakes if r.returncode == 0 else red).append(node)
        for node in flakes:
            print("passes alone (load flake): " + node)
        for node in red:
            print("fails alone too: " + node)
        print("suite: %.1f min on %d workers, %d tests or files failed in the suite, %d of them pass alone, %d red"
              % (took / 60, a.workers, len(nodes), len(flakes), len(red)))
        if a.keep:
            os.makedirs(a.keep, exist_ok=True)
            for f in (log, xml):
                if f.is_file():
                    shutil.copyfile(f, Path(a.keep) / f.name)
        return 1 if red else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        os.close(lock)


if __name__ == "__main__":
    sys.exit(main())
