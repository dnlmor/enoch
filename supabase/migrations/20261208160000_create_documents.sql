-- Milestone 2: uploaded documents and their extracted page text.
--
-- Original PDF bytes are NOT stored here: they live in file storage
-- (local disk in Version 1, Supabase Storage from Version 1.5), addressed by
-- storage_key. Extracted text lives in document_pages; chunks (Milestone 3)
-- get their own table.

create table public.documents (
    id              uuid primary key default gen_random_uuid(),
    owner_id        uuid        not null,
    -- Display name only: sanitized, never used to build a file path.
    filename        text        not null check (char_length(filename) between 1 and 255),
    -- Server-generated "<owner_id>/<uuid>.pdf"; unrelated to the uploaded filename.
    storage_key     text        not null unique,
    content_sha256  char(64)    not null,
    size_bytes      bigint      not null check (size_bytes > 0),
    page_count      integer     check (page_count > 0),
    status          text        not null default 'uploaded'
                    check (status in ('uploaded', 'processing', 'ready', 'failed')),
    error_code      text,
    title           text,
    author          text,
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now(),
    -- The same owner cannot upload the same file twice.
    unique (owner_id, content_sha256)
);

create index documents_owner_created_idx on public.documents (owner_id, created_at desc);

create table public.document_pages (
    document_id  uuid    not null references public.documents (id) on delete cascade,
    page_number  integer not null check (page_number > 0),  -- 1-based, as shown to users
    text         text    not null,
    char_count   integer not null check (char_count >= 0),
    primary key (document_id, page_number)
);

-- Closed by default to Supabase's public Data API (no policies yet).
-- The backend connects as the table owner and is not affected.
-- Version 1.5 adds per-user policies.
alter table public.documents enable row level security;
alter table public.document_pages enable row level security;
