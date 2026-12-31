---
okf_version: "0.1"
---

# lingo-loop knowledge bundle

An Open Knowledge Format (OKF) v0.1 bundle. Lifecycle policy:
[/conventions/documentation.md](/conventions/documentation.md).

## Repo-wide

- [Agents](/agents/index.md) - how agents read and write this bundle
- [Conventions](/conventions/index.md) - repo-wide prescriptive rules
- [Decisions](/decisions/index.md) - durable architectural decisions
- [Specifications](/specifications/index.md) - how the system works: mechanics, schemas, requirements
- [Glossary](/glossary/index.md) - repo-wide domain terms
- [References](/references/index.md) - external material and project research mirrored as concepts

## Subsystems

- [Memory](/memory/index.md) - the one file that holds what the teacher knows about the learner
- [Hosts](/hosts/index.md) - the programs in which the learner talks with the teacher
- [Adapters](/adapters/index.md) - host-adapter shims that normalize host hook JSON to and from canonical lifecycle events
- [Data access layer](/dal/index.md) - persistence boundary: YAML config plus an append-only SQLite event ledger over XDG paths
- [Installer](/installer/index.md) - source-backed, privacy-preserving host setup that detects, plans, applies, and verifies per provider
- [Engine](/engine/index.md) - pure, golden-tested core decision logic: contracts, lifecycle, SRS, scoring, learning modes, progress
- [CLI](/cli/index.md) - the single `tutor` Click entrypoint that user-facing skills shell out to
- [Evals](/evals/index.md) - quality measurement of a language lesson, with a money limit and a public cost ledger

## Guides

- [Configuration](/configuration.md) - the learner folder, the settings in the chat, and the old YAML files
- [Privacy](/privacy.md) - what is stored, who gets it, and how to delete it
- [Troubleshooting](/troubleshooting.md) - faults of the teacher and of the old product, with recovery steps
