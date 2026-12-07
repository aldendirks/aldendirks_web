import hashlib
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from PIL import Image, UnidentifiedImageError

from website.blog_html import validate_markers
from website.models import BlogBlock, BlogCategory, BlogImage, BlogPost
from website.weebly_import import SITE, parse_post


SPECIES_LIST = "running-list-of-eaten-species"
NAMESPACE = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


class Command(BaseCommand):
    help = "Import the public 1001 Mushrooms blog without replacing existing posts."

    def add_arguments(self, parser):
        parser.add_argument("--cache-dir", type=Path, required=True, help="Local directory for downloaded source files.")
        parser.add_argument("--commit", action="store_true", help="Write prepared posts and images to the database.")

    def cache_path(self, url):
        return self.cache_dir / hashlib.sha256(url.encode()).hexdigest()

    def download(self, url):
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc not in {"www.aldendirks.com", "aldendirks.com"}:
            raise CommandError(f"Unexpected source URL: {url}")
        target = self.cache_path(url)
        if target.is_file():
            return target.read_bytes()
        request = Request(url, headers={"User-Agent": "AldenDirksBlogMigration/1.0"})
        for attempt in range(3):
            try:
                with urlopen(request, timeout=60) as response:
                    final = urlsplit(response.geturl())
                    if final.scheme != "https" or final.netloc not in {"www.aldendirks.com", "aldendirks.com"}:
                        raise CommandError(f"Unexpected redirect from {url} to {response.geturl()}")
                    data = response.read()
                target.write_bytes(data)
                return data
            except HTTPError as exc:
                if exc.code not in {429, 500, 502, 503, 504} or attempt == 2:
                    raise
            except (URLError, TimeoutError):
                if attempt == 2:
                    raise
            time.sleep(attempt + 1)
        raise CommandError(f"Failed to download {url}")

    def listings(self, url):
        slugs = set()
        visited = set()
        while url:
            if url in visited:
                raise CommandError(f"Pagination loop at {url}")
            visited.add(url)
            soup = BeautifulSoup(self.download(url), "html.parser")
            for link in soup.select(".blog-post .blog-title a[href]"):
                path = urlsplit(urljoin(SITE, link["href"])).path
                if path.startswith("/1001-mushrooms/"):
                    slugs.add(path.rsplit("/", 1)[-1])
            previous = soup.select_one(".blog-page-nav-previous a[href]")
            url = urljoin(SITE, previous["href"]) if previous else None
        return slugs

    def prepare(self):
        sitemap = ET.fromstring(self.download(SITE + "/sitemap.xml"))
        entries = {}
        for item in sitemap.findall("s:url", NAMESPACE):
            url = item.findtext("s:loc", namespaces=NAMESPACE)
            path = urlsplit(url).path
            if path.startswith("/1001-mushrooms/") and path.count("/") == 2:
                entries[path.rsplit("/", 1)[-1]] = (url, item.findtext("s:lastmod", namespaces=NAMESPACE))
        if not entries:
            raise CommandError("No blog posts were found in the sitemap.")

        homepage = BeautifulSoup(self.download(SITE + "/1001-mushrooms.html"), "html.parser")
        categories = {}
        for link in homepage.select(".blog-category-list a[href]"):
            path = urlsplit(urljoin(SITE, link["href"])).path
            slug = path.rsplit("/", 1)[-1]
            if slug != "all":
                categories[slug] = (link.get_text(" ", strip=True), self.listings(urljoin(SITE, path)))
        listed = self.listings(SITE + "/1001-mushrooms.html")
        missing = listed - entries.keys()
        if missing:
            raise CommandError(f"Posts listed by the blog but missing from the sitemap: {sorted(missing)}")

        posts = []
        for slug, (url, lastmod) in entries.items():
            if slug == SPECIES_LIST:
                continue
            try:
                post = parse_post(self.download(url), slug, lastmod)
                sections = validate_markers(post.content)
                if sections != list(range(1, len(post.sections) + 1)):
                    raise ValueError("Image markers do not match parsed sections.")
            except (ValueError, KeyError) as exc:
                raise CommandError(f"Could not parse {slug}: {exc}") from exc
            posts.append(post)
        return posts, categories

    def prepare_image(self, image):
        try:
            source = image.url
            data = self.download(source)
        except HTTPError as exc:
            if exc.code not in {404, 410} or not image.fallback or image.fallback == image.url:
                raise
            source = image.fallback
            self.stderr.write(f"Original unavailable; using thumbnail: {image.url}")
            data = self.download(source)
        try:
            with Image.open(BytesIO(data)) as opened:
                opened.verify()
        except (UnidentifiedImageError, OSError) as exc:
            raise CommandError(f"Invalid image at {source}: {exc}") from exc
        return source, self.cache_path(source)

    def save_post(self, post, categories, downloaded):
        if BlogPost.objects.filter(slug=post.slug).exists():
            self.stdout.write(f"Skipped existing post: {post.slug}")
            return False
        created_files = []
        complete = False
        try:
            with transaction.atomic():
                item = BlogPost.objects.create(
                    slug=post.slug, title=post.title, formatted_title=post.formatted_title,
                    created_at=post.created_at, updated_at=post.updated_at, content=post.content,
                    published=True, species_number=post.species_number,
                    species_name=post.species_name, common_name=post.common_name,
                )
                for slug, (name, members) in categories.items():
                    if post.slug in members:
                        if slug == "provisional-species-names":
                            slug, name = "other", "Other"
                        category, _ = BlogCategory.objects.get_or_create(slug=slug, defaults={"name": name})
                        item.categories.add(category)
                for index, section in enumerate(post.sections, 1):
                    block = BlogBlock.objects.create(post=item, section=index, layout=section.layout,
                                                     caption=section.caption, order=index)
                    images = []
                    for image in section.images:
                        source, cached = downloaded[image.url]
                        values = {"source_url": source, "alt_text": image.alt, "caption": image.caption, "link": image.link}
                        saved = BlogImage.objects.filter(**values).first()
                        if saved and not saved.image.storage.exists(saved.image.name):
                            raise CommandError(f"Existing image file is missing: {saved.image.name}")
                        if not saved:
                            saved = BlogImage(**values)
                            filename = unquote(urlsplit(source).path.rsplit("/", 1)[-1])
                            saved.image.save(filename, ContentFile(cached.read_bytes()), save=False)
                            created_files.append((saved.image.storage, saved.image.name))
                            saved.full_clean()
                            saved.save()
                        if saved in images:
                            raise CommandError(f"Repeated image in section {index} of {post.slug}: {source}")
                        images.append(saved)
                    block.images.set(images)
                    block.image_order = ",".join(str(image.pk) for image in images)
                    block.save(update_fields=["image_order"])
            complete = True
        finally:
            if not complete:
                for storage, name in created_files:
                    storage.delete(name)
        self.stdout.write(f"Imported: {post.slug}")
        return True

    def handle(self, *args, **options):
        self.cache_dir = options["cache_dir"]
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        try:
            posts, categories = self.prepare()
            images = {image.url: image for post in posts for section in post.sections for image in section.images}
            self.stdout.write(f"Preparing {len(posts)} posts and {len(images)} distinct source images.")
            with ThreadPoolExecutor(max_workers=4) as executor:
                downloaded = dict(zip(images, executor.map(self.prepare_image, images.values())))
            for post in posts:
                for warning in post.warnings:
                    self.stderr.write(f"{post.slug}: {warning}")
            if not options["commit"]:
                self.stdout.write("Preparation complete; no database changes were made.")
                return
            imported = sum(self.save_post(post, categories, downloaded) for post in posts)
            self.stdout.write(self.style.SUCCESS(f"Imported {imported} posts. Existing posts were not changed."))
        except (HTTPError, URLError, TimeoutError, ET.ParseError, OSError) as exc:
            raise CommandError(f"Import failed: {exc}") from exc
