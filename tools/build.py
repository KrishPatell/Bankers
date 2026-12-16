#!/usr/bin/env python3
"""Build the deployable site from the Webflow export + the CMS CSVs.

    python tools/build.py [--skip-assets]

Reads the untouched Webflow export in src/ and writes a complete static site
into dist/. src/ is never modified, so any run is reproducible and a bad run is
undone by deleting dist/.
"""

import argparse
import html as htmllib
import json
import os
import re
import shutil
import sys
import unicodedata
import urllib.parse
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cmsdata
import nanofat
import schema as ENTITY_SCHEMA
import wfconfig as CFG
import wfhtml as W

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")

# The Webflow export lives in src/, deliberately not at the repository root.
# A root full of ready-looking index.html/css/images is dangerous: if the host is
# ever pointed at the root it will happily publish the *unbound* templates -
# empty collection lists, "No items found." everywhere - and the deploy looks
# successful. With the export under src/ that misconfiguration 404s instead.
SRC = os.path.join(ROOT, "src")

STATIC_DIRS = ["css", "js", "images", "fonts", "documents"]

STATIC_META = {
    "products.html": {
        "title": "Treatments and Consultation Locations | Bankers Vascular",
        "desc": "Explore treatment information and consultation locations from Bankers Vascular in Gujarat.",
    },
    "bankers-notes.html": {
        "title": "Bankers Notes | Dr. Mohal Banker | Bankers Vascular Centre",
        "desc": "Expert notes, practical guidance, and treatment insights personally shared by Dr. Mohal Banker.",
    },
    "youtube.html": {
        "title": "YouTube Videos | Bankers Vascular Centre",
        "desc": "Watch the latest vascular health, knee pain, varicose vein, and minimally invasive treatment videos from Bankers Vascular Centre.",
    },
    "bng-con-2025.html": {
        "title": "BnG Con 2025 | Bankers Vascular Centre",
        "desc": "Learn about BnG Con 2025, a Bankers Vascular Centre conference for vascular and interventional radiology professionals.",
    },
    "bng-con-2026.html": {
        "title": "BnG Conference 2026 | Bankers Vascular Centre",
        "desc": "Join BnG Conference 2026 by Bankers Vascular Centre, an annual virtual medical conference exploring medical innovations, interventional radiology and minimally invasive healthcare. Watch live on Facebook and YouTube.",
    },
    "bng-conference-november-2024.html": {
        "title": "BnG Conference November 2024 | Bankers Vascular Centre",
        "desc": "Highlights from the November 2024 BnG Conference at Bankers Vascular Centre.",
    },
}

MOHAL_DOCTOR_SLUG = "dr-mohal-banker"
MOHAL_PROFILE_URL = "/our-doctors/" + MOHAL_DOCTOR_SLUG
MOHAL_BLOG_AUTHOR_SLUG = "dr-mohal"

# These overrides correct known metadata defects using only the corresponding
# page's visible subject matter or profile identity.  They intentionally do
# not add medical efficacy, availability, or credential claims.
DETAIL_META_OVERRIDES = {
    ("blog", "plantar-fasciitis-why-some-patients-continue-to-suffer-despite-conventional-treatment"):
        "Understand why plantar fasciitis symptoms can persist despite conventional care and when to seek a clinical assessment.",
    ("blog", "the-rise-of-minimally-invasive-treatments-why-patients-prefer-them-over-surgery-for-varicose-veins"):
        "An overview of why some patients consider minimally invasive approaches for varicose veins and the questions to discuss with a clinician.",
    ("our-doctors", "dr-dimple"):
        "Learn about Dr. Dimple Parmar, a physiotherapist at Bankers Vascular Centre.",
    ("our-doctors", "dr-janvi"):
        "Learn about Dr. Janvi B. Shah and her professional profile at Bankers Vascular Centre.",
    ("our-doctors", "dr-payal-vadlani"):
        "Learn about Dr. Payal Vadlani, a physiotherapist at Bankers Vascular Centre, focused on rehabilitation, conservative care and patient support.",
    ("treatment", "foam-sclerotherap"):
        "Explore foam sclerotherapy information from Bankers Vascular Centre and discuss whether this treatment option may be appropriate for your needs.",
    ("blog", "uterine-fibroids"):
        "Learn about uterine fibroids, including where they can develop, common symptoms, diagnosis considerations and treatment options to discuss with a clinician.",
    ("blog", "venous-veins-and-thrombus"):
        "Understand superficial and deep venous thrombus, how they can relate to varicose veins, and why timely clinical evaluation of symptoms matters.",
    ("blog", "klippel-trenaunay-syndrome"):
        "Learn about Klippel-Trenaunay syndrome, a congenital condition affecting blood vessels and tissues, and approaches used to manage symptoms.",
    ("blog", "www-bankersvascular-ulcers"):
        "Read a varicose vein ulcer case study covering chronic venous ulcers, symptoms, clinical assessment, management, prevention and follow-up care.",
    ("blog", "why-obesity-is-a-major-cause-of-varicose-veins"):
        "Learn how excess body weight can increase venous pressure, affect vein valves and contribute to varicose vein symptoms and related leg discomfort.",
    ("blog", "piles"):
        "Understand piles (hemorrhoids), including common causes, symptoms, self-care measures and when to seek clinical advice for persistent symptoms.",
}

# Verified consultation/branch locations used only on their matching city pages.
CITY_LOCATION_DATA = {
    "ahmedabad": {
        "eyebrow": "Ahmedabad hospital",
        "heading": "Visit Bankers Vascular Hospital in Ahmedabad",
        "name": "Bankers Vascular Hospital",
        "address": "2nd & 3rd Floor, RJP House, 100 Ft Anand Nagar Rd, Opp. Scarlet Heights, Nr Gopi Restaurant, Ahmedabad, Gujarat 380015",
        "city": "Ahmedabad",
        "postal_code": "380015",
    },
    "rajkot": {
        "eyebrow": "Rajkot consultation location",
        "heading": "Visit us at Akanksha IVF Hospital",
        "name": "Akanksha IVF Hospital",
        "address": "Akshar Square, near Raiya Circle, Tirupati Nagar, Rajkot, Gujarat 360001",
        "city": "Rajkot",
        "postal_code": "360001",
    },
    "bhavnagar": {
        "eyebrow": "Bhavnagar consultation location",
        "heading": "Visit us at Bajrangdas Arogyadham",
        "name": "Shree Bajrangdasbapa Arogyadham",
        "address": "Chowk, Panwadi, Bhavnagar, Gujarat 364001",
        "city": "Bhavnagar",
        "postal_code": "364001",
    },
    "surat": {
        "eyebrow": "Surat consultation location",
        "heading": "Visit us at Gastron Hospital",
        "name": "Gastron Hospital - By Dr Vimal Dhaduk",
        "address": "202, Ayush Doctor House Station to Lal Darwaja Station Road, Lal Darwaja, Surat, Gujarat 395003",
        "city": "Surat",
        "postal_code": "395003",
    },
    "vadodara": {
        "eyebrow": "Vadodara branch",
        "heading": "Visit Bankers Vascular Centre in Vadodara",
        "name": "Bankers Vascular Centre",
        "address": "201, 2nd Floor, Ignite Complex, Above Meera Clinic and Eye Hospital, Opp. Agrawal Cars, Laxmi Colony, Anand Nagar, Akota, Vadodara, Gujarat 390007",
        "city": "Vadodara",
        "postal_code": "390007",
    },
    "rajasthan": {
        "eyebrow": "Rajasthan consultation location",
        "heading": "Visit us at Gyayak Hospital, Banswara",
        "name": "GYAYAK HOSPITAL",
        "address": "GCHF+3J5, 40, Banswara Road, Industrial Area, Banswara, Rajasthan 327001",
        "city": "Banswara",
        "postal_code": "327001",
    },
}

CITY_LOCATION_PHONES = ("9909908428", "9909903449")


# Shell pages copied through the shell-rewrite pass.
def shell_pages():
    pages = sorted(
        f for f in os.listdir(SRC)
        if f.endswith(".html") and f not in CFG.EXCLUDE_PAGES
    )
    return pages + sorted(CFG.EXTRA_SHELL_PAGES)


warnings = []


def warn(msg):
    warnings.append(msg)


# --------------------------------------------------------------- URL rewriting

# index.html -> /, everything else -> /<name>, with the three directory pages
# mapped to their folder form.
def page_url(filename):
    extra = CFG.EXTRA_SHELL_PAGES.get(filename)
    if extra:
        return extra["url"]
    if filename == "index.html":
        return "/"
    if filename in CFG.DIRECTORY_PAGES:
        return "/" + CFG.DIRECTORY_PAGES[filename].rsplit("/", 1)[0]
    return "/" + filename[:-len(".html")]


PAGE_URLS = None  # filled in main()

# Historic URLs still occur in exported CMS rich text and Webflow shells.
# Resolve them while building so they cannot reintroduce internal 404s.
LEGACY_INTERNAL_PATHS = {
    "/departments/platelet-rich-plasma": "/treatment/platelet-rich-plasma",
    "/departments/varicose-vein": "/departments/varicose-veins",
    "/varicose-vein": "/varicose-veins/ahmedabad",
    "/varicose-vein/": "/varicose-veins/ahmedabad",
}


def rewrite_links(html):
    """Make every in-page reference root-absolute.

    Generated CMS pages live one directory deep, so the export's relative
    'css/…' / 'images/…' / 'about.html' references would resolve wrongly there.
    Root-absolute paths remove the whole class of depth bugs at once. The CSS
    file is left alone: its '../images/' is already correct relative to /css/.
    """
    def fix(url):
        u = url.strip()
        if not u or u.startswith((
            "#", "/", "http://", "https://", "mailto:", "tel:", "data:",
            "javascript:",
        )):
            return url
        u = re.sub(r"^\./", "", u)
        u = re.sub(r"^(\.\./)+", "", u)
        base = u.split("?")[0].split("#")[0]
        tail = u[len(base):]
        if base in PAGE_URLS:
            return PAGE_URLS[base] + tail
        for d in STATIC_DIRS:
            if base.startswith(d + "/"):
                return "/" + u
        if base.endswith(".html"):
            return "/" + base[:-len(".html")] + tail
        return url

    def attr_sub(m):
        return '%s="%s"' % (m.group(1), fix(m.group(2)))

    html = re.sub(r'\b(href|src)="([^"]*)"', attr_sub, html)

    # The exported sidebar and CTA links use a Bitly redirect. Point visitors
    # directly to WhatsApp so the destination is transparent and dependable.
    html = html.replace(
        "https://bit.ly/4cMeFYa",
        "https://api.whatsapp.com/send/?phone=%2B919909908428&amp;text=&amp;type=phone_number&amp;app_absent=0",
    )

    def srcset_sub(m):
        parts = []
        for chunk in m.group(1).split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            bits = chunk.split(None, 1)
            bits[0] = fix(bits[0])
            parts.append(" ".join(bits))
        return 'srcset="%s"' % ", ".join(parts)

    html = re.sub(r'srcset="([^"]*)"', srcset_sub, html)

    # Keep in-content links to the live domain on-site.
    html = re.sub(
        r'https?://(?:www\.)?bankersvascular\.com(?=[/"\'\s])',
        "", html,
    )
    html = html.replace('href=""', 'href="/"')
    for old, new in LEGACY_INTERNAL_PATHS.items():
        html = html.replace('href="%s"' % old, 'href="%s"' % new)
    return html


# ------------------------------------------------------------------- head meta

def _esc_attr(s):
    return htmllib.escape(s or "", quote=True)


def set_head_meta(html, title=None, desc=None, image=None, canonical=None,
                  noindex=False, keywords=None):
    # Social crawlers need an absolute image URL.  Page content itself keeps
    # root-relative assets, but Open Graph/Twitter metadata must not.
    if image and image.startswith("/"):
        image = CFG.SITE_URL + image
    if title is not None:
        html = re.sub(r"<title>.*?</title>",
                      lambda m: "<title>%s</title>" % htmllib.escape(title),
                      html, count=1, flags=re.S)
    def meta(pattern, value):
        nonlocal html
        if value is None:
            return
        attr = pattern.replace("\\", "")
        # Webflow exports meta attributes in both orders. Match the entire tag
        # by its identifying attribute rather than assuming content comes first.
        rx = re.compile(r'<meta(?=[^>]*\b%s)[^>]*>' % re.escape(attr))
        repl = '<meta content="%s" %s>' % (_esc_attr(value), attr)
        if rx.search(html):
            html = rx.sub(lambda m: repl, html, count=1)
        else:
            html = html.replace("</head>", "  %s\n</head>" % repl, 1)

    meta('name="description"', desc)
    meta('name="keywords"', keywords)
    meta('property="og:title"', title)
    meta('property="og:description"', desc)
    meta('property="og:image"', image)
    meta('name="twitter:title"', title)
    meta('name="twitter:description"', desc)
    meta('name="twitter:image"', image)
    if canonical is not None:
        meta('property="og:url"', canonical)
        meta('name="twitter:card"', "summary_large_image")

    if canonical is not None:
        html = re.sub(r'<link href="[^"]*" rel="canonical">',
                      '<link href="%s" rel="canonical">' % _esc_attr(canonical),
                      html, count=1)
    if noindex and "<title>" in html:
        html = html.replace("</head>", '  <meta name="robots" content="noindex">\n</head>', 1)
    return html


def ensure_meta_description(html):
    """Give indexable pages a useful fallback when a CMS row has no excerpt."""
    has_description = re.search(
        r'<meta[^>]+name="description"[^>]+content="[^\"]+"|'
        r'<meta[^>]+content="[^\"]+"[^>]+name="description"', html, re.I)
    if has_description:
        return html
    title = re.search(r"<title>(.*?)</title>", html, re.S)
    subject = re.sub(r"\s+", " ", htmllib.unescape(title.group(1) if title else ""))
    subject = subject.replace(CFG.BRAND_TITLE, "").strip(" |-")
    return set_head_meta(
        html,
        desc=("Learn about %s at Bankers Vascular Centre. "
              "Contact our team to book a consultation." % subject)[:300],
    )


def enforce_single_h1(html):
    """Keep the first page H1 and demote accidental additional H1s."""
    matches = list(re.finditer(r"</?h1\b[^>]*>", html, re.I))
    if len(matches) <= 2:
        return html
    first_close = next((i for i, m in enumerate(matches) if m.group(0).lower().startswith("</")), None)
    if first_close is None:
        return html
    keep_until = matches[first_close].end()
    head, tail = html[:keep_until], html[keep_until:]
    tail = re.sub(r"<(/?)h1(?=[\s>])", r"<\1h2", tail, flags=re.I)
    return head + tail


# ------------------------------------------------------------------- rich text

_BARE_HOST = re.compile(r"^https?://[^/]+/?$", re.I)


def meaningful_url(u):
    """False for empty values and bare domains like 'https://www.facebook.com/'.

    Linking a doctor's 'profile' at facebook.com's homepage is worse than
    showing no icon, so those get dropped.
    """
    u = (u or "").strip()
    return bool(u) and not _BARE_HOST.match(u)


def clean_richtext(rt, assets):
    """Prepare CMS rich text for static hosting."""
    if not rt:
        return ""
    rt = assets.rewrite(rt)
    # Webflow leaves empty id="" on every element; they are noise and
    # duplicate ids are invalid HTML.
    rt = re.sub(r'\s+id=""', "", rt)
    # Keep internal links on-site; open external ones safely.
    rt = re.sub(r'https?://(?:www\.)?bankersvascular\.com(?=[/"\'])', "", rt)
    for old, new in LEGACY_INTERNAL_PATHS.items():
        rt = rt.replace('href="%s"' % old, 'href="%s"' % new)

    def anchor(m):
        tag = m.group(0)
        href = W.get_attr(tag, "href") or ""
        if href.startswith(("http://", "https://")):
            if 'target=' not in tag:
                tag = W.set_attr(tag, "target", "_blank")
            tag = W.set_attr(tag, "rel", "noopener")
        return tag

    rt = re.sub(r"<a\s[^>]*>", anchor, rt)
    # CMS images must not block first paint.
    rt = re.sub(r"<img\s(?![^>]*loading=)", '<img loading="lazy" ', rt)
    # The page template supplies the document H1. Demote pasted rich-text H1s
    # so each indexable page has one unambiguous primary heading.
    rt = re.sub(r"<(/?)h1(?=[\s>])", r"<\1h2", rt, flags=re.I)
    # Webflow's reserved placeholder is not meaningful alternative text.
    rt = re.sub(r'\balt=("|\')__wf_reserved_inherit\1',
                'alt="Medical treatment illustration"', rt)
    return rt


# ------------------------------------------------------------- item rendering

class Binder:
    """Applies a binding set to one cloned collection item."""

    def __init__(self, assets):
        self.assets = assets

    def value(self, item, field):
        """Resolve a field spec: a name, a fallback list, or an @-expression."""
        if isinstance(field, list):
            for f in field:
                v = self.value(item, f)
                if v:
                    return v
            return ""
        if field == "@date":
            d = item.get("_date")
            return d.strftime("%B %d, %Y") if d else ""
        if isinstance(field, str) and field.startswith("@author."):
            author = item.get("_author")
            if not author:
                return ""
            return (author.get(field[len("@author."):]) or "").strip()
        return (item.get(field) or "").strip()

    def apply(self, frag, item, bindings, url=None):
        url = url if url is not None else item.get("_url")
        for b in bindings:
            kind = b["kind"]
            if kind == "link":
                target = self.value(item, b["field"]) if b.get("field") else url
                frag = self._links(frag, target)
            elif kind == "self_text_link":
                frag = self._links(frag, url)
                frag = self._set_text_root(frag, item.name)
            elif kind == "price":
                frag = self._price(frag, self.value(item, b["field"]))
            else:
                frag = self._one(frag, item, b, url)
        return frag

    # -- individual binding kinds

    def _one(self, frag, item, b, url):
        start = W.find_bound(frag, b["cls"])
        if start < 0:
            return frag
        val = self.value(item, b["field"])
        kind = b["kind"]

        # An empty value with on_empty drops the element - or a named ancestor -
        # rather than leaving an empty node or Webflow's grey placeholder image.
        if not val and b.get("on_empty"):
            mode = b["on_empty"]
            if mode == "remove":
                s, e = W.find_block(frag, start)
                return frag[:s] + frag[e:]
            if mode.startswith("remove:"):
                wrapper = mode.split(":", 1)[1]
                blk = W.block_by_class(frag, wrapper)
                if blk:
                    return frag[:blk[0]] + frag[blk[1]:]
                s, e = W.find_block(frag, start)
                return frag[:s] + frag[e:]

        if kind == "img":
            if not val:
                return frag  # leave the placeholder rather than emit src=""
            src = self.assets.url(val)
            alt = self.value(item, b["alt"]) if b.get("alt") else ""
            def fix_img(tag):
                tag = W.set_attr(tag, "src", _esc_attr(src))
                tag = W.del_attr(tag, "srcset")
                tag = W.del_attr(tag, "sizes")
                tag = W.set_attr(tag, "alt", _esc_attr(alt))
                if "loading=" not in tag:
                    tag = W.set_attr(tag, "loading", "lazy")
                return W.drop_class(tag, "w-dyn-bind-empty")
            return W.edit_open_tag(frag, start, fix_img)

        if kind == "bg":
            if not val:
                return frag
            src = self.assets.url(val)
            style = 'background-image:url(&quot;%s&quot;)' % _esc_attr(src)
            return W.edit_open_tag(frag, start,
                                   lambda t: W.set_attr(t, "style", style))

        if kind == "richtext":
            body = clean_richtext(val, self.assets)
        elif kind == "text":
            body = htmllib.escape(val)
        else:
            raise ValueError("unknown binding kind %r" % kind)

        if not val:
            return frag
        frag = W.edit_open_tag(frag, start,
                              lambda t: W.drop_class(t, "w-dyn-bind-empty"))
        return W.set_inner(frag, W.find_block(frag, start), body)

    def _links(self, frag, target):
        if not target:
            return frag
        out, pos = [], 0
        for m in re.finditer(r'<a\s[^>]*href="#"[^>]*>', frag):
            tag = m.group(0)
            new = W.set_attr(tag, "href", _esc_attr(target))
            new = W.drop_class(new, "w-dyn-bind-empty")
            if target.startswith("http"):
                new = W.set_attr(new, "target", "_blank")
                new = W.set_attr(new, "rel", "noopener")
            out.append(frag[pos:m.start()])
            out.append(new)
            pos = m.end()
        out.append(frag[pos:])
        return "".join(out)

    def _set_text_root(self, frag, text):
        """Set the label on the item's anchor.

        Target the <a> specifically: in the Treatment dropdown the wrapping
        toggle <div> carries the same `nav-dropdown-link` class, and writing to
        that would wipe out the anchor inside it.
        """
        m = re.search(r"<a\s[^>]*>", frag)
        if not m:
            return frag
        start = m.start()
        frag = W.edit_open_tag(frag, start,
                              lambda t: W.drop_class(t, "w-dyn-bind-empty"))
        return W.set_inner(frag, W.find_block(frag, start),
                           htmllib.escape(text))

    def _price(self, frag, price):
        """The price <p> has no class of its own; it is the bound <p> inside the
        'Rs.' link block."""
        blk = W.block_by_class(frag, "link-block-15")
        if not blk:
            return frag
        seg = frag[blk[0]:blk[1]]
        i = W.find_by_class(seg, "w-dyn-bind-empty")
        if i < 0:
            return frag
        if not price:
            # No price on file: drop the whole "Rs. ___" link rather than
            # showing a bare "Rs." with nothing after it.
            return frag[:blk[0]] + frag[blk[1]:]
        try:
            shown = "{:,}".format(int(float(price)))
        except ValueError:
            shown = price
        seg = W.edit_open_tag(seg, i, lambda t: W.drop_class(t, "w-dyn-bind-empty"))
        seg = W.set_inner(seg, W.find_block(seg, i), htmllib.escape(shown))
        return frag[:blk[0]] + seg + frag[blk[1]:]


# ------------------------------------------------------------- list population

