"""Checks baked into the image. functional.sh runs this inside the container."""

import io

from dnsuri import ApiKind
from fetch import FetchKind, FetchResult
from lookup import ResultKind, lookup_icon
from PIL import Image

CARRIED = "/usr/local/share/icon-cache/carried/linkedin.com.png"


def check(condition, message):
    if not condition:
        raise SystemExit(message)


with open(CARRIED, "rb") as handle:
    carried = handle.read()

image = Image.open(io.BytesIO(carried))
image.load()
box = image.getchannel("A").getbbox()
check(image.format == "PNG" and image.size == (128, 128), f"baked icon is {image.format} {image.size}")
check(box is not None, "baked icon is empty")
check(box[2] - box[0] == 128 and box[3] - box[1] < 128, f"baked icon was cropped: {box}")
check(image.getpixel((0, 0))[3] == 0, "baked icon has no transparent margin")
check(image.getpixel((64, 64))[3] > 200, "baked icon centre is transparent")


def absent(url, cross_host="follow", head_only=False):
    return FetchResult(FetchKind.ABSENT, final_url=url, status=404)


def none(_name):
    return ApiKind.NONE, ()


got = lookup_icon("linkedin.com", fetch=absent, api=none)
check(got.kind == ResultKind.ICON and got.png == carried, "linkedin.com miss did not return the carried icon")
www = lookup_icon("www.linkedin.com", fetch=absent, api=none)
check(www.kind == ResultKind.ICON and www.png == carried, "www.linkedin.com did not use the carried icon")
other = lookup_icon("example.com", fetch=absent, api=none)
check(other.kind == ResultKind.MISS, "example.com miss used a carried icon")


def blocked(url, cross_host="follow", head_only=False):
    if url in ("https://linkedin.com/", "https://www.linkedin.com/"):
        return FetchResult(FetchKind.BLOCKED, final_url=url, status=403)
    return FetchResult(FetchKind.ABSENT, final_url=url, status=404)


blocked_result = lookup_icon("linkedin.com", fetch=blocked, api=none)
check(blocked_result.png == carried, "a blocked LinkedIn page did not use the carried icon")


def temporary(url, cross_host="follow", head_only=False):
    return FetchResult(FetchKind.TEMPORARY, final_url=url)


temporary_result = lookup_icon("linkedin.com", fetch=temporary, api=none)
check(temporary_result.kind == ResultKind.TEMPORARY, "a timeout used the carried icon")

green_image = Image.new("RGBA", (32, 32), (0, 255, 0, 255))
buffer = io.BytesIO()
green_image.save(buffer, format="PNG")
green = buffer.getvalue()


def fetched(url, cross_host="follow", head_only=False):
    if url.endswith("/favicon.ico"):
        return FetchResult(FetchKind.OK, body=green, final_url=url, status=200)
    return FetchResult(FetchKind.ABSENT, final_url=url, status=404)


real = lookup_icon("linkedin.com", fetch=fetched, api=none)
check(real.kind == ResultKind.ICON and real.png != carried, "a fetched icon did not win")


def uri_fetch(url, cross_host="follow", head_only=False):
    check(url == "https://cdn.example/icon.png", "uri lookup fetched " + url)
    return FetchResult(FetchKind.OK, body=green, final_url=url, status=200)


def uri_api(_name):
    return ApiKind.FOUND, ("https://cdn.example/icon.png", )


uri = lookup_icon("www.linkedin.com", fetch=uri_fetch, api=uri_api)
check(uri.kind == ResultKind.ICON and uri.png != carried, "a URI icon did not win")
