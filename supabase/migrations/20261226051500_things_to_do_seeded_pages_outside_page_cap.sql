-- Things To Do: pages seeded when a window opens no longer count against the
-- window's 40 new-page cap (owner decision 2026-12-26). The cap now limits only
-- pages the crawler discovers on its own. Window migrations mark their seed
-- pages seeded=true.
set local lock_timeout='5s';
set local statement_timeout='60s';

create function pg_temp.ttd_patch(p_proc text, p_hash text, p_needle text, p_repl text, p_count integer)
returns void language plpgsql as $patch$
declare d text; n integer;
begin
 d:=pg_get_functiondef(p_proc::regprocedure);
 if md5(d) is distinct from p_hash then raise exception 'predecessor changed: %',p_proc;end if;
 n:=(length(d)-length(replace(d,p_needle,'')))/length(p_needle);
 if n<>p_count then raise exception 'drift in %: expected % found %',p_proc,p_count,n;end if;
 execute replace(d,p_needle,p_repl);
end;$patch$;

alter table rq_curator_private.things_to_do_pilot_pages
 add column if not exists seeded boolean not null default false;

-- The open evergreen-v13 window seeded these 25 Anne Arundel listing pages.
update rq_curator_private.things_to_do_pilot_pages p set seeded=true
 from rq_curator_private.things_to_do_discovery_policy c
 where c.policy_version='evergreen-v13' and p.policy_version='evergreen-v13'
  and p.discovered_at between c.activated_at - interval '5 seconds' and c.activated_at + interval '1 second';

select pg_temp.ttd_patch('rq_curator_gateway.things_to_do_autonomous(text,text,jsonb)','c77c5f065e7ab4e5a52e77ab645fd596',
 'discovered_at>=c.activated_at)>=40','discovered_at>=c.activated_at and not seeded)>=40',2);
select pg_temp.ttd_patch('rq_curator_private.admit_activity_candidate()','2ce5b9099a157a3a62af9cac47eb8165',
 'discovered_at>=p.activated_at)>=40','discovered_at>=p.activated_at and not seeded)>=40',1);

do $verify$ begin
 if (select count(*) from rq_curator_private.things_to_do_pilot_pages where seeded)<>25 then
  raise exception 'expected 25 seeded v13 pages';end if;
 if pg_get_functiondef('rq_curator_gateway.things_to_do_autonomous(text,text,jsonb)'::regprocedure) not like '%and not seeded)>=40%'
  or pg_get_functiondef('rq_curator_private.admit_activity_candidate()'::regprocedure) not like '%and not seeded)>=40%' then
  raise exception 'page cap not updated';end if;
end $verify$;