# Blog categories in the CMS are intentionally broad.  The public blog index
# needs a more useful visitor-facing topic grouping without changing historic
# CMS records or their URLs.  A post may belong to more than one topic.
BLOG_TOPIC_PATTERNS = {
    "varicose": (
        r"\bvaricose\b", r"\bvenous\b", r"\bvein(?:s)?\b",
        r"\bsclerotherap", r"\bvenaseal\b", r"\bchronic venous\b",
    ),
    "knee-joint": (
        r"\bknee\b", r"\bjoint\b", r"\bosteoarthritis\b",
        r"\bgenicular\b", r"\bgae\b", r"\bheel pain\b",
        r"\bfrozen shoulder\b", r"\brotator cuff\b",
    ),
    "prp": (
        r"\bprp\b", r"\bplatelet.rich plasma\b", r"\bregenerative\b",
        r"\bmuscle strain\b", r"\bsports injur",
    ),
    "vascular": (
        r"\bperipheral artery\b", r"\bpad\b", r"\bdeep vein thrombosis\b",
        r"\bdvt\b", r"\bvascular ultrasound\b", r"\bultrasound\b",
        r"\bvenous ulcer\b", r"\bblood circulation\b",
    ),
    "womens-health": (
        r"\bpregnan", r"\buterine\b", r"\bfibroid\b", r"\bfibroadenoma\b",
        r"\bbreast\b", r"\bwomen'?s health\b",
    ),
    "weight-metabolic": (
        r"\bmounjaro\b", r"\btirzepatide\b", r"\bobes(?:ity|e)\b",
        r"\bmetabolic\b", r"\bweight loss\b",
    ),
    "piles-prostate": (
        r"\bpiles\b", r"\bhemorrhoid", r"\bprostate\b", r"\bpae\b",
    ),
}


def blog_topics(item):
    """Return visitor-friendly topic slugs inferred from published blog copy."""
    content = " ".join(str(item.get(field) or "") for field in (
        "Name", "Short Details", "Main Details",
    ))
    content = htmllib.unescape(re.sub(r"<[^>]+>", " ", content)).lower()
    return [topic for topic, patterns in BLOG_TOPIC_PATTERNS.items()
            if any(re.search(pattern, content) for pattern in patterns)]

def find_list(html, spec):
    """Locate (dyn_list_block, items_block) for a list spec."""
    if spec.get("container_cls"):
        outer = W.block_by_class(html, spec["container_cls"])
        if not outer:
            return None
        base = outer[0]
        lst = W.block_by_class(html, "w-dyn-list", base, outer[1])
    elif spec.get("items_cls"):
        i = W.find_by_class(html, spec["items_cls"])
        if i < 0:
            return None
        lst_start = W.open_tag_start(html, html.rfind("w-dyn-list", 0, i))
        lst = W.find_block(html, lst_start)
    else:
        i = W.find_by_class(html, spec["item_cls"])
        if i < 0:
            return None
        lst_start = W.open_tag_start(html, html.rfind("w-dyn-list", 0, i))
        lst = W.find_block(html, lst_start)
    if not lst:
        return None
    items = W.block_by_class(html, "w-dyn-items", lst[0], lst[1])
    return lst, items


def populate(html, spec, items, binder, urls=None, occurrence=0):
    """Fill one w-dyn-list with `items`, cloning its placeholder item."""
    found = find_list(html, spec)
    if not found:
        warn("list not found: %r" % (spec.get("items_cls") or spec.get("item_cls")
                                     or spec.get("container_cls")))
        return html
    lst, items_block = found
    seg = html[lst[0]:lst[1]]

    tpl_rel = W.block_by_class(seg, "w-dyn-item")
    if not tpl_rel:
        warn("no w-dyn-item template in list %r" % spec.get("items_cls"))
        return html
    template = seg[tpl_rel[0]:tpl_rel[1]]

    bindings = CFG.ITEM_BINDINGS[spec["bindings"]]
    field_overrides = spec.get("field_overrides", {})
    rendered = []
    for n, it in enumerate(items):
        url = urls[n] if urls else None
        overrides = field_overrides.get(it.get("Slug"), {})
        render_item = dict(it) if overrides else it
        if overrides:
            render_item.update(overrides)
        card = binder.apply(template, render_item, bindings, url=url)
        if spec.get("topic_filter"):
            topics = " ".join(blog_topics(render_item) or ["general"])
            card = W.edit_open_tag(
                card, 0, lambda tag: W.set_attr(tag, "data-blog-topics", topics)
            )
        rendered.append(card)
    body = "".join(rendered)

    # Replace the items container's contents, then drop the "No items found."
    # sibling now that the list is populated.
    items_rel = (items_block[0] - lst[0], items_block[1] - lst[0])
    seg = W.set_inner(seg, items_rel, body)
    empty = W.block_by_class(seg, "w-dyn-empty")
    if empty:
        if items:
            seg = seg[:empty[0]] + seg[empty[1]:]
        else:
            # A genuinely empty list keeps its empty-state block, but Webflow's
            # default "No items found." reads like a bug to a visitor.
            seg = W.set_inner(seg, empty,
                              "<div>%s</div>" % spec.get(
                                  "empty_text", "Nothing here yet."))
    if spec.get("drop_pagination"):
        pg = W.block_by_class(seg, "w-pagination-wrapper")
        if pg:
            seg = seg[:pg[0]] + seg[pg[1]:]
    return html[:lst[0]] + seg + html[lst[1]:]


def remove_dead_lists(html):
    """Delete Webflow template lists that have no CMS binding at all."""
    for cls in CFG.DEAD_LISTS:
        blk = W.block_by_class(html, cls)
        if blk:
            html = html[:blk[0]] + html[blk[1]:]
    return html


def remove_template_junk(html):
    """Remove the hidden nav <li> full of dead medicio.webflow.io demo links."""
    while True:
        i = html.find('<li class="nav-list-item position-relative hide">')
        if i < 0:
            break
        s, e = W.find_block(html, i)
        html = html[:s] + html[e:]
    # Any stragglers pointing at the template demo site.
    if "medicio.webflow.io" in html:
        html = re.sub(r'href="https?://medicio\.webflow\.io[^"]*"', 'href="/"', html)
    return html


def order_items(cms, spec):
    key = spec["collection"]
    order = spec.get("order")
    if order == "newest":
        items = cms.blogs_newest()
    elif isinstance(order, tuple):
        field, mode = order
        items = cms.sorted_by(key, field, numeric=(mode == "numeric"))
    else:
        items = list(cms.published[key])
    if spec.get("author_slug"):
        items = [item for item in items if item.get("_author") is not None
                 and item["_author"].slug == spec["author_slug"]]
    # Personal Bankers Notes must stay separate from the clinic-wide Blog
    # archive and the standard home-page blog cards.
    if spec.get("notes_only"):
        items = [item for item in items if str(item.get("Bankers Notes", "")).lower() == "true"]
    elif spec.get("exclude_notes"):
        items = [item for item in items if str(item.get("Bankers Notes", "")).lower() != "true"]
    if spec.get("include_slugs"):
        wanted = set(spec["include_slugs"])
        items = [item for item in items if item.slug in wanted]
    if spec.get("exclude_slugs"):
        excluded = set(spec["exclude_slugs"])
        items = [item for item in items if item.slug not in excluded]
    items = items[spec.get("offset", 0):]
    if spec.get("limit"):
        items = items[:spec["limit"]]
    return items


def apply_nav(html, cms, binder):
    # 401/404 are Webflow utility pages with no navbar at all.
    if "nav-menu-list-wrapper" not in html:
        return html
    for spec in CFG.NAV_LISTS:
        items = order_items(cms, spec)
        html = populate(html, spec, items, binder)
    return html


# ------------------------------------------------------------------ pagination

PAGINATION_TEMPLATE = None  # lifted from detail_treatment.html at startup


def load_pagination_template():
    src = read(os.path.join(SRC, "detail_treatment.html"))
    blk = W.block_by_class(src, "w-pagination-wrapper")
    return src[blk[0]:blk[1]] if blk else None


def build_pagination(page, total_pages, base):
    """Real prev/next controls using the export's own pagination markup."""
    if total_pages < 2 or not PAGINATION_TEMPLATE:
        return ""
    def href(p):
        return base if p == 1 else "%s/page/%d" % (base.rstrip("/"), p)
    frag = PAGINATION_TEMPLATE
    out, pos = [], 0
    for m in re.finditer(r'<a\s[^>]*href="#"[^>]*>', frag):
        tag = m.group(0)
        cls = W.get_attr(tag, "class") or ""
        if "w-pagination-previous" in cls:
            tag = (W.set_attr(tag, "href", href(page - 1)) if page > 1
                   else W.add_class(W.set_attr(tag, "href", "#"), "w-condition-invisible"))
        elif "w-pagination-next" in cls:
            tag = (W.set_attr(tag, "href", href(page + 1)) if page < total_pages
                   else W.add_class(W.set_attr(tag, "href", "#"), "w-condition-invisible"))
        out.append(frag[pos:m.start()]); out.append(tag); pos = m.end()
    out.append(frag[pos:])
    frag = "".join(out)
    # Hidden controls must not be clickable.
    frag = frag.replace('href="#"', 'href="#" aria-disabled="true" tabindex="-1"')
    return frag


# ------------------------------------------------------------------- utilities

def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def dir_size(path):
    return sum(os.path.getsize(os.path.join(b, f))
               for b, _d, fs in os.walk(path) for f in fs)


def write(rel, content):
    path = os.path.join(DIST, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)


# ----------------------------------------------------------------- form wiring

HONEYPOT = ('<input type="text" name="_gotcha" tabindex="-1" autocomplete="off" '
            'aria-hidden="true" style="position:absolute;left:-9999px;'
            'width:1px;height:1px;opacity:0">')


def canonical_field(tag, tagname):
    """Map the export's inconsistent field names onto one API contract.

    The same logical field is named four different ways across the site
    (Name / Name-2 / name-2 / name-3), and the phone input on 13 pages is
    misnamed 'email-2' while being type="tel". Normalising here means the
    endpoint has a single, checkable contract.
    """
    name = (W.get_attr(tag, "name") or "").strip()
    itype = (W.get_attr(tag, "type") or "").lower()
    # Webflow reused `email-3` for several plain-text message inputs. The
    # visible placeholder/class is the reliable signal, not that export name.
    low = " ".join(filter(None, [
        name,
        W.get_attr(tag, "id"),
        W.get_attr(tag, "placeholder"),
        W.get_attr(tag, "class"),
        W.get_attr(tag, "data-name"),
    ])).lower()
    if tagname == "textarea":
        return "Message"
    if "message" in low or "text-area" in low:
        return "Message"
    if "phone" in low or "mobile" in low or itype == "tel":
        return "Phone-Number"
    if low.startswith("name"):
        return "Name"
    if itype == "email":
        return "Email"
    if "email" in low:
        return "Email"
    if "date" in low:
        return "Date"
    if "message" in low or low.startswith("field"):
        return "Message"
    return name


def normalize_form_fields(seg):
    out, pos = [], 0
    for m in re.finditer(r"<(input|textarea|select)\s[^>]*>", seg):
        tag = m.group(0)
        if (W.get_attr(tag, "type") or "").lower() in ("submit", "hidden"):
            out.append(seg[pos:m.end()]); pos = m.end()
            continue
        if W.get_attr(tag, "name") == "_gotcha":
            out.append(seg[pos:m.end()]); pos = m.end()
            continue
        canon = canonical_field(tag, m.group(1))
        if canon:
            tag = W.set_attr(tag, "name", canon)
        out.append(seg[pos:m.start()]); out.append(tag); pos = m.end()
    out.append(seg[pos:])
    return "".join(out)


def ensure_submit(seg, page_label):
    """Give the contact form a real submit control.

    Four forms have no <input type="submit"> at all - their only button is
    <a href="#" class="outline-button">Send Message</a>, an anchor that cannot
    submit anything. Converting it to <button type="submit"> keeps every class
    (so the styling and hover interaction are unchanged) and makes the form
    actually work.
    """
    if 'type="submit"' in seg:
        return seg, False
    i = W.find_by_class(seg, "outline-button")
    if i < 0:
        warn("form on %s has no submit control and no outline-button to convert"
             % page_label)
        return seg, False
    s, e = W.find_block(seg, i)
    anchor = seg[s:e]
    open_m = re.match(r"<a\s[^>]*>", anchor)
    attrs = open_m.group(0)
    inner = anchor[open_m.end():anchor.rfind("</a>")]
    cls = W.get_attr(attrs, "class") or ""
    wid = W.get_attr(attrs, "data-w-id")
    btn = '<button type="submit" class="%s"%s data-wait="Please wait...">%s</button>' % (
        cls, ' data-w-id="%s"' % wid if wid else "", inner)
    return seg[:s] + btn + seg[e:], True


def wire_forms(html, page_label):
    """Point Webflow's dead forms at the serverless endpoint.

    Every form in the export is method="get" with no action, so submissions are
    silently dropped once the site leaves Webflow. They keep their existing
    markup and their `w-form-done` / `w-form-fail` blocks; js/forms.js drives
    those states from the POST result.
    """
    count = 0
    # Form metadata is displayed in notification emails. Use reader-friendly
    # labels instead of Webflow's export names such as "Email Form 2".
    page_display = {
        "contact-us.html": "Contact page",
    }.get(page_label, page_label.removesuffix(".html").replace("-", " ").title() + " page")
    out, pos = [], 0
    for m in re.finditer(r"<form\s[^>]*>", html):
        if m.start() < pos:
            continue
        tag = m.group(0)
        if "/.wf_auth" in tag:          # Webflow password page, not a lead form
            out.append(html[pos:m.end()]); pos = m.end()
            continue
        fstart, fend = W.find_block(html, m.start())
        seg = html[fstart:fend]
        name = W.get_attr(tag, "data-name") or W.get_attr(tag, "name") or "Form"
        if page_label == "contact-us.html":
            name = "Contact"

        new_tag = W.set_attr(tag, "method", "post")
        new_tag = W.set_attr(new_tag, "action", "/api/contact")
        new_tag = W.set_attr(new_tag, "data-form-name", _esc_attr(name))
        new_tag = W.set_attr(new_tag, "data-form-page", _esc_attr(page_display))
        for dead in ("data-wf-page-id", "data-wf-element-id", "redirect",
                     "data-redirect"):
            new_tag = W.del_attr(new_tag, dead)

        seg = new_tag + HONEYPOT + seg[m.end() - fstart:]
        seg = normalize_form_fields(seg)
        seg, _converted = ensure_submit(seg, page_label)

        out.append(html[pos:fstart])
        out.append(seg)
        pos = fend
        count += 1
    out.append(html[pos:])
    html = "".join(out)
    if count and "/js/forms.js" not in html:
        html = html.replace("</body>",
                            '  <script src="/js/forms.js" defer></script>\n</body>', 1)
    return html


# ------------------------------------------------------- dead-link repairs

def fix_dead_links(html):
    """Repair anchors the export left pointing at '#'.

    Only unambiguous cases: brand logos, the single-locale switcher, and the
    footer 'Training' link whose target page exists. Interaction-driven toggles
    (the chat widget) legitimately keep href="#".
    """
    # Brand logos in the mobile nav and the footer.
    html = re.sub(r'<a href="#"(\s+class="navbar-brand)', r'<a href="/"\1', html)
    # Single-locale switcher.
    html = re.sub(r'<a hreflang="en" href="#"', '<a hreflang="en" href="/"', html)

    # Footer link whose label names a page that exists.
    labels = {"Training": "/training", "Home": "/", "Blog": "/blog",
              "Contact Us": "/contact-us", "Departments": "/departments",
              "About Us": "/about-banker-vascular-center"}
    def footer_link(m):
        block = m.group(0)
        label = re.search(r"<div>([^<]+)</div>\s*</a>\s*$", block)
        if label:
            target = labels.get(label.group(1).strip())
            if target:
                return block.replace('href="#"', 'href="%s"' % target, 1)
        return block

    html = re.sub(r'<a href="#"\s+class="footer-link-two[^"]*"[^>]*>.*?</a>',
                  footer_link, html, flags=re.S)
    return html


def normalize_verified_branch_nap(html):
    """Keep the shared footer aligned with the verified Vadodara branch data.

    The Webflow export repeats this legacy footer in every template.  Updating
    it at build time keeps all generated pages consistent without hand-editing
    a large number of exported templates.
    """
    legacy = (r'<strong>Baroda</strong><br>201, Ignite, Opp\. Agrawal Motors\. <br>'
              r'Above Meera Clinic and Eye Hopsital,<br>Dinesh Mill Road, <br>'
              r'Akota,\s*Vadodara-390020')
    verified = ('<strong>Vadodara</strong><br>201, 2nd Floor, Ignite Complex,<br>'
                'Above Meera Clinic and Eye Hospital,<br>Opp. Agrawal Cars,<br>'
                'Laxmi Colony, Anand Nagar, Akota,<br>Vadodara, Gujarat 390007')
    return re.sub(legacy, verified, html)


def confirmed_location_hours(url):
    """Return confirmed hours only for a supported city landing-page URL."""
    if not url.startswith(("/varicose-veins/", "/non-surgical-knee-pain/")):
        return None
    city = url.rsplit("/", 1)[-1]
    return ENTITY_SCHEMA.LOCATION_HOURS.get(city)


def apply_city_opening_hours(html, url):
    """Apply the confirmed city's hours to its visible location surfaces."""
    hours = confirmed_location_hours(url)
    if not hours:
        return html
    display = hours["display"]

    # City pages inherit the shared footer template, but the footer must not
    # contradict the location-specific hours shown on the page.
    html = re.sub(
        r"<footer\b[^>]*>.*?</footer>",
        lambda match: match.group(0).replace("08:00 AM - 07:00 PM", display),
        html, count=1, flags=re.S | re.I)

    # The detail templates also contain a general Hospital Timings block.
    timing_pattern = (
        r'(<h5\b[^>]*>\s*Hospital Timings\s*</h5>\s*'
        r'<p\b[^>]*>)Monday\s*-\s*Saturday\s*\([^<]*\)'
        r'(<br>\s*Sunday\s*\(Closed\)\s*</p>)')
    html = re.sub(
        timing_pattern,
        lambda match: match.group(1) +
        "Monday - Saturday (%s)" % htmllib.escape(display) + match.group(2),
        html, count=1, flags=re.S | re.I)
    return html


def fix_obvious_typos(html):
    """Correct unambiguous export typos without changing medical claims."""
    replacements = {
        "Bankers Vacular": "Bankers Vascular",
        "Ahmedbad": "Ahmedabad",
        "Eye Hopsital": "Eye Hospital",
    }
    for old, new in replacements.items():
        html = html.replace(old, new)
    return html


GA4_MEASUREMENT_ID = "G-KJGLGHF9XR"


def ensure_direct_ga4(html):
    """Add the confirmed production GA4 tag exactly once per page."""
    config = re.compile(
        r"gtag\(\s*['\"]config['\"]\s*,\s*['\"]%s['\"]\s*\)"
        % re.escape(GA4_MEASUREMENT_ID)
    )
    if config.search(html):
        return html
    # Every public template already loads the Google tag for AW-337269747.
    # Reuse that single loader and add GA4 as a second destination rather than
    # loading gtag.js again, which keeps the page-view configuration singular.
    tag = '''  <script>
  gtag('config', '%s');
  </script>
</head>''' % GA4_MEASUREMENT_ID
    return html.replace("</head>", tag, 1)


def add_seo_internal_links(html, url):
    """Create visible, contextual routes between conditions, procedures and cities."""
    city_links = {
        "varicose": [
            ("Ahmedabad", "/varicose-veins/ahmedabad"), ("Vadodara", "/varicose-veins/vadodara"),
            ("Rajkot", "/varicose-veins/rajkot"), ("Surat", "/varicose-veins/surat"),
            ("Bhavnagar", "/varicose-veins/bhavnagar"), ("Rajasthan", "/varicose-veins/rajasthan")],
        "knee": [
            ("Ahmedabad", "/non-surgical-knee-pain/ahmedabad"), ("Vadodara", "/non-surgical-knee-pain/vadodara"),
            ("Rajkot", "/non-surgical-knee-pain/rajkot"), ("Surat", "/non-surgical-knee-pain/surat"),
            ("Bhavnagar", "/non-surgical-knee-pain/bhavnagar"), ("Rajasthan", "/non-surgical-knee-pain/rajasthan")],
    }
    links = []
    heading = "Related treatment information"
    if url == "/departments/varicose-veins":
        heading = "Varicose veins treatment locations"
        links = city_links["varicose"] + [("VenaSeal Glue Treatment", "/treatment/venaseal-glue-embolization"), ("Radiofrequency Ablation", "/treatment/radiofrequency-ablation"), ("Dr. Mohal Banker", MOHAL_PROFILE_URL)]
    elif url == "/departments/knee-pain" or url == "/treatment/genicular-artery-embolization":
        heading = "Non-surgical knee pain treatment locations"
        links = city_links["knee"] + [("Genicular Artery Embolization", "/treatment/genicular-artery-embolization"), ("Dr. Mohal Banker", MOHAL_PROFILE_URL)]
    elif url.startswith("/varicose-veins/"):
        links = [("Varicose veins treatment", "/departments/varicose-veins"), ("VenaSeal Glue Treatment", "/treatment/venaseal-glue-embolization"), ("Radiofrequency Ablation", "/treatment/radiofrequency-ablation"), ("Dr. Mohal Banker", MOHAL_PROFILE_URL)]
    elif url.startswith("/non-surgical-knee-pain/"):
        links = [("Knee pain treatment", "/departments/knee-pain"), ("Genicular Artery Embolization", "/treatment/genicular-artery-embolization"), ("Dr. Mohal Banker", MOHAL_PROFILE_URL)]
    elif url.startswith("/blog/"):
        slug = url.lower()
        if any(k in slug for k in ("varicose", "vein", "venaseal")):
            links = [("Varicose veins treatment", "/departments/varicose-veins"), ("Varicose veins treatment in Ahmedabad", "/varicose-veins/ahmedabad")]
        elif any(k in slug for k in ("knee", "gae", "genicular", "arthritis")):
            links = [("Genicular Artery Embolization", "/treatment/genicular-artery-embolization"), ("Non-surgical knee pain treatment in Ahmedabad", "/non-surgical-knee-pain/ahmedabad")]
        elif any(k in slug for k in ("prostate", "bph", "urination")):
            links = [("Prostate artery embolization", "/treatment/prostate-artery-embolization"), ("Non-surgical prostate treatment", "/departments/prostate")]
        elif any(k in slug for k in ("piles", "hemorrhoid", "stool")):
            links = [("Hemorrhoids treatment", "/treatment/hemorrhoids"), ("Non-surgical piles treatment", "/departments/piles")]
        elif "fibroadenoma" in slug:
            links = [("Non-surgical breast fibroadenoma treatment", "/departments/breast-fibroadenoma")]
    if not links or 'data-seo-links="true"' in html:
        return html
    items = "".join('<li><a href="%s">%s</a></li>' % (href, htmllib.escape(label)) for label, href in links)
    location = ""
    city = url.rsplit("/", 1)[-1]
    location_data = CITY_LOCATION_DATA.get(city) if url.startswith(("/varicose-veins/", "/non-surgical-knee-pain/")) else None
    if location_data:
        query = urllib.parse.quote_plus("%s, %s" % (location_data["name"], location_data["address"]))
        location = (
            '<section class="seo-location-section" aria-label="%s">'
            '<div class="seo-location-copy"><p class="seo-location-eyebrow">%s</p>'
            '<h2>%s</h2><p>Visit <strong>%s</strong> at %s.</p>'
            '<a class="seo-location-button" href="https://www.google.com/maps/search/?api=1&amp;query=%s" '
            'target="_blank" rel="noopener">Get directions <span aria-hidden="true">↗</span></a>'
            '<p>Call <a href="tel:+91%s">%s</a> or '
            '<a href="tel:+91%s">%s</a> to request an appointment.</p></div>'
            '<div class="seo-location-map"><iframe loading="lazy" title="%s" '
            'src="https://www.google.com/maps?q=%s&amp;output=embed" '
            'referrerpolicy="no-referrer-when-downgrade" allowfullscreen></iframe></div>'
            '</section>' % tuple(htmllib.escape(value) for value in (
                location_data["eyebrow"], location_data["eyebrow"], location_data["heading"],
                location_data["name"], location_data["address"], query,
                CITY_LOCATION_PHONES[0], CITY_LOCATION_PHONES[0],
                CITY_LOCATION_PHONES[1], CITY_LOCATION_PHONES[1],
                location_data["name"], query,
            ))
        )
        hours = confirmed_location_hours(url)
        if hours:
            hours_markup = (
                '<p>Opening hours: Monday - Saturday: <strong>%s</strong><br>'
                'Sunday: <strong>Closed</strong></p>'
                % htmllib.escape(hours["display"])
            )
            location = location.replace('<p>Call ', hours_markup + '<p>Call ', 1)
    module = ('<section class="seo-links-section" data-seo-links="true" aria-label="Related treatment links">'
              '<div class="seo-links-inner"><h2>%s</h2><ul>%s</ul>%s</div></section>'
              % (htmllib.escape(heading), items, location))
    return html.replace("<footer", module + "<footer", 1)


