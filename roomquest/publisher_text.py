"""Lossless decoding for bounded publisher responses."""
import codecs
import re


def decode_text(payload, encoding, *, errors='strict'):
    try:
        return payload.decode(encoding, errors=errors)
    except UnicodeDecodeError:
        # RFC 5545 section 3.1 explicitly requires restoring UTF-8 sequences
        # split by content-line folding. Only a complete calendar envelope and
        # declared UTF-8 may use this recovery. Never replace malformed bytes,
        # change another format, or alter the raw bytes used for receipts.
        body = payload.removeprefix(codecs.BOM_UTF8)
        if (errors != 'strict' or codecs.lookup(encoding).name not in ('utf-8', 'utf-8-sig')
                or not body.startswith(b'BEGIN:VCALENDAR\r\n')
                or not body.rstrip(b'\r\n').endswith(b'\r\nEND:VCALENDAR')):
            raise
        unfolded = re.sub(br'\r\n[ \t]', b'', payload)
        return unfolded.decode(encoding, errors='strict')
