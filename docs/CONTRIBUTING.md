# Contributing to Project Vox

Thank you for your interest in contributing to Project Vox!

## How to contribute

1. **Fork** the repository and create a feature branch.
2. **Set up your environment:** Install Python 3.12+, then `pip install -r requirements.txt` and `pip install -e .`
3. **Run the test suite:** `PYTHONPATH=src python scripts/testing/phase*.py` — all tests must pass.
4. **Make your changes** following the existing code style (type hints, docstrings, no unused imports).
5. **Run `py_compile`** on all changed files before committing.
6. **Commit** with a descriptive message (e.g. "Fix: handle missing microphone gracefully").
7. **Open a pull request** describing what changed and why.

## Coding standards

- Python 3.12+ syntax with `from __future__ import annotations`
- Type hints on all public functions
- Google-style docstrings
- Defensive exception handling with logging
- No silent failures — errors are logged and user-visible where appropriate
- Privacy by design: no telemetry, no cloud calls, no silent data collection

## Reporting issues

Use GitHub Issues for bugs and feature requests. For security issues, see `SECURITY.md`.

## License

By contributing, you agree that your contributions will be licensed under the MIT License.