# ------------------------------------------------------------------- shell pass

def prepare_shell(html, cms, binder, page_label):
    """Transforms every page gets, CMS shells and detail templates alike."""
    # The exported blog template carries one generic FAQPage JSON-LD block on
    # every article, irrespective of visible FAQ content. Remove it; FAQ schema
    # should only be emitted for pages with matching visible questions/answers.
    html = re.sub(r'<script type="application/ld\+json">\s*\{[^<]*"@type"\s*:\s*"FAQPage"[^<]*\}\s*</script>',
                  '', html, flags=re.S)
    # Video/maps below the fold should not compete with the hero for bandwidth.
    html = re.sub(r'<iframe\b(?![^>]*\bloading=)', '<iframe loading="lazy"', html,
                  flags=re.I)
    html = remove_template_junk(html)
    html = remove_dead_lists(html)
    html = rewrite_links(html)
    html = fix_dead_links(html)
    html = normalize_verified_branch_nap(html)
    html = fix_obvious_typos(html)
    html = ensure_direct_ga4(html)
    if page_label in ("products.html", "services-gujarat.html"):
        # The exported map cards reproduce Google Business Profile chrome and
        # include unverified ratings, review counts, status, hours, and travel
        # estimates. Keep the legitimate route and its location links, but do
        # not present imported/profile-like claims as website content.
        verified_locations = '''<section class="services-main-maps">
          <p class="services-eyebrow">Contact our locations</p>
          <div class="services-map-grid">
            <article><div class="services-map-heading"><span aria-hidden="true">📍</span><div><strong>Bankers Vascular Hospital — Ahmedabad</strong><small>For appointments and directions, contact the Bankers Vascular team.</small></div></div><a href="/contact-us">Contact the Ahmedabad team</a></article>
            <article><div class="services-map-heading"><span aria-hidden="true">📍</span><div><strong>Bankers Vascular Centre — Vadodara</strong><small>For appointments and directions, contact the Bankers Vascular team.</small></div></div><a href="/contact-us">Contact the Vadodara team</a></article>
          </div>
        </section>'''
        html = re.sub(r'<section class="services-main-maps">.*?</section>',
                      verified_locations, html, count=1, flags=re.S)
    html = apply_nav(html, cms, binder)
    html = wire_forms(html, page_label)
    return html


def add_bankers_notes_nav(html, current=False):
    """Add the personal-notes link beside Blog on every site header."""
    # A few body sections link to this archive too; only skip injection when
    # the header navigation link itself is already present.
    if re.search(r'<a href="/bankers-notes"[^>]*>Bankers Notes</a>', html):
        return html
    if current:
        html = html.replace(
            'href="/blog" aria-current="page" class="nav-link text-block-8 w--current"',
            'href="/blog" class="nav-link text-block-8"', 1)
    link = ('<li class="nav-list-item position-relative">\n'
            '                  <div class="nav-line"></div>\n'
            '                  <a href="/bankers-notes"%s class="nav-link text-block-8%s">Bankers Notes</a>\n'
            '                </li>') % (
                ' aria-current="page"' if current else '',
                ' w--current' if current else '')
    # Some exported static pages retain the relative `blog.html` nav URL,
    # while the blog archive itself has the clean `/blog` URL.  Recognise
    # both so Bankers Notes appears in every page's shared header.
    pattern = (r'(<li class="nav-list-item position-relative">\s*'
               r'<div class="nav-line"></div>\s*'
               r'<a href="(?:/blog|blog\.html)"[^>]*>Blog</a>\s*</li>)')
    return re.sub(pattern, r'\1\n                ' + link, html, count=1)


def add_youtube_footer_link(html):
    """Keep the existing footer YouTube link without adding a header item."""
    if re.search(r'<a href="/youtube" class="footer-link-two w-inline-block">', html):
        return html
    footer_link = ('<a href="/youtube" class="footer-link-two w-inline-block">'
                   '<div class="w-embed"><span aria-hidden="true">›</span></div>'
                   '<div>YouTube</div></a>')
    footer_pattern = r'(<a href="/blog" class="footer-link-two w-inline-block">.*?</a>)'
    return re.sub(footer_pattern, r'\1\n                ' + footer_link,
                  html, count=1, flags=re.S)


def add_bng_con_2026_nav(html, current=False):
    """Add the 2026 conference to the shared Events dropdown."""
    if re.search(r'href="/bng-con-2026"[^>]*>BnG Con 2026</a>', html):
        return html
    current_attr = ' aria-current="page"' if current else ''
    current_class = ' w--current' if current else ''
    link = ('<a href="/bng-con-2026"%s class="nav-dropdown-link w-dropdown-link%s">'
            'BnG Con 2026</a>') % (current_attr, current_class)
    pattern = r'(<a href="/bng-con-2025"[^>]*>BnG Con 2025</a>)'
    return re.sub(pattern, r'\1\n                        ' + link,
                  html, count=1)


