import nh3
import re

from django.core.exceptions import ValidationError


TITLE_TAGS = {"em", "i", "strong", "b"}
BODY_TAGS = TITLE_TAGS | {"div", "p", "br", "a", "ul", "ol", "li", "blockquote", "h3", "h4", "h5", "hr", "video", "source"}
MARKER = re.compile(r"\[\[(more|image:(\d+))\]\]")
MARKER_BLOCK = re.compile(r'<(p|div)(?:\s+style="[^"]*")?>\s*(\[\[(?:more|image:\d+)\]\])\s*</\1>', re.IGNORECASE)


def clean_title(value):
    return nh3.clean(value, tags=TITLE_TAGS, attributes={})


def clean_caption(value):
    return nh3.clean(
        value,
        tags=TITLE_TAGS | {"a", "br", "div"},
        attributes={"a": {"href", "title"}},
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
    )


def clean_body(value):
    return nh3.clean(
        value,
        tags=BODY_TAGS,
        attributes={
            "a": {"href", "title"},
            **{tag: {"style"} for tag in ("p", "div", "h3", "h4", "h5", "blockquote", "ul", "ol", "li")},
            "video": {"src", "controls", "preload", "width", "height"},
            "source": {"src", "type"},
        },
        filter_style_properties={"text-align"},
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
    )


def validate_markers(content):
    markers = list(MARKER.finditer(content))
    for candidate in re.findall(r"\[\[(?:image:|more)[^\]]*\]\]", content):
        if not MARKER.fullmatch(candidate):
            raise ValidationError(f"Invalid blog marker: {candidate}")
    sections = [int(marker.group(2)) for marker in markers if marker.group(2)]
    if len(sections) != len(set(sections)):
        raise ValidationError("Each image section marker may appear only once.")
    if sum(marker.group(1) == "more" for marker in markers) > 1:
        raise ValidationError("Use only one read-more break.")
    return sections
