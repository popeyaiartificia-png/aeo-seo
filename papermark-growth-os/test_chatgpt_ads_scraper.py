from chatgpt_ads_scraper import parse_brand, parse_list

LIST = (
    '<li><a class="library-result" aria-label="Dropbox, Inc., dropbox.com, 122 ads" href="/ads-library/dropbox.com">'
    '<span class="library-result_names"><span class="library-result_name">Dropbox, Inc.</span>'
    '<span class="library-result_domain">dropbox.com</span></span><svg></svg>'
    '<span class="library-result_count">122</span></a></li>'
    '<li><a class="library-result" href="/ads-library/levi.com"><span class="library-result_name">Levi&#x27;s</span>'
    '<span class="library-result_count">9</span></a></li>'
)

BRAND = (
    '<script type="application/ld+json">{"@graph":['
    '{"@type":"Organization","@id":"https://www.airops.com/#organization","url":"https://www.airops.com/"},'
    '{"@type":"Organization","@id":"x#advertiser","name":"GEICO","url":"https://geico.com"},'
    '{"@type":"ItemList","itemListElement":[{"item":{"headline":"Free Quotes"}},'
    '{"item":{"headline":"Free Quotes"}},{"item":{"headline":"Bundle"}}]}]}</script>'
    '<dl><dt>Active now</dt><dd>45<!-- --> of <!-- -->1,132</dd><dt>Days active</dt><dd>66</dd>'
    '<dt>7<!-- -->-day activity</dt>'
    '<svg aria-label="Ad appearances per day, last 7 days: 20, 8, 0"></svg></dl>'
)


def test_parse_list():
    assert parse_list(LIST) == [
        {"brand": "Dropbox, Inc.", "domain": "dropbox.com", "ads_observed": 122},
        {"brand": "Levi's", "domain": "levi.com", "ads_observed": 9},
    ]


def test_parse_brand():
    assert parse_brand(BRAND) == {
        "brand": "GEICO", "website": "https://geico.com", "ads_observed": 1132,
        "ads_active": 45, "days_active": 66,
        "ads_last_7d": 28, "top_ads": "Free Quotes | Bundle",
    }
