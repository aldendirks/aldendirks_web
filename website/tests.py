import re
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.forms.models import inlineformset_factory
from django.templatetags.static import static
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .admin import BlogImageSectionFormSet
from .blog_forms import BlogBlockForm, BlogImageForm, BlogPostForm
from .blog_html import validate_markers
from .management.commands.import_weebly_blog import Command
from .models import BlogBlock, BlogCategory, BlogComment, BlogImage, BlogPost, ContactMessage
from .weebly_import import SourceImage, SourcePost, SourceSection, parse_post


class StaticPageTests(TestCase):
    def test_page_heading_hierarchy(self):
        for name in ("research", "teaching", "consultation", "publications", "blog"):
            with self.subTest(page=name):
                html = self.client.get(reverse(name)).content.decode()
                levels = [int(level) for level in re.findall(r"<h([1-6])(?:\s[^>]*)?>", html)]
                self.assertEqual(levels[0], 1)
                self.assertEqual(levels.count(1), 1)
                for previous, current in zip(levels, levels[1:]):
                    if name == "publications" and (previous, current) == (2, 4):
                        continue
                    self.assertLessEqual(current, previous + 1)

        self.assertContains(self.client.get(reverse("teaching")), "<h3>Select Presentations</h3>")
        self.assertContains(self.client.get(reverse("consultation")), "<h2>Science Communication</h2>")
        publications = self.client.get(reverse("publications")).content.decode()
        years = re.findall(r'<div class="publication-year-section">(.*?)</div>', publications, re.DOTALL)
        self.assertEqual(len(years), 8)
        for section, year in zip(years, (2026, 2025, 2024, 2023, 2022, 2020, 2019, 2018)):
            self.assertIn(f'<h4 class="publication-year">{year}</h4>', section)
            self.assertIn('<p class="paragraph">', section)

    def test_research_project_titles_are_bold_paragraphs(self):
        research = self.client.get(reverse("research")).content.decode()
        projects = re.findall(r'<article class="research-project">(.*?)</article>', research, re.DOTALL)
        self.assertEqual(len(projects), 6)
        for project in projects:
            self.assertRegex(project, r'<p class="paragraph"><strong>[\s\S]*?</strong></p>')
            self.assertNotRegex(project, r"<h4\b")

    def test_static_pages_and_local_assets(self):
        pages = {
            "home": "Fungal Biologist &amp; Mushroom Aficionado",
            "research": "Genetics and Evolution of Gyromitrin",
            "teaching": "Classroom Teaching",
            "consultation": "Science Communication",
            "publications": "Peer-Reviewed Scholarship",
        }
        for name, text in pages.items():
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, text)
                html = response.content.decode()
                for url in set(re.findall(r"/static/[^\"'\s)<>]+", html)):
                    path = urlsplit(url).path.removeprefix("/static/")
                    self.assertIsNotNone(finders.find(path), f"{name}: missing {path}")

    def test_stylesheet_font_files_exist(self):
        stylesheet = Path(finders.find("css/site.css")).read_text()
        fonts = re.findall(r'url\(["\']\.\./(fonts/[^"\']+)["\']\)', stylesheet)
        self.assertTrue(fonts)
        for font in fonts:
            with self.subTest(font=font):
                self.assertIsNotNone(finders.find(font))

    def test_cv_preview_and_link_use_the_same_pdf(self):
        response = self.client.get(reverse("publications"))
        html = response.content.decode()
        preview = re.search(r'<iframe[^>]+src="([^"]+)', html)
        link = re.search(r'<a href="([^"]+)">Curriculum Vitae</a>', html)
        self.assertIsNotNone(preview)
        self.assertIsNotNone(link)
        self.assertEqual(urlsplit(preview.group(1)).path, urlsplit(link.group(1)).path)

    def test_publication_sections(self):
        html = self.client.get(reverse("publications")).content.decode()
        sections = re.findall(r'<section class="publication-section">(.*?)</section>', html, re.DOTALL)
        self.assertEqual(len(sections), 4)
        for section, heading in zip(sections, (
            "About Me", "Peer-Reviewed Scholarship", "Popular Literature", "Published Photography",
        )):
            self.assertRegex(section, rf"<h2>\s*{heading}\s*</h2>")

    def test_consultation_figures_have_caption_slots(self):
        html = self.client.get(reverse("consultation")).content.decode()
        figures = re.findall(r"<figure\b[^>]*>(.*?)</figure>", html, re.DOTALL)
        self.assertEqual(len(figures), 3)
        for figure in figures:
            self.assertRegex(figure, r"<figcaption>.*?</figcaption>")

    def test_research_gallery_has_a_shared_caption(self):
        html = self.client.get(reverse("research")).content.decode()
        figures = re.findall(r"<figure\b[^>]*>(.*?)</figure>", html, re.DOTALL)
        gallery = next(figure for figure in figures if 'class="research-gallery research-gallery-2"' in figure)
        self.assertIn('alt="Maublancomyces americanigigas"', gallery)
        self.assertIn('alt="Piscidiscina persicula"', gallery)
        self.assertRegex(gallery, r"<figcaption>.*?Maublancomyces americanigigas.*?Piscidiscina persicula.*?</figcaption>")

    def test_empty_blog_and_unknown_post(self):
        for path in ("/1001-mushrooms.html", "/1001-mushrooms"):
            with self.subTest(path=path):
                self.assertContains(self.client.get(path), "No posts are available yet.")
        self.assertEqual(self.client.get("/1001-mushrooms/a-post").status_code, 404)

    def test_unknown_page_is_not_found(self):
        self.assertEqual(self.client.get("/not-a-page").status_code, 404)


