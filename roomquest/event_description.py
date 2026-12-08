"""Bound publisher narrative without copying site navigation or inventing prose."""
import re
from html import unescape
from bs4 import BeautifulSoup


_URL_ONLY = re.compile(r'https?://[^\s<>]+(?:\s+https?://[^\s<>]+)*', re.I)
# Some WordPress event exports contain Visual Composer layout instead of its
# rendered HTML. Remove only known controls, retaining the enclosed narrative.
_VISUAL_COMPOSER_SHORTCODE = re.compile(
    r'\[/?(?:vc_section|vc_row|vc_row_inner|vc_column|vc_column_inner|'
    r'vc_column_text|vc_custom_heading|vc_empty_space|vc_separator|'
    r'vc_single_image|vc_button|vc_btn|vc_icon)(?=[\s/\]])[^\[\]]*\]',
    re.I,
)
# Divi controls observed in Hurrdat's event narrative, not arbitrary et_pb tags.
_DIVI_SHORTCODE = re.compile(
    r'\[/?(?:et_pb_section|et_pb_row|et_pb_column|et_pb_text|et_pb_code)'
    r'(?=[\s/\]])[^\[\]]*\]',
    re.I,
)


MAX_EVENT_DESCRIPTION_CHARACTERS = 12000


def description(value, *, limit=MAX_EVENT_DESCRIPTION_CHARACTERS):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise ValueError('invalid_event_description')
    if _URL_ONLY.fullmatch(value.strip()):
        return ''
    # TEC JSON-LD encodes the HTML narrative as entities. Decode before parsing,
    # otherwise BeautifulSoup turns &lt;p&gt; into literal tags in its text output
    # and the native-content validator correctly rejects the entire collection.
    # Bound repeated publisher escaping; never execute the decoded markup.
    for _ in range(3):
        decoded = unescape(value)
        if decoded == value:
            break
        value = decoded
    value = _VISUAL_COMPOSER_SHORTCODE.sub('\n', value)
    value = _DIVI_SHORTCODE.sub('\n', value)
    soup = BeautifulSoup(value, 'html.parser')
    for node in soup.select('script, style, template, noscript, nav, .post-navigation, .navigation, .sharedaddy'):
        node.decompose()
    text = '\n'.join(re.sub(r'[\t\r\f\v ]+', ' ', line).strip()
                     for line in soup.get_text('\n').splitlines() if line.strip())
    if _URL_ONLY.fullmatch(text):
        return ''
    return text[:limit]


def _calendar_description(item, title, *, preserve_primary, source_value):
    """Return one occurrence's best compatible narrative or its original field."""
    value = item.get("DESCRIPTION", "")
    raw = str(value)
    alternatives = []
    for field in ("X-ALT-DESC", "STYLED-DESCRIPTION"):
        values = item.get(field, [])
        for candidate in values if isinstance(values, list) else [values]:
            params = getattr(candidate, "params", {})
            media = str(params.get("FMTTYPE", "")).partition(";")[0].strip().lower()
            if media != "text/html" or str(params.get("VALUE", "TEXT" if field == "X-ALT-DESC" else "")).upper() != "TEXT":
                continue
            if params.get("ENCODING") or params.get("LANGUAGE") and getattr(value, "params", {}).get("LANGUAGE") and (
                    str(params["LANGUAGE"]).casefold() != str(value.params["LANGUAGE"]).casefold()):
                continue
            alternatives.append(candidate)
    if preserve_primary and not alternatives:
        return raw if source_value else raw.strip()[:MAX_EVENT_DESCRIPTION_CHARACTERS]
    primary = description(raw)
    normalized_title = " ".join(str(title).split()).casefold()
    primary_key = " ".join(primary.split()).casefold()
    choices = []
    for value in alternatives:
        candidate = description(str(value))
        candidate_key = " ".join(candidate.split()).casefold()
        if not candidate_key or candidate_key == normalized_title:
            continue
        # An abbreviated publisher teaser sometimes ends with an ellipsis that
        # isn't present in its expanded text. Keep conflicting translations or
        # different subjects from replacing an intact primary narrative.
        prefix = re.sub(r"(?:\.{3}|…)$", "", primary_key).rstrip()
        extends = (len(candidate_key) > len(primary_key) and
                   (primary_key in candidate_key or (prefix != primary_key and len(prefix) >= 16 and candidate_key.startswith(prefix))))
        if primary_key and primary_key != normalized_title and not extends:
            continue
        # Some specialized adapters read venue/detail links from the primary.
        # Keep that field intact if the alternate would remove this evidence.
        if preserve_primary and any(link not in candidate for link in re.findall(r"""https?://[^\s<>"']+""", raw)):
            continue
        choices.append((candidate_key, str(value) if source_value else candidate))
    if choices:
        richest_key, richest = max(choices, key=lambda choice: len(choice[0]))
        if all(key in richest_key for key, _ in choices):
            return richest
    if source_value:
        return raw
    return raw.strip()[:MAX_EVENT_DESCRIPTION_CHARACTERS] if preserve_primary else primary


def calendar_description(item, title="", *, preserve_primary=False):
    """Return the event narrative for a common collector record."""
    return _calendar_description(item, title, preserve_primary=preserve_primary, source_value=False)


def calendar_description_input(item):
    """Preserve complete source markup for adapters with their own validators and limits."""
    return _calendar_description(item, item.get("SUMMARY", ""), preserve_primary=True, source_value=True)
