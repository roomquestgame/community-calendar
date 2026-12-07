"""Read an exact publisher library record using its registered town/state scope."""
import re
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
from roomquest.ical_venue_address import complete_us_street
from roomquest.venue_research_address import valid_region


def address(soup, url, claim):
    from roomquest.venue_resolver import calendar_building_name, words
    scope = claim.get('research_scope') or {}
    name = claim.get('venue_name') or ''
    building = calendar_building_name(name) or words(name)
    locality, region = scope.get('locality'), scope.get('region')
    if (claim.get('provider') != 'feedzilla_venue_v1' or url != claim.get('evidence_hint')
            or scope.get('scope_version') != 'registered_venue_v1'
            or words(scope.get('venue')) != words(name) or scope.get('country') != 'US'
            or not valid_region('US', region) or not isinstance(locality, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z .'\-]{1,99}", locality)
            or urlsplit(url).hostname not in (scope.get('hosts') or [])
            or not building.endswith(' library')
            or not any(t.get('name', '').lower() == 'generator' and
                       'microsoft sharepoint' in t.get('content', '').lower()
                       for t in soup.select('meta'))):
        return None
    records = []
    for row in soup.select('div.ms-WPBody table tr')[:300]:
        cells = row.find_all('td', recursive=False)
        if not 3 <= len(cells) <= 30 or words(cells[1].get_text(' ', strip=True)) != building:
            continue
        link = cells[0].find('a', href=True)
        if (link is None or link['href'].rstrip('/') != url.rstrip('/')
                or words(link.get_text(' ', strip=True)) != building):
            continue
        records.append(cells)
    if len(records) != 1:
        return None
    candidates, physical = set(), False
    for cell in records[0]:
        # SharePoint publishes these list fields as escaped HTML, not script.
        raw = cell.get_text(' ', strip=True)
        field = BeautifulSoup(raw if raw.lstrip().startswith('<') else '', 'html.parser')
        for frame in field.select('iframe[title][src]'):
            parsed = urlsplit(frame['src'])
            if (words(frame['title']) == building and parsed.scheme == 'https'
                    and parsed.hostname in ('www.google.com', 'maps.google.com')
                    and parsed.path.startswith('/maps/embed')):
                physical = True  # Do not fetch maps or extract their coordinates.
        text = (field.get_text(' ', strip=True) if raw.lstrip().startswith('<') else raw).replace('\u200b', '').strip()
        match = re.fullmatch(r'(?P<street>\d[^,\n]{3,110}),\s*(?P<postal>\d{5}(?:-\d{4})?)', text)
        if match:
            found = complete_us_street(f"{match['street']}, {locality}, {region} {match['postal']}")
            if found:
                candidates.add(found)
    return next(iter(candidates)) if physical and len(candidates) == 1 else None
