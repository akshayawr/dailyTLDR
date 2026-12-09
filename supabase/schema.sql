-- The database setup for /ask. Run this ONCE in Supabase:
--   your project > SQL Editor > New query > paste this whole file > Run.
--
-- It creates:
--   1. the "articles" table, where each news article is saved with its embedding
--   2. a search function, match_articles(), that finds the articles closest to a question
--
-- An "embedding" is a list of 768 numbers that describes what a text is about.
-- Texts about similar things get similar numbers, so "closest numbers" means
-- "most related article". pgvector is the Postgres extension that stores
-- these lists (the "vector" type) and measures how close two of them are.

-- 1. Turn on pgvector.
create extension if not exists vector with schema extensions;

-- 2. The articles table.
create table if not exists public.articles (
  id         bigint generated always as identity primary key,
  link       text not null unique,          -- unique, so the same article is never saved twice
  title      text not null,
  source     text not null,                 -- e.g. "CNA"
  added_on   date not null,                 -- the day the bot saw it
  content    text not null,                 -- headline + summary (+ opening paragraphs for brief stories)
  embedding  extensions.vector(768) not null
);

-- An index makes the similarity search fast as the table grows.
-- "cosine" measures how similar two embeddings are by their direction.
create index if not exists articles_embedding_idx
  on public.articles using hnsw (embedding extensions.vector_cosine_ops);

create index if not exists articles_added_on_idx on public.articles (added_on);

-- 3. Security: switch on Row Level Security with NO policies. That blocks the
-- public ("publishable"/"anon") key completely. Only the secret key, which
-- lives in GitHub Secrets and Vercel and never in the code, can read or write.
alter table public.articles enable row level security;

-- Let ONLY the secret key's role (service_role) use the table through the
-- Data API. Needed when "Grant API access to new tables automatically" is
-- switched off (recommended); the public anon/authenticated roles get nothing.
revoke all on table public.articles from anon, authenticated;
grant select, insert, delete on table public.articles to service_role;

-- 4. The search function: the `match_count` articles closest to the question.
-- "<=>" is pgvector's cosine distance (0 = same meaning), so 1 - distance is
-- the similarity (1 = same meaning).
create or replace function public.match_articles(query_embedding extensions.vector(768), match_count int)
returns table (title text, link text, source text, added_on date, content text, similarity float)
language sql stable
set search_path = public, extensions
as $$
  select title, link, source, added_on, content, 1 - (embedding <=> query_embedding) as similarity
  from public.articles
  order by embedding <=> query_embedding
  limit least(match_count, 20);
$$;

-- Only the secret key may call the search function.
revoke execute on function public.match_articles(extensions.vector, int) from public, anon, authenticated;
grant execute on function public.match_articles(extensions.vector, int) to service_role;
