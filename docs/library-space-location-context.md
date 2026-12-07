# Shared calendar space resolution

Named library spaces (history/study/reading/computer/training rooms, commons,
makerspace) can reuse an explicitly named registered library's evidence. Room
labels may contain that library's own name; a different branch name is rejected.

An explicit physical building before an administrative library campus retains
the physical building: `Coleman-Bush Building, Larry R. Jackson Branch Library`
must resolve Coleman-Bush, never the branch. `Arts & Crafts Room at Kelly Rec
Complex, Kelly Branch Library` explicitly names its physical host; the generic
abbreviation `Rec` is normalized to `Recreation` for exact contact-card matching.

Municipal venue cards strip duplicate punctuation between address lines. Named
directory cards bind their own displayed address; the directory office and
other venue cards cannot supply the street. Map link text is evidence on the
publisher's page; no map service is fetched and map coordinates are not parsed.

Focused tests cover positive bindings, other branches, administrative-campus
misbinding, card ambiguity and retained full occurrence identities. No source
IDs, street addresses, coordinates or Lakeland host exceptions are in collector
logic. Existing robots, publisher pacing and geocoder verification remain.
