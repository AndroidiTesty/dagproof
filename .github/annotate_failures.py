"""Turn the FAIL/ERROR blocks of a unittest log into GitHub Actions annotations.

Annotations are readable without signing in, unlike the job log, so anyone
can see why a run failed from the run page or the public API.
"""
import re
import sys

SEP = "=" * 70


def main(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    blocks = [b for b in text.split(SEP)[1:] if b.strip()]
    if not blocks:
        blocks = [text[-3000:]]
    for b in blocks[:10]:
        b = b.split("-" * 70 + "\nRan ")[0].strip()
        title = b.splitlines()[0][:200] if b else "unittest failed"
        body = b[-3500:].replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::error title={re.sub(r'[:,]', ' ', title)}::{body}")


if __name__ == "__main__":
    main(sys.argv[1])
