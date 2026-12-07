"""Use only native response evidence; no second image hunt or network request."""
import pytest
from roomquest.preview_worker import calendar_image
from roomquest.mapsee_adapter import parse_tribe
from icalendar import Calendar

BASE='https://calendar.example.org/event/workshop/'
PIC='https://calendar.example.org/images/workshop.jpg'

def component(value):
 return Calendar.from_ical('BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:workshop\r\nURL:'+BASE+'\r\n'+value+'\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n').walk('VEVENT')[0]

@pytest.fixture(autouse=True)
def no_network(monkeypatch):
 def deny(*a,**k):raise AssertionError('Image extraction must not fetch another URL')
 monkeypatch.setattr('socket.getaddrinfo',deny)
 monkeypatch.setattr('requests.sessions.Session.request',deny)
 monkeypatch.setattr('urllib.request.urlopen',deny)
 from roomquest.collection_window import collection_scope
 with collection_scope({'collection_window':{'version':1,'start':'2030-01-01T00:00:00+00:00','end':'2030-03-02T00:00:00+00:00'}}):
  yield

@pytest.mark.parametrize('html',[
 '<img src="/images/placeholder.svg" data-src="/images/workshop.jpg">',
 '<img data-lazy-src="/images/workshop.jpg">',
 '<img srcset="/images/workshop.jpg 1200w">',
 '<picture><source srcset="/images/workshop.jpg 1200w"><img alt="Workshop"></picture>',
])
def test_ics_retains_image_in_native_html_body(html):
 assert calendar_image(component('X-ALT-DESC;FMTTYPE=text/html:'+html))==PIC

@pytest.mark.parametrize('field',[
 'ATTACH;VALUE=BINARY;ENCODING=BASE64;FMTTYPE=image/jpeg:aGVsbG8=',
 'IMAGE;VALUE=BINARY;ENCODING=BASE64:aGVsbG8=',
])
def test_embedded_binary_is_not_a_relative_image_url(field):
 assert calendar_image(component(field)) is None


def test_wordpress_description_image_is_not_dropped_when_featured_field_absent():
 payload={'id':42,'title':'Community workshop','status':'publish','event_status':'scheduled','timezone':'America/New_York','start_date':'2030-01-10 10:00:00','end_date':'2030-01-10 12:00:00','utc_start_date':'2030-01-10 15:00:00','utc_end_date':'2030-01-10 17:00:00','url':BASE,'image':None,'venue':{'venue':'Actual Hall','address':'12 Main St','city':'Raleigh','state':'NC','geo_lat':35.8,'geo_lng':-78.6}};payload['description']='<p>Make a creation.</p><img data-src="/images/workshop.jpg">'
 [row]=parse_tribe({'events':[payload]},retain_description=True)
 assert row['image_url']==PIC
 assert row['description']=='Make a creation.'

@pytest.mark.parametrize('html',[
 '<img src="/images/one.jpg"><img src="/images/two.jpg">',
 '<img src="http://127.0.0.1/private.jpg">',
 '<img src="data:image/png;base64,AAAA">',
 '<img src="/images/pixel.jpg" width="1" height="1">',
 '<script><img src="/images/workshop.jpg"></script>',
 '<aside><img src="/images/workshop.jpg"></aside>',
])
def test_missing_or_ambiguous_native_image_uses_no_image(html):
 assert calendar_image(component('X-ALT-DESC;FMTTYPE=text/html:'+html)) is None


def test_retired_media_endpoint_performs_no_collection(monkeypatch):
 import io
 import importlib.util
 from pathlib import Path
 path=Path(__file__).parents[1]/'api/media_demand.py'
 spec=importlib.util.spec_from_file_location('retired_media_handler',path)
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 obj=object.__new__(module.handler);obj.wfile=io.BytesIO()
 status=[];obj.send_response=status.append;obj.send_header=lambda *a:None;obj.end_headers=lambda:None
 obj.do_POST()
 assert status==[410]
 assert b'image_discovery_retired' in obj.wfile.getvalue()


def test_geocode_pipeline_never_falls_back_to_old_photo_worker(monkeypatch):
 from roomquest import venue_resolver,forward_geocoder,event_media
 from datetime import datetime,timezone
 class PhotoMinute(datetime):
  @classmethod
  def now(cls,tz=None):return cls(2030,1,1,0,2,tzinfo=timezone.utc)
 monkeypatch.setattr('datetime.datetime',PhotoMinute)
 monkeypatch.setattr(forward_geocoder,'run_batch',lambda **kw:{'geocoded':1})
 monkeypatch.setattr(venue_resolver,'run_batch',lambda **kw:{'resolved':1})
 def forbid(*a,**kw):raise AssertionError('Retired image phase must not check capabilities or run a worker')
 monkeypatch.setattr(event_media,'dedicated_media_ready',forbid)
 monkeypatch.setattr(event_media,'run_batch',forbid)
 result=venue_resolver.run_pipeline()
 assert result['geocoder']=={'geocoded':1} and result['venues']=={'resolved':1}
 assert result['photos']=={'stop_reason':'image_discovery_retired'}
