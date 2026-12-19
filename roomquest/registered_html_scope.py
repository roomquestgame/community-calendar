"""Narrow source-proven cross-host transports for registered HTML checkpoints."""
from roomquest import camino_eventbrite, registered_html_spektrix

def verified_api_host(url, body, target):
    return (camino_eventbrite.verified_detail_host(url, body, target)
            or registered_html_spektrix.verified_api_host(url, body, target))

def transport_hosts(source, target):
    if camino_eventbrite.event_url_allowed(source, target):
        return ('www.eventbrite.com',)
    return registered_html_spektrix.transport_hosts(source, target)