def customise_bng_con_2026(html):
    """Turn the existing conference shell into a scoped 2026 page."""
    html = html.replace("<body>", '<body class="conference-2026-page">', 1)
    old_nav = ('<a href="/bng-con-2025" aria-current="page" '
               'class="nav-dropdown-link w-dropdown-link w--current">'
               'BnG Con 2025</a>')
    html = html.replace(old_nav, '__BNG_CON_2025_NAV__', 1)
    html = html.replace("BnG Con 2025", "BnG Con 2026")
    html = html.replace("BnGcon 2025", "BnGcon 2026")
    html = html.replace("BnG conference December 2025", "BnG Conference 2026 — Details &amp; Registration")
    html = html.replace(
        "Complimentary free treatment for obesity &amp; hair fall for first 5 doctors ( one question should be asked during live talked to become eligible for free treatment)<br>",
        "Conference: BnG Con 2026 – Virtual Conference.<br>Theme: Providing Non-Surgical Treatment for Complex Medical Conditions.<br>Date: Thursday, 31st December 2026 | Time: 9 AM to 12 PM.<br>Venue: Online – Facebook &amp; YouTube Live.<br>Registration: Free but compulsory.<br>WhatsApp registration: 9909903449 or 9909908428. Send the message “BnGcon 2026”.<br>Registered participants will receive the YouTube and Facebook Live links.<br>")
    html = html.replace("28th December Sunday<br>9 am onwards", "31st December Thursday<br>9 AM to 12 PM")
    html = html.replace("Free but compulsory.", "Free but compulsory.")
    html = html.replace('href="documents/brochure.pdf"', 'href="#" aria-disabled="true"', 1)
    html = html.replace('href="/documents/Brochure-final.pdf" target="_blank"',
                        'href="#" aria-disabled="true"')
    html = html.replace("Download Brochure", "Brochure Coming Soon")

    html = html.replace(
        'class="about-hero-section about satya"',
        'class="about-hero-section about satya conference-2026-hero"', 1)
    html = re.sub(
        r'(<h1[^>]*class="breadcrumb-heading-3"[^>]*>).*?(</h1>)',
        r'\1BnG Con 2026<br>Virtual conference\2',
        html, count=1, flags=re.S)

    html = re.sub(
        r'<div class="big-video">\s*<iframe\b[^>]*>.*?</iframe>\s*</div>',
        '<div class="big-video conference-video-placeholder conference-video-poster" role="img" aria-label="BnG Conference 2026 upcoming virtual live conference with Facebook and YouTube viewing details">'
        '<img src="images/bng-conference-2026-live-card-31-dec.png" width="1742" height="903" loading="lazy" alt="BnG Conference 2026 Beyond Surgery Beyond Boundaries virtual medical conference on 31 December 2026 from 9:00 AM to 12:00 PM, live on Facebook and YouTube">'
        '</div>'
        '<div class="conference-video-socials" aria-label="Conference social links">'
        '<a class="conference-video-social-card" href="https://www.facebook.com/events/1180027978050135/" target="_blank" rel="noopener" aria-label="Watch BnG Conference 2026 on Facebook">'
        '<img src="images/facebook.svg" width="34" height="34" loading="lazy" alt="Facebook"><span>Watch on Facebook</span></a>'
        '<a class="conference-video-social-card" href="https://www.youtube.com/channel/UC6UCazRbcXgkVpIP6bhk74g" target="_blank" rel="noopener" aria-label="Watch BnG Conference 2026 on YouTube">'
        '<img src="images/mdi_youtube.svg" width="34" height="34" loading="lazy" alt="YouTube"><span>Watch on YouTube</span></a>'
        '</div>',
        html, count=1, flags=re.S)

    editorial = '''
      <section class="conference-pamphlet-section" aria-labelledby="conference-pamphlet-heading">
        <div class="conference-section-inner conference-pamphlet-inner">
          <div class="conference-pamphlet-copy">
            <p class="conference-eyebrow">CONFERENCE PAMPHLET</p>
            <h2 id="conference-pamphlet-heading">BnG Con 2026</h2>
            <p>Download the complete conference pamphlet for the Chairman’s Message, speakers and scientific programme.</p>
            <a class="conference-pamphlet-download" href="/documents/bng-con-2026-pamphlet.pdf" download>
              Download pamphlet <span aria-hidden="true">↓</span>
            </a>
          </div>
          <div class="conference-pamphlet-preview" aria-label="BnG Con 2026 pamphlet preview">
            <a href="/documents/bng-con-2026-pamphlet.pdf" target="_blank" rel="noopener" aria-label="Open the BnG Con 2026 pamphlet">
              <img src="/images/bng-con-2026-pamphlet-page-1.jpg" width="1192" height="839" loading="lazy" alt="BnG Con 2026 pamphlet page 1 showing the Chairman’s Message">
            </a>
            <a href="/documents/bng-con-2026-pamphlet.pdf" target="_blank" rel="noopener" aria-label="Open the BnG Con 2026 pamphlet">
              <img src="/images/bng-con-2026-pamphlet-page-2.jpg" width="1192" height="839" loading="lazy" alt="BnG Con 2026 pamphlet page 2 showing the scientific programme and conference details">
            </a>
          </div>
        </div>
      </section>
      <section class="conference-chairman-section" aria-labelledby="conference-chairman-heading">
        <div class="conference-section-inner conference-chairman-inner">
          <p class="conference-eyebrow">CHAIRMAN’S MESSAGE</p>
          <h2 id="conference-chairman-heading">Chairman’s Message</h2>
          <div class="conference-chairman-copy">
            <p>Hello everyone,</p>
            <p>As we approach the end of 2026, we reflect on an extraordinary year for Bankers Vascular Centre. At Bankers Vascular Centre, we have always taken the lead in introducing advanced non-surgical treatments for the benefit of our patients. Sometimes, we are the first to introduce a treatment at the national level, such as the Japanese treatment of genicular artery embolization, or at the state level, such as VenaSeal glue for varicose veins. This journey has continued for 26 years, giving us unique first-hand experience with these treatments.</p>
            <p>Whenever we have taken the initiative to introduce advanced treatments, we have encountered different experiences in terms of outcomes. Results always vary from patient to patient. When we started genicular artery embolization for knee pain in 2020, we had data from the Japanese population and their patient-selection criteria. However, the same approach does not always work in India. Our strong feedback system has helped us address this challenge and achieve better results based on data from Indian patients. The disease and treatment may be the same, but results always vary from patient to patient; as doctors, we understand this well. But do you know that a failed treatment can teach you more than a successful treatment, provided you try to understand “why it failed”? Finding the answer to that question is what makes you an experienced doctor. I believe:</p>
            <blockquote>“Experience is what you got when you didn’t get what you wanted”</blockquote>
            <h3>Foot Clinic</h3>
            <p>This year, we are launching a Foot Clinic at Bankers Vascular Hospital. Many patients suffer from multiple foot-related problems. Plantar fasciitis and diabetic neuropathy are well-known conditions affecting the feet, but the spectrum of foot disease is much broader. Currently, these conditions are not addressed comprehensively under one roof in a single hospital. At Bankers Vascular Centre, we aim to change this by offering comprehensive solutions for all foot-related problems under one roof, supported by a dedicated team of doctors.</p>
            <h3>NanoFat for Knee Osteoarthritis</h3>
            <p>At Bankers, we have started offering NanoFat treatment for knee osteoarthritis. We have performed a couple of cases in patients with meniscal tears and cartilage loss, and the results have been promising. We will discuss these cases at our conference.</p>
            <h3>Nerve Entrapment</h3>
            <p>Our results in treating nerve-entrapment pain have also been very promising. Positive results in carpal tunnel syndrome have convinced me that surgery may not be necessary for every appropriately selected patient. At Bankers, we have treated various types of nerve entrapment affecting different regions of the body, with good results. Hydrodissection has also produced very encouraging results in the treatment of nerve entrapment.</p>
            <h3>Northern Lights Experience</h3>
            <p>This year, Dr. Banker explored the Northern Lights in Norway. Chasing the Northern Lights in this Scandinavian country was an amazing experience. The most important thing is learning how to plan such a tour by yourself. Dr. Banker will share his experience and tips on how to chase the Northern Lights.</p>
            <p>We are delighted to share our experiences at our annual conference, BnG Con 2026. We will discuss what we have learned from our failures and experiences, and how we have improved ourselves. This conference is not only about academic discussions; it also offers a great feast of non-academic topics. Do join us at BnG Con 2026.</p>
          </div>
          <div class="conference-doctor-card-pair" aria-label="BnG Con 2026 conference doctors">
            <article class="conference-doctor-card">
              <div class="conference-doctor-card-photo">
                <img src="images/doctor-card-mohal-banker.png" width="800" height="800" loading="lazy" alt="Dr. Mohal Banker in black medical scrubs">
              </div>
              <div class="conference-doctor-card-body">
                <h3>Dr. Mohal Banker</h3>
                <p class="conference-doctor-card-role">Interventional Radiologist · Director</p>
                <p class="conference-doctor-card-detail">M.B.B.S., D.M.R.D.</p>
                <a class="conference-doctor-card-more" href="/our-doctors/dr-mohal-banker">More <span aria-hidden="true">→</span></a>
              </div>
            </article>
            <article class="conference-doctor-card">
              <div class="conference-doctor-card-photo">
                <img src="images/doctor-card-rozil-gandhi.png" width="800" height="800" loading="lazy" alt="Dr. Rozil Gandhi in black medical scrubs">
              </div>
              <div class="conference-doctor-card-body">
                <h3>Dr. Rozil Gandhi</h3>
                <p class="conference-doctor-card-role">Interventional Radiologist · Joint Director</p>
                <p class="conference-doctor-card-detail">DMRD, DNB, Fellowship in Radiology</p>
                <a class="conference-doctor-card-more" href="/our-doctors/dr-rozil-gandhi">More <span aria-hidden="true">→</span></a>
              </div>
            </article>
          </div>
        </div>
      </section>
      <section class="conference-theme-section" aria-labelledby="conference-theme-heading">
        <div class="conference-section-inner conference-theme-layout">
          <div class="conference-theme-copy">
            <p class="conference-eyebrow">BNG CON 2026 • VIRTUAL CONFERENCE</p>
            <h2 id="conference-theme-heading">Providing Non-Surgical Treatment for Complex Medical Conditions</h2>
            <p>Bankers Vascular Centre proudly presents <strong>BnG Con 2026 – Virtual Conference</strong>, continuing its annual tradition of medical education, innovation and knowledge sharing.</p>
            <p>Join a global virtual learning experience featuring medical expertise, scientific discussions, clinical experiences and advancements in interventional radiology and minimally invasive healthcare.</p>
            <p class="conference-theme-note"><strong>International viewership:</strong> More than 28 countries have joined our conference community. Registered participants will receive the YouTube and Facebook Live links.</p>
          </div>
          <div class="conference-theme-details">
            <div class="conference-detail-tile"><span class="conference-detail-label">Date</span><strong>Thursday, 31st December 2026</strong></div>
            <div class="conference-detail-tile"><span class="conference-detail-label">Time</span><strong>9 AM to 12 PM</strong></div>
            <div class="conference-detail-tile"><span class="conference-detail-label">Venue</span><strong>Online — Facebook &amp; YouTube Live</strong></div>
            <div class="conference-detail-tile"><span class="conference-detail-label">Registration</span><strong>Free but compulsory</strong></div>
          </div>
        </div>
      </section>
      <!-- __BNG_REGISTRATION__ -->
      <section class="conference-programme-section" aria-labelledby="conference-programme-heading">
        <div class="conference-section-inner">
          <p class="conference-eyebrow">SCIENTIFIC PROGRAMME</p>
          <h2 id="conference-programme-heading">Scientific Programme</h2>
          <div class="conference-table-wrap">
            <table class="conference-programme-table">
              <thead><tr><th scope="col">Sr. No.</th><th scope="col">Session Time</th><th scope="col">Scientific Topic</th><th scope="col">Speaker Name</th></tr></thead>
              <tbody>
                <tr><td>1</td><td>09:00–09:10 AM</td><td>Varicose veins treatment with glue</td><td>Dr. Mohal Banker</td></tr>
                <tr><td>2</td><td>09:10–09:20 AM</td><td>Knee pain treatment – G.A.E., Nanofat and regenerative treatment like PRP</td><td>Dr. Rozil Gandhi</td></tr>
                <tr><td>3</td><td>09:20–09:30 AM</td><td>Are you suffering from meniscal tear? With Nanofat + PRP treatment, no one needs meniscal repair surgery</td><td>Dr. Rozil Gandhi</td></tr>
                <tr><td>4</td><td>09:30–09:40 AM</td><td>Bleeding piles—don’t worry. Hemorrhoidal artery embolization (H.A.E.) will solve your problem non-surgically.</td><td>Dr. Mohal Banker</td></tr>
                <tr><td>5</td><td>09:40–09:50 AM</td><td>Breast fibroadenoma—V.A.B. technique</td><td>Dr. Mohal Banker</td></tr>
                <tr><td>6</td><td>09:50–10:00 AM</td><td>Prostatic artery embolization—non-surgical way to treat prostate and chronic prostatitis</td><td>Dr. Rozil Gandhi</td></tr>
                <tr><td>7</td><td>10:00–10:10 AM</td><td>Persistent arm or leg swelling? Heaviness and tightness that won’t go away? Discover treatment options for lymphedema</td><td>Dr. Dimple Parmar</td></tr>
                <tr><td>8</td><td>10:10–10:20 AM</td><td>Corns and plantar warts troubling you? Bandages failed? Discover non-surgical treatment options!</td><td>Dr. Dimple Parmar</td></tr>
                <tr><td>9</td><td>10:20–10:30 AM</td><td>Tired of tingling, burning and numbness? It’s time to treat peripheral neuropathy</td><td>Dr. Pratiksha Patoliya</td></tr>
                <tr><td>10</td><td>10:30–10:40 AM</td><td>Ganglion cyst keeps coming back? Discover non-surgical treatment options</td><td>Dr. Payal Vadlani</td></tr>
                <tr><td>11</td><td>10:40–10:50 AM</td><td>Can Morton’s neuroma be treated without surgery? Find out!</td><td>Dr. Disha Vadlani</td></tr>
                <tr><td>12</td><td>10:50–11:00 AM</td><td>That painful bump behind your heel won’t go away? Know your treatment options</td><td>Dr. Tensi Treviedi</td></tr>
                <tr><td>13</td><td>11:00–11:10 AM</td><td>Big toe deformity and painful bump? Don’t ignore it! Discover non-surgical treatment options for bunions!</td><td>Dr. Dimple Parmar</td></tr>
                <tr><td>14</td><td>11:10–11:20 AM</td><td>Twisted your ankle? Pain, swelling and difficulty walking: discover non-surgical treatment options for ankle sprain and strain</td><td>Dr. Payal Vadlani</td></tr>
                <tr><td>15</td><td>11:20–11:30 AM</td><td>Painful bent toes? Don’t ignore this foot deformity</td><td>Dr. Disha Barmeda</td></tr>
                <tr><td>16</td><td>11:30–11:40 AM</td><td>Stiff and painful big toe? Difficulty walking or bending your toe? Discover non-surgical treatment options for hallux rigidus</td><td>Dr. Tensi Trevidi</td></tr>
                <tr><td>17</td><td>11:40–11:50 AM</td><td>Can flat feet be managed without surgery? Find out</td><td>Dr. Pratiksha Patoliya</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
      <!-- __BNG_SPEAKERS__ -->
      <section class="conference-treatments-section" aria-labelledby="conference-treatments-heading">
        <div class="conference-section-inner">
          <p class="conference-eyebrow">NON-SURGICAL TREATMENTS</p>
          <h2 id="conference-treatments-heading">Non-Surgical Treatments Offered at Bankers Vascular Centre</h2>
          <div class="conference-treatment-grid">
            <article><h3>Varicose Veins</h3><p>VenaSeal Glue</p></article>
            <article><h3>Knee Osteoarthritis</h3><p>Genicular Artery Embolization, PRP and Prolotherapy</p></article>
            <article><h3>Meniscal Tear</h3><p>NanoFat + PRP</p></article>
            <article><h3>Piles</h3><p>Hemorrhoidal Artery Embolization</p></article>
            <article><h3>BPH and Chronic Prostatitis</h3><p>Prostatic Artery Embolization</p></article>
            <article><h3>Plantar Fasciitis and Achilles Tendinopathy</h3><p>Heel Pain Embolization</p></article>
            <article><h3>Carpal Tunnel Syndrome</h3><p>Hydrodissection of the Median Nerve</p></article>
            <article><h3>Frozen Shoulder</h3><p>Frozen Shoulder Embolization</p></article>
            <article><h3>Breast Fibroadenoma</h3><p>V.A.B. Technique (Vacuum-Assisted Breast Lesion Aspiration)</p></article>
            <article><h3>Foot Clinic</h3><p>Comprehensive Foot Care</p></article>
            <article><h3>Lymphedema and Wound Care</h3><p>Dedicated evaluation and care</p></article>
          </div>
          <p class="conference-medical-note"><strong>Medical review note:</strong> Treatment suitability, availability and outcomes depend on individual clinical assessment. Emerging or procedure-specific claims require medical approval before publication.</p>
        </div>
      </section>
      <section class="conference-reward-banner" aria-labelledby="conference-reward-heading">
        <div class="conference-section-inner conference-reward-inner">
          <div class="conference-reward-icon" aria-hidden="true">
            <svg viewBox="0 0 64 64" role="img" focusable="false">
              <path d="M20 9h24v15c0 8-5.3 14-12 14s-12-6-12-14V9Z" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/>
              <path d="M20 15H9v6c0 7 5 12 12 12M44 15h11v6c0 7-5 12-12 12M32 38v10M23 55h18M26 48h12" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
              <path d="M32 15.5 34.4 20l5 .7-3.6 3.5.9 5-4.7-2.4-4.7 2.4.9-5-3.6-3.5 5-.7 2.4-4.5Z" fill="currentColor" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>
            </svg>
          </div>
          <div class="conference-reward-copy">
            <p class="conference-reward-kicker">A special BnG Con 2026 opportunity</p>
            <h2 id="conference-reward-heading">Answer Correctly &amp; Win <span>FREE TREATMENT!</span></h2>
            <p class="conference-reward-focus">Varicose Veins <b>&amp;</b> Knee Pain</p>
            <p class="conference-reward-description">Participate in the BnG Conference 2026 Medical Quiz, answer all questions correctly and get a chance to receive free treatment at Bankers Vascular Centre.</p>
            <p class="conference-reward-disclaimer">Subject to medical eligibility, doctor’s evaluation and official offer terms and conditions.</p>
          </div>
        </div>
      </section>
      <section class="conference-quiz-section" id="quiz" aria-labelledby="conference-quiz-heading">
        <div class="conference-section-inner conference-quiz-card">
          <div class="conference-quiz-intro">
            <p class="conference-eyebrow">CONFERENCE QUIZ</p>
            <h2 id="conference-quiz-heading">BnG CON 2026 – Medical Quiz</h2>
            <p class="conference-quiz-subtitle">Test Your Knowledge</p>
            <p class="conference-quiz-category">Category: <span>Varicose Veins</span></p>
          </div>
          <div class="conference-quiz-app" data-bng-quiz data-config-url="/data/bng-con-2026-quiz.json">
            <div class="conference-quiz-status" data-quiz-status>
              <p class="conference-quiz-status-label">QUIZ COMING SOON</p>
              <h3>Quiz Coming Soon</h3>
              <p data-quiz-event-date>31 December 2026</p>
            </div>
            <div class="conference-quiz-play" data-quiz-play hidden>
              <div class="conference-quiz-participant-fields">
                <label>Participant Name<input type="text" data-quiz-participant-name autocomplete="name" maxlength="120" placeholder="Enter your name" required></label>
                <label>Registration ID or mobile number <span>(optional)</span><input type="text" data-quiz-registration-id autocomplete="tel" maxlength="40" placeholder="Enter ID or mobile"></label>
                <p class="conference-quiz-privacy-note">Your completed response will be saved securely for conference administration.</p>
                <p class="conference-quiz-submit-status" data-quiz-participant-status aria-live="polite"></p>
              </div>
              <div class="conference-quiz-progress-head"><span data-quiz-progress>Question 1 of 5</span><span data-quiz-category>Varicose Veins</span></div>
              <div class="conference-quiz-progress-track" role="progressbar" aria-label="Quiz progress" aria-valuemin="1" aria-valuemax="5" aria-valuenow="1"><span data-quiz-progress-bar></span></div>
              <div class="conference-quiz-question-wrap" data-quiz-question-wrap>
                <p class="conference-quiz-question-number" data-quiz-question-number>Question 1</p>
                <h3 data-quiz-question></h3>
                <div class="conference-quiz-options" role="radiogroup" aria-label="Quiz answers" data-quiz-options></div>
              </div>
              <div class="conference-quiz-controls">
                <button type="button" class="conference-quiz-button conference-quiz-button--secondary" data-quiz-previous>Previous</button>
                <button type="button" class="conference-quiz-button conference-quiz-button--primary" data-quiz-next>Next</button>
                <button type="button" class="conference-quiz-button conference-quiz-button--primary" data-quiz-submit hidden>Submit Quiz</button>
              </div>
              <p class="conference-quiz-submit-status" data-quiz-submit-status aria-live="polite"></p>
            </div>
            <div class="conference-quiz-result" data-quiz-result hidden>
              <p class="conference-quiz-result-kicker">QUIZ COMPLETED!</p>
              <h3>Quiz Completed!</h3>
              <p class="conference-quiz-score" data-quiz-score>Your Score: 0/5</p>
              <p class="conference-quiz-summary" data-quiz-summary></p>
              <div class="conference-quiz-review" data-quiz-review></div>
              <p class="conference-quiz-disclaimer">This quiz is for educational purposes only and does not provide medical diagnosis or medical advice.</p>
              <button type="button" class="conference-quiz-button conference-quiz-button--primary" data-quiz-retake>Retake Quiz</button>
            </div>
            <noscript><p class="conference-quiz-error">JavaScript is required to take this interactive quiz.</p></noscript>
          </div>
        </div>
      </section>
      <section class="conference-legacy-section" id="conference-legacy" aria-labelledby="conference-legacy-heading">
        <div class="conference-section-inner">
          <p class="conference-eyebrow">OUR CONFERENCE LEGACY</p>
          <h2 id="conference-legacy-heading">A continuing tradition of knowledge sharing</h2>
          <div class="conference-legacy-grid">
            <article class="conference-legacy-card">
              <a href="/bng-conference-november-2024" class="conference-legacy-card-media" aria-label="Open BnG Con 2024"><span>2024</span></a>
              <div class="conference-legacy-card-content"><p class="conference-legacy-year">2024</p><h3>BnG Con 2024</h3><p>Explore the Satyamev Jayate conference page, its event story and recorded sessions.</p><div class="conference-card-links"><a href="/bng-conference-november-2024" class="conference-text-link">Open BnG Con 2024</a><a href="https://www.youtube.com/watch?v=BE1U7iyxnuQ" class="conference-text-link" target="_blank" rel="noopener">Watch video</a></div></div>
            </article>
            <article class="conference-legacy-card">
              <a href="/bng-con-2025" class="conference-legacy-card-media" aria-label="Open BnG Con 2025"><span>2025</span></a>
              <div class="conference-legacy-card-content"><p class="conference-legacy-year">2025</p><h3>BnG Con 2025</h3><p>Explore the annual virtual conference page, live-stream format and event details.</p><div class="conference-card-links"><a href="/bng-con-2025" class="conference-text-link">Open BnG Con 2025</a><a href="https://www.youtube.com/watch?v=KRl2b6U8QPc" class="conference-text-link" target="_blank" rel="noopener">Watch video</a></div></div>
            </article>
            <article class="conference-legacy-card conference-legacy-card--current">
              <a href="/bng-con-2026" class="conference-legacy-card-media" aria-label="Open BnG Con 2026"><span>2026</span></a>
              <div class="conference-legacy-card-content"><p class="conference-legacy-year">Current conference</p><h3>BnG Con 2026</h3><p>Providing non-surgical treatment for complex medical conditions. 31 December 2026, 9:00 AM–12:00 PM.</p><a href="/bng-con-2026" class="conference-text-link" aria-current="page">Open BnG Con 2026</a></div>
            </article>
          </div>
        </div>
      </section>
'''

    contact_match = re.search(r'<section id="contact"[^>]*>.*?</section>', html, flags=re.S)
    old_content_match = re.search(r'<section class="section-2 c">.*?</section>', html, flags=re.S)
    if not contact_match or not old_content_match:
        raise RuntimeError("BnG conference registration or content section is missing")
    contact_section = contact_match.group(0)
    form_block = W.block_by_class(contact_section, "contact-form-block")
    if not form_block:
        raise RuntimeError("BnG conference registration form is missing")
    form_start, form_end = form_block
    contact_section = (
        contact_section[:form_start]
        + '''<div class="conference-registration-card">
              <div class="conference-registration-card-intro">
                <p class="conference-eyebrow">REGISTER FREE • COMPULSORY</p>
                <h3>Reserve your place at BnG Con 2026</h3>
                <p>Use the existing registration form or scan one of the compact QR codes. WhatsApp message: <strong>BnGcon 2026</strong>.</p>
                <div class="conference-qr-pair" aria-label="Conference registration QR codes">
                  <a class="conference-qr-mini" href="https://wa.me/919909903449?text=BnGcon%202026" target="_blank" rel="noopener">
                    <img src="images/bng-con-2026-whatsapp-qr.png" width="150" height="150" loading="lazy" alt="WhatsApp QR code for BnG Conference 2026 registration">
                    <span>WhatsApp registration</span>
                  </a>
                  <a class="conference-qr-mini" href="/bng-con-2026#contact">
                    <img src="images/bng-con-2026-registration-qr.png" width="150" height="150" loading="lazy" alt="QR code for the BnG Conference 2026 registration form">
                    <span>Website form</span>
                  </a>
                </div>
                <p class="conference-qr-help">WhatsApp: <a href="tel:+919909903449">9909903449</a> or <a href="tel:+919909908428">9909908428</a></p>
              </div>
              <div class="conference-registration-card-form">
                <h3>Registration form</h3>
                <p>Share your details and we will send the Facebook and YouTube Live links.</p>'''
        + contact_section[form_start:form_end]
        + '''</div>
            </div>'''
        + contact_section[form_end:]
    )
    html = html[:old_content_match.start()] + editorial.replace(
        '<!-- __BNG_REGISTRATION__ -->', contact_section, 1
    ) + html[contact_match.end():]

    # Reuse the exact Home page doctor section. This keeps the conference
    # speaker area aligned with the site's existing nine-doctor component and
    # lets the normal CMS population pass fill it with the published doctors.
    home_source = read(os.path.join(SRC, "index.html"))
    home_team = W.block_by_class(home_source, "team-member-section")
    if not home_team:
        raise RuntimeError("Home doctor section is missing from src/index.html")
    home_doctor_section = home_source[home_team[0]:home_team[1]]
    # The copied Home section carries Home-only scroll-reveal opacity styles.
    # BnG uses a different Webflow page interaction map, so those styles would
    # leave the copied cards hidden instead of letting the section render.
    home_doctor_section = re.sub(r'\sstyle="opacity:0"', '', home_doctor_section)
    home_doctor_section = home_doctor_section.replace("Our Team", "BnG Conference 2026", 1)
    home_doctor_section = home_doctor_section.replace(
        "Meet Our Experienced Doctor", "Meet Our Conference Speakers", 1)
    # Remove the old conference speaker block before inserting the Home section.
    # Doing this first avoids a broad post-insertion regex consuming the
    # treatments, quiz and legacy sections that follow the new speaker block.
    old_team = W.block_by_class(html, "team-member-section")
    if old_team:
        html = html[:old_team[0]] + html[old_team[1]:]
    html = html.replace('<!-- __BNG_SPEAKERS__ -->', home_doctor_section, 1)

    custom_css = '''
<style id="conference-2026-styles">
  .conference-2026-page { --conference-teal: #00687B; --conference-navy: #10283d; --conference-red: #d84c58; }
  .conference-2026-page .conference-2026-hero { background-color: #d9eff1; background-image: url('../images/Non-surgical-treatment-for-bone-on-bone-knee-pain_2Non-surgical treatment for bone-on-bone knee pain'), url('../images/hero-medical-pattern-v2.png'); background-position: 100% 100%, 100% 100%; background-repeat: no-repeat, no-repeat; background-size: auto 82%, 90%; }
  .conference-2026-page .conference-2026-hero .breadcrumb-heading-3 { color: var(--conference-navy); max-width: 760px; }
  .conference-2026-page .conference-theme { color: var(--conference-teal); font-size: .66em; letter-spacing: .02em; }
  .conference-2026-page .conference-subtitle { display: inline-block; margin-top: .16em; color: #49616c; font-size: .42em; font-weight: 600; letter-spacing: .04em; text-transform: uppercase; }
  .conference-2026-page .conference-hero-details { margin: 22px 0 26px; color: #294b5a; font-size: 17px; line-height: 1.75; }
  .conference-2026-page .conference-hero-details a { color: var(--conference-teal); font-weight: 700; text-decoration: underline; text-underline-offset: 3px; }
  .conference-2026-page .conference-video-placeholder { display: flex; align-items: center; justify-content: center; box-sizing: border-box; width: min(80%, 900px); max-width: 900px; min-height: 280px; aspect-ratio: 16 / 9; margin: 0 auto !important; padding: 32px; border: 1px solid #b8d9dd; border-radius: 18px; background: linear-gradient(135deg, #e8f5f5, #f8fbfb); color: #365d6c; text-align: center; font-size: clamp(18px, 3vw, 28px); font-weight: 700; box-shadow: 0 20px 45px rgba(16, 40, 61, .10); }
  /* Keep the supplied conference artwork independent from Webflow embed sizing. */
  .conference-2026-page .conference-video-poster { position: relative; display: block; height: auto !important; min-height: 0; aspect-ratio: auto !important; overflow: hidden; padding: 0; line-height: 0; background: #e8f5f5; }
  .conference-2026-page .conference-video-poster img { position: relative; inset: auto; display: block; width: 100% !important; height: auto !important; max-width: none; max-height: none; object-fit: contain; opacity: 1; }
  .conference-2026-page .conference-video-socials { display: flex; align-items: flex-start; justify-content: center; gap: 22px; margin: 22px auto 0; }
  .conference-2026-page .conference-video-social-card { display: flex; width: 142px; min-height: 112px; box-sizing: border-box; flex-direction: column; align-items: center; justify-content: center; gap: 9px; padding: 15px 10px; border: 1px solid #edf0f2; border-radius: 16px; background: #fff; color: #163671; box-shadow: 0 9px 22px rgba(16, 40, 61, .12); font-size: 13px; font-weight: 700; line-height: 1.25; text-align: center; text-decoration: none; transition: box-shadow .2s ease, transform .2s ease; }
  .conference-2026-page .conference-video-social-card:hover, .conference-2026-page .conference-video-social-card:focus-visible { box-shadow: 0 13px 28px rgba(16, 40, 61, .18); transform: translateY(-2px); }
  .conference-2026-page .conference-video-social-card img { width: 34px; height: 34px; object-fit: contain; filter: brightness(0) saturate(100%) invert(21%) sepia(35%) saturate(1408%) hue-rotate(181deg) brightness(83%) contrast(94%); }
  .conference-2026-page .conference-editorial-section, .conference-2026-page .conference-legacy-section, .conference-2026-page .conference-status-section { padding: 92px 24px; }
  .conference-2026-page .conference-editorial-section { background: #fff; }
  .conference-2026-page .conference-section-inner { width: min(1120px, 100%); margin: 0 auto; }
  .conference-2026-page .conference-eyebrow { margin: 0 0 14px; color: var(--conference-red); font-size: 13px; font-weight: 800; letter-spacing: .15em; }
  .conference-2026-page .conference-section-inner h2 { margin: 0 0 24px; color: var(--conference-navy); font-size: clamp(30px, 4vw, 52px); line-height: 1.1; }
  .conference-2026-page .conference-about-copy { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px 48px; max-width: 980px; color: #36515d; font-size: 17px; line-height: 1.75; }
  .conference-2026-page .conference-about-copy p { margin: 0; }
  .conference-2026-page .conference-highlights { display: grid; grid-template-columns: minmax(240px, .8fr) minmax(0, 1.2fr); gap: 48px; padding: 46px; border-radius: 24px; background: var(--conference-navy); color: #fff; }
  .conference-2026-page .conference-highlights h2 { color: #fff; font-size: clamp(26px, 3vw, 40px); }
  .conference-2026-page .conference-highlight-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 28px; margin: 0; padding: 0; list-style: none; color: #d9eef0; font-size: 16px; line-height: 1.5; }
  .conference-2026-page .conference-highlight-list li { position: relative; padding-left: 22px; }
  .conference-2026-page .conference-highlight-list li::before { position: absolute; top: .55em; left: 0; width: 8px; height: 8px; border-radius: 50%; background: var(--conference-red); content: ""; }
  .conference-2026-page .conference-legacy-section { background: #f3f8f8; }
  .conference-2026-page .conference-legacy-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 24px; }
  .conference-2026-page .conference-legacy-card { overflow: hidden; border: 1px solid #d5e5e7; border-radius: 20px; background: #fff; box-shadow: 0 14px 34px rgba(16, 40, 61, .08); }
  .conference-2026-page .conference-legacy-card-media { display: flex; width: 100%; height: 220px; align-items: center; justify-content: center; background: linear-gradient(135deg, #0b5367, #10283d); color: #fff; font-size: 74px; font-weight: 800; text-decoration: none; transition: filter .2s ease, transform .2s ease; }
  .conference-2026-page .conference-legacy-card-media:hover, .conference-2026-page .conference-legacy-card-media:focus-visible { filter: brightness(1.12); }
  .conference-2026-page .conference-legacy-card-content { padding: 24px; }
  .conference-2026-page .conference-legacy-year { margin: 0 0 8px; color: var(--conference-red); font-size: 13px; font-weight: 800; letter-spacing: .12em; text-transform: uppercase; }
  .conference-2026-page .conference-legacy-card h3 { margin: 0 0 10px; color: var(--conference-navy); font-size: 24px; }
  .conference-2026-page .conference-legacy-card p:not(.conference-legacy-year) { margin: 0 0 18px; color: #49616c; line-height: 1.6; }
  .conference-2026-page .conference-card-links { display: flex; flex-wrap: wrap; gap: 14px 20px; }
  .conference-2026-page .conference-text-link { color: var(--conference-teal); font-weight: 800; text-decoration: underline; text-underline-offset: 4px; }
  .conference-2026-page .conference-status-section { background: #fff; text-align: center; }
  .conference-2026-page .conference-status-inner { max-width: 760px; }
  .conference-2026-page .conference-status-inner p:not(.conference-eyebrow):not(.conference-status-label) { color: #49616c; font-size: 17px; line-height: 1.65; }
  .conference-2026-page .conference-status-label { display: inline-block; margin: 8px 0 0; padding: 12px 20px; border-radius: 999px; background: #eaf4f5; color: var(--conference-teal); font-weight: 800; letter-spacing: .06em; text-transform: uppercase; }
  .conference-2026-page .conference-registration-strip { margin: 34px 0 46px; padding: 18px 22px; border-left: 4px solid var(--conference-teal); background: #eef7f7; color: #36515d; font-size: 16px; line-height: 1.7; }
  .conference-2026-page .conference-registration-strip a { color: var(--conference-teal); font-weight: 800; text-decoration: underline; }
  .conference-2026-page .conference-registration-qrs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 22px; max-width: 760px; margin: 0 auto 54px; }
  .conference-2026-page .conference-qr-card { position: relative; display: grid; justify-items: center; gap: 10px; padding: 28px 24px 24px; border: 1px solid #d7e8e9; border-radius: 22px; background: linear-gradient(145deg, #fff, #f4fbfb); box-shadow: 0 15px 34px rgba(16, 40, 61, .11); text-align: center; }
  .conference-2026-page .conference-qr-card::before { position: absolute; top: 0; right: 28px; left: 28px; height: 4px; border-radius: 0 0 8px 8px; background: linear-gradient(90deg, var(--conference-teal), var(--conference-red)); content: ""; }
  .conference-2026-page .conference-qr-icon { display: inline-flex; width: 42px; height: 42px; align-items: center; justify-content: center; border-radius: 50%; color: #fff; font-family: Arial, sans-serif; font-size: 23px; font-weight: 800; }
  .conference-2026-page .conference-qr-icon--whatsapp { background: #20bd67; }
  .conference-2026-page .conference-qr-icon--form { background: var(--conference-teal); }
  .conference-2026-page .conference-qr-label { margin: 0 0 3px; color: var(--conference-red); font-size: 12px; font-weight: 800; letter-spacing: .13em; text-transform: uppercase; }
  .conference-2026-page .conference-qr-card h3 { margin: 0; color: var(--conference-navy); font-size: 23px; line-height: 1.2; }
  .conference-2026-page .conference-qr-card img { display: block; width: 188px; height: 188px; padding: 10px; border: 1px solid #e1eeee; border-radius: 14px; background: #fff; box-shadow: 0 6px 16px rgba(16, 40, 61, .08); image-rendering: pixelated; }
  .conference-2026-page .conference-qr-card p:not(.conference-qr-label) { max-width: 270px; margin: 0; color: #49616c; font-size: 14px; line-height: 1.5; }
  .conference-2026-page .conference-qr-card > a { color: var(--conference-teal); font-size: 14px; font-weight: 800; text-decoration: underline; text-underline-offset: 3px; }
  .conference-2026-page .conference-pamphlet-section { padding: 58px 24px; border-top: 1px solid #d9e9ea; border-bottom: 1px solid #d9e9ea; background: linear-gradient(135deg, #edf7f7 0%, #f7fbfb 100%); }
  .conference-2026-page .conference-pamphlet-inner { display: grid; grid-template-columns: minmax(240px, .72fr) minmax(0, 1.28fr); gap: 34px; align-items: center; max-width: 1120px; padding: 28px; border: 1px solid #c9e1e3; border-radius: 26px; background: rgba(255, 255, 255, .92); box-shadow: 0 18px 42px rgba(16, 40, 61, .10); }
  .conference-2026-page .conference-pamphlet-copy h2 { margin: 0 0 14px; color: var(--conference-navy); font-size: clamp(30px, 4vw, 46px); line-height: 1.08; }
  .conference-2026-page .conference-pamphlet-copy > p:not(.conference-eyebrow) { max-width: 360px; margin: 0 0 22px; color: #49616c; font-size: 16px; line-height: 1.65; }
  .conference-2026-page .conference-pamphlet-download { display: inline-flex; align-items: center; gap: 10px; min-height: 48px; padding: 12px 20px; border-radius: 999px; background: var(--conference-teal); color: #fff; font-size: 15px; font-weight: 800; text-decoration: none; box-shadow: 0 10px 22px rgba(0, 104, 123, .20); transition: background .2s ease, transform .2s ease, box-shadow .2s ease; }
  .conference-2026-page .conference-pamphlet-download:hover, .conference-2026-page .conference-pamphlet-download:focus-visible { background: var(--conference-navy); transform: translateY(-1px); box-shadow: 0 12px 26px rgba(16, 40, 61, .18); }
  .conference-2026-page .conference-pamphlet-download span { font-size: 21px; line-height: 1; }
  .conference-2026-page .conference-pamphlet-preview { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
  .conference-2026-page .conference-pamphlet-preview a { display: block; overflow: hidden; border: 1px solid #c9e1e3; border-radius: 16px; background: #eaf5f5; box-shadow: 0 10px 24px rgba(16, 40, 61, .10); }
  .conference-2026-page .conference-pamphlet-preview img { display: block; width: 100%; height: auto; aspect-ratio: 1192 / 839; object-fit: cover; transition: transform .25s ease; }
  .conference-2026-page .conference-pamphlet-preview a:hover img, .conference-2026-page .conference-pamphlet-preview a:focus-visible img { transform: scale(1.025); }
  .conference-2026-page .conference-chairman-section, .conference-2026-page .conference-programme-section, .conference-2026-page .conference-treatments-section, .conference-2026-page .conference-quiz-section { padding: 82px 24px; background: #f7fbfb; }
  .conference-2026-page .conference-chairman-section { background: #fff; }
  .conference-2026-page .conference-chairman-inner { max-width: 920px; }
  .conference-2026-page .conference-chairman-copy { color: #36515d; font-size: 17px; line-height: 1.75; }
  .conference-2026-page .conference-chairman-copy p { margin: 0 0 20px; }
  .conference-2026-page .conference-chairman-copy h3 { margin: 34px 0 10px; color: var(--conference-teal); font-size: 25px; line-height: 1.2; }
  .conference-2026-page .conference-chairman-copy blockquote { margin: 30px 0 36px; padding: 20px 24px; border-left: 4px solid var(--conference-red); background: #f9eeee; color: var(--conference-navy); font-size: clamp(20px, 3vw, 30px); font-style: italic; font-weight: 700; line-height: 1.35; }
  .conference-2026-page .conference-chairman-signatures { display: flex; flex-wrap: wrap; gap: 30px; margin-top: 36px; }
  .conference-2026-page .conference-chairman-signatures figure { width: min(100%, 440px); margin: 0; text-align: center; }
  .conference-2026-page .conference-chairman-signatures img { display: block; width: 100%; height: auto; max-height: 360px; margin: 0 auto 12px; border-radius: 16px; background: #f4f8f8; object-fit: contain; }
  .conference-2026-page .conference-chairman-signatures figcaption { color: var(--conference-navy); font-weight: 800; }
  .conference-2026-page .conference-doctor-card-pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 24px; max-width: 760px; margin: 36px auto 0; }
  .conference-2026-page .conference-doctor-card { overflow: hidden; border: 1px solid #d5e5e7; border-radius: 22px; background: #fff; box-shadow: 0 14px 32px rgba(16, 40, 61, .12); }
  .conference-2026-page .conference-doctor-card-photo { position: relative; aspect-ratio: 1 / 1; overflow: hidden; background: linear-gradient(145deg, #dceff0 0%, #aeb8c8 100%); }
  .conference-2026-page .conference-doctor-card-photo img { position: absolute; top: 0; left: 0; display: block; width: 100%; height: 100%; object-fit: contain; object-position: center bottom; transform: translateY(27px) scale(1.1); transform-origin: center bottom; }
  .conference-2026-page .conference-doctor-card-body { padding: 18px 20px 21px; text-align: left; }
  .conference-2026-page .conference-doctor-card-body h3 { margin: 0 0 8px; color: var(--conference-navy); font-size: 24px; line-height: 1.15; }
  .conference-2026-page .conference-doctor-card-role { margin: 0 0 5px; color: var(--conference-teal); font-size: 13px; font-weight: 800; line-height: 1.4; }
  .conference-2026-page .conference-doctor-card-detail { margin: 0 0 14px; color: #49616c; font-size: 13px; line-height: 1.45; }
  .conference-2026-page .conference-doctor-card-more { display: inline-flex; align-items: center; gap: 8px; color: var(--conference-teal); font-size: 14px; font-weight: 800; text-decoration: none; }
  .conference-2026-page .conference-doctor-card-more span { font-size: 18px; line-height: 1; transition: transform .2s ease; }
  .conference-2026-page .conference-doctor-card-more:hover span, .conference-2026-page .conference-doctor-card-more:focus-visible span { transform: translateX(3px); }
  .conference-2026-page .conference-programme-section { background: linear-gradient(180deg, #edf7f7 0%, #f7fbfb 100%); }
  .conference-2026-page .conference-programme-section .conference-section-inner { padding: 34px 34px 38px; border: 1px solid #c9e1e3; border-radius: 28px; background: rgba(255, 255, 255, .86); box-shadow: 0 18px 42px rgba(16, 40, 61, .09); }
  .conference-2026-page .conference-programme-section .conference-eyebrow { display: inline-flex; align-items: center; gap: 12px; }
  .conference-2026-page .conference-programme-section .conference-eyebrow::after { display: inline-block; width: 52px; height: 2px; background: var(--conference-red); content: ""; }
  .conference-2026-page .conference-programme-section h2 { display: flex; align-items: center; gap: 16px; margin-bottom: 30px; }
  .conference-2026-page .conference-programme-section h2::after { display: inline-block; width: 64px; height: 8px; border-radius: 99px; background: var(--conference-teal); content: ""; }
  .conference-2026-page .conference-table-wrap { overflow-x: auto; border: 2px solid var(--conference-teal); border-radius: 18px; background: #fff; box-shadow: 0 12px 28px rgba(16, 40, 61, .10); }
  .conference-2026-page .conference-programme-table { width: 100%; min-width: 820px; border-collapse: collapse; color: #36515d; font-size: 15px; line-height: 1.45; }
  .conference-2026-page .conference-programme-table th { padding: 15px 14px; background: var(--conference-navy); color: #fff; font-size: 14px; text-align: left; }
  .conference-2026-page .conference-programme-table td { padding: 14px; border-top: 1px solid #e1eded; vertical-align: top; transition: background .2s ease; }
  .conference-2026-page .conference-programme-table tbody tr:nth-child(even) { background: #f4fafa; }
  .conference-2026-page .conference-programme-table tbody tr:hover td { background: #e5f4f4; }
  .conference-2026-page .conference-programme-table td:first-child { width: 58px; color: var(--conference-teal); font-weight: 800; }
  .conference-2026-page .conference-programme-table td:nth-child(2) { width: 145px; white-space: nowrap; color: var(--conference-teal); font-weight: 800; }
  .conference-2026-page .conference-programme-table td:last-child { width: 190px; color: var(--conference-navy); font-weight: 800; }
  .conference-2026-page .conference-treatment-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; }
  .conference-2026-page .conference-treatment-grid article { padding: 22px; border: 1px solid #d5e5e7; border-radius: 16px; background: #fff; box-shadow: 0 8px 20px rgba(16, 40, 61, .06); }
  .conference-2026-page .conference-treatment-grid h3 { margin: 0 0 8px; color: var(--conference-navy); font-size: 20px; line-height: 1.25; }
  .conference-2026-page .conference-treatment-grid p { margin: 0; color: #49616c; line-height: 1.55; }
  .conference-2026-page .conference-medical-note { margin: 28px 0 0; padding: 16px 18px; border: 1px solid #ead6a6; border-radius: 12px; background: #fff9e9; color: #6b5520; font-size: 14px; line-height: 1.6; }
   .conference-2026-page .conference-reward-banner { padding: 28px 24px 0; background: #fff; }
   .conference-2026-page .conference-reward-inner { display: grid; grid-template-columns: 94px minmax(0, 1fr); gap: 26px; align-items: center; max-width: 1120px; padding: 28px 34px; border: 1px solid #a8d6d9; border-radius: 24px; background: linear-gradient(120deg, #D9EFF1 0%, #eefafb 62%, #fff 100%); box-shadow: 0 14px 34px rgba(57, 98, 115, .12); }
   .conference-2026-page .conference-reward-icon { display: grid; width: 76px; height: 76px; place-items: center; border: 1px solid rgba(57, 98, 115, .20); border-radius: 22px; background: #396273; color: #fff; box-shadow: 0 10px 20px rgba(57, 98, 115, .18); transform: rotate(-3deg); }
   .conference-2026-page .conference-reward-icon svg { width: 48px; height: 48px; }
   .conference-2026-page .conference-reward-copy { min-width: 0; }
   .conference-2026-page .conference-reward-kicker { margin: 0 0 7px; color: #396273; font-size: 12px; font-weight: 800; letter-spacing: .14em; text-transform: uppercase; }
   .conference-2026-page .conference-reward-copy h2 { margin: 0 0 8px; color: var(--conference-navy); font-size: clamp(27px, 3.2vw, 42px); line-height: 1.12; }
   .conference-2026-page .conference-reward-copy h2 span { color: #c84652; }
   .conference-2026-page .conference-reward-focus { display: inline-flex; align-items: center; gap: 9px; margin: 0 0 10px; padding: 7px 13px; border-radius: 999px; background: #396273; color: #fff; font-size: 16px; font-weight: 800; line-height: 1.2; }
   .conference-2026-page .conference-reward-focus b { color: #f3d9a0; }
   .conference-2026-page .conference-reward-description { max-width: 820px; margin: 0 0 8px; color: #36515d; font-size: 16px; line-height: 1.6; }
   .conference-2026-page .conference-reward-disclaimer { margin: 0; color: #527481; font-size: 13px; font-style: italic; line-height: 1.5; }
  .conference-2026-page .conference-quiz-section { padding: 78px 24px; background: #fff; }
  .conference-2026-page #quiz [hidden] { display: none !important; }
  .conference-2026-page .conference-quiz-card { padding: 42px; border: 1px solid #b9dcde; border-radius: 26px; background: linear-gradient(145deg, #f8fdfd 0%, #D9EFF1 100%); box-shadow: 0 18px 44px rgba(57, 98, 115, .12); color: #17354b; }
  .conference-2026-page .conference-quiz-intro { max-width: 760px; margin-bottom: 28px; }
  .conference-2026-page .conference-quiz-card h2 { margin: 0 0 10px; color: #17354b; }
  .conference-2026-page .conference-quiz-subtitle { margin: 0 0 6px; color: #396273; font-size: 20px; font-weight: 700; line-height: 1.5; }
  .conference-2026-page .conference-quiz-category { margin: 0; color: #527481; font-size: 15px; line-height: 1.5; }
  .conference-2026-page .conference-quiz-category span { color: #396273; font-weight: 800; }
  .conference-2026-page .conference-quiz-app { padding: 28px; border: 1px solid rgba(57, 98, 115, .22); border-radius: 20px; background: rgba(255, 255, 255, .76); box-shadow: 0 12px 28px rgba(57, 98, 115, .08); }
  .conference-2026-page .conference-quiz-status { display: grid; gap: 8px; padding: 28px; border: 1px solid #b9dcde; border-radius: 16px; background: #fff; text-align: center; }
  .conference-2026-page .conference-quiz-status-label { margin: 0; color: #d84a4a; font-size: 12px; font-weight: 800; letter-spacing: .14em; }
  .conference-2026-page .conference-quiz-status h3 { margin: 0; color: #17354b; font-size: 26px; line-height: 1.25; }
  .conference-2026-page .conference-quiz-status p:last-child { margin: 0; color: #396273; font-size: 18px; font-weight: 800; line-height: 1.45; }
  .conference-2026-page .conference-quiz-start { display: flex; align-items: center; justify-content: space-between; gap: 24px; }
  .conference-2026-page .conference-quiz-start p { margin: 0; color: #396273; font-size: 17px; line-height: 1.6; }
  .conference-2026-page .conference-quiz-start-copy { display: grid; gap: 8px; min-width: 220px; }
  .conference-2026-page .conference-quiz-privacy-note { color: #527481 !important; font-size: 13px !important; }
  .conference-2026-page .conference-quiz-participant-fields { display: grid; grid-template-columns: repeat(2, minmax(150px, 1fr)); gap: 10px; min-width: min(100%, 410px); }
  .conference-2026-page .conference-quiz-play .conference-quiz-participant-fields { margin-bottom: 24px; padding: 16px; border: 1px solid #b9dcde; border-radius: 14px; background: rgba(217, 239, 241, .52); }
  .conference-2026-page .conference-quiz-participant-fields label { display: grid; gap: 5px; color: #396273; font-size: 12px; font-weight: 800; line-height: 1.3; }
  .conference-2026-page .conference-quiz-participant-fields label span { color: #527481; font-weight: 400; }
  .conference-2026-page .conference-quiz-participant-fields input { width: 100%; min-height: 44px; padding: 10px 12px; border: 1px solid #b9dcde; border-radius: 10px; background: #fff; color: #17354b; font: inherit; font-size: 14px; }
  .conference-2026-page .conference-quiz-submit-status { grid-column: 1 / -1; min-height: 18px; margin: 0; color: #9c3f3f; font-size: 13px; line-height: 1.45; }
  .conference-2026-page .conference-quiz-play .conference-quiz-privacy-note { grid-column: 1 / -1; margin: 0; }
  .conference-2026-page .conference-quiz-progress-head { display: flex; align-items: center; justify-content: space-between; gap: 18px; margin-bottom: 10px; color: #396273; font-size: 14px; font-weight: 800; }
  .conference-2026-page .conference-quiz-progress-track { height: 8px; overflow: hidden; border-radius: 999px; background: #d7e8e9; }
  .conference-2026-page .conference-quiz-progress-track span { display: block; width: 0; height: 100%; border-radius: inherit; background: #396273; transition: width .35s ease; }
  .conference-2026-page .conference-quiz-question-wrap { padding: 28px 0 10px; opacity: 1; transform: translateY(0); transition: opacity .2s ease, transform .2s ease; }
  .conference-2026-page .conference-quiz-question-wrap.is-changing { opacity: 0; transform: translateY(8px); }
  .conference-2026-page .conference-quiz-question-number { margin: 0 0 8px; color: #396273; font-size: 13px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; }
  .conference-2026-page .conference-quiz-question-wrap h3 { max-width: 860px; margin: 0 0 22px; color: #17354b; font-size: clamp(22px, 3vw, 30px); line-height: 1.3; }
  .conference-2026-page .conference-quiz-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .conference-2026-page .conference-quiz-option { display: flex; align-items: flex-start; gap: 13px; width: 100%; min-height: 64px; padding: 16px 18px; border: 1px solid #b9dcde; border-radius: 14px; background: #fff; color: #17354b; cursor: pointer; font: inherit; font-size: 17px; line-height: 1.45; text-align: left; transition: border-color .2s ease, background .2s ease, box-shadow .2s ease, transform .2s ease; }
  .conference-2026-page .conference-quiz-option:hover { border-color: #396273; box-shadow: 0 7px 16px rgba(57, 98, 115, .10); transform: translateY(-1px); }
  .conference-2026-page .conference-quiz-option:focus-visible, .conference-2026-page .conference-quiz-button:focus-visible { outline: 3px solid rgba(57, 98, 115, .35); outline-offset: 3px; }
  .conference-2026-page .conference-quiz-option.is-selected { border-color: #396273; background: #D9EFF1; box-shadow: inset 0 0 0 1px #396273; }
  .conference-2026-page .conference-quiz-option-label { display: grid; flex: 0 0 30px; width: 30px; height: 30px; place-items: center; border-radius: 50%; background: #396273; color: #fff; font-size: 15px; font-weight: 800; }
  .conference-2026-page .conference-quiz-option-copy { padding-top: 2px; font-size: 17px; line-height: 1.5; }
  .conference-2026-page .conference-quiz-controls { display: flex; justify-content: flex-end; gap: 12px; margin-top: 26px; }
  .conference-2026-page .conference-quiz-button { min-height: 46px; padding: 11px 22px; border: 1px solid #396273; border-radius: 999px; cursor: pointer; font: inherit; font-size: 15px; font-weight: 800; line-height: 1.2; transition: background .2s ease, color .2s ease, transform .2s ease, box-shadow .2s ease; }
  .conference-2026-page .conference-quiz-controls .conference-quiz-button { min-width: 128px; font-size: 20px !important; }
  .conference-2026-page .conference-quiz-button:hover { transform: translateY(-1px); box-shadow: 0 8px 18px rgba(57, 98, 115, .16); }
  .conference-2026-page .conference-quiz-button--primary { background: #396273; color: #fff; }
  .conference-2026-page .conference-quiz-button--primary:hover { background: #2d5362; }
  .conference-2026-page .conference-quiz-button--secondary { background: #fff; color: #396273; }
  .conference-2026-page .conference-quiz-button:disabled { opacity: .48; cursor: not-allowed; transform: none; box-shadow: none; }
  .conference-2026-page .conference-quiz-result h3 { margin: 0 0 6px; color: #17354b; font-size: 30px; }
  .conference-2026-page .conference-quiz-result-kicker { margin: 0 0 8px; color: #396273; font-size: 12px; font-weight: 800; letter-spacing: .14em; }
  .conference-2026-page .conference-quiz-score { margin: 0 0 6px; color: #396273; font-size: 24px; font-weight: 800; }
  .conference-2026-page .conference-quiz-summary { margin: 0 0 24px; color: #527481; font-size: 16px; }
  .conference-2026-page .conference-quiz-review { display: grid; gap: 12px; margin-bottom: 24px; }
  .conference-2026-page .conference-quiz-review-item { padding: 18px; border-left: 4px solid #396273; border-radius: 12px; background: #fff; box-shadow: 0 6px 16px rgba(57, 98, 115, .08); }
  .conference-2026-page .conference-quiz-review-item.is-incorrect { border-left-color: #b45353; }
  .conference-2026-page .conference-quiz-review-question { margin: 0 0 8px; color: #17354b; font-size: 17px; line-height: 1.45; }
  .conference-2026-page .conference-quiz-review-result { margin: 0 0 6px; color: #396273; font-size: 13px; font-weight: 800; text-transform: uppercase; }
  .conference-2026-page .conference-quiz-review-item.is-incorrect .conference-quiz-review-result { color: #9c3f3f; }
  .conference-2026-page .conference-quiz-review-details, .conference-2026-page .conference-quiz-review-explanation { margin: 0 0 5px; color: #527481; font-size: 14px; line-height: 1.55; }
  .conference-2026-page .conference-quiz-review-explanation { margin-bottom: 0; color: #396273; }
  .conference-2026-page .conference-quiz-disclaimer { max-width: 780px; margin: 0 0 20px; color: #527481; font-size: 13px; line-height: 1.6; }
  .conference-2026-page .conference-quiz-error { margin: 0; color: #9c3f3f; line-height: 1.6; }
  .conference-2026-page .conference-chairman-section { padding: 82px 24px 70px; border-top: 1px solid #d9e9ea; background: #fff; }
  .conference-2026-page .conference-chairman-inner { max-width: 1000px; }
  .conference-2026-page .conference-chairman-copy { max-width: 920px; }
  .conference-2026-page .conference-chairman-signatures { justify-content: flex-start; }
  .conference-2026-page .conference-theme-section { padding: 78px 24px; background: linear-gradient(135deg, #0f2b3f 0%, #0b5367 100%); color: #eefbfb; }
  .conference-2026-page .conference-theme-layout { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(340px, .9fr); gap: 52px; align-items: center; }
  .conference-2026-page .conference-theme-copy h2 { max-width: 700px; color: #fff; }
  .conference-2026-page .conference-theme-copy p:not(.conference-eyebrow) { max-width: 720px; margin: 0 0 18px; color: #d9eff1; font-size: 17px; line-height: 1.7; }
  .conference-2026-page .conference-theme-copy strong { color: #fff; }
  .conference-2026-page .conference-theme-note { padding-top: 16px; border-top: 1px solid rgba(217, 239, 241, .32); }
  .conference-2026-page .conference-theme-details { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  .conference-2026-page .conference-detail-tile { min-height: 108px; padding: 20px; border: 1px solid rgba(255, 255, 255, .22); border-radius: 16px; background: rgba(255, 255, 255, .10); box-shadow: 0 12px 28px rgba(0, 0, 0, .08); }
  .conference-2026-page .conference-detail-label { display: block; margin-bottom: 10px; color: #a7e6e8; font-size: 12px; font-weight: 800; letter-spacing: .13em; text-transform: uppercase; }
  .conference-2026-page .conference-detail-tile strong { color: #fff; font-size: 17px; line-height: 1.45; }
  .conference-2026-page #contact { margin-top: 0; padding: 0 24px 82px; background: #f2f8f8; }
  .conference-2026-page #contact .main-container { width: min(1160px, 100%); }
  .conference-2026-page #contact .section-heading-wrapper { padding-top: 76px; }
  .conference-2026-page #contact .section-heading { color: var(--conference-navy); }
  .conference-2026-page #contact .about-us-paragraph-two { color: #49616c; }
  .conference-2026-page #contact .get-in-touch-wrapper { grid-template-columns: minmax(250px, .72fr) minmax(0, 1.28fr); gap: 28px; align-items: stretch; }
  .conference-2026-page #contact .div-block-17 { border: 1px solid #d5e5e7; border-radius: 24px; background: #fff; box-shadow: 0 16px 36px rgba(16, 40, 61, .08); }
  .conference-2026-page #contact .conference-registration-card { display: grid; grid-template-columns: minmax(0, .9fr) minmax(0, 1.1fr); gap: 24px; padding: 26px; border: 1px solid #b9dcde; border-radius: 26px; background: #fff; box-shadow: 0 18px 40px rgba(16, 40, 61, .12); }
  .conference-2026-page #contact .conference-registration-card-intro { padding: 8px 4px; }
  .conference-2026-page #contact .conference-registration-card-intro h3, .conference-2026-page #contact .conference-registration-card-form h3 { margin: 0 0 10px; color: var(--conference-navy); font-size: 25px; line-height: 1.2; }
  .conference-2026-page #contact .conference-registration-card-intro p:not(.conference-eyebrow), .conference-2026-page #contact .conference-registration-card-form > p { margin: 0 0 18px; color: #49616c; font-size: 14px; line-height: 1.6; }
  .conference-2026-page #contact .conference-registration-card-form { padding: 18px 0 0 24px; border-left: 1px solid #dbeaec; }
  .conference-2026-page #contact .conference-registration-card-form .contact-form-block { margin: 0; padding: 0; background: transparent; }
  .conference-2026-page #contact .conference-registration-card-form .contact-form-grid { gap: 12px; }
  .conference-2026-page #contact .conference-registration-card-form .input-field { min-height: 48px; border: 1px solid #cfe3e5; border-radius: 10px; background: #f8fcfc; }
  .conference-2026-page #contact .conference-registration-card-form .contact-submit-button-wrapper { margin-top: 16px; }
  .conference-2026-page #contact .conference-registration-card-form .outline-button { border-radius: 999px; background: var(--conference-teal); }
  .conference-2026-page .conference-qr-pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 20px 0 14px; }
  .conference-2026-page .conference-qr-mini { display: grid; justify-items: center; gap: 8px; padding: 10px 8px 12px; border: 1px solid #d9e9ea; border-radius: 14px; background: #f8fcfc; color: var(--conference-navy); font-size: 12px; font-weight: 800; line-height: 1.25; text-align: center; text-decoration: none; }
  .conference-2026-page .conference-qr-mini:hover, .conference-2026-page .conference-qr-mini:focus-visible { border-color: var(--conference-teal); background: #eef8f8; }
  .conference-2026-page .conference-qr-mini img { display: block; width: 116px; height: 116px; padding: 5px; border: 1px solid #e2eeee; border-radius: 8px; background: #fff; image-rendering: pixelated; }
  .conference-2026-page .conference-qr-help { margin: 0 !important; color: #49616c; font-size: 12px !important; }
  .conference-2026-page .conference-qr-help a { color: var(--conference-teal); font-weight: 800; text-decoration: underline; }
  .conference-2026-page .team-member-section { padding: 84px 24px; background: #dceff0; }
  .conference-2026-page .team-member-section .section-heading { color: var(--conference-navy); }
  .conference-2026-page .team-member-section .doctor-archive-wrapper { margin-top: 30px; }
  .conference-2026-page .conference-programme-section { padding-top: 72px; padding-bottom: 72px; }
  .conference-2026-page .conference-programme-section .conference-section-inner { padding: 30px; }
  .conference-2026-page .conference-treatment-grid { gap: 14px; }
  .conference-2026-page .conference-treatment-grid article { min-height: 112px; padding: 20px; }
  .conference-2026-page .conference-treatment-grid h3 { margin: 0 0 10px; color: var(--conference-navy); font-size: 20px; line-height: 1.25; }
  .conference-2026-page .conference-treatment-grid p { margin: 0; color: #49616c; font-size: 15px; line-height: 1.5; }
  @media screen and (max-width: 767px) {
    .conference-2026-page .conference-hero-details { font-size: 15px; }
    .conference-2026-page .conference-video-placeholder { width: 100%; min-height: 190px; border-radius: 12px; }
    .conference-2026-page .conference-video-socials { gap: 14px; }
    .conference-2026-page .conference-video-social-card { width: 136px; min-height: 104px; }
    .conference-2026-page .conference-registration-qrs { grid-template-columns: 1fr; max-width: 330px; }
    .conference-2026-page .conference-pamphlet-section { padding: 48px 18px; }
    .conference-2026-page .conference-pamphlet-inner { grid-template-columns: 1fr; gap: 26px; padding: 22px; border-radius: 20px; }
    .conference-2026-page .conference-pamphlet-copy > p:not(.conference-eyebrow) { max-width: none; }
    .conference-2026-page .conference-editorial-section, .conference-2026-page .conference-legacy-section, .conference-2026-page .conference-status-section { padding: 64px 18px; }
    .conference-2026-page .conference-about-copy, .conference-2026-page .conference-highlights, .conference-2026-page .conference-legacy-grid { grid-template-columns: 1fr; }
    .conference-2026-page .conference-highlights { gap: 28px; padding: 28px 22px; border-radius: 18px; }
    .conference-2026-page .conference-highlight-list { grid-template-columns: 1fr; }
    .conference-2026-page .conference-chairman-section, .conference-2026-page .conference-programme-section, .conference-2026-page .conference-treatments-section, .conference-2026-page .conference-quiz-section { padding: 64px 18px; }
    .conference-2026-page .conference-chairman-copy { font-size: 16px; }
    .conference-2026-page .conference-chairman-signatures { justify-content: center; }
    .conference-2026-page .conference-doctor-card-pair { grid-template-columns: 1fr; max-width: 420px; gap: 18px; }
    .conference-2026-page .conference-doctor-card-body { padding: 17px 18px 20px; }
    .conference-2026-page .conference-programme-section .conference-section-inner { padding: 24px 14px 28px; border-radius: 20px; }
    .conference-2026-page .conference-programme-section h2 { display: block; }
    .conference-2026-page .conference-programme-section h2::after { display: block; margin-top: 14px; }
    .conference-2026-page .conference-treatment-grid { grid-template-columns: 1fr; }
     .conference-2026-page .conference-reward-banner { padding: 20px 18px 0; }
     .conference-2026-page .conference-reward-inner { grid-template-columns: 1fr; gap: 18px; padding: 24px 20px; border-radius: 20px; text-align: center; }
     .conference-2026-page .conference-reward-icon { margin: 0 auto; }
     .conference-2026-page .conference-reward-description { margin-right: auto; margin-left: auto; }
    .conference-2026-page .conference-quiz-card { padding: 28px 22px; border-radius: 18px; }
    .conference-2026-page .conference-quiz-app { padding: 20px 16px; border-radius: 16px; }
    .conference-2026-page .conference-quiz-status { padding: 24px 16px; }
    .conference-2026-page .conference-quiz-status h3 { font-size: 22px; }
    .conference-2026-page .conference-quiz-start { display: block; }
    .conference-2026-page .conference-quiz-start p { margin-bottom: 18px; }
    .conference-2026-page .conference-quiz-start-copy { margin-bottom: 18px; }
    .conference-2026-page .conference-quiz-participant-fields { grid-template-columns: 1fr; min-width: 0; margin-bottom: 18px; }
    .conference-2026-page .conference-quiz-participant-fields .conference-quiz-submit-status { margin-bottom: 0; }
    .conference-2026-page .conference-quiz-options { grid-template-columns: 1fr; }
    .conference-2026-page .conference-quiz-option, .conference-2026-page .conference-quiz-option-copy { font-size: 16px; }
    .conference-2026-page .conference-quiz-progress-head { align-items: flex-start; flex-direction: column; gap: 4px; }
    .conference-2026-page .conference-quiz-controls { display: grid; grid-template-columns: 1fr 1fr; }
    .conference-2026-page .conference-quiz-controls .conference-quiz-button:last-child { grid-column: 1 / -1; }
    .conference-2026-page .conference-quiz-button { width: 100%; }
    .conference-2026-page .conference-chairman-section, .conference-2026-page .conference-theme-section, .conference-2026-page #contact, .conference-2026-page .team-member-section { padding-right: 18px; padding-left: 18px; }
    .conference-2026-page .conference-theme-layout, .conference-2026-page #contact .get-in-touch-wrapper, .conference-2026-page #contact .conference-registration-card { grid-template-columns: 1fr; }
    .conference-2026-page .conference-theme-layout { gap: 28px; }
    .conference-2026-page .conference-theme-section { padding-top: 60px; padding-bottom: 60px; }
    .conference-2026-page .conference-theme-details { gap: 10px; }
    .conference-2026-page .conference-detail-tile { min-height: 0; padding: 16px; }
    .conference-2026-page .conference-detail-tile strong { font-size: 15px; }
    .conference-2026-page #contact .section-heading-wrapper { padding-top: 58px; }
    .conference-2026-page #contact .conference-registration-card { padding: 18px; border-radius: 20px; }
    .conference-2026-page #contact .conference-registration-card-form { padding: 22px 0 0; border-top: 1px solid #dbeaec; border-left: 0; }
    .conference-2026-page .conference-qr-mini img { width: 104px; height: 104px; }
    .conference-2026-page .team-member-section { padding-top: 62px; padding-bottom: 62px; }
    .conference-2026-page .conference-programme-section .conference-section-inner { padding: 22px 12px 24px; }
  }
</style>
'''
    html = html.replace('</head>', custom_css + '</head>', 1)
    html = html.replace('</body>', '  <script src="/js/bng-con-2026-quiz.js" defer></script>\n</body>', 1)
    html = html.replace('__BNG_CON_2025_NAV__',
                        '<a href="/bng-con-2025" class="nav-dropdown-link w-dropdown-link">'
                        'BnG Con 2025</a>', 1)
    return html


