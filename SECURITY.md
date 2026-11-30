# Security

## Before Running Checked-In Executables/DLLs

**WARNING: Scan all binaries before execution.**

Before installing or running any checked-in executable or DLL from this project:

1. **Scan with Microsoft Defender** (or your preferred antivirus) to verify no threats are present.
2. **Verify provenance with the maintainer** — do not rely on a filename or the mere presence of source code alone. Attackers can rename binaries or inject malicious code into seemingly legitimate projects.
3. **Confirm the binary matches the committed source** by rebuilding from the pinned source tree if possible.

The project is local-first and emphasizes privacy, but like any software, binaries should be vetted before execution, especially when downloaded from distributed channels.

## Secret and Dependency Scanning

- This project uses `requirements.txt` for Python dependencies. See `dependencies.md` for version pins.
- A `requirements-lock.txt` (or `bun.lockb` for tooling) is recommended for reproducible installs.
- Run `pip-compile --generate-hashes requirements.txt` to produce a locked, hashed requirements file.
- Consider integrating `pip-audit` or `safety` into CI to flag vulnerable dependencies.

## GitHub Security

- **Enable security alerts** in the repository settings.
- **Enable branch protections** requiring passing status checks and secret scanning on all PRs.
- Add a GitHub Actions workflow for regular dependency scanning (e.g., using `dependabot`).

## Commit Provenance

- Configure `user.name` and `user.email` in git so commits have verifiable authorship.
- Consider enabling `gpgsign` in git and signing commits for auditability.
- The repository history should be reviewed with the owner to ensure all commits have proper attribution.
- Avoid massaging commit authorship after the fact; if commits are machine-generated (as during initial setup), document this transparently in the project onboarding guide.

## Dependency Management

- Python dependencies are listed in `requirements.txt`.
- For reproducible installs, generate a locked requirements file:
  ```bash
  pip install pip-tools
  pip-compile --generate-hashes requirements.txt
  ```
- Pin specific versions in `requirements.txt` rather than using wildcards when possible.
- Avoid committing `venv/` or `*.egg-info/` directories — they are listed in `.gitignore`.