-- Security advisor (lints 0028/0029): public.rls_auto_enable() is a SECURITY DEFINER
-- function that the anon and authenticated roles may execute through the Data API
-- (/rest/v1/rpc/rls_auto_enable). It is Supabase's event-trigger function that turns
-- on row-level security for new tables (the "automatic RLS" project setting); it is
-- not ours and is not meant to be called by clients.
--
-- Event-trigger functions cannot be called directly, so the practical risk is low,
-- but nobody outside the database needs EXECUTE on it. The owner keeps it. The
-- `ensure_rls` event trigger is expected to keep working (trigger firing is not an
-- EXECUTE call); docs/security.md describes how to confirm it after pushing.
--
-- The function (and the anon/authenticated roles) exist only on Supabase. Plain
-- Postgres, used by CI and the evaluation database, has neither, so the revoke runs
-- only where the function exists.
do $$
begin
  if to_regprocedure('public.rls_auto_enable()') is not null then
    revoke execute on function public.rls_auto_enable() from public, anon, authenticated;
  end if;
end
$$;
