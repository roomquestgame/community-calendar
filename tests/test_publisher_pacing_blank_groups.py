"""Publisher formatting must not weaken crawl-delay or agent precedence."""
import pytest
from roomquest.publisher_pacing import robots_crawl_delay, MAX_PUBLISHER_WAIT

UA = 'RoomQuestCommunityCalendar/0.2 (+https://roomquestapp.vercel.app/)'


def delay(text):
    return robots_crawl_delay(text.splitlines(), UA)


def test_yuma_blank_line_after_agent_keeps_120_seconds():
    assert delay('User-agent: *\n\n  Crawl-delay: 120\n  Disallow: /layouts/\n  Allow: /*') == 120


def test_comments_blank_lines_and_fraction_round_up():
    assert delay('User-agent: *\n# comment\n\nCrawl-delay: 1.2 # seconds\n') == 2


def test_specific_agent_takes_precedence_and_equal_groups_merge():
    assert delay('User-agent: *\nCrawl-delay: 120\nUser-agent: RoomQuest\nCrawl-delay: 3\n'
                 'User-agent: RoomQuestCommunityCalendar\nCrawl-delay: 7\n'
                 'User-agent: RoomQuestCommunityCalendar\nCrawl-delay: 9') == 9


def test_specific_permission_group_does_not_inherit_wildcard_delay():
    assert delay('User-agent: *\nCrawl-delay: 120\nUser-agent: RoomQuestCommunityCalendar\nAllow: /') == 1


def test_agent_only_delay_group_does_not_leak_into_next_agent():
    assert delay('User-agent: RoomQuestCommunityCalendar\nCrawl-delay: 120\nUser-agent: Other\nCrawl-delay: 1') == 120


def test_adjacent_agents_share_directives_despite_blank_line():
    assert delay('User-agent: Other\n\nUser-agent: RoomQuestCommunityCalendar\n\nCrawl-delay: 120') == 120


@pytest.mark.parametrize('value', ['86401', 'NaN', '-1', 'invalid'])
def test_invalid_or_oversize_selected_delay_remains_review_hold(value):
    assert delay('User-agent: *\n\nCrawl-delay: '+value) == MAX_PUBLISHER_WAIT + 1


def test_unmatched_group_and_orphan_delay_do_not_apply():
    assert delay('Crawl-delay: 120\nUser-agent: Other\nCrawl-delay: 120') == 1


def test_cached_raw_policy_reparses_without_network_or_old_derived_delay():
    from roomquest import preview_worker as worker
    from unittest.mock import patch
    host = 'yumalibrary.bibliocommons.com'
    raw = b'User-agent: *\n\n  Crawl-delay: 120\n  Allow: /*\n'
    with patch.dict(worker._robots_cache, {}, clear=True), patch.dict(worker._robots_delays, {}, clear=True):
        assert worker.seed_activity_robots(host, 200, raw)
        assert worker._robots_delays[host] == 120
