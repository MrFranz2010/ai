-- Allow the per-user personal data file (provider, modello, chiave, prompt).
-- Run this in the Supabase SQL Editor before deploying the build that uses it.
-- It is safe to run more than once.
alter table public.app_state drop constraint if exists app_state_key_check;
alter table public.app_state add constraint app_state_key_check check (
  key ~ '^(user/[A-Za-z0-9_.-]+/)?(config\.json|workflows\.json|planner\.json|telegram\.json|google_calendar\.json|chats\.json|memories\.json|api\.json|hub\.json|jobs\.json|usage\.json|push\.json|env\.json|user_data\.json)$'
);
