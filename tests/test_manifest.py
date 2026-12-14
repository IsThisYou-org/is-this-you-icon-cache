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


def test_monochrome_icon_is_skipped_in_favour_of_a_smaller_any_icon():
    body = json.dumps({
        "icons": [
            {
                "src": "/red-192.png",
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any"
            },
            {
                "src": "/white-512.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "monochrome"
            },
        ]
    }).encode()
    assert manifest_icons(body, "https://www.youtube.com/manifest.webmanifest") == [
        "https://www.youtube.com/red-192.png",
    ]


def test_purpose_any_monochrome_is_accepted():
    body = json.dumps({
        "icons": [{
            "src": "both.png",
            "sizes": "512x512",
            "purpose": "any monochrome"
        }, {
            "src": "white.png",
            "sizes": "512x512",
            "purpose": "monochrome"
        }]
    }).encode()
    assert manifest_icons(body, "https://cdn.example/manifest.webmanifest") == [
        "https://cdn.example/both.png",
    ]


def test_maskable_is_used_only_when_no_any_icon_is_usable():
    only_maskable = json.dumps({
        "icons": [
            {
                "src": "full.png",
                "sizes": "512x512",
                "purpose": "maskable"
            },
            {
                "src": "white.png",
                "sizes": "256x256",
                "purpose": "monochrome"
            },
        ]
    }).encode()
    assert manifest_icons(only_maskable, "https://cdn.example/manifest.webmanifest") == [
        "https://cdn.example/full.png",
    ]
    with_any = json.dumps({
        "icons": [
            {
                "src": "full.png",
                "sizes": "512x512",
                "purpose": "maskable"
            },
            {
                "src": "plain.png",
                "sizes": "48x48",
                "purpose": "any"
            },
        ]
    }).encode()
    assert manifest_icons(with_any, "https://cdn.example/manifest.webmanifest") == [
        "https://cdn.example/plain.png",
    ]
    svg_any = json.dumps({
        "icons": [
            {
                "src": "mark.svg",
                "type": "image/svg+xml",
                "purpose": "any",
                "sizes": "any"
            },
            {
                "src": "full.png",
                "sizes": "192x192",
                "purpose": "maskable"
            },
        ]
    }).encode()
    assert manifest_icons(svg_any, "https://cdn.example/manifest.webmanifest") == [
        "https://cdn.example/full.png",
    ]


def test_missing_purpose_means_any():
    body = json.dumps({
        "icons": [
            {
                "src": "plain.png",
                "sizes": "64x64"
            },
            {
                "src": "blank.png",
                "sizes": "128x128",
                "purpose": "  "
            },
            {
                "src": "full.png",
                "sizes": "512x512",
                "purpose": "maskable"
            },
        ]
    }).encode()
    assert manifest_icons(body, "https://cdn.example/manifest.webmanifest") == [
        "https://cdn.example/blank.png",
        "https://cdn.example/plain.png",
    ]


def test_invalid_manifest_has_no_icons():
    assert manifest_icons(b"not json", "https://example.com/manifest.webmanifest") == []
    assert manifest_icons(b"[]", "https://example.com/manifest.webmanifest") == []
    assert manifest_icons(b'{"name":"x"}', "https://example.com/manifest.webmanifest") == []
