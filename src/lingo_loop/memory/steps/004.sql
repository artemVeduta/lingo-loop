-- A turn can be of a run or a person that is not of the lesson, so its reply is not stored.
ALTER TABLE chats DROP COLUMN turn;
ALTER TABLE chats ADD COLUMN turn TEXT NOT NULL DEFAULT 'learner'
    CHECK (turn IN ('learner', 'opener', 'other'));
