-- Milestone 3: retrieval chunks with their embeddings.
--
-- Chunks are derived data: they can always be rebuilt from document_pages.
-- Deleting a document deletes its chunks (cascade).

-- Lets chunks reference (document id, owner) together, so a chunk can never
-- carry a different owner than its document.
alter table public.documents
    add constraint documents_id_owner_key unique (id, owner_id);

alter table public.documents
    add column chunk_count integer check (chunk_count >= 0);

create table public.chunks (
    id               uuid primary key default gen_random_uuid(),
    document_id      uuid        not null,
    owner_id         uuid        not null,
    chunk_index      integer     not null check (chunk_index >= 0),
    -- 1-based page numbers the chunk covers (more than one if it crosses a page break).
    page_numbers     integer[]   not null check (cardinality(page_numbers) > 0),
    text             text        not null,
    token_count      integer     not null check (token_count between 1 and 512),
    embedding        extensions.vector(384) not null,
    embedding_model  text        not null,
    -- Keyword index for hybrid search (Milestone 7).
    fts              tsvector generated always as (to_tsvector('english', text)) stored,
    created_at       timestamptz not null default now(),
    unique (document_id, chunk_index),
    foreign key (document_id, owner_id)
        references public.documents (id, owner_id) on delete cascade
);

-- Every retrieval filters by owner (and usually document) first.
create index chunks_owner_document_idx on public.chunks (owner_id, document_id);
-- Approximate nearest-neighbour search on normalised vectors (cosine distance).
create index chunks_embedding_hnsw_idx on public.chunks
    using hnsw (embedding extensions.vector_cosine_ops);
create index chunks_fts_idx on public.chunks using gin (fts);

alter table public.chunks enable row level security;
