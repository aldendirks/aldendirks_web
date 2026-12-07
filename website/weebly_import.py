import html
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, time
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Comment
from django.utils import timezone

from .blog_html import MARKER, clean_body, clean_title


SITE = "https://www.aldendirks.com"
LOCAL_DOCUMENTS = {
    "1-s2.0-s105579032500003x-main.pdf": "/static/documents/dirks_et_al_2025_phylogenomic_insights.pdf",
    "dirks_et_al._2023_not_all_bad_gyromitrin_has_a_limited_distribution_in_the_false_morels_as_determined_by_a_new_ultra_high-performance_li.pdf": "/static/documents/dirks_et_al_2022_not_all_bad.pdf",
}


@dataclass
class SourceImage:
    url: str
    fallback: str = ""
    alt: str = ""
    caption: str = ""
    link: str = ""


@dataclass
class SourceSection:
    layout: str
    images: list[SourceImage]
    caption: str = ""


@dataclass
class SourcePost:
    slug: str
    title: str
    formatted_title: str
    created_at: datetime
    updated_at: datetime
    content: str
    sections: list[SourceSection] = field(default_factory=list)
    species_number: int | None = None
    species_name: str = ""
    common_name: str = ""
    warnings: list[str] = field(default_factory=list)


def image_url(value):
    if not value:
        raise ValueError("An image has no source URL.")
    return urljoin(SITE + "/", value)


def single_image(node):
    image = node.find("img")
    if not image:
        raise ValueError("An image section contains no image.")
    caption_node = node.find("div")
    caption = caption_node.get_text(" ", strip=True) if caption_node else ""
    anchor = image.find_parent("a")
    link = anchor.get("href", "") if anchor else ""
    if link:
        link = urljoin(SITE, link)
    return SourceImage(image_url(image.get("src")), alt=image.get("alt", ""), caption=caption, link=link)


def parse_post(data, slug, lastmod):
    soup = BeautifulSoup(data, "html.parser")
    post = soup.select_one(".blog-post")
    if not post:
        raise ValueError(f"{slug}: post not found.")
    heading = post.select_one(".blog-title")
    date = post.select_one(".date-text")
    body = post.select_one(".blog-content")
    if not heading or not date or not body:
        raise ValueError(f"{slug}: post title, date, or content is missing.")
    title = heading.get_text(" ", strip=True).replace("\xa0", " ")
    day = datetime.strptime(date.get_text(strip=True), "%m/%d/%Y").date()
    created = timezone.make_aware(datetime.combine(day, time(12)))
    updated = datetime.fromisoformat(lastmod.replace("Z", "+00:00")) if lastmod else created

    match = re.match(r"^#(\d+)\s*[-–—]\s*(.*?)\s*\(([^()]*)\)\s*$", title)
    number, common_name, species_name = (int(match[1]), match[2], match[3]) if match else (None, "", "")
    formatted_title = html.escape(title)
    if species_name:
        formatted_title = formatted_title.replace(html.escape(species_name), f"<em>{html.escape(species_name)}</em>")

    result = SourcePost(slug, title, clean_title(formatted_title), created, updated, "",
                        species_number=number, species_name=species_name, common_name=common_name)

    def replace_section(node, layout, images):
        if not images:
            raise ValueError(f"{slug}: an image section has no images.")
        result.sections.append(SourceSection(layout, images))
        marker = soup.new_tag("p")
        marker.string = f"[[image:{len(result.sections)}]]"
        node.replace_with(marker)

    for columns in list(body.select(".wsite-multicol")):
        images = columns.select(".wsite-image")
        if 2 <= len(images) <= 4 and not columns.select(".paragraph, .imageGallery, [id$='-slideshow']"):
            replace_section(columns, {2: "two", 3: "three", 4: "four"}[len(images)],
                            [single_image(node) for node in images])

    for node in list(body.select(".imageGallery, .wsite-image, [id$='-slideshow'], .wsite-video")):
        if node.find_parent(class_="blog-content") is None:
            continue
        classes = node.get("class", [])
        if "wsite-video" in classes:
            script = node.find("script")
            video = re.search(r"video=([^&'\"]+)", script.get_text() if script else "")
            if not video:
                raise ValueError(f"{slug}: could not recover the video link.")
            link = soup.new_tag("a", href="https://www.weebly.com/uploads/" + video.group(1))
            link.string = "View video"
            node.replace_with(link)
            result.warnings.append("A video remains linked to Weebly; it was not downloaded.")
        elif "imageGallery" in classes:
            images = []
            for image in node.select("img"):
                anchor = image.find_parent("a")
                thumbnail = image_url(image.get("src"))
                original = image_url(anchor.get("href")) if anchor and anchor.get("href") else thumbnail
                images.append(SourceImage(original, fallback=thumbnail, alt=image.get("alt", ""),
                                          caption=anchor.get("title", "") if anchor else ""))
            replace_section(node, "gallery", images)
        elif "wsite-image" in classes:
            replace_section(node, "single", [single_image(node)])
        else:
            script = node.find_next_sibling("script")
            text = script.get_text() if script else ""
            match = re.search(r"\bimages\s*:\s*(\[)", text)
            if not match:
                raise ValueError(f"{slug}: slideshow image data is missing.")
            images, _ = json.JSONDecoder().raw_decode(text[match.start(1):])
            parsed = [SourceImage(image_url("/uploads/" + image["url"].lstrip("/")),
                                  caption=html.unescape(image.get("caption", ""))) for image in images]
            replace_section(node, "gallery", parsed)
            script.decompose()

    if body.find("img"):
        raise ValueError(f"{slug}: an image was not converted to a section.")
    for comment in body.find_all(string=lambda value: isinstance(value, Comment)):
        if "BLOG_SUMMARY_END" in comment:
            comment.replace_with("[[more]]")
        else:
            comment.extract()
    for node in body.select("script, style, iframe"):
        node.decompose()
    for heading in body.select("h2"):
        heading.name = "h3"
    for paragraph in body.select("div.paragraph"):
        if not paragraph.find(["div", "ul", "ol", "blockquote", "h3"], recursive=False):
            paragraph.name = "p"
    for link in body.select("a[href]"):
        href = urljoin(SITE, link["href"])
        parsed = urlsplit(href)
        if parsed.netloc in {"aldendirks.com", "www.aldendirks.com"} and parsed.path.startswith("/uploads/"):
            filename = parsed.path.rsplit("/", 1)[-1]
            if filename in LOCAL_DOCUMENTS:
                link["href"] = LOCAL_DOCUMENTS[filename]
            else:
                link["href"] = href
                result.warnings.append(f"External upload link needs review: {href}")
        elif parsed.netloc in {"aldendirks.com", "www.aldendirks.com"}:
            link["href"] = parsed.path + (f"?{parsed.query}" if parsed.query else "") + (f"#{parsed.fragment}" if parsed.fragment else "")
    content = clean_body(body.decode_contents())
    order = [int(marker.group(2)) for marker in MARKER.finditer(content) if marker.group(2)]
    if sorted(order) != list(range(1, len(result.sections) + 1)):
        raise ValueError(f"{slug}: image sections are missing or duplicated.")
    result.sections = [result.sections[number - 1] for number in order]
    next_section = iter(range(1, len(order) + 1))
    result.content = MARKER.sub(
        lambda marker: f"[[image:{next(next_section)}]]" if marker.group(2) else marker.group(0),
        content,
    )
    return result
