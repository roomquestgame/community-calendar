import codecs

import pytest
from icalendar import Calendar

from roomquest.publisher_text import decode_text


def calendar(value):
    return (b'BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:one\r\n'
            b'DTSTART:20270101T180000Z\r\nSUMMARY:' + value +
            b'\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n')


@pytest.mark.parametrize('text', ['café', 'books – music', '読書', 'Family 🎨'])
@pytest.mark.parametrize('fold', [b'\r\n ', b'\r\n\t'])
def test_restores_multioctet_folds_without_losing_characters(text, fold):
    raw = text.encode('utf-8')
    for index in range(1, len(raw)):
        payload = calendar(raw[:index] + fold + raw[index:])
        result = decode_text(payload, 'utf-8-sig')
        assert str(Calendar.from_ical(result).walk('VEVENT')[0]['summary']) == text


def test_utf8_bom_and_raw_payload_are_preserved():
    payload = codecs.BOM_UTF8 + calendar(b'caf\xc3\r\n \xa9')
    original = bytes(payload)
    result = decode_text(payload, 'utf-8-sig')
    assert 'café' in result
    assert payload == original


@pytest.mark.parametrize('payload', [
    calendar(b'bad\xff'),
    calendar(b'bad\xe2\r\n x\x80\x93'),
    calendar(b'bad\xe2\n \x80\x93'),
    b'{"title":"caf\xc3\r\n \xa9"}',
    b'<html>caf\xc3\r\n \xa9</html>',
    b'BEGIN:VCALENDAR\r\nSUMMARY:caf\xc3\r\n \xa9',
])
def test_rejects_genuine_encoding_errors_and_noncalendars(payload):
    with pytest.raises(UnicodeDecodeError):
        decode_text(payload, 'utf-8')


def test_valid_text_and_declared_legacy_encoding_are_unchanged():
    payload = calendar(b'Long line\r\n  continues')
    assert decode_text(payload, 'utf-8') == payload.decode('utf-8')
    assert decode_text(b'caf\xe9', 'windows-1252') == 'café'
