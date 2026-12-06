from copy import deepcopy

from roomquest.event_content import attach_original_event_content, original_event_content


SOURCE = {
    "kind": "html", "platform_adapter": "html",
    "timezone": "America/New_York", "publisher_name": "Provider A",
}


def event():
    return {
        "id": "publisher-42", "title": "Community class",
        "description": "Bring a notebook.",
        "starts_at": "2026-12-02T14:00:00+00:00",
        "ends_at": "2026-12-02T15:00:00+00:00",
        "event_url": "https://example.org/events/42",
        "venue_name": "Town Hall", "venue_address": "1 Main St",
        "timezone": "America/New_York", "publisher_categories": ["Class", "Free"],
        "image_url": "https://example.org/events/42.jpg",
    }


def test_provider_label_is_not_part_of_common_event_facts():
    row = event()
    renamed = deepcopy(SOURCE)
    renamed["publisher_name"] = "Provider B"
    assert original_event_content(row, SOURCE) == original_event_content(row, renamed)


def test_event_detail_change_changes_common_event_facts():
    row = event()
    changed = deepcopy(row)
    changed["title"] = "Community class — updated"
    assert original_event_content(row, SOURCE) != original_event_content(changed, SOURCE)


def test_shared_writer_covers_html_json_and_wordpress_rss_only_once():
    for source in (
        SOURCE,
        {"kind": "json", "platform_adapter": "wordpress", "timezone": "UTC"},
        {"kind": "rss", "platform_adapter": "wordpress", "timezone": "UTC"},
    ):
        rows = [event()]
        attach_original_event_content(rows, source)
        first = deepcopy(rows[0]["collector_event_content_v1"])
        source["publisher_name"] = "Renamed provider"
        attach_original_event_content(rows, source)
        assert rows[0]["collector_event_content_v1"] == first


def test_local_publisher_schedule_is_preserved_without_provider_metadata():
    row = event()
    row["starts_at"] = "2026-12-02T09:00:00"
    row["ends_at"] = "2026-12-02T10:00:00"
    facts = original_event_content(row, SOURCE)["facts"]
    assert facts["starts_at_local"] == "2026-12-02T09:00:00"
    assert facts["ends_at_local"] == "2026-12-02T10:00:00"
    assert "starts_at_utc" not in facts
    assert "publisher_name" not in facts


def test_unsupported_writer_does_not_leak_unknown_envelope_to_legacy_rpc():
    rows = [event()]
    attach_original_event_content(rows, {"kind": "rss", "platform_adapter": "library"})
    assert "collector_event_content_v1" not in rows[0]



def test_publisher_cost_registration_audience_and_people_are_event_facts():
    row = event()
    row['publisher_details'] = {
        'cost': '$10 admission', 'standard_fee': 10, 'is_free': False,
        'registration': 'Reserve a place', 'registration_required': True,
        'registration_urls': ['https://example.org/register'],
        'audience': ['Adults'], 'children_welcome': False,
        'organizer_name': 'Publisher Book Club', 'organizer_url': 'https://example.org/club',
        'performer_names': ['Author'], 'attendance_mode': 'in_person',
    }
    facts = original_event_content(row, SOURCE)['facts']
    assert facts['cost_text'] == '$10 admission'
    assert facts['standard_fee'] == 10
    assert facts['registration_required'] is True
    assert facts['audience'] == ['Adults']
    assert facts['publisher_details']['organizer_name'] == 'Publisher Book Club'
    for key, value in [('cost', '$12 admission'), ('registration_required', False),
                       ('audience', ['Families']), ('organizer_name', 'Changed club'),
                       ('performer_names', ['Other author'])]:
        changed = deepcopy(row)
        changed['publisher_details'][key] = value
        assert original_event_content(changed, SOURCE) != original_event_content(row, SOURCE)


def test_ttl_versions_provider_labels_and_enrichment_never_enter_common_facts():
    row = event()
    original = original_event_content(row, SOURCE)
    changed = deepcopy(row)
    changed.update(expires_at='2099-01-01', last_seen_at='2099-01-01',
                   provider_label='Other', processor_version=999, lat=10, lng=20,
                   location_method='eventquest_geocoded')
    changed['publisher_details'] = {'refresh_minutes': 10080, 'provider_label': 'Other',
                                    'worker_lease': 'lease', 'image_candidate_only': 'https://example.org/default.jpg'}
    assert original_event_content(changed, {**SOURCE, 'refresh_minutes': 10080}) == original


def test_registration_options_exclude_processing_metadata():
    row = event()
    row['publisher_details'] = {'registration_options': [
        {'label': 'Adult', 'price': 5, 'currency': 'USD', 'refresh_minutes': 5760,
         'worker_status': 'pending'},
    ]}
    facts = original_event_content(row, SOURCE)['facts']
    assert facts['registration_options'] == [{'label': 'Adult', 'price': 5, 'currency': 'USD'}]
    changed = deepcopy(row)
    changed['publisher_details']['registration_options'][0].update(refresh_minutes=10080, worker_status='done')
    assert original_event_content(changed, SOURCE)['facts'] == facts


def test_existing_specialized_publisher_envelope_is_never_replaced():
    row = event()
    row['collector_event_content_v1'] = {'version': 1, 'event_id': 'original-id',
                                       'facts': {'publisher_status': 'cancelled'}}
    expected = deepcopy(row['collector_event_content_v1'])
    attach_original_event_content([row], SOURCE)
    assert row['collector_event_content_v1'] == expected


def test_explicit_all_day_publisher_dates_are_preserved_without_inventing_a_timezone_conversion():
    row = event() | {"is_all_day": True, "all_day_start_date": "2026-12-20",
                     "all_day_end_date_exclusive": "2026-12-21"}
    facts = original_event_content(row, SOURCE)["facts"]
    assert facts["is_all_day"] is True
    assert facts["all_day_start_date"] == "2026-12-20"
    assert "starts_at_utc" not in facts and "starts_at_local" not in facts
    assert original_event_content(row | {"all_day_end_date_exclusive": None}, SOURCE) is None


def test_invalid_fee_numbers_do_not_break_canonical_input():
    for value in (float("nan"), float("inf"), "Free", ""):
        facts = original_event_content(event() | {"publisher_details": {"standard_fee": value}}, SOURCE)["facts"]
        assert "standard_fee" not in facts