LOVE_U_ZINDAGI_GUJARAT = [
    ("Patan Ni Vav — Reversal of Taj Mahal", "https://loveuzindagiorg.wordpress.com/2015/11/20/%e0%aa%aa%e0%aa%be%e0%aa%9f%e0%aa%a3-%e0%aa%a8%e0%ab%80-%e0%aa%b5%e0%aa%be%e0%aa%b5-reversal-of-tajmahal/", "https://mohalbankerdotcom.files.wordpress.com/2015/11/img_20241.jpg"),
    ("Kutchh Rann Utsav — Mhaaro Kutchhdo", "https://loveuzindagiorg.wordpress.com/2016/02/21/kutchh-rann-utsav-%e0%aa%ae%e0%ab%8d%e0%aa%b9%e0%aa%be%e0%aa%b0%e0%ab%8b-%e0%aa%95%e0%aa%9a%e0%ab%8d%e0%aa%9b%e0%aa%a1%e0%ab%8b-%e0%aa%ac%e0%aa%be%e0%aa%b0%e0%ab%87-%e0%aa%ae%e0%aa%be%e0%aa%b8/", "https://mohalbankerdotcom.files.wordpress.com/2016/02/img_4413.jpg"),
    ("Jurassic Jungle — Gir Forest", "https://loveuzindagiorg.wordpress.com/2014/08/19/jurasic-jungle-gir-forest/", "https://mohalbankerdotcom.files.wordpress.com/2016/06/61.jpg"),
    ("Hidden Waterfall Trail — Dediapada Forest", "https://loveuzindagiorg.wordpress.com/2016/08/16/waterfall-trail-of-dediapada-forest/", "https://mohalbankerdotcom.files.wordpress.com/2016/08/trip-042.jpg"),
    ("Don Hill at Dang", "https://loveuzindagiorg.wordpress.com/2015/02/26/don-hill-dang/", "https://mohalbankerdotcom.files.wordpress.com/2015/02/img_6666-e1425444621165.jpg"),
    ("Vadla Bird Sanctuary", "https://loveuzindagiorg.wordpress.com/2015/03/08/vadla-bird-century/", "https://mohalbankerdotcom.files.wordpress.com/2015/03/3.jpg"),
    ("Ahmedabad Mirror Travel Article", "https://loveuzindagiorg.wordpress.com/2015/06/03/ahmedabad-mirror-article-on-my-arunachal-pradesh-trip-this-is-my-attempt-to-popularise-incredible-india/", "https://mohalbankerdotcom.files.wordpress.com/2015/06/page-1-for-media.jpg"),
    ("Ratanmahal Sloth Bear Sanctuary", "https://loveuzindagiorg.wordpress.com/2017/07/17/ratanmahal-sloth-bear-sanctuarygujarat-a-game-of-pleasure-chemical/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2017/07/1.jpg"),
    ("Border — Who Can Be Winner?", "https://loveuzindagiorg.wordpress.com/2017/08/27/border-who-can-be-winner/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2017/08/img_3257.jpg"),
    ("Being Parents — Jambughoda", "https://loveuzindagiorg.wordpress.com/2018/09/24/being-a-parents-jambughoda/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2018/09/img_10801.jpg"),
    ("Rupal Ni Palli", "https://loveuzindagiorg.wordpress.com/2018/10/24/rupal-ni-palli-is-it-culture-or-religion/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2018/10/img_7557.jpg"),
    ("Dwarka — Happiness Is a Mindset", "https://loveuzindagiorg.wordpress.com/2018/11/14/happiness-is-a-mindset/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2018/11/img_20181109_194438.jpg"),
    ("Aravalli Waterfall", "https://loveuzindagiorg.wordpress.com/2019/08/25/aravalli-waterfall-is-travelling-losers-game/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2019/08/3.jpg"),
    ("Discover Dediapada", "https://loveuzindagiorg.wordpress.com/2021/10/04/is-the-glass-half-empty-or-half-full-discover-dediapada/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2021/10/img_20211003_145635.jpg"),
    ("Tail Event — Waterfall Hunter", "https://loveuzindagiorg.wordpress.com/2022/08/11/tail-event-make-me-waterfall-hunter/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2022/08/img_9368.jpg"),
]

