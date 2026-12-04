"""Check (default) or --write the golden display lists."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.design.golden import FIXTURES, cases, render_ops  # noqa: E402


def dump(ops: list) -> str:
    """One op per line: stable and readable in diffs."""
    return "[\n" + ",\n".join(json.dumps(op, ensure_ascii=False) for op in ops) + "\n]\n"


def outputs():
    """(path, content bytes) for every golden file."""
    for case in cases():
        yield FIXTURES / "ops" / f"{case['name']}.json", dump(render_ops(case)).encode()


def main(write: bool) -> int:
    changed = []
    for path, content in outputs():
        if not path.exists() or path.read_bytes() != content:
            changed.append(str(path.relative_to(ROOT)))
            if write:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
    for name in changed:
        print(("wrote " if write else "differs ") + name)
    return 1 if changed and not write else 0


if __name__ == "__main__":
    raise SystemExit(main("--write" in sys.argv[1:]))
