"""Web app manifest icons: sizes order the list, and only real HTTPS targets are kept."""

import json

from manifest import manifest_icons


def test_largest_declared_size_comes_first_and_relative_src_uses_the_manifest():
    body = json.dumps({
        "icons": [
            {
                "src": "small.png",
                "sizes": "32x32"
            },
            {
                "src": "/any.png",
                "sizes": "any"
            },
            {
                "src": "big.png",
                "sizes": "48x48 192x192"
            },
            {
                "src": "mark.svg",
                "type": "image/svg+xml",
                "sizes": "512x512"
            },
            "skip",
            {
                "src": "http://cdn.example/plain.png",
                "sizes": "256x256"
            },
        ]
    }).encode()
    assert manifest_icons(body, "https://cdn.example/app/manifest.webmanifest") == [
        "https://cdn.example/app/big.png",
        "https://cdn.example/app/small.png",
        "https://cdn.example/any.png",
    ]


def test_invalid_manifest_has_no_icons():
    assert manifest_icons(b"not json", "https://example.com/manifest.webmanifest") == []
    assert manifest_icons(b"[]", "https://example.com/manifest.webmanifest") == []
    assert manifest_icons(b'{"name":"x"}', "https://example.com/manifest.webmanifest") == []
