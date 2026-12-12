# market-structure-notes

Maintain portable Markdown notes for paper trading and review.

Start with `msn/cli.py`, `msn/store.py`, `notes`, `templates`.

## Boundaries

- Never delete or rewrite user notes during migrations or refactors. Preserve manually supplied values and idempotent backfill. Keep filename stems as IDs across store, CLI and web. Preserve template hashes and cross-references. Creation can overwrite a matching note. Isolate both CLI and store paths in tests.
- Keep core dependency-free and web imports lazy. Serve on loopback by default because there is no authentication. Require safe note paths, HTML and URL escaping, host allowlisting and cross-site write protection. Use guarded POST for new mutations.
- Keep exports read-only and changes focused on paper review. No live trading or speculative integrations. Verify release metadata against pyproject.toml and update changelog and roadmap together.

## Commands

- `python -m unittest discover -s tests -v`

## Pull requests

Use a branch and a PR to `main`. Never push directly to `main` or merge your own PR. Report changes, checks and results, skipped checks, remaining risks and rollback steps for risky changes. Keep credentials and private data out of commits, logs and PRs.
