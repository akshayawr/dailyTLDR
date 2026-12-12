-- The database setup for /ask. Run this in Supabase:
--   your project > SQL Editor > New query > paste this whole file > Run.
-- Run it again whenever this file changes. That's safe: it only adds what's
-- missing, and never deletes your articles.
--
-- It creates:
--   1. the "articles" table, where each news article is saved with its embedding
--   2. the search function, search_articles(), which looks for articles both by
--      meaning (embeddings) and by exact words: "hybrid search"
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

-- 4. The old search function: meaning only. The bot falls back to it if
-- search_articles() (below) hasn't been created yet.
-- It returns the `match_count` articles closest to the question.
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

-- 5. Keyword search. "words" is the article's text broken into searchable words
-- ("rising" and "rises" both become "rise"; "the" and "of" are dropped).
-- Postgres fills it in by itself, for old articles too.
alter table public.articles add column if not exists words tsvector
  generated always as (to_tsvector('english'::regconfig, title || ' ' || content)) stored;
create index if not exists articles_words_idx on public.articles using gin (words);

-- 6. Hybrid search. Embeddings are good at meaning ("train tickets" finds "MRT
-- fares") but can miss exact names; keywords are the opposite. So this returns
-- the top `match_count` articles from EACH, with the position (rank) they came
-- in. tldr/news/ask.py combines the two rankings.
--
-- A keyword counts for more the rarer it is: "Bumitama" says much more about
-- what you want than "Singapore", which is in most articles.
--
-- `since` (optional) only searches articles saved on or after that date.
create or replace function public.search_articles(
  query_embedding extensions.vector(768), query_text text, match_count int, since date default null)
returns table (title text, link text, source text, added_on date, content text,
               similarity float, meaning_rank int, keyword_rank int)
language sql stable
set search_path = public, extensions
as $$
  with pool as materialized (
    select a.id, a.words, 1 - (a.embedding <=> query_embedding) as similarity
    from articles a
    where since is null or a.added_on >= since
  ),
  by_meaning as (
    select p.id, row_number() over (order by p.similarity desc, p.id) as place from pool p
  ),
  -- The question's words, each written the way Postgres searches for them.
  terms as (
    select ('''' || replace(replace(t.lexeme, '\', '\\'), '''', '''''') || '''')::tsquery as term
    from unnest(to_tsvector('english'::regconfig, query_text)) as t
  ),
  hits as (
    select p.id, t.term from pool p join terms t on p.words @@ t.term
  ),
  weights as (
    select h.term, ln(1 + (select count(*) from pool)::float / count(*)) as weight
    from hits h group by h.term
  ),
  by_keyword as (
    select h.id, row_number() over (order by sum(w.weight) desc, max(p.similarity) desc, h.id) as place
    from hits h join weights w on w.term = h.term join pool p on p.id = h.id
    group by h.id
  )
  select a.title, a.link, a.source, a.added_on, a.content,
         p.similarity, m.place::int, k.place::int
  from pool p
  join articles a on a.id = p.id
  join by_meaning m on m.id = p.id
  left join by_keyword k on k.id = p.id
  where m.place <= least(match_count, 50) or k.place <= least(match_count, 50)
  order by m.place;
$$;

revoke execute on function public.search_articles(extensions.vector, text, int, date) from public, anon, authenticated;
grant execute on function public.search_articles(extensions.vector, text, int, date) to service_role;

-- 7. Tell the Data API that something new was added, so it can be used right away.
notify pgrst, 'reload schema';
