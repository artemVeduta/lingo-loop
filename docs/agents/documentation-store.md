---
type: Convention
title: Documentation store rules for agents
description: How an agent finds, cites, and records knowledge in this bundle.
timestamp: 2026-12-30
---

# Documentation store rules for agents

The [documentation lifecycle policy](/conventions/documentation.md) is the source of truth
for frontmatter, types, reserved files, and the create, update, and supersede flow. This
concept adds only what an agent needs to work with the bundle.

## Read

- Read the [bundle index](/index.md), then this concept, then the lifecycle policy.
- Before work in an area, read the index of its subsystem, the related
  [decisions](/decisions/index.md) and [specifications](/specifications/index.md), and the
  [glossary](/glossary/index.md).
- Search by filename and full text. There is no search by meaning, so a search with no
  result does not prove that a concept is absent. Read the index of the section too.
- When a doc and the code disagree about current behavior, the code is correct. Report the
  difference.

## Scope

There is one bundle. Knowledge for the whole repo goes in a top-level section. Knowledge for
one subsystem goes below that subsystem.

## Cite

- The handle of a concept is its file path. Inside the bundle, use the bundle-relative link.
- In a ticket, a commit message, or a pull request, write one line: the path from the repo
  root, the title, and why it applies.
- A path does not survive a move. Do not move a concept; supersede it, so the old path stays.

## Write

- An ordinary file edit is the write mechanism. Use the `docs-add` skill for a new concept.
  Edit the file directly to amend one.
- A write is complete when the parent `index.md` and `log.md` are updated and
  `npm run docs:validate` shows no error.
- Record a term as one `Glossary` file. Record an architectural choice as one `Decision`
  file, with the body that the lifecycle policy gives.
- The filename is the kebab-case title, never a sequence number. When the file exists, amend
  it; do not make a second one.
- Amend a `Decision` with a dated entry under `# Amendments`. To replace a concept, use the
  supersede keys of the lifecycle policy.

## Use

- Use each term as the glossary defines it.
- When a concept does not exist, continue without a report. Write it when its knowledge exists.
- When your output contradicts a recorded decision, name the decision and say why it is worth
  a new look. Do not override it silently.

## Boundary

The bundle holds knowledge that stays true after a ticket ends. Tickets, ticket specs, and
maps stay in the tracker. Plans, prototypes, and run state stay outside the bundle. A
`Specification` here describes how the system works, not the work of one ticket.
