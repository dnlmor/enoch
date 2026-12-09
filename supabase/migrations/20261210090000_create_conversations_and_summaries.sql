-- Milestone 7d: saved conversations and per-document summaries.
--
-- A message row is one turn: the user's question and Enoch's verified answer.
-- Citations are stored as a snapshot (filename, pages, excerpt), so a past answer
-- still reads correctly after its document is deleted. Each turn records the
-- documents it searched, because the selection can change during a conversation.

create table public.conversations (
    id          uuid primary key default gen_random_uuid(),
    owner_id    uuid        not null,
    title       text        not null check (char_length(title) between 1 and 200),
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now(),
    unique (id, owner_id)
);

create index conversations_owner_updated_idx
    on public.conversations (owner_id, updated_at desc);

create table public.messages (
    id                   uuid primary key default gen_random_uuid(),
    conversation_id      uuid        not null,
    owner_id             uuid        not null,
    position             integer     not null check (position >= 0),
    question             text        not null check (char_length(question) between 1 and 2000),
    -- The follow-up rewritten as a standalone question, when that was done.
    standalone_question  text,
    answer               text        not null,
    abstained            boolean     not null,
    abstention_reason    text,
    partial              boolean     not null default false,
    not_covered          text,
    citations            jsonb       not null default '[]'::jsonb,
    document_ids         uuid[]      not null check (cardinality(document_ids) > 0),
    created_at           timestamptz not null default now(),
    unique (conversation_id, position),
    foreign key (conversation_id, owner_id)
        references public.conversations (id, owner_id) on delete cascade
);

create table public.document_summaries (
    document_id  uuid primary key,
    owner_id     uuid        not null,
    summary      text        not null,
    citations    jsonb       not null default '[]'::jsonb,
    model        text        not null,
    -- A long document does not fit in one prompt: the summary is built from evenly
    -- spaced passages, and the UI says how many of the document's passages it used.
    passages_used   integer  not null check (passages_used > 0),
    passages_total  integer  not null check (passages_total >= passages_used),
    created_at   timestamptz not null default now(),
    foreign key (document_id, owner_id)
        references public.documents (id, owner_id) on delete cascade
);

-- Closed to Supabase's public Data API like the other tables; the backend
-- connects as the table owner. Version 1.5 adds per-user policies.
alter table public.conversations enable row level security;
alter table public.messages enable row level security;
alter table public.document_summaries enable row level security;
