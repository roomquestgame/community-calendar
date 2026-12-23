-- Things To Do: batched saving for large pages ("stage" then "finish").
-- Owner request 2026-12-23: fix the Broward 40-record finish timeout and make the
-- pattern reusable for any page with the same problem.
-- Cause: the collector calls the gateway as anon (statement_timeout 3s) and each
-- activity row costs ~80 ms in assign_things_to_do_categories, so one finish
-- with 40 activities ran past 3 s and was cancelled (57014), staging nothing.
-- Fix: a new "stage" action saves one batch of activities under the live lease
-- without finishing the page; the collector sends batches of 15, then the last
-- batch with the ordinary "finish". Same validation, caps, duplicate checks and
-- private staging as finish. At most 8 staged batches per run; counts are kept
-- on the run and added to the finish receipt.
begin;
set local lock_timeout='5s';
set local statement_timeout='60s';

create function pg_temp.ttd_patch(p_proc text, p_needles text[], p_repl text[], p_counts integer[])
returns void language plpgsql as $patch$
declare d text; i integer; n integer;
begin
 d:=pg_get_functiondef(p_proc::regprocedure);
 for i in 1..array_length(p_needles,1) loop
  n:=(length(d)-length(replace(d,p_needles[i],'')))/length(p_needles[i]);
  if n<>p_counts[i] then
   raise exception 'finish-stage drift: % needle % expected % found %',p_proc,i,p_counts[i],n;
  end if;
  d:=replace(d,p_needles[i],p_repl[i]);
 end loop;
 execute d;
end;$patch$;

do $guard$
begin
 if md5(pg_get_functiondef('rq_curator_gateway.things_to_do_autonomous(text,text,jsonb)'::regprocedure))
    is distinct from 'c7e3ad55c1482dbfac34aac39e9da165'
  or md5(pg_get_functiondef('rq_curator_gateway.things_to_do_pilot(text,text,jsonb)'::regprocedure))
    is distinct from 'dca1b1d8c7c336f0d77e34f2eed05cd5' then
  raise exception 'finish-stage predecessor changed';
 end if;
end $guard$;

alter table rq_curator_private.things_to_do_pilot_runs
 add column staged jsonb not null default '{}'::jsonb;

select pg_temp.ttd_patch('rq_curator_gateway.things_to_do_autonomous(text,text,jsonb)',
 array[
  $n$if p_action not in ('claim','finish','status')$n$,
  $n$raise exception 'Only successful pages may stage activities' using errcode='22023';end if;
$n$,
  $n$   v_accepted:=v_accepted+1;
  end loop;
$n$,
  $n$'indexed',v_indexed)||case$n$],
 array[
  $r$if p_action not in ('claim','finish','stage','status')$r$,
  $r$raise exception 'Only successful pages may stage activities' using errcode='22023';end if;
 -- Batched saving (2026-12-23): a stage call carries activities only.
 if p_action='stage' and (v_status<>'success'
  or jsonb_array_length(coalesce(p_payload->'activities','[]'))=0
  or jsonb_array_length(coalesce(p_payload->'discovered_urls','[]'))<>0
  or p_payload ? 'discovered_index_urls' or p_payload ? 'robots_snapshot'
  or p_payload ? 'publisher_wait_unbounded' or p_payload ? 'publisher_crawl_delay_seconds'
  or p_payload ? 'publisher_retry_after_seconds') then
  raise exception 'Invalid staged batch' using errcode='22023';end if;
 if p_action='stage' and jsonb_array_length(coalesce(r.staged->'batches','[]'))>=8 then
  raise exception 'Staged batch limit' using errcode='22023';end if;
$r$,
  $r$   v_accepted:=v_accepted+1;
  end loop;
  if p_action='stage' then
   v_receipt:=jsonb_build_object('accepted',v_accepted,'inserted',v_inserted,'updated',v_updated,
    'unchanged',v_unchanged,'skipped',v_skipped,'skip_reasons',v_skips);
   update rq_curator_private.things_to_do_pilot_runs
    set staged=jsonb_build_object('batches',coalesce(r.staged->'batches','[]')||jsonb_build_array(v_receipt))
    where job_id=r.job_id;
   return jsonb_build_object('status','staged')||v_receipt;
  end if;
$r$,
  $r$'indexed',v_indexed)||case when jsonb_array_length(coalesce(r.staged->'batches','[]'))>0
   then jsonb_build_object('staged_batches',r.staged->'batches') else '{}'::jsonb end||case$r$],
 array[1,1,1,1]);

select pg_temp.ttd_patch('rq_curator_gateway.things_to_do_pilot(text,text,jsonb)',
 array[$n$(p_action='finish' and$n$],array[$r$(p_action in ('finish','stage') and$r$],array[1]);

do $verify$
declare d text:=pg_get_functiondef('rq_curator_gateway.things_to_do_autonomous(text,text,jsonb)'::regprocedure);
begin
 if d not like '%''claim'',''finish'',''stage'',''status''%' or d not like '%Invalid staged batch%'
  or d not like '%return jsonb_build_object(''status'',''staged'')||v_receipt;%'
  or d not like '%''staged_batches''%'
  or pg_get_functiondef('rq_curator_gateway.things_to_do_pilot(text,text,jsonb)'::regprocedure)
     not like '%p_action in (''finish'',''stage'')%' then
  raise exception 'finish-stage verification failed';
 end if;
end $verify$;
commit;
