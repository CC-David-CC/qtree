"""Runs only inside qtree's disposable Python test sandbox."""

import contextlib
import importlib.util
import json
import sys
import unittest
from pathlib import Path


def load(path):
    folder = path.parent
    if all(
        (part / "__init__.py").is_file() for part in path.parents if part != Path(".")
    ):
        return unittest.defaultTestLoader.loadTestsFromName(
            ".".join(path.with_suffix("").parts)
        )
    # A tests/ folder without __init__.py is common in small projects.
    sys.path.insert(0, str(folder.resolve()))
    key = "_qtree_case_" + str(len(sys.modules))
    spec = importlib.util.spec_from_file_location(key, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return unittest.defaultTestLoader.loadTestsFromModule(module)


def main():
    sys.path.insert(0, str(Path.cwd()))
    with contextlib.redirect_stdout(sys.stderr):
        suite = unittest.TestSuite(load(Path(path)) for path in sys.argv[1:])
        report = unittest.TextTestRunner(verbosity=2).run(suite)
    print(
        json.dumps(
            {
                "ran": report.testsRun,
                "failed": len(report.failures) + len(report.unexpectedSuccesses),
                "errors": len(report.errors),
                "skipped": len(report.skipped) + len(report.expectedFailures),
            }
        )
    )


if __name__ == "__main__":
    main()
