-- Milestone 8d: the optional "Beyond your documents" section (the model's general
-- knowledge, unchecked against the documents) is kept with its turn, apart from the
-- verified answer. Null when the user did not ask for it. Never used as history.
alter table public.messages add column if not exists beyond_documents text;
