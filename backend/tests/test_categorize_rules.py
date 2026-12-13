"""DEFAULT_RULES coverage against the descriptor formats of bank and card
feeds. Each case uses the description alone (payee empty), so a match
can't lean on a helpful SimpleFIN payee."""
import re

import pytest

from backend.app.engine.categorize import DEFAULT_RULES, categorize_text


@pytest.fixture(scope="module")
def compiled():
    return [(re.compile(p, re.IGNORECASE), c)
            for _, p, c in sorted(DEFAULT_RULES, key=lambda r: r[0])]


@pytest.mark.parametrize("text, category", [
    # A PayPal merchant purchase must not fall to the priority-90 `paypal`
    # transfer rule, which would also hide it from subscription detection.
    ("PAYPAL DES:PURCHASE ID:GOOGLE YOUTUBE INDN:PAT CO ID:PAYPALSI77", "subscriptions"),
    ("PAYPAL DES:PURCHASE ID:GOOGLE GOOGLE_Y INDN:PAT", "subscriptions"),
    ("PAYPAL DES:INST XFER ID:BATTLE.NET INDN:PAT", "entertainment"),
    ("PAYPAL DES:PURCHASE ID:NINTENDOAME INDN:PAT", "entertainment"),
    ("PAYPAL *CRAFTSHOP 5550100300 CA", "shopping"),
    ("PAYPAL *HULU 5550100300 CA", "subscriptions"),
    # One plan can come under several descriptors: Battle.net with and
    # without its dot, a Google plan as `GOOGLE GOOGLE C` or `GOOGLEPAYME GOO`.
    ("PAYPAL DES:PURCHASE ID:BATTLE NET INDN:PAT", "entertainment"),
    ("PAYPAL DES:PURCHASE ID:GOOGLE GOOGLE C INDN:PAT", "subscriptions"),
    ("PAYPAL DES:INST XFER ID:GOOGLEPAYME GOO INDN:PAT", "subscriptions"),
    # An unknown merchant behind a PayPal purchase is still spend.
    ("PAYPAL DES:INST XFER ID:SOMESHOP INC INDN:PAT", "shopping"),
    # The PayPal fallback ranks below every merchant rule.
    ("PAYPAL *STEAM GAMES 5550100300 WA", "entertainment"),
    ("PAYPAL *DELTA AIR LINES", "travel"),
    ("PAYPAL *GEICO", "insurance"),
    ("PAYPAL *UBER", "transport"),
    # Google Play's concatenated form: no word boundary after `youtube`.
    ("GOOGLE *YouTubePremium g.co/helppay#CA", "subscriptions"),
    ("BLUE POOL SERVICE SPRINGFIELD IL", "home_services"),
    ("GREENFIELD LAWNWORKS", "home_services"),
    ("SPARKLE CLEANING", "home_services"),
    ("AMERICAN0010000000000 United States AZ", "travel"),
    ("WDW RESORT FL", "travel"),
    ("DLR TICKETS CA", "travel"),
    ("DCL BOOKING", "travel"),
    ("THE RITZ-CARLTON", "travel"),
    ("WESTIN HOTELS", "travel"),
    ("LAKE ELECTRIC CO DES:PAYMENT ID:12345", "utilities"),
    ("HARBOR NATURAL GAS", "utilities"),
    # Their neighbours.
    ("DISNEY+", "subscriptions"),
    ("Zelle payment to JANE DOE", "transfer"),
    ("PAYPAL DES:TRANSFER ID:XXXXX", "transfer"),
    ("PAYPAL DES:INST XFER ID:XXXXX00000000 INDN:PAT", "transfer"),
])
def test_descriptor_categorized(compiled, text, category):
    assert categorize_text(text, compiled, direction="out") == category


@pytest.mark.parametrize("text", [
    "AMERICAN EAGLE OUTFITTERS 0123 SPRINGFIELD IL United States",
    "AMERICAN EXPRESS ACH PMT",
])
def test_other_american_merchants_are_not_travel(compiled, text):
    assert categorize_text(text, compiled, direction="out") != "travel"