# Original Love U Zindagi stories, organised from the supplied WordPress
# export.  Each destination opens independently so visitors can browse places
# without losing their position in the directory.
LOVE_U_ZINDAGI_DESTINATIONS = [
    ("Gujarat", "https://mohalbankerdotcom.files.wordpress.com/2016/02/img_4413.jpg", LOVE_U_ZINDAGI_GUJARAT + [
        ("Ghar Kone Kahevay — Mandvi, Nakhatrana & Chharichand", "https://loveuzindagiorg.wordpress.com/2017/03/27/ghar-kone-kahevay/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2017/03/5.jpg"),
        ("Pol Ni Uttarayan", "https://loveuzindagiorg.wordpress.com/2016/01/15/%e0%aa%aa%e0%ab%8b%e0%aa%b3-%e0%aa%a8%e0%ab%80-%e0%aa%89%e0%aa%a4%e0%ab%8d%e0%aa%a4%e0%aa%b0%e0%aa%be%e0%aa%af%e0%aa%a3-a-feast-of-indian-festival/", "https://mohalbankerdotcom.files.wordpress.com/2016/01/img_37181.jpg"),
        ("Mysterious Island — Bankers Island", "https://loveuzindagiorg.wordpress.com/2013/12/22/mysterious-island-bankers-island/", "https://mohalbankerdotcom.files.wordpress.com/2016/03/1.jpg"),
    ]),
    ("Andaman & Nicobar", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2017/01/20161225_172647.jpg", [
        ("Havelock Island — Love U Zindagi", "https://loveuzindagiorg.wordpress.com/2017/01/01/havelock-island-love-u-zindagi/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2017/01/20161225_172647.jpg"),
    ]),
    ("Madhya Pradesh", "https://mohalbankerdotcom.files.wordpress.com/2015/08/11856361_10207591362401194_5764355214743304467_o.jpg", [
        ("Mandu — Monsoon Magic", "https://loveuzindagiorg.wordpress.com/2015/08/19/mandu-monsoon-magic/", "https://mohalbankerdotcom.files.wordpress.com/2015/08/11856361_10207591362401194_5764355214743304467_o.jpg"),
        ("Simhasth Kumbh — A Spiritual Journey", "https://loveuzindagiorg.wordpress.com/2016/04/24/simhasth-kumbh-a-spiritual-journey/", "https://mohalbankerdotcom.files.wordpress.com/2016/04/23.jpg"),
    ]),
    ("Rajasthan", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2017/10/img_2322.jpg", [
        ("Deogarh Mahal — Padharo Mhare Des", "https://loveuzindagiorg.wordpress.com/2015/11/18/deogarh-mahal-%e0%a4%aa%e0%a4%a7%e0%a4%be%e0%a4%b0%e0%a5%8b-%e0%a4%ae%e0%a5%8d%e0%a4%b9%e0%a4%be%e0%a4%b0%e0%a5%87-%e0%a4%a6%e0%a5%87%e0%a4%b6-padharo-mahare-desh/", "https://mohalbankerdotcom.files.wordpress.com/2015/11/img_1333.jpg"),
        ("Jaipur — A Royal City", "https://loveuzindagiorg.wordpress.com/2017/10/30/jaipur-a-royal-city/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2017/10/img_2322.jpg"),
        ("Jaisalmer — Small Things Matter", "https://loveuzindagiorg.wordpress.com/2019/11/07/jaisalmer-small-things-matter-a-lot/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2019/11/img_20191030_181709_original.jpg"),
    ]),
    ("Goa & Konkan", "https://mohalbankerdotcom.files.wordpress.com/2015/12/2.jpg", [
        ("Stay Hungry Stay Foolish — Goa & Konkan", "https://loveuzindagiorg.wordpress.com/2014/10/31/stay-hungry-stay-foolish-goa-konkan/", "https://mohalbankerdotcom.files.wordpress.com/2015/12/2.jpg"),
    ]),
    ("Lakshadweep", "https://mohalbankerdotcom.files.wordpress.com/2016/01/img_2416.jpg", [
        ("Amazing Lakshadweep", "https://loveuzindagiorg.wordpress.com/2016/01/03/amazing-lakshadweep/", "https://mohalbankerdotcom.files.wordpress.com/2016/01/img_2416.jpg"),
    ]),
    ("Tamil Nadu", "https://mohalbankerdotcom.files.wordpress.com/2016/01/img_3032.jpg", [
        ("Valparai — Tea & Coffee Gardens", "https://loveuzindagiorg.wordpress.com/2016/01/05/valparai-land-of-tea-coffee-gardens/", "https://mohalbankerdotcom.files.wordpress.com/2016/01/img_3032.jpg"),
    ]),
    ("Maharashtra", "https://mohalbankerdotcom.files.wordpress.com/2016/03/0-7.jpg", [
        ("Vineyard Trail — Nashik", "https://loveuzindagiorg.wordpress.com/2016/03/17/vineyard-trail-nashik/", "https://mohalbankerdotcom.files.wordpress.com/2016/03/0-7.jpg"),
        ("Fireflies Trail — Purushwadi", "https://loveuzindagiorg.wordpress.com/2016/06/09/fireflies-trail-purushwadi/", "https://mohalbankerdotcom.files.wordpress.com/2016/06/3-2.jpg"),
        ("Velas Turtle Festival", "https://loveuzindagiorg.wordpress.com/2018/03/21/velas-turtle-festival-a-concept-of-inner-score-card/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2018/03/71.jpg"),
    ]),
    ("Arunachal Pradesh", "https://mohalbankerdotcom.files.wordpress.com/2015/06/10995572_10206792086259790_8424106195667674787_n.jpg", [
        ("Ahmedabad Mirror — Arunachal Pradesh Trip", "https://loveuzindagiorg.wordpress.com/2015/06/03/ahmedabad-mirror-article-on-my-arunachal-pradesh-trip-this-is-my-attempt-to-popularise-incredible-india/", "https://mohalbankerdotcom.files.wordpress.com/2015/06/page-1-for-media.jpg"),
        ("The Land of Rising Sun — Arunachal Pradesh", "https://loveuzindagiorg.wordpress.com/2015/06/03/the-land-of-rising-sun-arunachal-pradesh/", "https://mohalbankerdotcom.files.wordpress.com/2015/06/10995572_10206792086259790_8424106195667674787_n.jpg"),
        ("Hanging Bridge in Arunachal Pradesh", "https://loveuzindagiorg.wordpress.com/2015/06/03/hanging-bridge-in-arunachal-pradesh-hanging-bridge-are-lifeline-for-arunachal-pradesh-in-my-trip-i-encounter-minimum-8-different-hanging-bridge-of-different-variety/", "https://mohalbankerdotcom.files.wordpress.com/2015/06/img_3549.jpg"),
        ("Mechuka Valley — Any Body Can Travel", "https://loveuzindagiorg.wordpress.com/2015/06/22/a-b-c-td-any-body-can-travel-mechuka-valley/", "https://mohalbankerdotcom.files.wordpress.com/2015/06/10986652_10207117341230961_3666773959899489769_n.jpg"),
    ]),
    ("Sikkim", "https://mohalbankerdotcom.files.wordpress.com/2016/05/1.jpg", [
        ("Sikkim — A Land of Flowers", "https://loveuzindagiorg.wordpress.com/2016/05/15/sikkim-a-land-of-flower/", "https://mohalbankerdotcom.files.wordpress.com/2016/05/1.jpg"),
    ]),
    ("Himachal Pradesh", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2023/05/photo-2023-05-28-11-52-39_1.jpg", [
        ("Bir Billing & Palampur", "https://loveuzindagiorg.wordpress.com/2016/11/09/bir-billing-palampur/", "https://mohalbankerdotcom.files.wordpress.com/2016/11/img_9211.jpg"),
        ("Jibhi — Happiness Fluctuates Like Stock Market", "https://loveuzindagiorg.wordpress.com/2023/05/28/jibhi-happiness-fluctuate-like-a-stock-market/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2023/05/photo-2023-05-28-11-52-39_1.jpg"),
        ("Spiti Valley Bike Tour", "https://loveuzindagiorg.wordpress.com/2023/07/09/spiti-valley-bike-tour-the-greatest-pleasure-in-life-is-doing-what-people-say-you-cannot-do-it/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2023/07/image.png"),
    ]),
    ("Ladakh", "https://mohalbankerdotcom.files.wordpress.com/2015/12/110.jpg", [
        ("Rendezvous in Ladakh", "https://loveuzindagiorg.wordpress.com/2014/06/11/rendezvous-in-ladakh/", "https://mohalbankerdotcom.files.wordpress.com/2015/12/110.jpg"),
    ]),
    ("Kerala", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2017/08/img_1914.jpg", [
        ("Snake Boat Race — Alleppey", "https://loveuzindagiorg.wordpress.com/2017/08/19/snake-boat-race-alleppy/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2017/08/img_1914.jpg"),
    ]),
    ("Karnataka", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2018/01/img_0912.jpg", [
        ("Chikmagalur & Gokarna", "https://loveuzindagiorg.wordpress.com/2018/01/02/chikmagalur-gokarna/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2018/01/img_0912.jpg"),
    ]),
    ("Meghalaya & Manipur", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2018/05/xwfr0650.jpg", [
        ("Don't Be a Chicken — Meghalaya & Manipur", "https://loveuzindagiorg.wordpress.com/2018/05/13/dont-be-a-chicken-meghalaya-manipur/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2018/05/xwfr0650.jpg"),
    ]),
    ("Odisha", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2019/05/1.jpg", [
        ("Desia — Rich Tribal Culture of Odisha", "https://loveuzindagiorg.wordpress.com/2019/06/02/desia/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2019/05/1.jpg"),
    ]),
    ("Uttarakhand", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2021/11/5.5.jpg", [
        ("Rishikesh — Does It Have a Magical Formula?", "https://loveuzindagiorg.wordpress.com/2021/11/11/rishikesh-does-it-have-a-magical-formula/", "https://loveuzindagiorg.wordpress.com/wp-content/uploads/2021/11/5.5.jpg"),
    ]),
    ("Incredible India", "https://mohalbankerdotcom.files.wordpress.com/2015/10/img_0377.jpg", [
        ("Tribal Tourism — Kauncha Village", "https://loveuzindagiorg.wordpress.com/2015/10/06/tribal-tourism-kauncha-villagedudhani/", "https://mohalbankerdotcom.files.wordpress.com/2015/10/img_0377.jpg"),
    ]),
]


