-- Enable pgvector for chunk embeddings (Milestone 4 creates the tables that use it).
-- Supabase keeps extensions in the "extensions" schema, not "public".
create extension if not exists vector with schema extensions;
