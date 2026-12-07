from django import template
from django.template.loader import render_to_string
from django.utils.html import escape
from django.utils.safestring import mark_safe

from website.blog_html import MARKER, MARKER_BLOCK, clean_body, clean_caption, clean_title

register = template.Library()


@register.filter
def blog_title(post):
    return mark_safe(clean_title(post.formatted_title or post.title))


@register.filter
def blog_body(value):
    return mark_safe(clean_body(value))


@register.filter
def blog_caption(value, is_html):
    return mark_safe(clean_caption(value)) if is_html else escape(value)


@register.simple_tag
def blog_content(post, preview=False):
    content = MARKER_BLOCK.sub(r"\2", clean_body(post.content))
    blocks = {block.section: block for block in post.blocks.all()}
    pieces = []
    start = 0

    def add_text(value):
        cleaned = clean_body(value)
        if cleaned.strip():
            pieces.append(f'<div class="blog-body">{cleaned}</div>')

    for match in MARKER.finditer(content):
        add_text(content[start:match.start()])
        if match.group(1) == "more":
            if preview:
                start = len(content)
                break
        elif int(match.group(2)) in blocks:
            pieces.append(render_to_string("blog/block.html", {"block": blocks[int(match.group(2))]}))
        else:
            pieces.append(escape(match.group(0)))
        start = match.end()
    add_text(content[start:])
    return mark_safe("".join(pieces))
