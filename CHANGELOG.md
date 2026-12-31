# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/)
and this project adheres to [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

While the project is on `0.x`, minor releases MAY contain breaking changes
(per SemVer §4). Breaking changes are always called out in the relevant
release section.

## [Unreleased]

### Added
- **One teacher in Claude Code:** `tutor init` makes the learner folder `~/lingo-loop` with one teacher, three hooks and four tools. `tutor doctor` names each fault with one action. `tutor move` copies the history of version 0.1 one time.
- **Import and level:** after your yes, the teacher imports messages that you typed to Claude Code, Codex and OpenCode. It offers a level test and tells your level. A forgotten message does not come back with an import.
- **Old mistakes and words come back:** the teacher brings back a pattern or a saved word on a later day and sees when it is learned. `recall` also gives the progress and what the memory knows about the learner.
- **Codex, Hermes and OpenClaw:** `tutor init` sets up the same teacher with the same memory in these hosts, and the import also reads Hermes and OpenClaw.
- **Orca bot:** `tutor bot install` makes an Orca bot the same teacher, which can write to you first. Telegram is not tested yet.
- **Lesson evals:** `python -m evals run|judge-check|report` measures the quality of a lesson of the old product inside a limit of 25 USD. `evals/` is not part of the wheel.
- **Save before grade:** `tutor attempt save|pending|grade|discard` save a learner answer before grading and attach feedback to the same attempt.
- **Assessment skills:** `attempt save` accepts `grammar` and `vocabulary` (a judge-graded vocabulary item). `vocab` stays for one-step SRS cards and is still rejected, with a hint to use `vocabulary`.
- **Attempt support:** `attempt save` requires `support` (`independent` or `assisted`). Migration `006_attempt_support.sql` adds the column; older rows stay NULL ("not recorded").
- **Skill evidence:** `progress` reports `skill_evidence` per skill: independent, assisted, and not-recorded counts, and graded versus pending counts. It shows no answer text.
- **Schemas:** `attempt_save.schema.json` and `attempt_grade.schema.json`.

### Changed
- **Breaking:** `tutor init` and `tutor doctor` are new commands. They do not install the skills of version 0.1.
- **Breaking:** `attempt save` fails validation without `support`.
- **Breaking:** `ErrorTag` now names English error categories for Ukrainian, Russian, and Polish learners: `articles`, `prepositions`, `tense`, `verb_form`, `agreement`, `countability`, `pronouns`, `word_order`, `vocabulary`, `collocation`, `spelling`, `punctuation`, `uncategorized`. `case`, `aspect`, `animacy`, `verbs_of_motion`, and `interference` are removed.
- **tutor-judge:** The skill carries the tag table and a root-cause rule. It no longer expects `allowed_error_tags` in input.

### Fixed

### Removed
- **Breaking:** `tutor host targets` no longer returns `contract_path` and `primary_subagent`, and the `host_setup_profile` schema is gone.
- Old feature specs, the feature workflow skill, and the tests that only checked spec files.

## [0.1.5] - 2026-06-22

### Added
- **Tutor Book:** Added book reading companion flow (`tutor-book` skill).

### Changed
- **Docs:** Migrated repository documentation to OKF v0.1 bundle (PR #29).

### Fixed

### Removed

## [0.1.4] - 2026-05-31

### Added
- **Unified Skill Hub Install:** Created a flat personal skills hub structure resolving skills into `<root>/skills/` for all four supported providers (Claude, Codex, Hermes, OpenClaw).
- **tutor-judge Skill:** Converted the judge agent (`agents/tutor-judge.md`) into a shared skill (`skills/tutor-judge/SKILL.md`) that is packaged and deployed with the other six learning flows.
- **Installer Service Seams:** Subclassed installers to support a list of multiple managed areas instead of one single location.
- **Configuration Root Resolvers:** Implemented custom root path resolution utilizing `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, and `HERMES_HOME` environment variables.

### Removed
- Outdated Claude (`.claude-plugin`) and Codex (`.codex-plugin`) plugin directory surfaces and manifests, shifting entirely to personal skills hub.

### Changed

### Fixed

### Removed

## [0.1.3] - 2026-05-31

### Fixed

- `tutor init` no longer crashes rendering its human-readable result. Under the
  base model's `use_enum_values=True`, an explicitly-set `ProviderActionStage`
  (e.g. `BLOCKED`/`APPLIED`) is stored as a plain `str`, so `action.stage.value`
  raised `AttributeError: 'str' object has no attribute 'value'`. Non-`--json`
  runs that produced a blocked or applied action — including the Hermes and
  OpenClaw provider repair paths — aborted with a traceback. Now renders via
  `str(action.stage)`.

## [0.1.2] - 2026-05-31

### Added

- Wheel runtime payload now includes SQL migrations, tutor skill markdown, skill helper scripts, the tutor judge agent, and the CLI shim so installed packages can validate and run without a source checkout.
- OpenClaw wheel payload now includes the built `dist/index.js` and `dist/index.d.ts` plugin runtime entries.

### Changed

- `tutor doctor --json` validates packaged runtime payloads and reports exact missing filenames with reinstall hints.
- OpenClaw plugin tools now invoke the local `tutor` CLI through an allowlisted command boundary instead of returning empty placeholder text.

### Fixed

- Wheel installs no longer pass `tutor doctor --json` while silently lacking SQL migration files needed for the first real tutor session.

### Removed

## [0.1.1] - 2026-05-30

### Added

- `tutor doctor` JSON now carries an aggregate `status` field (`ok`/`fail`);
  `n/a` checks do not count as failures.

### Changed

- `tutor doctor` resolves the plugin `manifest` check via the bundled-assets
  resolver, so it is honest on wheel/PyPI installs.

### Fixed

- `tutor doctor` no longer reports spurious `fail` for `setup_skill`,
  `vocab_skill`, `writing_skill`, `progress_skill`, `judge_agent`, and `cli` on
  non-editable (wheel/PyPI) installs. These source-only payloads are neither
  bundled nor installed (install contract = manifest only) and are now reported
  `n/a` outside an editable checkout.

### Removed

## [0.1.0] - 2026-05-29

### Added

- MIT `LICENSE` file at repo root.
- `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `RELEASING.md`.
- Per-host install documentation under `docs/install/`.
- `.github/` scaffold: CI workflow, issue and PR templates, dependabot config.

### Changed

- **Renamed:** repository and PyPI distribution name from `language-tutor`
  to `lingo-loop`. Scope is **name-only** in this release — the Python
  module remains `language_tutor` and the CLI command remains `tutor`. A
  follow-up release will complete the code-level rename. GitHub auto-redirects
  the old repo URL (HTTP 301), so existing clones continue to work.
- README restructured for end-user language learners (was contributor-focused).
- License made explicit and consistent: MIT across `LICENSE`,
  `pyproject.toml`, plugin manifests (already MIT), and
  `hermes-profile/distribution.yaml` (was `see repository`).
- **Interactive provider installer** now models each host as a bundled
  directory tree: every declared file is materialized, verified, and
  drift-checked per file; missing or content-divergent siblings are
  reported as `needs-repair` and rewritten individually. A missing host
  config root or a missing bundled asset in the wheel now yields
  `BLOCKED` with a kind-tagged repair hint (CLI / config root / packaging
  defect) linking to `docs/install/<host>.md`.
- **Distribution metadata** now requires `pyproject.toml [project].name`
  to be exactly `lingo-loop` and `[tool.hatch.build.targets.wheel.force-include]`
  to enumerate every file declared by every provider installer (no
  reliance on globs picking up bundled assets implicitly).
- **Tagged releases** workflow provisions Python 3.12 via an explicit
  `actions/setup-python@v5` step before every `uv` invocation, with
  `UV_PYTHON: "3.12"` on each affected job — the prior `python-version`
  input to `astral-sh/setup-uv@v3` was silently ignored.
- **Per-host install documentation** is now gated by a docs-correctness
  test (`tests/docs/test_install_docs.py`) that asserts every `tutor`
  CLI example parses against the shipped CLI, every relative link
  resolves, every documented config-root path matches the installer's
  reported path on macOS, and every `language-tutor` mention is in
  contrast context with `lingo-loop`.

### Fixed

- `hermes-profile/distribution.yaml` `source_url` corrected from the upstream
  Hermes URL to this repository's URL.
