from page import icon_links


def test_link_tags_prefer_the_largest_declared_https_icon():
    html = """
    <html><head>
      <link rel="shortcut icon" href="/small.png" sizes="16x16">
      <link rel="apple-touch-icon" href="/apple.png" sizes="180x180">
      <link rel="icon" href="https://cdn.example/a.svg" type="image/svg+xml">
      <link rel="icon" href="http://cdn.example/a.png">
      <link rel="icon" href="data:,">
    </head></html>
    """
    assert icon_links(html, "https://example.com/") == [
        "https://example.com/apple.png",
        "https://example.com/small.png",
    ]


def test_base_href_resolves_relative_icons():
    html = '<base href="https://cdn.example/static/"><link rel="icon" href="i.png">'
    assert icon_links(html, "https://example.com/index.html") == ["https://cdn.example/static/i.png"]


def test_sizes_any_sorts_ahead_of_a_fixed_size():
    html = """
    <link rel="icon" href="/fixed.png" sizes="32x32">
    <link rel="icon" href="/any.png" sizes="any">
    """
    assert icon_links(html, "https://example.com/")[0] == "https://example.com/any.png"
