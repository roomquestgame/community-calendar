"""Read an event item's full WordPress RSS body, with its excerpt as fallback."""
from bs4 import BeautifulSoup

from roomquest.event_description import description


def item_description(item):
    for tag in ('{http://purl.org/rss/1.0/modules/content/}encoded', 'description'):
        raw = item.findtext(tag)
        if not raw:
            continue
        soup = BeautifulSoup(raw, 'html.parser')
        paragraphs = soup.find_all('p')
        if paragraphs:
            footer = paragraphs[-1]
            links = footer.find_all('a', href=True)
            if (len(links) == 2 and links[0]['href'] == item.findtext('link')
                    and ' '.join(footer.stripped_strings).startswith('The post ')
                    and ' appeared first on ' in ' '.join(footer.stripped_strings)):
                footer.decompose()
        narrative = description(str(soup))
        if narrative:
            return narrative
    return ''
