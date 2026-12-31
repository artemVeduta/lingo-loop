# Memory

The memory of the one teacher: one SQLite file in the learner folder. The code is
`src/lingo_loop/memory/`, and its interface is `memory/__init__.py`.

## What it does

- `memory/events.py` saves each hook event and gives the state text.
- `memory/text_filter.py` removes secrets and large pastes before a new message is saved.
- `memory/remember.py` stores what the teacher reports, and `memory/forget.py` removes what
  the learner asks to remove, also the copies in `backups/`. A delete also writes the file
  again. When that is not possible, the next `remember` or `forget` does it.
- `memory/state_text.py` makes the text that tells the model what the memory knows.
- `memory/items.py` reads each pattern and saved word with its uses, and chooses the items that
  return.
- `memory/schedule.py` computes from the unaided uses when an item returns and when it is learned.
- `memory/recall.py` answers the `recall` tool.
- `memory/steps/` has the structure. `memory/numbers.py` has each limit and count.

## Concepts

- [A new memory file](/decisions/new-memory-file.md) - why only events are stored
- [The one teacher](/specifications/one-teacher.md) - the seams of the memory
- [Glossary](/glossary/index.md) - message, item, use, mistake, fact and the other terms
