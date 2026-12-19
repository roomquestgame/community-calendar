from datetime import datetime, timezone
import pytest
from roomquest import victoria_sitefinity as v
from roomquest import preview_worker
from roomquest.registration_formats import source_key

URL = v.URLS[0]
ID = '130d2285-3a28-4952-8b5f-eacd56461110'
ID2 = 'c94127a8-0bf8-44eb-ada6-a1c2d7772fd7'
PATH = 'events/event/2027/01/26/default-calendar/cowboy-way'
PATH2 = 'events/event/2027/02/11/default-calendar/lecture'
HEADER = '<script>{"timeZoneId":"Central Standard Time"}</script><img alt="Museum of the Coastal Bend header logo">'
FOOTER = '<footer>2200 E Red River Street Victoria, TX 77901</footer>'

class ClockMeta(type):
    def __instancecheck__(cls, value):
        return isinstance(value, datetime)

class FrozenDateTime(datetime, metaclass=ClockMeta):
    @classmethod
    def now(cls, tz=None):
        value=datetime(2026,12,19,12,tzinfo=timezone.utc)
        return value.astimezone(tz) if tz else value.replace(tzinfo=None)

def card(identity=ID, title='Cowboy Way', day='January 26, 2027', summary='5:30-8 p.m. Ranching discussion.', path=PATH):
    return f'<li class="sfeventListItem" data-sf-id="{identity}" data-sf-type="{v.TYPE}"><h2 class="sfeventTitle"><a href="{path}">{title}</a></h2><div class="sfeventMetaInfo">Date(s): {day}</div><div class="sfeventContent">{summary}</div></li>'

def detail(identity=ID,title='Cowboy Way',day='January 26, 2027'):
    return HEADER+f'<div data-sf-id="{identity}" data-sf-type="{v.TYPE}"><h1 class="sfeventTitle">{title}</h1><ul class="sfeventDatesLocationContacts"><li>Date(s): {day}</li></ul><div data-sf-field="Content">Public lecture and discussion at the museum.</div></div>'+FOOTER

@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(v,'datetime',FrozenDateTime)
    monkeypatch.setattr(preview_worker,'datetime',FrozenDateTime)

def run(listing, details=None, **kwargs):
    calls=[]
    details=details or {URL+'/event/2027/01/26/default-calendar/cowboy-way':detail()}
    def fetch(url,accept):
        calls.append(url)
        assert accept=='text/html'
        return details[url]
    rows=v.collect({'feed_url':URL,'source_key':source_key(URL)},fetch,listing=HEADER+listing+FOOTER,**kwargs)
    return rows,calls

def test_real_record_path_preserves_explicit_end_and_omits_unknown_end():
    listing=card()+card(ID2,'Lecture','February 11, 2027 - February 11, 2027','5:30 p.m. Public talk.',PATH2)
    data={URL+'/event/2027/01/26/default-calendar/cowboy-way':detail(),URL+'/event/2027/02/11/default-calendar/lecture':detail(ID2,'Lecture','February 11, 2027 - February 11, 2027')}
    rows,calls=run(listing,data)
    assert len(rows)==2 and len(calls)==2
    assert rows[0]['starts_at']=='2027-01-26T23:30:00+00:00'
    assert rows[0]['ends_at']=='2027-01-27T02:00:00+00:00'
    assert rows[1]['ends_at'] is None
    assert all(r['venue_address']==v.ADDRESS and r['lat'] is None and r['lng'] is None for r in rows)

def test_closure_and_outside_window_do_not_fetch_or_publish():
    rows,calls=run(card()+card(ID2,'CLOSED for Winter Break','December 19, 2026 - January 04, 2027','Closed')+card('850d7e0f-5ce0-4ee4-849a-b58f08250034','Future Lecture','April 08, 2027','5:30 p.m. Talk.',PATH2))
    assert len(rows)==1 and len(calls)==1

@pytest.mark.parametrize('broken',[
    card(day='January 26'),
    card(day='January 26, 2027 - January 27, 2027'),
    card(summary='Evening event'),
    card(summary='10-1 p.m. Ambiguous crossing'),
    card(path='https://other.example/event/2027/01/26/test'),
    card()+card(),
    '<div class="sf_pager">Next</div>'+card(),
])
def test_incomplete_or_ambiguous_listing_is_not_partial_success(broken):
    with pytest.raises(ValueError):
        run(broken)

@pytest.mark.parametrize('bad',[
    detail(day='January 27, 2027'),
    detail(title='Different event'),
    detail().replace('Central Standard Time','Eastern Standard Time'),
    detail().replace('2200 E Red River Street','10 Other Street'),
    detail().replace('Public lecture','Off-site public lecture'),
    detail().replace(ID,ID2),
])
def test_changed_detail_is_a_source_hold(bad):
    with pytest.raises(ValueError):
        run(card(),{URL+'/event/2027/01/26/default-calendar/cowboy-way':bad})

def test_detail_fetch_failure_and_deadline_fail_closed():
    with pytest.raises(KeyError):
        run(card(),{'unexpected':'not used'})
    with pytest.raises(ValueError,match='collection_deadline'):
        run(card(),deadline_at=0)

def test_source_identity_and_url_scope_are_required():
    with pytest.raises(ValueError,match='unregistered_html_source'):
        v.collect({'feed_url':URL,'source_key':'other'},None,listing='')
    with pytest.raises(ValueError,match='unregistered_html_source'):
        v.allowed_hosts('https://www.weldercenter.org/events')

