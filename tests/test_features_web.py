"""Feature hub: every feature page renders, forms are CSRF-protected and results come from the service layer."""

import pytest

from sve.features_web import FEATURES


@pytest.fixture
def workspace(client, login, db, make_user):
    from sve import tenancy

    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://example.com", authorized=True)
    csrf = login()
    return tenant, site, csrf


def test_hub_and_every_feature_page_render(client, workspace):
    tenant, site, _ = workspace
    hub = client.get(f"/t/{tenant.id}/features")
    assert hub.status_code == 200 and "Everything you can do to be found" in hub.text
    assert hub.text.count('class="fx-card"') == len(FEATURES)
    for key, f in FEATURES.items():
        page = client.get(f"/t/{tenant.id}/features/{key}?site_id={site.id}")
        assert page.status_code == 200, key
        assert f["title"].replace("&", "&amp;") in page.text and "Why it matters" in page.text, key
    assert client.get(f"/t/{tenant.id}/features/nope").status_code == 404


def test_feature_run_shows_result_and_errors(client, workspace):
    tenant, site, csrf = workspace
    url = f"/t/{tenant.id}/features/llms-txt"
    ok = client.post(url, data={"csrf": csrf, "site_id": str(site.id), "mode": "check",
                                "text": "# Acme\n\n## Docs\n- [Guide](https://example.com/g)\n"})
    assert ok.status_code == 200 and "Result" in ok.text and "fx-yes" in ok.text
    gen = client.post(url, data={"csrf": csrf, "site_id": str(site.id), "mode": "generate"})
    assert gen.status_code == 422 and "Run a website audit first" in gen.text
    bad = client.post(f"/t/{tenant.id}/features/connect", data={"csrf": csrf, "site_id": str(site.id), "provider": "perplexity"})
    assert bad.status_code == 422 and "Enter the key" in bad.text
    assert client.post(url, data={"csrf": "wrong", "site_id": str(site.id), "mode": "check", "text": "# A"}).status_code == 403


def test_connect_then_feature_becomes_ready(client, workspace):
    tenant, site, csrf = workspace
    hub = client.get(f"/t/{tenant.id}/features?site_id={site.id}").text
    def card(html):
        i = html.index('class="fx-card" href="/t/' + str(tenant.id) + '/features/keywords')
        return html[i:i + 600]
    assert "Setup needed" in card(hub)
    r = client.post(f"/t/{tenant.id}/features/connect", data={"csrf": csrf, "site_id": str(site.id), "provider": "dataforseo",
                                                             "name": "DFS", "login": "l", "password": "p", "location_codes": "US=2840"})
    assert r.status_code == 200 and "Connected dataforseo" in r.text and 'value="p"' not in r.text
    hub = client.get(f"/t/{tenant.id}/features?site_id={site.id}").text
    assert "Ready" in card(hub)
    page = client.get(f"/t/{tenant.id}/features/keywords?site_id={site.id}").text
    assert "DFS (dataforseo)" in page