class ContactTests(TestCase):
    def test_name_fields_have_labels_without_placeholders(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, ">First name *</label>")
        self.assertContains(response, ">Last name *</label>")
        self.assertNotContains(response, 'placeholder="First"')
        self.assertNotContains(response, 'placeholder="Last"')

    def test_required_field_notice_is_never_shown(self):
        for response in (self.client.get(reverse("home")), self.client.post(reverse("home"), {})):
            self.assertNotContains(response, "Indicates required field")

    def test_valid_contact_message_is_saved(self):
        response = self.client.post(reverse("home"), {
            "first_name": "A", "last_name": "Visitor",
            "email": "visitor@example.com", "comment": "Hello",
        })
        self.assertRedirects(response, "/#contact", fetch_redirect_response=False)
        self.assertEqual(ContactMessage.objects.get().comment, "Hello")
        self.assertContains(self.client.get(reverse("home")), "Thank you for your message.")

    def test_invalid_or_empty_form_is_not_saved(self):
        for data in ({}, {"first_name": "A", "last_name": "Visitor", "email": "bad", "comment": "Hello"}):
            with self.subTest(data=data):
                response = self.client.post(reverse("home"), data)
                self.assertContains(response, "Please correct the errors below.")
                self.assertEqual(ContactMessage.objects.count(), 0)