def travel_local_slug(source_url):
    """Match the stable local slug created from a WordPress post URL."""
    source_slug = urllib.parse.unquote(urllib.parse.urlparse(source_url).path.rstrip("/").rsplit("/", 1)[-1])
    source_slug = unicodedata.normalize("NFKD", source_slug).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", source_slug.lower()).strip("-")[:110]


def bankers_notes_destination_directory(cms):
    """Return the first place-wise travel collection for the Bankers Notes page.

    These verified WordPress export links keep the original travel journal
    intact while the Bankers Notes landing page becomes its branded directory.
    Further destinations use the same card system as their media is curated.
    """
    imported_names = {item.slug: item.name for item in cms.all.get("blog", [])}

    def cards_for(destination, stories):
        return "".join(
            '<a class="travel-story-card" href="%s">'
            '<img src="%s" alt="%s" loading="lazy">'
            '<span class="travel-story-overlay"></span><span class="travel-story-copy">'
            '<span class="travel-story-location">%s journey</span><strong>%s</strong>'
            '<span class="travel-story-read">Read story <b aria-hidden="true">↗</b></span>'
            '</span></a>' % (htmllib.escape(url, quote=True), htmllib.escape(image, quote=True),
                              htmllib.escape(display_title, quote=True), htmllib.escape(destination),
                              htmllib.escape(display_title))
            for title, url, image in stories
            for slug, display_title in [(
                travel_local_slug(url),
                imported_names.get(travel_local_slug(url)) or title,
            )]
        )

    destinations = "".join(
        '<details class="travel-destination"><summary>'
        '<img src="%s" alt="%s travel destination" loading="lazy">'
        '<span class="travel-destination-cover"></span>'
        '<span class="travel-destination-title"><em>Travel through</em>%s'
        '<small>%d %s explored</small></span><i aria-hidden="true">+</i></summary>'
        '<div class="travel-story-grid">%s</div></details>' % (
            htmllib.escape(cover, quote=True), htmllib.escape(destination, quote=True),
            htmllib.escape(destination), len(stories), "place" if len(stories) == 1 else "places",
            cards_for(destination, stories))
        for destination, cover, stories in LOVE_U_ZINDAGI_DESTINATIONS
    )
    return ('<section class="travel-directory" aria-labelledby="travel-directory-heading">'
            '<div class="travel-directory-heading"><p>Travel journals by Dr. Mohal Banker</p>'
            '<h2 id="travel-directory-heading">Explore journeys by destination</h2>'
            '<span>Choose a state to see every place and story.</span></div>'
            '<div class="travel-destination-grid">%s</div></section>') % destinations


def customise_bankers_notes(html, cms):
    """Turn the cloned blog archive into Dr. Mohal Banker's personal page."""
    html = html.replace("Our Blog", "Bankers Notes")
    html = html.replace("Latest blog articles<br>", "Notes from Dr. Mohal Banker<br>")
    html = html.replace(
        "Are you willing to not going for any operative procedure in your body? Than interventional radiologist is a right choice for your treatment. Interventional radiologist treat different disease with small needle puncture, without any kind of cut or suture.",
        "Expert notes, practical guidance, and treatment insights personally shared by Dr. Mohal Banker.")
    html = html.replace('class="about-hero-section about">',
                        'class="about-hero-section about bankers-notes-hero">', 1)
    # Topic filters belong to the clinic-wide Blog archive, not Dr. Mohal's
    # dedicated Bankers Notes travel directory.
    for cls in ("blog-topic-filter", "blog-topic-empty"):
        block = W.block_by_class(html, cls)
        if block:
            html = html[:block[0]] + html[block[1]:]
    directory = bankers_notes_destination_directory(cms)
    # The page is now a dedicated travel directory; keep the clinic's Mirchi
    # recognition post out of this layout.
    archive = W.block_by_class(html, "blog-archive-wrapper")
    if archive:
        html = html[:archive[0]] + directory + html[archive[1]:]
    return html


def customise_booking_page(html):
    """Compose the compact public appointment page from the shared shell.

    The contact page remains the source of truth for the Webflow header,
    footer, form classes and submission markup. This page only keeps those
    shared pieces and adds the focused booking hero/card required by Google
    Business Profile visitors.
    """
    header_block = W.block_by_class(html, "navbar-two")
    footer_block = W.block_by_class(html, "footer-two")
    form_block = W.block_by_class(html, "appointment-form-block")
    if not header_block or not footer_block or not form_block:
        warn("booking page could not isolate shared header, footer, or form")
        return html

    header = html[header_block[0]:header_block[1]]
    footer = html[footer_block[0]:footer_block[1]]
    form = html[form_block[0]:form_block[1]]

    # Keep the familiar form card styling while making the dedicated page
    # shorter and clearer than the full Contact Us page.
    form = re.sub(
        r'<p class="appointment-form-kicker">.*?</p>',
        '', form, count=1, flags=re.S)
    form = re.sub(
        r'<h2 class="appointment-form-heading">.*?</h2>',
        '<h2 class="booking-form-card-title">Appointment details</h2>',
        form, count=1, flags=re.S)
    form = re.sub(
        r'<p class="appointment-form-intro">.*?</p>',
        '<p class="booking-form-card-intro">Share a few details and our hospital team will contact you to confirm the appointment.</p>',
        form, count=1, flags=re.S)

    # The dedicated GBP form only exposes the two primary branches plus a
    # safe fallback. The full contact form continues to use the configurable
    # city list for broader OPD enquiries.
    form = re.sub(
        r'(<form\b[^>]*data-appointment-form="true")',
        r'\1 data-appointment-scope="primary" '
        r'data-appointment-city-scope="Ahmedabad|Vadodara|Other City"',
        form, count=1)
    form = re.sub(
        r'(<select\b[^>]*data-appointment-city[^>]*>).*?</select>',
        r'\1<option value="" selected disabled>Select your city</option>'
        '<option value="Ahmedabad">Ahmedabad</option>'
        '<option value="Vadodara">Vadodara</option>'
        '<option value="Other City">Other City</option></select>',
        form, count=1, flags=re.S)

    # Add an accessible city-name field for the Other City branch. It remains
    # hidden until the visitor selects that option, and the client/server both
    # validate it before sending the request.
    if "data-appointment-other-city" not in form:
        city_field = re.search(
            r'<label class="appointment-field-wrap"><span>Select City.*?</label>',
            form, flags=re.S)
        if city_field:
            other_city = (
                '<label class="appointment-field-wrap appointment-other-city-wrap" '
                'data-other-city-wrap hidden><span>City Name <b aria-hidden="true">*</b></span>'
                '<input class="input-field contact" maxlength="100" name="Other-City" '
                'data-name="Other City" data-appointment-other-city '
                'placeholder="Enter your city name" autocomplete="address-level2" type="text"></label>'
            )
            form = form[:city_field.end()] + other_city + form[city_field.end():]

    # A datalist provides a native, keyboard-friendly searchable condition
    # picker without introducing a third-party widget or network dependency.
    disease_label = re.search(
        r'<label class="appointment-field-wrap"><span>Select Disease.*?</label>',
        form, flags=re.S)
    if disease_label:
        searchable_disease = (
            '<label class="appointment-field-wrap"><span>Select Disease / Condition '
            '<b aria-hidden="true">*</b></span>'
            '<input class="input-field contact appointment-search-input" name="Disease" '
            'data-name="Select Disease / Condition" data-appointment-disease '
            'list="appointment-disease-options" placeholder="Search or select a condition" '
            'autocomplete="off" required>'
            '<datalist id="appointment-disease-options">'
            '<option value="Knee Pain"><option value="Varicose Veins">'
            '<option value="Prostate Enlargement"><option value="Piles">'
            '<option value="Breast Fibroadenoma"><option value="Heel Pain">'
            '<option value="Frozen Shoulder"><option value="Hair Fall">'
            '<option value="Obesity"><option value="Lymphedema">'
            '<option value="Tennis Elbow / Golfer’s Elbow">'
            '<option value="Vascular Malformation"><option value="Carpal Tunnel Syndrome">'
            '<option value="Other Health Condition"></datalist></label>'
        )
        form = form[:disease_label.start()] + searchable_disease + form[disease_label.end():]

    form = re.sub(
        r'<button type="submit"([^>]*appointment-submit-button[^>]*)>.*?</button>',
        r'<button type="submit"\1><span>Book Appointment</span>'
        '<span class="booking-button-icon" aria-hidden="true">'
        '<svg viewBox="0 0 24 24" focusable="false"><path d="M7 3v3m10-3v3M4.5 9.5h15M6 5h12a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Zm3 9 2 2 4-4"/></svg>'
        '</span></button>', form, count=1, flags=re.S)

    done_block = W.block_by_class(form, "w-form-done")
    if done_block:
        success = (
            '<div class="success-message-2 w-form-done">'
            '<div class="booking-success-title">Appointment Request Submitted Successfully!</div>'
            '<p>Thank you! Your appointment request has been received. Our hospital team will contact you shortly to confirm your appointment.</p>'
            '</div>'
        )
        form = form[:done_block[0]] + success + form[done_block[1]:]

    contact_strip = (
        '<div class="booking-contact-strip" aria-label="Appointment phone numbers">'
        '<span>Our hospital team will contact you to confirm your appointment.</span>'
        '<span class="booking-contact-numbers">'
        '<a href="tel:+919909908428">+91 99099 08428</a>'
        '<span aria-hidden="true">|</span>'
        '<a href="tel:+919909903449">+91 99099 03449</a>'
        '</span></div>'
    )
    form = form.replace('</form>', contact_strip + '</form>', 1)

    hero = '''<section class="booking-page-hero" aria-labelledby="booking-page-title">
      <div class="booking-page-hero-icon" aria-hidden="true">
        <svg viewBox="0 0 48 48" focusable="false"><path d="M14 7v7m20-7v7M9 19h30M12 11h24a3 3 0 0 1 3 3v23a3 3 0 0 1-3 3H12a3 3 0 0 1-3-3V14a3 3 0 0 1 3-3Zm7 17 5 5 9-10"/></svg>
      </div>
      <p class="booking-page-eyebrow">Bankers Vascular Hospital</p>
      <h1 id="booking-page-title">Book Your Appointment</h1>
      <p class="booking-page-gujarati" lang="gu">તમારી અપોઇન્ટમેન્ટ બુક કરો</p>
    </section>'''

    head_end = html.lower().find('</head>')
    body_end = html.lower().rfind('</body>')
    script_start = html.rfind('<script src="https://d3e54')
    if head_end < 0 or body_end < 0 or script_start < 0:
        warn("booking page could not isolate document head or scripts")
        return html
    head = html[:head_end + len('</head>')]
    scripts = html[script_start:body_end]
    body = (
        '<body class="body-2 booking-page">'
        '<main class="page-wrapper booking-page-wrapper">'
        '<main class="main-wrapper">' + header + hero +
        '<section class="booking-page-main" aria-label="Appointment booking">'
        '<div class="booking-page-container">' + form + '</div></section>'
        '</main>' + footer + '</main>' + scripts + '</body></html>'
    )
    return head + body


def customise_training(html):
    """Replace the exported training body with the doctor-focused page copy.

    The exported shared header, standard Training banner, footer and existing
    floating contact widget remain sourced from the Webflow export. The page
    body lives in a small source partial so the long medical-education layout
    stays readable and can only affect /training.
    """
    fragment = read(os.path.join(SRC, "training-content.partial"))
    chat = W.block_by_class(html, "div-block-32")
    chat_markup = html[chat[0]:chat[1]] if chat else ""
    hero = W.block_by_class(html, "training-hero-compact")
    hero_markup = html[hero[0]:hero[1]] if hero else ""
    if chat_markup and hero_markup:
        hero_markup = hero_markup.replace(chat_markup, "")
    fragment = fragment.replace("<!-- TRAINING_FLOATING_CHAT -->", chat_markup)
    html = html.replace("<body>", '<body class="training-page-body">', 1)
    return re.sub(
        r'<main\b[^>]*class="main-wrapper"[^>]*>.*?</main>',
        lambda _match: '<main class="main-wrapper">\n%s\n%s\n    </main>' % (hero_markup, fragment),
        html, count=1, flags=re.S | re.I)


def add_training_schema(html):
    """Add only verified Course JSON-LD for the two published programmes."""
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Course",
                "@id": "https://bankersvascular.com/training#gae-course",
                "name": "Genicular Artery Embolization (GAE) Training",
                "description": ("Professional GAE training for doctors with theoretical learning, "
                                "10+ live training cases and hands-on experience."),
                "provider": {
                    "@type": "Organization",
                    "name": "Bankers Vascular Centre",
                    "url": "https://bankersvascular.com",
                },
                "offers": {
                    "@type": "Offer",
                    "price": "400000",
                    "priceCurrency": "INR",
                    "description": "Published one-time programme fee",
                },
            },
            {
                "@type": "Course",
                "@id": "https://bankersvascular.com/training#varicose-course",
                "name": "Varicose Veins Treatment Training",
                "description": ("Professional Varicose Veins Treatment Training for doctors with "
                                "five theoretical modules, an online course option, hands-on experience "
                                "and personalized training."),
                "provider": {
                    "@type": "Organization",
                    "name": "Bankers Vascular Centre",
                    "url": "https://bankersvascular.com",
                },
                "offers": {
                    "@type": "Offer",
                    "price": "200000",
                    "priceCurrency": "INR",
                    "description": "Published programme fee starting from INR 200000",
                },
            },
        ],
    }
    tag = '  <script type="application/ld+json">%s</script>\n</head>' % json.dumps(
        graph, ensure_ascii=False)
    return html.replace("</head>", tag, 1)


