import pytest

from app.services.enrichment import (
    classify_source,
    country_from_ip,
    is_bot,
    is_same_site,
    parse_page_url,
    parse_user_agent,
)

CHROME_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
EDGE_WIN = CHROME_WIN + " Edg/131.0.0.0"
SAFARI_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
SAFARI_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15"
CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
ANDROID_TABLET = "Mozilla/5.0 (Linux; Android 13; SM-X700) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
SAMSUNG = "Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/26.0 Chrome/122.0.0.0 Mobile Safari/537.36"
FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
IPAD = "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
OPERA = CHROME_WIN + " OPR/115.0.0.0"


@pytest.mark.parametrize(
    ("ua", "device", "browser", "os"),
    [
        (CHROME_WIN, "desktop", "Chrome", "Windows"),
        (EDGE_WIN, "desktop", "Edge", "Windows"),
        (OPERA, "desktop", "Opera", "Windows"),
        (SAFARI_IPHONE, "mobile", "Safari", "iOS"),
        (SAFARI_MAC, "desktop", "Safari", "macOS"),
        (CHROME_ANDROID, "mobile", "Chrome", "Android"),
        (ANDROID_TABLET, "tablet", "Chrome", "Android"),
        (SAMSUNG, "mobile", "Samsung Internet", "Android"),
        (FIREFOX_LINUX, "desktop", "Firefox", "Linux"),
        (IPAD, "tablet", "Safari", "iPadOS"),
    ],
)
def test_parse_user_agent(ua, device, browser, os):
    info = parse_user_agent(ua)
    assert (info.device, info.browser, info.os) == (device, browser, os)


def test_unknown_ua_falls_back_to_screen_width():
    assert parse_user_agent("SomethingWeird/1.0", 390).device == "mobile"
    assert parse_user_agent("SomethingWeird/1.0", 1920).device == "desktop"
    assert parse_user_agent("SomethingWeird/1.0").device == "unknown"
    assert parse_user_agent(None).browser == "Unknown"


@pytest.mark.parametrize(
    "ua",
    [
        "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 HeadlessChrome/131.0.0.0 Safari/537.36",
        "curl/8.4.0",
        "python-requests/2.32",
        "facebookexternalhit/1.1",
        "",
        None,
    ],
)
def test_bots_detected(ua):
    assert is_bot(ua)


@pytest.mark.parametrize("ua", [CHROME_WIN, SAFARI_IPHONE, FIREFOX_LINUX, SAMSUNG])
def test_real_browsers_not_bots(ua):
    assert not is_bot(ua)


@pytest.mark.parametrize(
    ("referrer", "utm_source", "utm_medium", "expected", "ref_domain"),
    [
        (None, None, None, "direct", None),
        ("", None, None, "direct", None),
        ("https://www.google.com/", None, None, "search", "google.com"),
        ("https://www.google.co.in/search?q=x", None, None, "search", "google.co.in"),
        ("https://duckduckgo.com/", None, None, "search", "duckduckgo.com"),
        ("https://www.bing.com/", None, None, "search", "bing.com"),
        ("https://l.facebook.com/l.php", None, None, "social", "l.facebook.com"),
        ("https://t.co/abc", None, None, "social", "t.co"),
        ("https://www.linkedin.com/feed", None, None, "social", "linkedin.com"),
        ("https://news.ycombinator.com/", None, None, "social", "news.ycombinator.com"),
        ("https://someblog.dev/post", None, None, "referral", "someblog.dev"),
        ("https://notgoogle.com/", None, None, "referral", "notgoogle.com"),
        # internal navigation is not a new source
        ("https://shop.example.com/cart", None, None, "direct", None),
        ("https://www.shop.example.com/cart", None, None, "direct", None),
        # UTM tags win over the referrer
        ("https://someblog.dev/", "newsletter", "email", "referral", "someblog.dev"),
        (None, "google", "cpc", "search", None),
        (None, "facebook", "paid_social", "social", None),
        (None, "newsletter", "email", "referral", "newsletter"),
    ],
)
def test_classify_source(referrer, utm_source, utm_medium, expected, ref_domain):
    info = classify_source(referrer, "shop.example.com", "shop.example.com", utm_source, utm_medium)
    assert info.source == expected
    assert info.referrer_domain == ref_domain


def test_same_site():
    assert is_same_site("shop.example.com", "shop.example.com")
    assert is_same_site("www.shop.example.com", "shop.example.com")
    assert is_same_site("blog.shop.example.com", "shop.example.com")
    assert not is_same_site("evil.com", "shop.example.com")
    assert not is_same_site("notshop.example.com", "shop.example.com")
    assert not is_same_site(None, "shop.example.com")


def test_parse_page_url_strips_query_keeps_utm():
    p = parse_page_url("https://shop.example.com/pricing/?email=a@b.com&utm_source=google&utm_medium=cpc&utm_campaign=x")
    assert p.path == "/pricing"
    assert p.host == "shop.example.com"
    assert (p.utm_source, p.utm_medium, p.utm_campaign) == ("google", "cpc", "x")
    assert "email" not in p.path


def test_parse_page_url_hash_routes():
    assert parse_page_url("https://a.com/#/settings").path == "/#/settings"
    assert parse_page_url("https://a.com/page#section").path == "/page"
    assert parse_page_url("https://a.com").path == "/"


def test_country_lookup():
    assert country_from_ip("8.8.8.8") == "US"
    # Private, loopback and garbage addresses are Unknown, never guessed.
    assert country_from_ip("192.168.1.10") is None
    assert country_from_ip("127.0.0.1") is None
    assert country_from_ip("::1") is None
    assert country_from_ip("not-an-ip") is None
    assert country_from_ip(None) is None
