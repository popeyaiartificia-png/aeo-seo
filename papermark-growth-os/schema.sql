-- Papermark database (Postgres / Supabase). db.py runs this on start; every statement is idempotent.
-- Everything lives in schema "app", which Supabase's public REST API does not expose: only the server's
-- DATABASE_URL connection can read it. RLS is on with no policies as a second lock.
--
-- Layer 1, app storage: app.documents holds one JSONB row per project per store, keyed "AGENCY::PROJECT"
--   (the same key the app already uses), plus one "_meta" row per store for everything not per project.
--   store = 'root'       companies, projects, tasks (the browser workspace)
--           'growth'     audits, rank tracking, blogs, reports, billing
--           'governance' brand facts, prohibited claims, leads, channels, audit chain
--           'keys'       API keys saved in the app (secrets: never select this into a prompt)
-- Layer 2, AI: read-only views that flatten those documents into rows, and app.ai_context(key), which
--   returns one compact JSON object to paste into a prompt as grounding for SEO/AEO work.

create schema if not exists app;

create table if not exists app.documents (
  store      text        not null,
  key        text        not null,
  data       jsonb       not null,
  updated_at timestamptz not null default now(),
  primary key (store, key)
);
alter table app.documents enable row level security;

-- Files the server used to keep in data/ (a container's disk is wiped on every deploy): generated reports
-- (reports/REP-….pdf|json), workspace snapshots (snapshots/….json), and the server's own keys
-- (data/vapid_private.pem for browser push, data/free_audit_signing.key for signed free-audit reports).
create table if not exists app.files (
  name       text        primary key,
  content    bytea       not null,
  updated_at timestamptz not null default now()
);
alter table app.files enable row level security;

-- One row per AI call (llm_gateway): workspace, task, model, tokens, USD, flags. No prompt text. Budgets are summed
-- from it, so they survive deploys.
create table if not exists app.llm_usage (
  id     bigserial   primary key,
  at     timestamptz not null default now(),
  tenant text        not null,
  rec    jsonb       not null
);
create index if not exists llm_usage_tenant_at on app.llm_usage (tenant, at);
create index if not exists llm_usage_at on app.llm_usage (at);
alter table app.llm_usage enable row level security;
revoke all on schema app from public;
do $$ begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on schema app from anon, authenticated';
  end if;
end $$;

-- ---------------------------------------------------------------- AI views (one row per thing, keyed by project)

create or replace view app.v_projects as
select d.key as project_key,
       split_part(d.key, '::', 1) as company_id,
       d.data->>'name' as name,
       d.data->>'domain' as domain,
       d.data->>'industry' as industry,
       d.updated_at
from app.documents d
where d.store = 'root' and d.key <> '_meta' and not coalesce((d.data->>'placeholder')::boolean, false);

create or replace view app.v_brand_facts as
select d.key as project_key, f->>'id' as id, f->>'claim' as claim, f->>'source_url' as source_url,
       nullif(f->>'valid_until', '') as valid_until,
       coalesce((f->>'approved')::boolean, true) as approved
from app.documents d, jsonb_array_elements(coalesce(d.data->'brand_facts', '[]')) f
where d.store = 'governance';

create or replace view app.v_prohibited_claims as
select d.key as project_key, c->>'phrase' as phrase, c->>'reason' as reason
from app.documents d, jsonb_array_elements(coalesce(d.data->'prohibited_claims', '[]')) c
where d.store = 'governance';

create or replace view app.v_keywords as
select d.key as project_key, rp.key as rank_project_id, k->>'keyword' as keyword,
       array(select jsonb_array_elements_text(coalesce(k->'tags', '[]'))) as tags,
       (k->'history'->-1->>'position')::int as position,
       (k->'history'->-2->>'position')::int as previous_position,
       k->'history'->-1->>'url' as ranking_url,
       k->'history'->-1->>'date' as checked_on,
       k->'history'->-1->'features' as serp_features,
       coalesce((k->'history'->-1->>'snippet_owned')::boolean, false) as owns_snippet
from app.documents d,
     jsonb_each(coalesce(d.data->'rank'->'projects', '{}')) rp,
     jsonb_each(coalesce(rp.value->'keywords', '{}')) kw(id, k)
where d.store = 'growth';

create or replace view app.v_blog_posts as
select d.key as project_key, b.key as blog_id, p->>'id' as post_id, p->>'title' as title,
       p->>'status' as status,
       array(select jsonb_array_elements_text(coalesce(p->'tags', '[]'))) as tags,
       left(p->>'body', 400) as excerpt,
       p->>'created_at' as created_at
from app.documents d,
     jsonb_each(coalesce(d.data->'blogs', '{}')) b,
     jsonb_each(coalesce(b.value->'posts', '{}')) po(id, p)
where d.store = 'growth';

create or replace view app.v_audit_runs as
select d.key as project_key, s.key as domain, r->>'id' as run_id, r->>'state' as state,
       (r->>'created_at')::timestamptz as created_at, (r->>'pages')::int as pages,
       r->'scorecard' as scorecard
from app.documents d,
     jsonb_each(coalesce(d.data->'sites', '{}')) s,
     jsonb_each(coalesce(s.value->'runs', '{}')) ru(id, r)
where d.store = 'growth';

-- ---------------------------------------------------------------- one call → prompt-ready JSON
-- select app.ai_context('AG1::P1');
-- Small on purpose: only approved, unexpired facts; the 50 best-ranked keywords; 20 newest posts;
-- the latest completed audit scorecard per domain. Paste the result into the system prompt.

create or replace function app.ai_context(p_key text) returns jsonb
language sql stable as $$
  select jsonb_build_object(
    'project', (select to_jsonb(p) - 'updated_at' from app.v_projects p where p.project_key = p_key),
    'brand_facts', coalesce((select jsonb_agg(jsonb_build_object('claim', claim, 'source', source_url))
                             from app.v_brand_facts
                             where project_key = p_key and approved
                               and (valid_until is null or valid_until >= current_date::text)), '[]'),
    'never_claim', coalesce((select jsonb_agg(phrase) from app.v_prohibited_claims where project_key = p_key), '[]'),
    'keywords', coalesce((select jsonb_agg(jsonb_build_object('keyword', keyword, 'position', position,
                                   'previous', previous_position, 'url', ranking_url, 'owns_snippet', owns_snippet)
                                   order by position nulls last)
                          from (select * from app.v_keywords where project_key = p_key
                                order by position nulls last limit 50) k), '[]'),
    'recent_posts', coalesce((select jsonb_agg(jsonb_build_object('title', title, 'status', status, 'tags', tags)
                                       order by created_at desc)
                              from (select * from app.v_blog_posts where project_key = p_key
                                    order by created_at desc limit 20) b), '[]'),
    'latest_audits', coalesce((select jsonb_agg(jsonb_build_object('domain', domain, 'at', created_at,
                                       'pages', pages, 'scorecard', scorecard))
                               from (select distinct on (domain) * from app.v_audit_runs
                                     where project_key = p_key and state = 'completed'
                                     order by domain, created_at desc) a), '[]')
  );
$$;
