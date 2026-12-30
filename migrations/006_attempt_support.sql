-- Record whether a saved attempt was answered without help; NULL means "not recorded".
ALTER TABLE answer_events
  ADD COLUMN support TEXT CHECK (support IN ('independent', 'assisted'));
