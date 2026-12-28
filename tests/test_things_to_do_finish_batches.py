"""Large pages are saved in bounded "stage" calls before "finish" (2026-12-23)."""
from roomquest import things_to_do_worker as worker
from roomquest.things_to_do_records import FINISH_BATCH, MAX_PAGE_RECORDS

JOB = "23453960-4229-4b89-a29b-835d895b7c18"
CLAIM = {"job_id": JOB, "lease_token": "62d1e480-7c0f-43b8-bbca-c43b771f1f03"}
HASH = "a" * 64


def records(n):
    return [{"external_id": f"web:sha256:{i:064x}", "title": f"Park {i}"} for i in range(n)]


class Database:
    def __init__(self, stage=None):
        self.calls, self.stage = [], stage

    def __call__(self, action, payload):
        self.calls.append((action, payload))
        n = len(payload["activities"])
        if action == "stage":
            if self.stage:
                return self.stage(len(self.calls))
            return {"status": "staged", "accepted": n, "inserted": n, "updated": 0,
                    "unchanged": 0, "skipped": 0}
        return {"status": "finished", "outcome": payload["status"], "accepted": n,
                "inserted": n, "updated": 0, "unchanged": 0, "skipped": 0, "enqueued": 0}


def test_shared_limits_keep_each_save_small():
    assert FINISH_BATCH == 15 and MAX_PAGE_RECORDS == 150


def test_small_page_is_one_finish():
    db = Database()
    result = worker._finish(db, CLAIM, "success", activities=records(FINISH_BATCH), content_hash=HASH)
    assert [a for a, _ in db.calls] == ["finish"]
    assert result["accepted"] == FINISH_BATCH and "staged_batches" not in result


def test_large_page_is_staged_in_batches_then_finished():
    db = Database()
    items = records(54)
    result = worker._finish(db, CLAIM, "success", activities=items, links=["https://x.test/a"],
                            content_hash=HASH)
    assert [a for a, _ in db.calls] == ["stage", "stage", "stage", "finish"]
    sent = [r for _, p in db.calls for r in p["activities"]]
    assert sent == items
    for action, payload in db.calls[:-1]:
        assert payload["discovered_urls"] == [] and payload["content_hash"] == HASH
        assert len(payload["activities"]) == FINISH_BATCH and payload["status"] == "success"
        assert set(payload) == {"job_id", "lease_token", "status", "content_hash",
                                "activities", "discovered_urls"}
    final = db.calls[-1][1]
    assert len(final["activities"]) == 9 and final["discovered_urls"] == ["https://x.test/a"]
    assert result["accepted"] == 54 and result["inserted"] == 54 and result["staged_batches"] == 3


def test_failed_stage_never_finishes_the_page():
    def stage(n):
        if n == 2:
            raise RuntimeError("canceling statement due to statement timeout")
        return {"status": "staged", "accepted": 15}
    db = Database(stage)
    result = worker._finish(db, CLAIM, "success", activities=records(40), content_hash=HASH)
    assert result == {"status": "finish_unavailable", "job_id": JOB}
    assert [a for a, _ in db.calls] == ["stage", "stage"]


def test_expired_lease_during_staging_is_reported():
    db = Database(lambda n: {"status": "lease_expired"})
    result = worker._finish(db, CLAIM, "success", activities=records(30), content_hash=HASH)
    assert result == {"status": "lease_expired", "job_id": JOB}
    assert [a for a, _ in db.calls] == ["stage"]


def test_failed_pages_never_stage():
    db = Database()
    worker._finish(db, CLAIM, "held", error_code="unusable_activity_page")
    assert [a for a, _ in db.calls] == ["finish"]


def test_complete_listing_cards_do_not_queue_their_own_pages():
    from roomquest.things_to_do_records import annotate, covered_links
    page = "https://example.gov/parks/"
    records = annotate([
        {"title": "A Park", "source_url": "https://example.gov/parks/a-park/", "extracted_from_url": page,
         "location_text": "1 Main St, Town, MD 20878", "evidence_level": "listing"},
        {"title": "B Park", "source_url": "https://example.gov/parks/b-park/", "extracted_from_url": page,
         "location_text": "Town, MD", "evidence_level": "listing"},
        {"title": "C Park", "source_url": page, "extracted_from_url": page,
         "location_text": "3 Main St, Town, MD 20878", "evidence_level": "listing"},
    ])
    links = ["https://example.gov/parks/a-park/", "https://example.gov/parks/b-park/",
             "https://example.gov/parks/page/2/"]
    assert covered_links(links, records) == ["https://example.gov/parks/b-park/",
                                             "https://example.gov/parks/page/2/"]
