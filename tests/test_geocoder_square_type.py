"""Square/Sq equivalence retains the existing physical-address checks."""
import pytest
from roomquest.forward_geocoder import address_matches, canonical, _street_words_match


def result(**overrides):
    components = dict(number="50", street="Town", suffix="Sq", city="Lima",
                      state_province="OH", zip="45801", country="US")
    components.update(overrides)
    return {"address_components": components, "accuracy_type": "rooftop", "accuracy": 1}


@pytest.mark.parametrize("query,suffix", [
    ("50 Town Square,Lima,OH 45801", "Sq"),
    ("50 Town Sq,Lima,OH 45801", "Square"),
    ("50 Town Square,Lima,OH", "Sq."),
])
def test_terminal_type_equivalence(query, suffix):
    assert address_matches(result(suffix=suffix), query)


@pytest.mark.parametrize("override", [
    {"number": "51"}, {"city": "Findlay"}, {"state_province": "MI"},
    {"street": "Market"}, {"suffix": "Street"}, {"zip": "45802"},
])
def test_existing_identity_checks_remain(override):
    assert not address_matches(result(**override), "50 Town Square,Lima,OH 45801")


def test_only_terminal_type_changes_comparison_not_durable_key():
    assert not _street_words_match("sq town st", "square town st", "oh")
    assert not _street_words_match("town sq room 2", "town square room 2", "oh")
    assert canonical("1 Cooper Square,New York,NY") == "1 cooper square,new york,ny"
    assert canonical("50 Town Sq,Lima,OH") == "50 town sq,lima,oh"
    assert _street_words_match("e second st", "e 2nd st", "oh")
    assert not _street_words_match("w second st", "e 2nd st", "oh")