class BlogTests(TestCase):
    def setUp(self):
        self.category = BlogCategory.objects.create(name="Field Notes", slug="field-notes")
        self.post = BlogPost.objects.create(
            title="Example species", formatted_title="Example <em>species</em>", slug="example-species",
            published=True, species_number=2, species_name="Example species",
            content="<p>Visible preview</p><p>[[more]]</p><p>Full post only</p>",
        )
        self.post.categories.add(self.category)

    def test_blog_heading_is_visually_hidden(self):
        for url in (
            reverse("blog"), self.post.get_absolute_url(),
            reverse("blog_category", args=[self.category.slug]), reverse("blog_species"),
        ):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), '<h1 class="visually-hidden">1001 Mushrooms</h1>')

    def test_blog_pages_display_the_banner(self):
        self.assertIsNotNone(finders.find("images/banner_1001-mushrooms.jpg"))
        for url in (
            reverse("blog"), self.post.get_absolute_url(),
            reverse("blog_category", args=[self.category.slug]), reverse("blog_species"),
        ):
            with self.subTest(url=url):
                soup = BeautifulSoup(self.client.get(url).content, "html.parser")
                banner = soup.select_one(".banner-header .banner-image-blog")
                self.assertIsNotNone(banner)
                self.assertEqual(banner["src"], static("images/banner_1001-mushrooms.jpg"))

    def test_page_size_control_is_in_listing_sidebar(self):
        for url in (reverse("blog"), reverse("blog_category", args=[self.category.slug])):
            with self.subTest(url=url):
                response = self.client.get(url, {"per_page": 20})
                soup = BeautifulSoup(response.content, "html.parser")
                form = soup.select_one(".blog-sidebar form.blog-page-size")
                self.assertIsNotNone(form)
                self.assertEqual(form.get("method"), "get")
                self.assertEqual(form.select_one("option[selected]")["value"], "20")
                category_list = form.find_previous_sibling("ul")
                self.assertEqual(category_list.find_previous_sibling("h2").get_text(strip=True), "Categories")
                self.assertEqual(len(soup.select("form.blog-page-size")), 1)
        self.assertNotContains(self.client.get(self.post.get_absolute_url()), "blog-page-size")

    def test_old_provisional_category_redirects_to_other(self):
        response = self.client.get("/1001-mushrooms/category/provisional-species-names?per_page=20")
        self.assertRedirects(response, "/1001-mushrooms/category/other?per_page=20",
                             status_code=301, fetch_redirect_response=False)

    def test_listing_dividers_only_appear_between_posts(self):
        self.assertNotContains(self.client.get(reverse("blog")), 'class="blog-post-divider"')
        BlogPost.objects.create(title="Another post", slug="another-post", published=True)
        soup = BeautifulSoup(self.client.get(reverse("blog")).content, "html.parser")
        divider = soup.select_one("hr.blog-post-divider")
        self.assertIsNotNone(divider)
        self.assertEqual(len(soup.select("hr.blog-post-divider")), 1)
        self.assertIn("blog-post", divider.find_previous_sibling().get("class", []))
        self.assertIn("blog-post", divider.find_next_sibling().get("class", []))
        self.assertNotContains(self.client.get(self.post.get_absolute_url()), 'class="blog-post-divider"')

    def test_listing_pagination_categories_and_drafts(self):
        for number in range(11):
            BlogPost.objects.create(title=f"Post {number}", slug=f"post-{number}", published=True)
        BlogPost.objects.create(title="Secret draft", slug="draft")
        response = self.client.get(reverse("blog"))
        self.assertEqual(len(response.context["page"]), 10)
        self.assertContains(response, "?per_page=10&amp;page=2")
        self.assertNotContains(response, "Secret draft")
        response = self.client.get(reverse("blog"), {"per_page": 20})
        self.assertEqual(len(response.context["page"]), 12)
        self.assertContains(response, "Visible preview")
        self.assertContains(response, ">Read More</a>")
        self.assertNotContains(response, "Full post only")
        self.assertContains(self.client.get(self.post.get_absolute_url()), "Full post only")
        self.assertContains(response, "Example <em>species</em>")
        self.assertEqual(self.client.get(reverse("blog"), {"per_page": 999}).status_code, 400)
        filtered = self.client.get(reverse("blog_category", args=["field-notes"]))
        self.assertContains(filtered, '<p class="blog-category-label">Showing category: Field Notes</p>')
        self.assertContains(filtered, "Example <em>species</em>")
        self.assertNotContains(filtered, "Post 1")
        self.assertNotContains(self.client.get(reverse("blog")), "Showing category:")
        self.assertEqual(self.client.get(reverse("blog_post", args=["draft"])).status_code, 404)

    def test_listing_order_and_pagination(self):
        first_date = timezone.make_aware(datetime(2020, 1, 1))
        self.post.created_at = first_date
        self.post.save(update_fields=["created_at"])
        for number in range(12):
            post = BlogPost.objects.create(
                title=f"Ordered {number}", slug=f"ordered-{number}", published=True,
                created_at=first_date + timedelta(days=number // 2),
            )
            if number % 2 == 0:
                post.categories.add(self.category)
        expected = list(BlogPost.objects.filter(published=True).order_by("created_at", "pk"))
        url = reverse("blog")
        newest = self.client.get(url)
        self.assertEqual(list(newest.context["page"]), list(reversed(expected))[:10])
        first = self.client.get(url, {"order": "oldest", "per_page": 10})
        self.assertEqual(list(first.context["page"]), expected[:10])
        self.assertContains(first, '?per_page=10&amp;page=2&amp;order=oldest')
        selected = BeautifulSoup(first.content, "html.parser").select_one('select[name="order"] option[selected]')
        self.assertEqual(selected["value"], "oldest")
        second = self.client.get(url, {"order": "oldest", "per_page": 10, "page": 2})
        self.assertEqual(list(second.context["page"]), expected[10:])
        for filtered_url in (reverse("blog_category", args=[self.category.slug]),
                             reverse("blog_archive", args=["1-2020"])):
            with self.subTest(url=filtered_url):
                response = self.client.get(filtered_url, {"order": "oldest", "per_page": 20})
                posts = list(response.context["page"])
                self.assertEqual(posts, sorted(posts, key=lambda post: (post.created_at, post.pk)))
        self.assertEqual(self.client.get(url, {"order": "invalid"}).status_code, 400)

    def test_comments_are_moderated_and_escaped(self):
        url = self.post.get_absolute_url()
        response = self.client.post(url, {"name": "Visitor", "body": "<script>alert(1)</script>"})
        self.assertRedirects(response, url + "#comments", fetch_redirect_response=False)
        comment = BlogComment.objects.get()
        self.assertFalse(comment.approved)
        self.assertContains(self.client.get(url), "0 comments")
        comment.approved = True
        comment.save()
        response = self.client.get(url)
        self.assertContains(response, "1 comment")
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_species_list_uses_published_data_in_both_orders(self):
        BlogPost.objects.create(title="Another", slug="another", published=True, species_number=10, species_name="Alpha")
        BlogPost.objects.create(title="Draft", slug="draft", species_number=1, species_name="Hidden")
        response = self.client.get(reverse("blog_species"))
        self.assertEqual([p.species_number for p in response.context["numbered_species"]], [2, 10])
        self.assertEqual([p.species_name for p in response.context["alphabetical_species"]], ["Alpha", "Example species"])
        self.assertNotContains(response, "Hidden")

    def test_gallery_validation_and_legacy_urls(self):
        form = BlogBlockForm(data={"post": self.post.pk, "section": 1})
        self.assertFalse(form.is_valid())
        self.assertIn("images", form.errors)
        self.assertEqual(self.client.get(reverse("blog_post", args=[self.post.slug])).status_code, 200)
        url = reverse("blog_legacy_post", kwargs={"year": self.post.created_at.year, "month": self.post.created_at.month, "slug": self.post.slug})
        self.assertRedirects(self.client.get(url), self.post.get_absolute_url(), status_code=301)

    def test_rich_text_is_sanitized_when_rendered(self):
        self.post.content = '<p>Text <em>italic</em><script>alert(1)</script><a href="javascript:alert(1)">link</a></p><div>Second paragraph</div>'
        self.post.save()
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, "<em>italic</em>")
        self.assertContains(response, "<div>Second paragraph</div>")
        self.assertNotContains(response, "<script>alert")
        self.assertNotContains(response, 'href="javascript:')

    def test_text_alignment_survives_editor_and_renders_safely(self):
        form = BlogPostForm(data={
            "title": self.post.title, "slug": self.post.slug, "published": "on",
            "content": '<p style="text-align: center; color:red" onclick="alert(1)">Centered</p>',
            "created_at": "2020-01-01 12:00:00", "updated_at": "2020-01-01 12:00:00",
        }, instance=self.post)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, '<p style="text-align:center">Centered</p>')
        self.assertNotContains(response, "color:red")
        self.assertNotContains(response, "onclick=")

    def test_video_survives_editor_and_renders_safely(self):
        content = (
            '<video controls preload="metadata" width="720" onerror="alert(1)">'
            '<source src="/media/blog/test.mp4" type="video/mp4">'
            '<a href="/media/blog/test.mp4">View video</a></video>'
        )
        form = BlogPostForm(data={
            "title": self.post.title, "slug": self.post.slug, "content": content, "published": "on",
            "created_at": "2020-01-01 12:00:00", "updated_at": "2020-01-01 12:00:00",
        }, instance=self.post)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, "<video controls")
        self.assertContains(response, '<source src="/media/blog/test.mp4" type="video/mp4">')
        self.assertContains(response, '<a href="/media/blog/test.mp4"')
        self.assertNotContains(response, "onerror=")

    def test_video_disallows_unsafe_urls_and_scripts(self):
        self.post.content = (
            '<video src="javascript:alert(1)" controls autoplay onerror="alert(1)">'
            '<source src="javascript:alert(1)" type="video/mp4"><script>alert(1)</script></video>'
        )
        self.post.save()
        response = self.client.get(self.post.get_absolute_url())
        self.assertNotContains(response, "javascript:")
        self.assertNotContains(response, "onerror=")
        self.assertNotContains(response, "autoplay")
        self.assertNotContains(response, "<script>alert")

    def test_sections_and_read_more_follow_editor_order(self):
        first = BlogImage.objects.create(image="blog/first.png", caption="First image")
        second = BlogImage.objects.create(image="blog/second.png")
        section = BlogBlock.objects.create(post=self.post, section=1, layout="two", image_order=f"{second.pk},{first.pk}")
        section.images.set([first, second])
        self.post.content = '<p>Before</p><p style="text-align:center">[[image:1]]</p><p>[[more]]</p><p>After</p>'
        self.post.save()
        listing = self.client.get(reverse("blog")).content.decode()
        self.assertLess(listing.index("second.png"), listing.index("first.png"))
        self.assertIn("First image", listing)
        self.assertNotIn(">After<", listing)
        detail = self.client.get(self.post.get_absolute_url()).content.decode()
        self.assertLess(detail.index("Before"), detail.index("second.png"))
        self.assertLess(detail.index("first.png"), detail.index(">After<"))
        self.assertNotIn('<p style="text-align:center"></p>', detail)

    def test_images_use_gallery_viewer_regardless_of_legacy_layout(self):
        images = [
            BlogImage.objects.create(image=f"blog/image-{number}.png", alt_text=f"Image {number}",
                                     caption=f"Caption {number}" if number < 3 else "",
                                     link="https://example.com/photo" if number == 1 else "")
            for number in range(1, 6)
        ]
        layouts = (("single", 1), ("gallery", 1), ("gallery", 2), ("gallery", 3), ("gallery", 4),
                   ("gallery", 5), ("two", 2), ("three", 3), ("four", 4))
        self.post.content = "".join(f"<p>[[image:{section}]]</p>" for section in range(1, len(layouts) + 1))
        self.post.save()
        for section, (layout, count) in enumerate(layouts, 1):
            block = BlogBlock.objects.create(post=self.post, section=section, layout=layout, caption="Section caption")
            block.images.set(images[:count])
        soup = BeautifulSoup(self.client.get(self.post.get_absolute_url()).content, "html.parser")
        groups = soup.select(".blog-images")
        self.assertEqual([int(group["data-image-count"]) for group in groups], [count for _, count in layouts])
        for group, (_, count) in zip(groups, layouts):
            links = group.select("a.blog-image-view")
            self.assertEqual(len(links), count)
            self.assertEqual(links[0]["href"], "/media/blog/image-1.png")
            self.assertEqual(links[0]["aria-label"], f"View image 1 of {count}: Image 1")
            captions = group.select("figure > figcaption.blog-image-caption")
            self.assertEqual([caption.get_text(strip=True) for caption in captions],
                             [f"Caption {number}" for number in range(1, min(count, 2) + 1)])
            for caption in captions:
                self.assertEqual(caption.has_attr("hidden"), count > 2)
            self.assertEqual(group.parent.find("figcaption", recursive=False).get_text(strip=True), "Section caption")
            self.assertIsNone(group.select_one('a[href="https://example.com/photo"]'))
            self.assertNotIn("Image link", group.get_text())
        self.assertIsNotNone(soup.select_one('dialog[aria-label="Image viewer"]'))

    def test_caption_formatting_is_sanitized_and_legacy_text_is_preserved(self):
        rich = BlogImage.objects.create(
            image="blog/rich.png", caption='<em>Species</em> <a href="javascript:alert(1)" onclick="alert(1)">link</a><script>alert(1)</script>',
            caption_is_html=True,
        )
        legacy = BlogImage.objects.create(image="blog/legacy.png", caption="A <species> & B")
        block = BlogBlock.objects.create(
            post=self.post, section=1, layout="gallery",
            caption='<strong>Gallery</strong> <img src=x onerror=alert(1)>', caption_is_html=True,
        )
        block.images.set([rich, legacy])
        self.post.content = "<p>[[image:1]]</p>"
        self.post.save()
        soup = BeautifulSoup(self.client.get(self.post.get_absolute_url()).content, "html.parser")
        captions = soup.select(".blog-image-caption")
        self.assertEqual(captions[0].em.string, "Species")
        self.assertFalse(captions[0].a.has_attr("href"))
        self.assertEqual(captions[1].get_text(), "A <species> & B")
        section_caption = soup.select_one(".blog-images + figcaption")
        self.assertEqual(section_caption.strong.string, "Gallery")
        self.assertIsNone(section_caption.img)
        self.assertNotIn("alert(1)", str(captions[0]))

    def test_caption_forms_preserve_legacy_text_and_clean_formatting(self):
        image = BlogImage.objects.create(image="blog/image.png", caption="A <species> & B")
        form = BlogImageForm(instance=image)
        self.assertEqual(form["caption"].value(), "A &lt;species&gt; &amp; B")
        form = BlogImageForm(data={"caption": 'A &lt;species&gt; &amp; <em>B</em><script>alert(1)</script>'}, instance=image)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        image.refresh_from_db()
        self.assertTrue(image.caption_is_html)
        self.assertEqual(image.caption, "A &lt;species&gt; &amp; <em>B</em>")
        block = BlogBlock.objects.create(post=self.post, section=1, layout="gallery", caption="A <species> & B")
        block.images.add(image)
        form = BlogBlockForm(data={
            "post": self.post.pk, "section": 1, "gallery_style": "gallery", "images": [image.pk],
            "caption": '<strong>Shared</strong> <a href="https://example.com">link</a><img src=x onerror=alert(1)>',
        }, instance=block)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        block.refresh_from_db()
        self.assertTrue(block.caption_is_html)
        self.assertIn("<strong>Shared</strong>", block.caption)
        self.assertIn('href="https://example.com"', block.caption)
        self.assertNotIn("onerror", block.caption)

    def test_gallery_form_supports_any_count_and_legacy_layouts(self):
        images = [BlogImage.objects.create(image=f"blog/{number}.png") for number in range(5)]
        form = BlogBlockForm(data={"post": self.post.pk, "section": 1, "gallery_style": "gallery", "images": [image.pk for image in images]})
        self.assertTrue(form.is_valid(), form.errors)
        block = form.save()
        self.assertEqual(block.layout, BlogBlock.Layout.GALLERY)
        self.assertEqual(block.images.count(), 5)
        block.layout = BlogBlock.Layout.SINGLE
        block.save()
        form = BlogBlockForm(
            data={"post": self.post.pk, "section": 1, "gallery_style": "gallery", "images": [image.pk for image in images[:2]]},
            instance=block,
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.assertEqual(block.layout, BlogBlock.Layout.SINGLE)
        self.assertEqual(block.images.count(), 2)

    def test_featured_gallery_requires_three_images_and_can_switch_styles(self):
        images = [BlogImage.objects.create(image=f"blog/featured-{number}.png", caption=f"Image {number}") for number in range(4)]
        for count in (1, 2, 4):
            form = BlogBlockForm(data={
                "post": self.post.pk, "section": 1, "gallery_style": "featured",
                "images": [image.pk for image in images[:count]],
            })
            self.assertFalse(form.is_valid())
            self.assertIn("exactly three", str(form.errors["images"]))
        form = BlogBlockForm(data={
            "post": self.post.pk, "section": 1, "gallery_style": "featured",
            "images": [image.pk for image in images[:3]],
            "image_order": ",".join(str(image.pk) for image in reversed(images[:3])),
            "caption": "Shared caption",
        })
        self.assertTrue(form.is_valid(), form.errors)
        block = form.save()
        self.assertEqual(block.layout, BlogBlock.Layout.FEATURED)
        self.assertEqual(BlogBlockForm(instance=block)["gallery_style"].value(), "featured")
        self.post.content = "<p>[[image:1]]</p>"
        self.post.save()
        soup = BeautifulSoup(self.client.get(self.post.get_absolute_url()).content, "html.parser")
        gallery = soup.select_one(".blog-images-featured[data-image-count='3']")
        self.assertIsNotNone(gallery)
        self.assertEqual(gallery.select_one(".blog-image-view")["href"], "/media/blog/featured-2.png")
        self.assertTrue(all(caption.has_attr("hidden") for caption in gallery.select(".blog-image-caption")))
        self.assertEqual(gallery.find_next_sibling("figcaption").get_text(), "Shared caption")
        form = BlogBlockForm(data={
            "post": self.post.pk, "section": 1, "gallery_style": "gallery",
            "images": [image.pk for image in images[:3]],
        }, instance=block)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        block.refresh_from_db()
        self.assertEqual(block.layout, BlogBlock.Layout.GALLERY)

    def test_marker_and_section_validation(self):
        with self.assertRaises(ValidationError):
            validate_markers("[[image:1]] [[image:1]]")
        with self.assertRaises(ValidationError):
            validate_markers("[[more]] [[more]]")
        with self.assertRaises(ValidationError):
            validate_markers("[[image:nope]]")
        image = BlogImage.objects.create(image="blog/test.png")
        self.post.content = "<p>[[image:2]]</p>"
        formset_class = inlineformset_factory(
            BlogPost, BlogBlock, form=BlogBlockForm, formset=BlogImageSectionFormSet,
            fields=("section", "gallery_style", "images", "image_order", "caption"), extra=0,
        )
        formset = formset_class(data={
            "blocks-TOTAL_FORMS": "1", "blocks-INITIAL_FORMS": "0",
            "blocks-MIN_NUM_FORMS": "0", "blocks-MAX_NUM_FORMS": "1000",
            "blocks-0-section": "1", "blocks-0-gallery_style": "gallery", "blocks-0-images": [str(image.pk)],
        }, instance=self.post)
        self.assertFalse(formset.is_valid())
        self.assertIn("must match", str(formset.non_form_errors()))


class BlogImageAdminTests(TestCase):
    def setUp(self):
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.settings = override_settings(MEDIA_ROOT=self.media.name)
        self.settings.enable()
        self.addCleanup(self.settings.disable)
        user = get_user_model().objects.create_superuser("admin", "admin@example.com", "test-password")
        self.client.force_login(user)

    def image_upload(self, name):
        content = BytesIO()
        Image.new("RGB", (4, 4), "red").save(content, format="PNG")
        return SimpleUploadedFile(name, content.getvalue(), content_type="image/png")

    def test_duplicate_upload_warns_and_image_can_be_renamed(self):
        add_url = reverse("admin:website_blogimage_add")
        self.client.post(add_url, {"image": self.image_upload("photo.png"), "alt_text": "One"})
        response = self.client.post(add_url, {"image": self.image_upload("photo.png"), "alt_text": "Two"}, follow=True)
        self.assertContains(response, "already exists")
        first, second = BlogImage.objects.order_by("pk")
        self.assertNotEqual(first.image.name, second.image.name)
        change_url = reverse("admin:website_blogimage_change", args=[second.pk])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(change_url, {"alt_text": "Two", "rename_to": "renamed.png", "_save": "Save"})
        self.assertEqual(response.status_code, 302)
        second.refresh_from_db()
        self.assertEqual(second.image.name, "blog/renamed.png")
        self.assertTrue(second.image.storage.exists(second.image.name))

    def test_editing_one_image_caption_does_not_change_another(self):
        first = BlogImage.objects.create(image="blog/first.png", caption="First")
        second = BlogImage.objects.create(image="blog/second.png", caption="Second")
        url = reverse("admin:website_blogimage_change", args=[first.pk])
        response = self.client.post(url, {"caption": "Updated first", "_save": "Save"})
        self.assertEqual(response.status_code, 302)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.caption, "Updated first")
        self.assertEqual(second.caption, "Second")

    def test_visual_editor_available_in_post_admin(self):
        response = self.client.get(reverse("admin:website_blogpost_add"))
        self.assertContains(response, f'src="{static("js/blog-admin.js")}?v=5"', count=1)
        self.assertContains(response, f'href="{static("css/blog-admin.css")}?v=4"', count=1)
        self.assertContains(response, "blog-visual-editor")
        self.assertContains(response, "tinymce/tinymce.min.js")
        self.assertContains(response, "blog-post-editor")
        self.assertContains(response, "data-image-edit-url")
        self.assertContains(response, 'name="blocks-__prefix__-caption"')
        image = BlogImage.objects.create(image="blog/image.png")
        image_response = self.client.get(reverse("admin:website_blogimage_change", args=[image.pk]))
        self.assertContains(image_response, 'class="blog-visual-editor"')

    def test_image_section_deletion_note_appears_under_heading(self):
        response = self.client.get(reverse("admin:website_blogpost_add"))
        soup = BeautifulSoup(response.content, "html.parser")
        heading = soup.select_one("#blocks-group h2")
        note = heading.find_next_sibling("p")
        self.assertIn("remove its matching", note.get_text())
        self.assertIn("[[image:N]]", note.get_text())
        self.assertIn("check Delete", note.get_text())
        self.assertIn("Remaining sections keep their original numbers", note.get_text())

    def test_existing_image_section_can_grow_without_layout_field(self):
        post = BlogPost.objects.create(title="Example", slug="example", content="<p>[[image:1]]</p>")
        first = BlogImage.objects.create(image="blog/first.png", link="https://example.com/photo")
        second = BlogImage.objects.create(image="blog/second.png")
        block = BlogBlock.objects.create(post=post, section=1, layout=BlogBlock.Layout.SINGLE)
        block.images.add(first)
        url = reverse("admin:website_blogpost_change", args=[post.pk])
        self.assertNotContains(self.client.get(url), 'name="blocks-0-layout"')
        response = self.client.post(url, {
            "title": post.title, "slug": post.slug, "content": post.content,
            "created_at_0": "2020-01-01", "created_at_1": "12:00:00",
            "updated_at_0": "2020-01-01", "updated_at_1": "12:00:00",
            "blocks-TOTAL_FORMS": "1", "blocks-INITIAL_FORMS": "1",
            "blocks-MIN_NUM_FORMS": "0", "blocks-MAX_NUM_FORMS": "1000",
            "blocks-0-id": str(block.pk), "blocks-0-section": "1", "blocks-0-gallery_style": "gallery",
            "blocks-0-images": [str(first.pk), str(second.pk)],
            "blocks-0-image_order": f"{second.pk},{first.pk}", "blocks-0-caption": "Gallery",
            "_save": "Save",
        })
        self.assertEqual(response.status_code, 302)
        block.refresh_from_db()
        self.assertEqual(block.layout, BlogBlock.Layout.SINGLE)
        self.assertEqual([image.pk for image in block.ordered_images()], [second.pk, first.pk])
        first.refresh_from_db()
        self.assertEqual(first.link, "https://example.com/photo")

    def test_new_post_saves_image_section_without_layout_field(self):
        image = BlogImage.objects.create(image="blog/image.png")
        response = self.client.post(reverse("admin:website_blogpost_add"), {
            "title": "New post", "slug": "new-post", "content": "<p>[[image:1]]</p>",
            "created_at_0": "2020-01-01", "created_at_1": "12:00:00",
            "updated_at_0": "2020-01-01", "updated_at_1": "12:00:00",
            "blocks-TOTAL_FORMS": "1", "blocks-INITIAL_FORMS": "0",
            "blocks-MIN_NUM_FORMS": "0", "blocks-MAX_NUM_FORMS": "1000",
            "blocks-0-section": "1", "blocks-0-gallery_style": "gallery", "blocks-0-images": [str(image.pk)],
            "blocks-0-image_order": str(image.pk), "_save": "Save",
        })
        self.assertEqual(response.status_code, 302)
        section = BlogPost.objects.get(slug="new-post").blocks.get()
        self.assertEqual(section.layout, BlogBlock.Layout.GALLERY)
        self.assertEqual(list(section.images.all()), [image])

    def test_duplicate_upload_warning_is_visible_in_popup(self):
        url = reverse("admin:website_blogimage_add")
        self.client.post(url, {"image": self.image_upload("photo.png")})
        response = self.client.post(url + "?_popup=1&_to_field=id", {
            "image": self.image_upload("photo.png"), "_popup": "1", "_to_field": "id",
        })
        self.assertContains(response, "already exists")
        self.assertContains(response, "blog-popup-continue")