def build_shells(pages, cms, binder, assets):
    written = []
    for page in pages:
        extra = CFG.EXTRA_SHELL_PAGES.get(page, {})
        source = extra.get("source", page)
        source_html = read(os.path.join(SRC, source))
        if page == "training.html":
            source_html = customise_training(source_html)
        html = prepare_shell(source_html, cms, binder, page)
        if page in {
                "book-appointment.html",
                "book-appointment-ahmedabad.html",
                "book-appointment-vadodara.html",
        }:
            html = customise_booking_page(html)
        if page == "nanofat-for-joint-pain.html":
            html = nanofat.customise_shell(html)
            # The standalone form is injected after the shared shell pass, so
            # run the same normalisation used by every source form on it.
            html = wire_forms(html, page)
        if page == "bankers-notes.html":
            html = customise_bankers_notes(html, cms)
        if page == "bng-con-2026.html":
            html = customise_bng_con_2026(html)
        html = add_youtube_footer_link(
            add_bankers_notes_nav(html, current=(page == "bankers-notes.html")),
        )
        html = add_bng_con_2026_nav(html, current=(page == "bng-con-2026.html"))
        out_rel = extra.get("output", CFG.DIRECTORY_PAGES.get(page, page))
        url = page_url(page)
        specs = CFG.PAGE_LISTS.get(page, [])

        paginated = [s for s in specs if s.get("paginate")]
        plain = [s for s in specs if not s.get("paginate")]
        for spec in plain:
            html = populate(html, spec, order_items(cms, spec), binder)

        if not paginated:
            metadata = {**extra, **STATIC_META.get(page, {})}
            html = set_head_meta(html, title=metadata.get("title"),
                                 desc=metadata.get("desc"), canonical=CFG.SITE_URL + url,
                                 keywords=metadata.get("keywords"),
                                 noindex=page in CFG.NOINDEX_PAGES)
            if page not in CFG.NOINDEX_PAGES:
                html = add_seo_internal_links(ensure_meta_description(enforce_single_h1(html)), url)
                html = add_page_schema(html, url)
                if page == "nanofat-for-joint-pain.html":
                    html = nanofat.add_schema(html, CFG.SITE_URL)
                if page == "training.html":
                    html = add_training_schema(html)
            write(out_rel, html)
            written.append((out_rel, url, page not in CFG.NOINDEX_PAGES))
            continue

        spec = paginated[0]
        items = order_items(cms, spec)
        per = spec["paginate"]
        total = max(1, -(-len(items) // per))
        for p in range(1, total + 1):
            chunk = items[(p - 1) * per: p * per]
            page_html = populate(html, spec, chunk, binder)
            controls = build_pagination(p, total, url)
            if controls:
                found = find_list(page_html, spec)
                if found:
                    lst = found[0]
                    page_html = (page_html[:lst[1] - len("</div>")] + controls
                                 + page_html[lst[1] - len("</div>"):])
            rel = out_rel if p == 1 else "%s/page/%d.html" % (
                out_rel.rsplit("/", 1)[0] if "/" in out_rel else out_rel[:-5], p)
            purl = url if p == 1 else "%s/page/%d" % (url.rstrip("/"), p)
            metadata = {**extra, **STATIC_META.get(page, {})}
            page_html = set_head_meta(
                page_html, canonical=CFG.SITE_URL + purl,
                title=metadata.get("title") if p == 1 else "%s - Page %d %s" % (
                    "Bankers Notes" if page == "bankers-notes.html" else "Blog", p,
                    CFG.BRAND_TITLE),
                desc=metadata.get("desc") if p == 1 else (
                    "Browse page %d of Bankers Vascular's patient education articles and medical updates." % p))
            page_html = add_seo_internal_links(ensure_meta_description(enforce_single_h1(page_html)), purl)
            page_html = add_page_schema(page_html, purl)
            write(rel, page_html)
            written.append((rel, purl, True))
    return written


# ------------------------------------------------------------------ detail pass

def build_details(cms, binder, assets):
    written = []
    for spec in CFG.COLLECTIONS:
        tpl = spec.get("template")
        if not tpl:
            continue
        key = spec["key"]
        # The nav/junk/link/form work is identical for every item, so do it
        # once per template rather than 282 times.
        base = add_youtube_footer_link(add_bankers_notes_nav(
            prepare_shell(read(os.path.join(SRC, tpl)), cms, binder, tpl)))
        items = cms.published[key]
        for item in items:
            html = render_detail(base, spec, item, cms, binder, assets)
            rel = "%s/%s.html" % (spec["folder"], item.slug)
            write(rel, html)
            written.append((rel, item.url, True))
        print("  %-24s %3d pages" % (key, len(items)))
    return written


def render_detail(base, spec, item, cms, binder, assets):
    html = base

    if (spec["key"] == "blog"
            and str(item.get("Bankers Notes", "")).lower() == "true"):
        back_link = ('<a class="back-to-bankers-notes" href="/bankers-notes" '
                     'aria-label="Back to Bankers Notes">'
                     '<span aria-hidden="true">←</span> Back to Bankers Notes</a>')
        html = html.replace("<main", back_link + "<main", 1)

    for b in spec.get("bind", []):
        html = binder._one(html, item, b, item.url) if b["kind"] != "link" else html

    # Long blog headlines must remain wholly inside the shared hero, above the
    # breadcrumb.  Mark them here instead of altering the published title or
    # relying on a per-post manual layout adjustment.
    if spec["key"] == "blog":
        headline = item.get_text(*spec.get("title", ["Name"]))
        if len(headline) >= 90:
            heading = W.find_by_class(html, "breadcrumb-heading-3")
            if heading >= 0:
                html = W.edit_open_tag(
                    html, heading,
                    lambda tag: W.add_class(tag, "blog-title--long"),
                )

    # The exported detail banners are desktop-wide canvases.  At phone and
    # tablet widths use a purpose-made version of *that item's* artwork so
    # every page keeps its own clinical image instead of sharing one banner.
    responsive_families = {
        "treatment": "about-hero-section",
        "departments": "new-combo",
        "varicose-veins": "new-combo",
        "non-surgical-knee-pain": "new-combo",
    }
    hero_class = responsive_families.get(spec["key"])
    if hero_class:
        hero = W.find_by_class(html, hero_class)
        if hero >= 0:
            mobile_asset = "../images/mobile-%s-%s.webp" % (spec["key"], item.slug)
            html = W.edit_open_tag(
                html, hero,
                lambda t: W.set_attr(
                    W.set_attr(
                        W.add_class(t, "responsive-treatment-hero"),
                        "data-mobile-hero", item.slug),
                    "style", (W.get_attr(t, "style") or "") +
                    ";--responsive-hero-image:url('%s')" % mobile_asset),
            )

    html = fill_repeated_richtext(html, spec, item, assets)
    html = fill_author_block(html, spec, item, assets)
    html = fill_socials(html, spec, item)
    html = fill_blog_discovery_links(html, spec, item, cms)
    html = fill_detail_lists(html, spec, item, cms, binder)
    html = apply_city_opening_hours(html, item.url)

    title_txt = item.get_text(*spec.get("title", ["Name"]))
    tpl_title = re.search(r"<title>(.*?)</title>", base, re.S).group(1).strip()
    if tpl_title.startswith("|"):
        full_title = "%s %s" % (title_txt, tpl_title)
    else:
        full_title = "%s %s" % (title_txt, CFG.BRAND_TITLE)
    desc = item.get_text(*spec.get("desc", []))
    desc = re.sub(r"<[^>]+>", " ", desc)
    desc = re.sub(r"\s+", " ", htmllib.unescape(desc)).strip()[:300]
    desc = DETAIL_META_OVERRIDES.get((spec["key"], item.slug), desc)
    if spec["key"] == "blog-author" and item.slug == MOHAL_BLOG_AUTHOR_SLUG:
        # The exported author record contains a fictional identity.  Keep this
        # author archive distinct from the doctor profile, but point readers to
        # the canonical existing profile without claiming authorship or review.
        safe_bio = ("Dr. Mohal Banker is an Interventional Radiologist at "
                    "Bankers Vascular Centre. "
                    '<a href="%s">View Dr. Mohal Banker’s profile</a>.' % MOHAL_PROFILE_URL)
        html = re.sub(
            r'(<p\b[^>]*\bclass="[^"]*\bauthor-bio\b[^"]*"[^>]*>).*?(</p>)',
            lambda match: match.group(1) + safe_bio + match.group(2), html,
            count=1, flags=re.S)
        desc = "Learn more about Dr. Mohal Banker, Interventional Radiologist at Bankers Vascular Centre."
    og = item.get_text(*spec.get("og_image", []))
    html = set_head_meta(
        html,
        title=full_title.strip(),
        desc=desc,
        image=assets.url(og) if og else None,
        canonical=CFG.SITE_URL + item.url,
    )
    if spec["key"] == "our-doctors" and item.slug == MOHAL_DOCTOR_SLUG:
        html = set_head_meta(
            html,
            title="Dr. Mohal Banker | Interventional Radiologist in Ahmedabad & Vadodara",
            desc=("Dr. Mohal Banker is an Interventional Radiologist at Bankers Vascular Centre, "
                  "specializing in minimally invasive, image-guided treatments for varicose veins, "
                  "knee osteoarthritis, enlarged prostate, piles, uterine fibroids and pain conditions."),
            keywords=("Dr Mohal Banker, Interventional Radiologist Ahmedabad, "
                      "Interventional Radiologist Vadodara, Varicose Veins Laser RFA VenaSeal, "
                      "Genicular Artery Embolization GAE, Prostatic Artery Embolization PAE, "
                      "Hemorrhoidal Artery Embolization HAE, Uterine Fibroid Embolization UFE"),
        )
        html = re.sub(r'<meta(?=[^>]*\bproperty="og:type")[^>]*>',
                      '<meta property="og:type" content="profile">', html, count=1)
    html = add_seo_internal_links(ensure_meta_description(enforce_single_h1(html)), item.url)
    html = add_article_schema(html, spec, item, assets)
    return add_page_schema(html, item.url, spec, item)


def fill_repeated_richtext(html, spec, item, assets):
    """Fill N identically-classed rich-text blocks in document order."""
    conf = spec.get("repeated_richtext")
    if not conf:
        return html
    cls, fields = conf["cls"], conf["fields"]
    # A cursor is essential here: the blocks keep their shared class after being
    # filled, so searching from 0 each time would rewrite the first block over
    # and over and leave the rest unbound.
    cursor = 0
    for field in fields:
        start = W.find_by_class(html, cls, cursor)
        if start < 0:
            break
        val = (item.get(field) or "").strip()
        if not val:
            # No content for this slot: remove the empty block so the page does
            # not render a stray gap.
            s, e = W.find_block(html, start)
            html = html[:s] + html[e:]
            cursor = s
            continue
        html = W.edit_open_tag(html, start,
                               lambda t: W.drop_class(t, "w-dyn-bind-empty"))
        block = W.find_block(html, start)
        html = W.set_inner(html, block, clean_richtext(val, assets))
        cursor = W.find_block(html, start)[1]
    return html


def fill_author_block(html, spec, item, assets):
    conf = spec.get("author_block")
    if not conf:
        return html
    author = item.get("_author")
    block = W.block_by_class(html, conf["container"])
    if not block:
        return html
    if not author:
        # No author, or the author is a draft: drop the block rather than show
        # an empty avatar and a link to nowhere.
        return html[:block[0]] + html[block[1]:]
    seg = html[block[0]:block[1]]
    pic = (author.get("Picture") or "").strip()
    i = W.find_by_class(seg, conf["image"])
    if i >= 0 and pic:
        src = assets.url(pic)
        seg = W.edit_open_tag(seg, i, lambda t: W.drop_class(
            W.set_attr(W.set_attr(W.del_attr(t, "srcset"), "src", _esc_attr(src)),
                       "alt", _esc_attr(author.name)), "w-dyn-bind-empty"))
    j = W.find_by_class(seg, conf["link"])
    if j >= 0:
        author_url = (MOHAL_PROFILE_URL if author.name.strip().casefold() == "dr. mohal banker"
                      else author.url)
        seg = W.edit_open_tag(seg, j, lambda t: W.drop_class(
            W.set_attr(t, "href", author_url), "w-dyn-bind-empty"))
        seg = W.set_inner(seg, W.find_block(seg, j), htmllib.escape(author.name))
    return html[:block[0]] + seg + html[block[1]:]


def fill_socials(html, spec, item):
    conf = spec.get("socials")
    if not conf:
        return html
    cls, fields = conf["cls"], conf["fields"]
    # Walk right-to-left so removing one anchor cannot shift the others.
    starts = list(W.iter_by_class(html, cls))[:len(fields)]
    for start, field in reversed(list(zip(starts, fields))):
        url = (item.get(field) or "").strip()
        s, e = W.find_block(html, start)
        if meaningful_url(url):
            seg = W.edit_open_tag(html[s:e], 0, lambda t: W.set_attr(
                W.set_attr(W.set_attr(t, "href", _esc_attr(url)),
                           "target", "_blank"), "rel", "noopener"))
            html = html[:s] + seg + html[e:]
        else:
            html = html[:s] + html[e:]
    return html


def fill_detail_lists(html, spec, item, cms, binder):
    for lspec in CFG.DETAIL_LISTS.get(spec.get("template"), []):
        source = lspec["source"]
        if source == "recent_blogs":
            items = [b for b in cms.blogs_newest() if b.slug != item.slug]
        elif source == "related_blogs":
            current_topics = set(blog_topics(item))
            candidates = [b for b in cms.blogs_newest() if b.slug != item.slug]
            # Keep newest ordering within each relevance tier, and fall back to
            # recent posts when the CMS has no topic match for an older article.
            matching = [b for b in candidates
                        if current_topics.intersection(blog_topics(b))]
            items = matching + [b for b in candidates if b not in matching]
        elif source == "author_posts":
            items = cms.posts_by_author(item.slug)
        elif source == "category_posts":
            items = cms.posts_by_category(item.slug)
        elif source == "siblings":
            items = [x for x in cms.published[spec["key"]] if x.slug != item.slug]
        else:
            continue
        if lspec.get("limit"):
            items = items[:lspec["limit"]]
        html = populate(html, lspec, items, binder)
    return html


BLOG_TOPIC_LABELS = {
    "varicose": "Varicose veins",
    "knee-joint": "Knee & joint pain",
    "prp": "PRP & regenerative care",
    "vascular": "Vascular health",
    "womens-health": "Women’s health",
    "weight-metabolic": "Weight & metabolic health",
    "piles-prostate": "Piles & prostate",
}


def youtube_video_id(url):
    """Return an embeddable id only from a direct YouTube video URL."""
    parsed = urllib.parse.urlparse((url or "").strip())
    host = parsed.netloc.casefold().removeprefix("www.")
    if host == "youtu.be":
        candidate = parsed.path.strip("/").split("/")[0]
    elif host in {"youtube.com", "m.youtube.com"}:
        candidate = urllib.parse.parse_qs(parsed.query).get("v", [""])[0]
    else:
        return ""
    return candidate if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate or "") else ""


def topic_video(item, cms):
    """Find a verified direct Bankers YouTube video in the same topic."""
    current_topics = set(blog_topics(item))
    if not current_topics:
        return None
    candidates = [item] + [blog for blog in cms.blogs_newest()
                           if blog.slug != item.slug]
    for candidate in candidates:
        video_url = (candidate.get("youtube") or "").strip()
        video_id = youtube_video_id(video_url)
        if video_id and current_topics.intersection(blog_topics(candidate)):
            return candidate, video_url, video_id
    return None


def fill_blog_discovery_links(html, spec, item, cms):
    """Add reusable topic links and verified video cards to blog details."""
    if spec.get("template") != "detail_blog.html":
        return html

    topic_block = W.block_by_class(html, "blog-detail-topic-links")
    topics = blog_topics(item)
    if topic_block:
        if not topics:
            html = html[:topic_block[0]] + html[topic_block[1]:]
        else:
            links = "".join(
                '<a class="blog-detail-topic-link" href="/blog?topic=%s">%s</a>' %
                (topic, htmllib.escape(BLOG_TOPIC_LABELS[topic]))
                for topic in topics
            )
            html = W.set_inner(html, topic_block,
                               '<span class="blog-detail-topic-label">Related topics:</span>' + links)

    video_block = W.block_by_class(html, "blog-related-video-card")
    matched_video = topic_video(item, cms)
    if video_block:
        if not matched_video:
            html = html[:video_block[0]] + html[video_block[1]:]
        else:
            video_item, video_url, video_id = matched_video
            segment = html[video_block[0]:video_block[1]]
            for start in reversed(list(W.iter_by_class(segment, "blog-related-video-link"))):
                segment = W.edit_open_tag(segment, start, lambda tag: W.set_attr(
                    W.set_attr(W.set_attr(tag, "href", _esc_attr(video_url)),
                               "target", "_blank"), "rel", "noopener"))
            thumb = W.find_by_class(segment, "blog-related-video-thumbnail")
            if thumb >= 0:
                segment = W.edit_open_tag(segment, thumb, lambda tag: W.set_attr(
                    W.set_attr(tag, "src", "https://i.ytimg.com/vi/%s/hqdefault.jpg" % video_id),
                    "alt", _esc_attr(video_item.name)))
            title = W.find_by_class(segment, "blog-related-video-title")
            if title >= 0:
                segment = W.set_inner(segment, W.find_block(segment, title),
                                      htmllib.escape(video_item.name))
            html = html[:video_block[0]] + segment + html[video_block[1]:]
    return html


def add_article_schema(html, spec, item, assets):
    """BlogPosting schema for blog posts; the export ships none."""
    if spec["key"] != "blog":
        return html
    author = item.get("_author")
    img = item.get_text("Main Image", "Blog Thumbnail")
    canonical_url = CFG.SITE_URL + item.url
    data = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "@id": canonical_url + "#article",
        "headline": item.name,
        "url": canonical_url,
        "mainEntityOfPage": {"@type": "WebPage", "@id": canonical_url},
        "publisher": {"@id": ENTITY_SCHEMA.ENTITY_IDS["organization"]},
    }
    if img:
        data["image"] = CFG.SITE_URL + assets.url(img) if assets.url(img).startswith("/") \
            else assets.url(img)
    if item.get("_date"):
        data["datePublished"] = item["_date"].strftime("%Y-%m-%d")
    if author and author.name.strip().casefold() == "dr. mohal banker":
        data["author"] = {"@id": ENTITY_SCHEMA.ENTITY_IDS["mohal_banker"]["person"]}
    elif author:
        # Do not attribute another author's post to Dr. Mohal Banker.
        data["author"] = {"@type": "Person", "name": author.name,
                          "url": CFG.SITE_URL + author.url}
    desc = re.sub(r"\s+", " ", item.get_text("Short Details"))[:300]
    if desc:
        data["description"] = desc
    tag = ('  <script type="application/ld+json">%s</script>\n</head>'
           % json.dumps(data, ensure_ascii=False))
    return html.replace("</head>", tag, 1)


def add_page_schema(html, url, spec=None, item=None):
    """Emit one page-appropriate graph using stable shared entity IDs."""
    crumbs = [{"@type": "ListItem", "position": 1, "name": "Home",
               "item": CFG.SITE_URL + "/"}]
    path = url.strip("/")
    if path:
        current = ""
        for position, part in enumerate(path.split("/"), start=2):
            current += "/" + part
            crumbs.append({"@type": "ListItem", "position": position,
                           "name": part.replace("-", " ").title(),
                           "item": CFG.SITE_URL + current})
    if spec and spec.get("key") == "our-doctors" and item:
        # There is no published /our-doctors archive; do not manufacture one.
        crumbs = [crumbs[0], {"@type": "ListItem", "position": 2,
                              "name": item.name, "item": CFG.SITE_URL + url}]
    canonical_url = CFG.SITE_URL + url
    graph = [{
        "@type": "BreadcrumbList", "@id": CFG.SITE_URL + url + "#breadcrumb",
        "itemListElement": crumbs,
    }, {
        "@type": "WebPage", "@id": canonical_url + "#webpage",
        "url": canonical_url,
        "isPartOf": {"@id": ENTITY_SCHEMA.ENTITY_IDS["website"]},
        "about": {"@id": ENTITY_SCHEMA.ENTITY_IDS["organization"]},
        "breadcrumb": {"@id": canonical_url + "#breadcrumb"},
    }]
    if url == "/":
        locations = []
        for key, location in ENTITY_SCHEMA.LOCATIONS.items():
            location_type = "Hospital" if key == "ahmedabad" else "MedicalClinic"
            location_node = {
                "@type": location_type,
                "@id": location["id"],
                "name": location["name"],
                "url": canonical_url,
                "telephone": location["telephone"],
                "parentOrganization": {"@id": ENTITY_SCHEMA.ENTITY_IDS["organization"]},
                "address": {
                    "@type": "PostalAddress",
                    "streetAddress": location["street_address"],
                    "addressLocality": location["city"],
                    "addressRegion": "Gujarat",
                    "postalCode": location["postal_code"],
                    "addressCountry": "IN",
                },
            }
            hours = location.get("opening_hours")
            if hours:
                location_node["openingHoursSpecification"] = [{
                    "@type": "OpeningHoursSpecification",
                    "dayOfWeek": ["Monday", "Tuesday", "Wednesday", "Thursday",
                                   "Friday", "Saturday"],
                    "opens": hours["opens"],
                    "closes": hours["closes"],
                }]
            locations.append(location_node)
        graph.extend((
            {"@type": "WebSite", "@id": ENTITY_SCHEMA.ENTITY_IDS["website"],
             "url": CFG.SITE_URL + "/", "name": "Bankers Vascular",
             "publisher": {"@id": ENTITY_SCHEMA.ENTITY_IDS["organization"]}},
            {"@type": "MedicalOrganization", "@id": ENTITY_SCHEMA.ENTITY_IDS["organization"],
             "name": "Bankers Vascular", "url": CFG.SITE_URL + "/",
             "sameAs": list(ENTITY_SCHEMA.ORGANIZATION_SAME_AS),
             "subOrganization": [{"@id": location["id"]} for location in ENTITY_SCHEMA.LOCATIONS.values()]},
        ))
        graph.extend(locations)
    city = url.rsplit("/", 1)[-1]
    if url.startswith(("/varicose-veins/", "/non-surgical-knee-pain/")) and city in ENTITY_SCHEMA.LOCATIONS:
        graph[1]["about"] = {"@id": ENTITY_SCHEMA.LOCATIONS[city]["id"]}
    if spec and spec.get("key") == "blog-author" and item and item.slug == MOHAL_BLOG_AUTHOR_SLUG:
        # Reference the one existing doctor Person rather than creating a
        # second Person for the author archive.
        graph[1]["about"] = {"@id": ENTITY_SCHEMA.ENTITY_IDS["mohal_banker"]["person"]}
    if spec and spec.get("key") == "our-doctors" and item and item.slug == MOHAL_DOCTOR_SLUG:
        person_id = ENTITY_SCHEMA.ENTITY_IDS["mohal_banker"]["person"]
        image = item.get_text("Doctor Details Image", "Doctor Thumbnail")
        person = {
            "@type": ["Person", "Physician"], "@id": person_id,
            "name": "Dr. Mohal Banker",
            "honorificPrefix": "Dr.", "url": ENTITY_SCHEMA.ENTITY_IDS["mohal_banker"]["url"],
            "jobTitle": "Interventional Radiologist",
            "medicalSpecialty": "Interventional Radiology",
            "description": ("Dr. Mohal Banker is an Interventional Radiologist and Chairman of "
                            "Bankers Vascular Centre, specializing in minimally invasive, image-guided "
                            "treatments for vascular, musculoskeletal and pain conditions in Ahmedabad "
                            "and Vadodara, Gujarat."),
            "worksFor": {"@id": ENTITY_SCHEMA.ENTITY_IDS["organization"]},
            "affiliation": {"@id": ENTITY_SCHEMA.ENTITY_IDS["organization"]},
            "knowsAbout": [
                "Interventional Radiology",
                "Varicose Veins – Laser, RFA, VenaSeal",
                "Knee Osteoarthritis – Genicular Artery Embolization (GAE)",
                "Enlarged Prostate (BPH) – Prostatic Artery Embolization (PAE)",
                "Piles – Hemorrhoidal Artery Embolization (HAE)",
                "Uterine Fibroids – Uterine Fibroid Embolization (UFE)",
                "Frozen Shoulder – Minimally Invasive Treatment",
                "Chronic Heel Pain – Image-Guided Treatment",
                "Breast Fibroadenoma – Vacuum-Assisted Excision (VABB)",
            ],
        }
        if image:
            image_url = image if image.startswith(("http://", "https://")) else CFG.SITE_URL + image
            person["image"] = {"@type": "ImageObject", "url": image_url}
        graph.extend((
            {"@type": "ProfilePage", "@id": ENTITY_SCHEMA.ENTITY_IDS["mohal_banker"]["profile_page"],
             "url": ENTITY_SCHEMA.ENTITY_IDS["mohal_banker"]["url"],
             "name": "Dr. Mohal Banker | Interventional Radiologist in Ahmedabad & Vadodara",
             "isPartOf": {"@id": ENTITY_SCHEMA.ENTITY_IDS["website"]},
             "mainEntity": {"@id": person_id}, "about": {"@id": person_id}},
            person,
        ))
    tag = '  <script type="application/ld+json">%s</script>\n</head>' % json.dumps(
        {"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False)
    return html.replace("</head>", tag, 1)


# ------------------------------------------------------------ static + sitemap

def prune_unused_cms_assets():
    """Ship only the CMS images that published pages actually reference.

    images/cms/ is the download cache and holds assets belonging to drafts,
    archived items and unused Webflow template leftovers too. Copying all of it
    would bloat the deployment with files nothing links to.
    """
    cms_dir = os.path.join(DIST, "images", "cms")
    if not os.path.isdir(cms_dir):
        return 0, 0
    used = set()
    for base, _dirs, files in os.walk(DIST):
        for f in files:
            if not f.endswith((".html", ".xml")):
                continue
            # Unescape first: hero backgrounds are written as
            # style="background-image:url(&quot;/images/cms/x.avif&quot;)", and
            # matching the raw text captured the trailing &quot; as part of the
            # filename - which made a referenced file look unused and deleted it.
            text = htmllib.unescape(read(os.path.join(base, f)))
            for m in re.finditer(r"/images/cms/([^\"'\s>)&]+)", text):
                used.add(urllib.parse.unquote(m.group(1)))
    removed = freed = 0
    for f in os.listdir(cms_dir):
        if f in used:
            continue
        p = os.path.join(cms_dir, f)
        freed += os.path.getsize(p)
        os.remove(p)
        removed += 1
    return removed, freed


def strip_missing_refs(missing):
    """Remove <img> tags pointing at assets that no longer exist anywhere.

    Two conference photos were lost in the export and are not on the live site
    either. A removed image is better than a broken-image icon in production.
    """
    if not missing:
        return 0
    targets = ["/" + m for m in missing]
    removed = 0
    for base, _dirs, files in os.walk(DIST):
        for f in files:
            if not f.endswith(".html"):
                continue
            path = os.path.join(base, f)
            html = read(path)
            if not any(t in html for t in targets):
                continue
            out, pos, hits = [], 0, 0
            for m in re.finditer(r"<img\s[^>]*>", html):
                src = W.get_attr(m.group(0), "src") or ""
                if urllib.parse.unquote(src) not in targets:
                    continue
                out.append(html[pos:m.start()])
                pos = m.end()
                hits += 1
            if hits:
                out.append(html[pos:])
                with open(path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write("".join(out))
                removed += hits
    return removed


def home_page_assets(cms):
    """CDN URLs the home page renders: the doctor gallery, the testimonial
    backdrops and the four newest blog cards (plus their author avatars)."""
    urls = set()

    def add(*vals):
        for v in vals:
            v = (v or "").strip()
            if v.startswith("http"):
                urls.add(v)

    for d in cms.published.get("our-doctors", []):
        add(d.get("Doctor Thumbnail"), d.get("Doctor Details Image"))
    for t in cms.published.get("testimonials", []):
        add(t.get("BG Image"))
    for p in cms.blogs_newest()[:4]:
        add(p.get("Blog Thumbnail"), p.get("Main Image"))
        if p.get("_author"):
            add(p["_author"].get("Picture"))
    return urls


def copy_static(assets):
    for d in STATIC_DIRS:
        src = os.path.join(SRC, d)
        if os.path.isdir(src):
            # cms/ is the raw download cache and cms-opt/ holds the WebP copies
            # actually referenced by the pages. Ship the latter, as images/cms/.
            shutil.copytree(src, os.path.join(DIST, d), dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("cms", "cms-opt"))
    opt = os.path.join(SRC, "images", "cms-opt")
    if os.path.isdir(opt):
        shutil.copytree(opt, os.path.join(DIST, "images", "cms"),
                        dirs_exist_ok=True)
    # The appointment client reads this existing source-of-truth configuration
    # at runtime; publish it alongside the generated static assets.
    data_files = ("appointment-config.json", "bng-con-2026-quiz.json")
    for data_filename in data_files:
        data_file = os.path.join(SRC, "data", data_filename)
        if not os.path.isfile(data_file):
            continue
        os.makedirs(os.path.join(DIST, "data"), exist_ok=True)
        shutil.copy2(data_file, os.path.join(DIST, "data", data_filename))
    assets.static_report = assets.repair_static_images(DIST)
    # Nothing else is copied in. Cloudflare deploys the generated dist/ assets;
    # package.json and the
    # api/ functions are read from the root - copying them into dist/ would
    # only publish the function's source at /api/contact.js and serve the
    # config as a static file.


def write_sitemap(written):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    urls = []
    for _rel, url, indexable in written:
        if not indexable:
            continue
        urls.append("  <url><loc>%s%s</loc><lastmod>%s</lastmod></url>"
                    % (CFG.SITE_URL, urllib.parse.quote(url, safe="/-_.~"), today))
    write("sitemap.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + "\n".join(urls) + "\n</urlset>\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-assets", action="store_true",
                    help="reuse already-downloaded CMS assets")
    args = ap.parse_args()

    global PAGE_URLS, PAGINATION_TEMPLATE
    os.chdir(ROOT)

    import assets as assets_mod
    assets = assets_mod.AssetMap(skip_download=args.skip_assets)

    # Load the CMS before prefetching so the home page's images can be
    # optimised first - it is the page most people see, and an interrupted run
    # then still leaves the landing page complete.
    cms = cmsdata.Collections(CFG.COLLECTIONS, CFG.SITE_URL)
    assets.home_urls = home_page_assets(cms)
    assets.prefetch()

    print(cms.report())
    print()

    pages = shell_pages()
    PAGE_URLS = {f: page_url(f) for f in pages}
    PAGE_URLS.update({"index.html": "/"})
    PAGINATION_TEMPLATE = load_pagination_template()

    binder = Binder(assets)

    if os.path.isdir(DIST):
        shutil.rmtree(DIST)
    os.makedirs(DIST)

    written = []
    written += build_shells(pages, cms, binder, assets)
    written += build_details(cms, binder, assets)

    copy_static(assets)
    write_sitemap(written)
    write("robots.txt", "User-agent: *\nAllow: /\n\nSitemap: %s/sitemap.xml\n"
          % CFG.SITE_URL)

    gone = strip_missing_refs(assets.static_report.get("still_missing", []))
    if gone:
        print("stripped %d <img> ref(s) to assets that no longer exist" % gone)

    removed, freed = prune_unused_cms_assets()
    if removed:
        print("pruned %d unreferenced CMS images from dist (%.0f MB)"
              % (removed, freed / 1e6))
    print("dist size: %.0f MB" % (dir_size(DIST) / 1e6))
    print("pages written: %d" % len(written))
    if warnings:
        print("\n%d warning(s):" % len(warnings))
        for w in sorted(set(warnings)):
            print("  !", w)
    assets.write_report(os.path.join(ROOT, "tools", "asset-report.txt"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

