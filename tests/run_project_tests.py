"""Run the module suites and cross-module acceptance checks from one entry point."""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def main() -> int:
    """Parse runner options and execute repository validation, Python tests, frontend checks, and
    Chromium smoke tests.

    :returns: Exit status zero if every command succeeds, or one after reporting the failing
        commands.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node", default="node", help="Path to the Node.js executable")
    parser.add_argument("--word-clip", type=Path, help="Authorized KArSL hospital clip")
    parser.add_argument(
        "--external-media", action="store_true", help="Play hosted catalogue videos"
    )
    args = parser.parse_args()

    node = shutil.which(args.node)
    if node is None:
        parser.error("Node.js is required. Add it to PATH or pass --node.")
    node = str(Path(node).absolute())
    if args.word_clip is not None and not args.word_clip.is_file():
        parser.error("--word-clip must point to a readable local clip.")

    virtual_environment_python = ROOT / ".venv" / "bin" / "python"
    python_executable = (
        str(virtual_environment_python)
        if virtual_environment_python.is_file()
        else sys.executable
    )

    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["SIGNOVA_E2E_PYTHON"] = python_executable
    environment["PATH"] = os.pathsep.join(
        (str(Path(node).parent), environment.get("PATH", os.defpath))
    )
    if args.word_clip is not None:
        environment["SIGNOVA_E2E_WORD_CLIP"] = str(args.word_clip.resolve())
    if args.external_media:
        environment["SIGNOVA_E2E_EXTERNAL_MEDIA"] = "1"

    python = [python_executable, "-B"]
    pytest_paths = ["backend/tests", "ml/words/tests", "tests/integration"]
    chatbot_tests = ROOT / "Chatbot" / "tests"
    if chatbot_tests.is_dir():
        pytest_paths.append(str(chatbot_tests))

    checks = (
        (
            "Repository checker tests",
            [
                *python,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests/ci",
                "-p",
                "test_*.py",
            ],
            ROOT,
        ),
        ("Repository validation", [*python, "scripts/check_repository.py"], ROOT),
        (
            "Backend, model, and cross-module tests",
            [*python, "-m", "pytest", "-c", "backend/pytest.ini", "-ra", *pytest_paths],
            ROOT,
        ),
        (
            "Frontend unit tests",
            [node, "node_modules/vitest/vitest.mjs", "run"],
            FRONTEND,
        ),
        (
            "Frontend type check",
            [node, "node_modules/typescript/bin/tsc", "-b"],
            FRONTEND,
        ),
        (
            "Frontend production build",
            [node, "node_modules/vite/bin/vite.js", "build"],
            FRONTEND,
        ),
        (
            "Chromium end-to-end tests",
            [node, "node_modules/@playwright/test/cli.js", "test"],
            FRONTEND,
        ),
    )

    failures = []
    for name, command, directory in checks:
        print(f"\n{name}", flush=True)
        result = subprocess.run(command, cwd=directory, env=environment, check=False)
        if result.returncode:
            failures.append(name)

    if failures:
        print(f"\nChecks that failed include {', '.join(failures)}.", file=sys.stderr)
        return 1
    print("\nAll verification commands passed. Review any skip reasons above.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
