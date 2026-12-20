"""Narrow source-proven cross-host transports for registered HTML checkpoints."""
from roomquest import camino_eventbrite, registered_html_spektrix, morristown_imgoing

def verified_api_host(url, body, target):
    return (morristown_imgoing.verified_api_host(url, body, target)
            or camino_eventbrite.verified_detail_host(url, body, target)
            or registered_html_spektrix.verified_api_host(url, body, target))

def transport_hosts(source, target):
    hosts = morristown_imgoing.transport_hosts(source, target)
    if hosts:
        return hosts
    if camino_eventbrite.event_url_allowed(source, target):
        return ('www.eventbrite.com',)
    return registered_html_spektrix.transport_hosts(source, target)
