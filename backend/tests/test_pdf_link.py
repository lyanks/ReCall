import socket

import httpx
import pytest

from app.modules.files import extract as file_formats
from app.modules.ingestion import fetch
from app.modules.ingestion.adapters import PdfLinkExtractor

from test_files import make_pdf

PUBLIC = "93.184.216.34"
REAL_CLIENT = httpx.Client


def serve(monkeypatch, handler, ips=None):
    """Fake DNS (host -> ip, default a public one) and a fake web server, so tests never touch the network."""
    ips = ips or {}

    def resolve(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ips.get(host, PUBLIC), port))]

    monkeypatch.setattr(fetch.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(fetch.httpx, "Client", lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(handler), **kw))


def test_pdf_link_text_is_extracted(monkeypatch):
    pdf = make_pdf(["Merge sort splits the array", "Quick sort picks a pivot"])
    serve(monkeypatch, lambda req: httpx.Response(200, content=pdf, headers={"content-type": "application/pdf"}))
    ex = PdfLinkExtractor().extract("https://ucu.edu.ua/files/Lecture_3_sorting.pdf")
    assert ex.title == "Lecture 3 sorting"
    assert "Merge sort" in ex.text and "pivot" in ex.text


def test_redirect_is_followed_and_rechecked(monkeypatch):
    pdf = make_pdf(["Normal forms"])

    def handler(req):
        if req.url.host == "short.link":
            return httpx.Response(302, headers={"location": "https://cdn.example.org/db.pdf"})
        return httpx.Response(200, content=pdf)

    serve(monkeypatch, handler)
    assert "Normal forms" in PdfLinkExtractor().extract("https://short.link/db.pdf").text

    # a redirect into our own network is refused even when the first address is public
    serve(monkeypatch, lambda req: httpx.Response(302, headers={"location": "http://metadata.internal/x.pdf"}),
          ips={"metadata.internal": "169.254.169.254"})
    with pytest.raises(fetch.FetchError, match="private_address"):
        fetch.download("https://evil.example/a.pdf", 1000)


@pytest.mark.parametrize("url,ip", [("http://localhost/a.pdf", "127.0.0.1"), ("http://db/a.pdf", "10.0.0.5"),
                                    ("http://x/a.pdf", "169.254.169.254"), ("http://v6/a.pdf", "::1"),
                                    ("http://m/a.pdf", "::ffff:192.168.1.1")])
def test_internal_addresses_are_refused(monkeypatch, url, ip):
    calls = []
    serve(monkeypatch, lambda req: calls.append(req) or httpx.Response(200, content=b"%PDF"),
          ips={urlhost: ip for urlhost in ["localhost", "db", "x", "v6", "m"]})
    with pytest.raises(fetch.FetchError, match="private_address"):
        fetch.download(url, 1000)
    assert not calls  # nothing was requested
    # the card is still saved, with the file name and no text
    assert PdfLinkExtractor().extract(url).title == "a"


def test_bad_scheme_refused():
    with pytest.raises(fetch.FetchError, match="bad_url"):
        fetch.check_public("file:///etc/passwd")


def test_too_large_and_not_a_pdf_keep_the_card(monkeypatch):
    big = file_formats.MAX_FILE_MB * 1024 * 1024 + 1
    serve(monkeypatch, lambda req: httpx.Response(200, headers={"content-length": str(big)}, content=b"%PDF"))
    with pytest.raises(fetch.FetchError, match="too_large"):
        fetch.download("https://x.org/a.pdf", file_formats.MAX_FILE_MB * 1024 * 1024)

    # no content-length header: the stream is cut at the limit
    serve(monkeypatch, lambda req: httpx.Response(200, content=b"%PDF" + b"0" * 5000))
    with pytest.raises(fetch.FetchError, match="too_large"):
        fetch.download("https://x.org/a.pdf", 1000)

    # a login page served at a .pdf address
    serve(monkeypatch, lambda req: httpx.Response(200, content=b"<html>Please sign in</html>"))
    ex = PdfLinkExtractor().extract("https://moodle.ucu.edu.ua/pluginfile.php/1/Exam%20tickets.pdf")
    assert ex.title == "Exam tickets" and ex.text == ""

    serve(monkeypatch, lambda req: httpx.Response(404))
    assert PdfLinkExtractor().extract("https://x.org/gone.pdf").text == ""
