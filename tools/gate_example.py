"""Run the "plan gate" step of examples/ci/plan-gate.yml, unchanged, on plans.

    python tools/gate_example.py examples/release.plan        exit 0
    python tools/gate_example.py examples/late.plan           exit 1, over and fix
    DAGPROOF="python dist/dagproof.pyz" python tools/gate_example.py <plan>...

The step's shell script is cut out of the workflow file by its name and run
with bash from the repository root, with PLANS set to the given plans and
DAGPROOF to "python -m dagproof" unless it is set already. So the gate that
users copy is the gate that dagproof's CI runs (job "plan gate example" in
.github/workflows/test.yml) and that tests/test_ci_gate.py tests. Exit code
and output are the step's own.
"""

import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, "examples", "ci", "plan-gate.yml")
STEP = "plan gate"


def gate_script(path=WORKFLOW, step=STEP):
    """The `run: |` block of the step named `step`, dedented."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    for i, line in enumerate(lines):
        if re.match(r"^\s*- name: %s\s*$" % re.escape(step), line):
            break
    else:
        raise ValueError("no step %r in %s" % (step, path))
    for j in range(i + 1, len(lines)):
        m = re.match(r"^(\s*)run: \|\s*$", lines[j])
        if m:
            break
        if re.match(r"^\s*- ", lines[j]):
            raise ValueError("step %r has no 'run: |' block" % step)
    else:
        raise ValueError("step %r has no 'run: |' block" % step)
    key_indent = len(m.group(1))
    block = []
    for line in lines[j + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) <= key_indent:
            break
        block.append(line)
    indent = min(len(l) - len(l.lstrip()) for l in block if l.strip())
    return "\n".join(l[indent:] for l in block).rstrip("\n") + "\n"


def find_bash():
    """bash for the script; on Windows the one that comes with Git, not WSL."""
    if os.name != "nt":
        return shutil.which("bash")
    found = shutil.which("bash")
    if found and "system32" not in found.lower():
        return found
    git = shutil.which("git")
    d = os.path.dirname(os.path.realpath(git)) if git else None
    while d and os.path.dirname(d) != d:
        for cand in (os.path.join(d, "bin", "bash.exe"), os.path.join(d, "usr", "bin", "bash.exe")):
            if os.path.isfile(cand):
                return cand
        d = os.path.dirname(d)
    return None


def run(plans, dagproof=None, capture=False):
    """Run the gate on plans; returns the CompletedProcess."""
    bash = find_bash()
    if bash is None:
        raise RuntimeError("bash not found")
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
    env["PLANS"] = " ".join(p.replace("\\", "/") for p in plans)
    env["DAGPROOF"] = dagproof or env.get("DAGPROOF") or "python -m dagproof"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run([bash, "-c", gate_script()], cwd=ROOT, env=env,
                          capture_output=capture, timeout=300)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if argv else 3
    return run(argv).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
