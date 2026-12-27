from __future__ import annotations

import socket

import pytest

from core.suspilne_news_feed import FeedError, SuspilneNewsAdapter, parse_feed


RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Suspilne</title>
 <item><guid>a</guid><title>Older</title><link>https://suspilne.media/1-old/</link><description><![CDATA[<p>Old lead</p>]]></description><category>World</category><pubDate>Mon, 01 Jan 2024 10:00:00 +0000</pubDate></item>
 <item><guid>b</guid><title>Newest</title><link>https://suspilne.media/3-new/</link><description><![CDATA[<b>New lead</b>]]></description><category>Politics</category><pubDate>Mon, 01 Jan 2024 12:00:00 +0000</pubDate></item>
 <item><guid>b-copy</guid><title>Duplicate link</title><link>https://suspilne.media/3-new/</link><pubDate>Mon, 01 Jan 2024 12:01:00 +0000</pubDate></item>
 <item><guid>evil</guid><title>Not publisher</title><link>https://example.test/story</link><pubDate>Mon, 01 Jan 2024 13:00:00 +0000</pubDate></item>
 <item><guid>c</guid><title>Middle</title><link>https://kyiv.suspilne.media/2-mid/</link><description>Middle lead</description><pubDate>Mon, 01 Jan 2024 11:00:00 +0000</pubDate></item>
 <item><guid>d</guid><title>Fourth</title><link>https://suspilne.media/0-fourth/</link><pubDate>Mon, 01 Jan 2024 09:00:00 +0000</pubDate></item>
</channel></rss>"""


ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom">
 <entry><id>x</id><title>Atom story</title><link href="https://suspilne.media/atom-story/"/><summary>Atom lead</summary><category>News</category><updated>2024-01-02T10:00:00Z</updated></entry>
</feed>"""


def test_rss_is_validated_deduplicated_sorted_and_limited() -> None:
    items = parse_feed(RSS)
    assert [item["title"] for item in items] == ["Newest", "Middle", "Older"]
    assert items[0] == {
        "title": "Newest", "description": "New lead", "category": "Politics",
        "url": "https://suspilne.media/3-new/", "published_at": "2024-01-01T12:00:00Z",
    }
    assert items[1]["category"] == "Новини"


def test_atom_feed_is_supported() -> None:
    item = parse_feed(ATOM)[0]
    assert item["url"] == "https://suspilne.media/atom-story/"
    assert item["category"] == "News"


@pytest.mark.parametrize("document", [b"not xml", b"<html/>", b'<!DOCTYPE rss [<!ENTITY x "bad">]><rss/>'])
def test_invalid_or_unsafe_xml_is_rejected(document: bytes) -> None:
    with pytest.raises(FeedError):
        parse_feed(document)


def test_cache_freshness_stale_fallback_and_unavailable_state() -> None:
    now = [1000.0]
    calls = [RSS, FeedError("offline"), FeedError("offline")]

    def fetcher() -> bytes:
        result = calls.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    adapter = SuspilneNewsAdapter(fetcher=fetcher, clock=lambda: now[0], cache_seconds=10, stale_seconds=30)
    assert adapter.latest()["status"] == "fresh"
    now[0] += 5
    assert adapter.latest()["status"] == "cached"
    assert len(calls) == 2
    now[0] += 6
    stale = adapter.latest()
    assert stale["status"] == "stale"
    assert stale["age_seconds"] == 11
    now[0] += 30
    unavailable = adapter.latest()
    assert unavailable["status"] == "unavailable"
    assert unavailable["items"] == []


def test_timeout_becomes_explicit_unavailable_without_fake_items() -> None:
    def timeout() -> bytes:
        raise socket.timeout("timed out")

    result = SuspilneNewsAdapter(fetcher=timeout).latest()
    assert result["status"] == "unavailable"
    assert result["items"] == []