class WeeblyImportTests(TestCase):
    def test_provisional_species_category_is_imported_as_other(self):
        now = timezone.now()
        post = SourcePost("example", "Example", "Example", now, now, "<p>Example</p>")
        categories = {
            "provisional-species-names": ("Provisional Species Names", {"example"}),
            "other": ("Other", {"example"}),
        }
        self.assertTrue(Command().save_post(post, categories, {}))
        saved = BlogPost.objects.get(slug="example")
        self.assertEqual(list(saved.categories.values_list("slug", flat=True)), ["other"])
        self.assertFalse(BlogCategory.objects.filter(slug="provisional-species-names").exists())

    def test_parser_preserves_text_breaks_and_image_sections(self):
        html = b"""
        <div class="blog-post">
          <h2 class="blog-title">#1 - Example (Example species)</h2>
          <span class="date-text">1/2/2020</span>
          <div class="blog-content">
            <div class="paragraph">Before <em>italic</em>.</div>
            <div class="wsite-image"><a><img src="/uploads/a.jpg" alt="Example"></a><div>Caption</div></div>
            <div><!--BLOG_SUMMARY_END--></div>
            <div class="imageGallery"><a href="/uploads/b_orig.jpg" title="Credit"><img src="/uploads/b.jpg"></a></div>
            <div id="123-slideshow"></div>
            <script>render({images:[{"url":"9/1/c.jpg","caption":"Slide"}]})</script>
            <div class="paragraph">After.</div>
          </div>
        </div>
        """
        post = parse_post(html, "1-example", "2021-01-02T10:00:00+00:00")
        self.assertEqual((post.species_number, post.common_name, post.species_name), (1, "Example", "Example species"))
        self.assertEqual([section.layout for section in post.sections], ["single", "gallery", "gallery"])
        self.assertEqual(post.sections[0].images[0].caption, "Caption")
        self.assertEqual(post.sections[1].images[0].caption, "Credit")
        self.assertEqual(post.sections[1].images[0].fallback, "https://www.aldendirks.com/uploads/b.jpg")
        self.assertIn("[[more]]", post.content)
        self.assertEqual(validate_markers(post.content), [1, 2, 3])
        self.assertIn("<em>italic</em>", post.content)

    def test_import_is_idempotent_and_preserves_image_order(self):
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            picture = Path(directory) / "source.png"
            Image.new("RGB", (4, 4), "red").save(picture)
            now = timezone.now()
            images = [SourceImage("https://www.aldendirks.com/uploads/a.png"),
                      SourceImage("https://www.aldendirks.com/uploads/b.png")]
            post = SourcePost("example", "Example", "Example", now, now, "<p>[[image:1]]</p>",
                              sections=[SourceSection("two", images)])
            downloaded = {image.url: (image.url, picture) for image in images}
            command = Command()
            self.assertTrue(command.save_post(post, {}, downloaded))
            block = BlogPost.objects.get(slug="example").blocks.get()
            self.assertEqual([image.source_url for image in block.ordered_images()], [image.url for image in images])
            self.assertFalse(command.save_post(post, {}, downloaded))
            self.assertEqual(BlogPost.objects.count(), 1)
