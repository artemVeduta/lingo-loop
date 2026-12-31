CREATE TABLE chats (
    id INTEGER PRIMARY KEY,
    host TEXT NOT NULL CHECK (host IN (
        'claude_code', 'codex', 'hermes', 'openclaw', 'orca', 'opencode', 'old_lingo_loop'
    )),
    host_chat_id TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    state_at TEXT,
    state_day TEXT,
    turn TEXT NOT NULL DEFAULT 'learner' CHECK (turn IN ('learner', 'opener')),
    channel TEXT NOT NULL DEFAULT 'app' CHECK (channel IN ('app', 'telegram')),
    UNIQUE (host, host_chat_id),
    CHECK ((state_at IS NULL) = (state_day IS NULL))
);

CREATE TABLE messages (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL REFERENCES chats (id),
    host_message_id TEXT NOT NULL,
    origin TEXT NOT NULL CHECK (origin IN ('live', 'imported', 'moved')),
    state TEXT NOT NULL DEFAULT 'unchecked' CHECK (state IN (
        'unchecked', 'checked', 'not_evidence', 'unknown_form', 'forgotten'
    )),
    text TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    day TEXT NOT NULL,
    batch INTEGER,
    UNIQUE (chat_id, host_message_id),
    CHECK (origin = 'imported' OR batch IS NULL)
);

CREATE TABLE items (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('pattern', 'word')),
    key TEXT NOT NULL,
    label TEXT NOT NULL,
    tag TEXT CHECK (tag IN (
        'articles', 'prepositions', 'tense', 'verb_form', 'agreement', 'countability',
        'pronouns', 'word_order', 'vocabulary', 'collocation', 'spelling', 'punctuation',
        'uncategorized'
    )),
    meaning TEXT,
    sentence TEXT,
    source TEXT,
    added_by TEXT CHECK (added_by IN ('learner', 'teacher', 'moved')),
    message_id INTEGER REFERENCES messages (id) ON DELETE SET NULL,
    first_due TEXT,
    created_day TEXT NOT NULL,
    UNIQUE (kind, key),
    CHECK ((kind = 'pattern') = (tag IS NOT NULL)),
    CHECK ((kind = 'word') = (added_by IS NOT NULL)),
    CHECK (kind = 'word' OR (meaning IS NULL AND sentence IS NULL AND source IS NULL))
);

CREATE TABLE uses (
    id INTEGER PRIMARY KEY,
    item_id INTEGER REFERENCES items (id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL REFERENCES messages (id),
    result TEXT NOT NULL CHECK (result IN ('right', 'wrong')),
    quote TEXT NOT NULL,
    better TEXT,
    changes_meaning INTEGER NOT NULL DEFAULT 0 CHECK (changes_meaning IN (0, 1)),
    unaided INTEGER NOT NULL CHECK (unaided IN (0, 1)),
    old_tag TEXT CHECK (old_tag IN (
        'articles', 'prepositions', 'tense', 'verb_form', 'agreement', 'countability',
        'pronouns', 'word_order', 'vocabulary', 'collocation', 'spelling', 'punctuation',
        'uncategorized'
    )),
    note TEXT,
    UNIQUE (message_id, item_id, result, quote),
    CHECK (item_id IS NOT NULL OR (result = 'wrong' AND old_tag IS NOT NULL)),
    CHECK (result = 'wrong' OR better IS NULL)
);

CREATE TABLE facts (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('interest', 'goal', 'story', 'situation', 'wish')),
    text TEXT NOT NULL,
    on_day TEXT,
    message_id INTEGER REFERENCES messages (id),
    created_at TEXT NOT NULL,
    closed_at TEXT
);

CREATE TABLE levels (
    id INTEGER PRIMARY KEY,
    skill TEXT NOT NULL CHECK (skill IN ('reading', 'listening', 'writing', 'speaking')),
    band TEXT NOT NULL CHECK (band IN ('A1', 'A2', 'B1', 'B2', 'C1', 'C2')),
    source TEXT NOT NULL CHECK (source IN ('test', 'texts')),
    test_name TEXT,
    taken_on TEXT,
    unaided_task INTEGER NOT NULL DEFAULT 0 CHECK (unaided_task IN (0, 1)),
    message_id INTEGER NOT NULL REFERENCES messages (id),
    created_at TEXT NOT NULL,
    CHECK (source = 'test' OR (test_name IS NULL AND taken_on IS NULL))
);

CREATE TABLE teacher_texts (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL REFERENCES chats (id),
    kind TEXT NOT NULL CHECK (kind IN ('reply', 'opener')),
    text TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    day TEXT NOT NULL
);

CREATE TABLE settings (
    name TEXT NOT NULL PRIMARY KEY CHECK (name IN (
        'native_language', 'time_zone', 'target_level', 'openers', 'opener_hour', 'corrections',
        'import_counts', 'import_offer', 'test_offer', 'new_test_offer', 'language_question',
        'import_consent', 'bot_notice'
    )),
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
