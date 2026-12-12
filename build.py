#!/usr/bin/env python3
"""Build getrapidrecall.com.

    python3 build.py              -> dist/     production site for GitHub Pages
    python3 build.py --preview    -> preview/  review copy (launch mode, relative links, no analytics, no blog)

The site is published by .github/workflows/deploy.yml, which runs this script on every push and
every few minutes, then deploys dist/ to GitHub Pages. dist/ is never committed.

Blog (/blog and /blog/{slug}): articles are read from the HeyCatch API at build time (see blog.py).
The key comes from the HEYCATCH_API_KEY environment variable, a GitHub Actions secret. Without a
key the site builds with no articles and no "Blog" link. If HeyCatch cannot be read, nothing is
published, so the site that is already live stays up.

    --if-changed   do nothing when the live site already matches this build (used by the schedule)
    --strict       exit with an error when the articles cannot be read (used for pushes and manual runs)

Production refuses to build while any class="tbd" placeholder remains (items Dan must confirm).
Pass --allow-tbd to override.

Launch switch: APP_STORE_ID. Set = launch mode (App Store badge, Smart App Banner, launch
announcement, download section). Empty = beta mode if TESTFLIGHT_URL is set, else "coming soon".
The app went live on the App Store on Nov 26, 2026 and the TestFlight beta closed with it.
"""
import hashlib, html, json, os, re, shutil, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

import blog

# ---------------- Config ----------------
SITE = "https://getrapidrecall.com"
DOMAIN = "getrapidrecall.com"
APP_STORE_ID = "6822512202"       # App Store Connect > App Information > Apple ID (live since Nov 26, 2026)
TESTFLIGHT_URL = ""               # public beta link; empty because the beta closed at launch
MIN_IOS = "17"                    # from the App Store listing ("Requires iOS 17.0 or later")
COUNTRIES = "the United States, the United Kingdom and Canada"   # where the app is offered
SUPPORT_EMAIL = "support@getrapidrecall.com"
BUTTONDOWN_USER = ""              # Buttondown newsletter username. Empty = no sign-up box on the site.
                                  # (No Buttondown account exists as of Dec 2026; set the username here once one does.)
PLAUSIBLE = True                  # cookieless analytics (prod only)
YEAR = "2026"
# ----------------------------------------

ROOT = Path(__file__).parent
SRC = ROOT / "src"
PREVIEW = "--preview" in sys.argv
ALLOW_TBD = "--allow-tbd" in sys.argv
IF_CHANGED = "--if-changed" in sys.argv
STRICT = "--strict" in sys.argv
OUT = ROOT / ("preview" if PREVIEW else "dist")
LAUNCHED = bool(APP_STORE_ID)
TF_LINK = TESTFLIGHT_URL or ("https://testflight.apple.com/join/PREVIEW" if PREVIEW else "")
BETA = bool(TF_LINK) and not LAUNCHED   # beta CTA shows until the App Store launch
MAILTO = f'<a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a>'

LOGO = '<img src="/assets/logo-96.png" width="36" height="36" alt="">'

APP_URL = f"https://apps.apple.com/app/id{APP_STORE_ID or '0000000000'}"
BADGE = (f'<a class="badge-link" href="{APP_URL}" aria-label="Download RapidRecall AI on the App Store">'
         f'<img src="/assets/app-store-badge.svg" alt="Download on the App Store" width="144" height="48"></a>')

DEVICE_NOTE = f"Free to download · iPhone · iOS {MIN_IOS} or later"
# Apple's identity guidelines allow one App Store badge per layout: the badge is the hero call to
# action, and every other download link is a plain text button.
DOWNLOAD_BTN = f'<a class="btn" href="{APP_URL}">Download on the App Store</a>'

if LAUNCHED:
    CTA_HERO = BADGE + f'\n        <span class="cta-note">{DEVICE_NOTE}</span>'
elif BETA:
    CTA_HERO = (f'<a class="btn" href="{TF_LINK}">Join the iPhone beta</a>\n'
                '        <a class="btn btn-ghost" href="#beta">How the beta works</a>\n'
                '        <span class="soon">Free beta through Apple\'s TestFlight app · App Store launch coming soon</span>')
else:
    if not BUTTONDOWN_USER:
        sys.exit('"Coming soon" mode needs BUTTONDOWN_USER: its main button leads to the sign-up box.')
    CTA_HERO = ('<a class="btn" href="#updates">Get launch updates</a>\n'
                '        <span class="soon">Coming soon to the App Store</span>')

# Launch announcement chip above the hero headline
HERO_FLAG = '<p class="flag"><span class="flag-tag">New</span> Now on the App Store</p>' if LAUNCHED else ""

NAV_CTA = f'\n      <a class="btn btn-sm nav-cta" href="{APP_URL}">Get the app</a>' if LAUNCHED else ""

CTA_PRICING = (f'''<div class="cta-row price-cta">
      {DOWNLOAD_BTN}
      <span class="cta-note">Free to download. Try it before you pay.</span>
    </div>''' if LAUNCHED else "")

TESTFLIGHT_APP = "https://apps.apple.com/app/testflight/id899247664"
BETA_SECTION = f'''<section class="band beta" id="beta" aria-labelledby="beta-title">
  <div class="wrap split">
    <div class="stack">
      <p class="eyebrow">Beta testers</p>
      <h2 id="beta-title">Try RapidRecall AI before it launches</h2>
      <p class="muted measure">The beta is free and runs through TestFlight, Apple's app for testing new iPhone apps. In-app purchases in the beta are test purchases, so you're never charged. Tell us what works and what doesn't, and you'll help shape the app before it reaches the App Store.</p>
      <div class="cta-row"><a class="btn" href="{TF_LINK}">Join the iPhone beta</a></div>
    </div>
    <ol class="beta-steps">
      <li><strong>Install TestFlight.</strong> Get Apple's free <a href="{TESTFLIGHT_APP}">TestFlight app</a> from the App Store.</li>
      <li><strong>Open the invite on your iPhone.</strong> Tap <a href="{TF_LINK}">Join the iPhone beta</a> on your phone. It opens in TestFlight.</li>
      <li><strong>Tap Accept, then Install.</strong> RapidRecall AI appears on your home screen like any other app.</li>
      <li><strong>Send feedback.</strong> Take a screenshot in the app and TestFlight asks if you want to send it to us, or email {MAILTO}.</li>
    </ol>
  </div>
</section>''' if BETA else ""

BETA_FAQ = f'''<h3>How do I join the beta?</h3>
      <p>Install Apple's free <a href="{TESTFLIGHT_APP}">TestFlight app</a>, then open <a href="{TF_LINK}">our beta invite</a> on your iPhone and tap Accept, then Install. Beta builds expire after 90 days; TestFlight will offer the newest build automatically.</p>
      ''' if BETA else ""

# ---- Launch mode: download section, note for former beta testers, FAQ entries ----
WHERE_ANSWER = (f'RapidRecall AI is on the <a href="{APP_URL}">App Store</a> for iPhone and needs iOS {MIN_IOS} or later. '
                f"It's free to download, and it's available in {COUNTRIES}.")
TESTER_ANSWER = ("The TestFlight beta has ended. Download RapidRecall AI from the App Store, then sign in with the same "
                 "Apple, Google or email account you used in the beta to pick up your courses. Purchases made in the beta "
                 f"were free test purchases, so they don't carry over. If anything is missing, email {MAILTO}.")

LAUNCH_SECTION = f'''<section class="band launch" id="download" aria-labelledby="download-title">
  <div class="wrap">
    <div class="launch-grid">
      <div class="stack">
        <p class="eyebrow">Now available</p>
        <h2 id="download-title">RapidRecall AI is on the <span class="hl">App Store</span></h2>
        <p class="muted measure">The beta is over and the app is out. Download it free on your iPhone, add a class or a certification exam, and start practicing.</p>
        <div class="cta-row">
          {DOWNLOAD_BTN}
          <span class="cta-note">{DEVICE_NOTE}</span>
        </div>
      </div>
      <figure class="qr">
        <img src="/assets/app-store-qr.svg" width="168" height="168" loading="lazy" alt="QR code that opens RapidRecall AI on the App Store">
        <figcaption>On a computer? Point your iPhone camera at this code.</figcaption>
      </figure>
    </div>
    <aside class="callout tester-note" id="beta" aria-labelledby="tester-title">
      <h3 id="tester-title">Were you a beta tester?</h3>
      <p>Thank you for testing. {TESTER_ANSWER}</p>
    </aside>
  </div>
</section>''' if LAUNCHED else ""

LAUNCH_FAQ_HOME = f'''<details>
        <summary>Where can I get RapidRecall AI?</summary>
        <div class="answer">
          <p>{WHERE_ANSWER}</p>
        </div>
      </details>
      ''' if LAUNCHED else ""

LAUNCH_FAQ_SUPPORT = f'''<h3>Where can I get RapidRecall AI?</h3>
      <p>{WHERE_ANSWER}</p>
      <h3>I was a beta tester. What do I do now?</h3>
      <p>{TESTER_ANSWER}</p>
      ''' if LAUNCHED else ""

MAILTO = f'<a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a>'
EMAIL_BLOCK = (f'<div class="email-line"><code id="support-email">{SUPPORT_EMAIL}</code>'
               f'<button class="copy-btn" type="button" data-copy="{SUPPORT_EMAIL}">Copy</button>'
               f'<a href="mailto:{SUPPORT_EMAIL}">Open in Mail</a></div>')

SIGNUP = f'''<form class="signup-form" id="signup" action="https://buttondown.com/api/emails/embed-subscribe/{BUTTONDOWN_USER}" method="post">
      <label class="sr-only" for="signup-email">Email address</label>
      <div class="field-row">
        <input type="email" id="signup-email" name="email" required autocomplete="email" inputmode="email" placeholder="you@school.edu">
        <button class="btn" type="submit">Sign up</button>
      </div>
      <input type="hidden" name="tag" value="website">
      <p class="form-msg" id="signup-msg" role="status" aria-live="polite"></p>
    </form>'''

# The newsletter band only appears when there is an account to receive the sign-ups.
SIGNUP_SECTION = f'''<section class="band signup" id="updates" aria-labelledby="signup-title">
  <div class="wrap">
    <div class="stack">
      <h2 id="signup-title">Get study tips and updates</h2>
      <p class="muted">Practical study techniques, new exams as we add them, and what's new in RapidRecall AI. Unsubscribe anytime.</p>
    </div>
    {SIGNUP}
  </div>
</section>''' if BUTTONDOWN_USER else ""

SCRIPT = f'''<script>
(function () {{
  var f = document.getElementById("signup");
  if (f) f.addEventListener("submit", function (e) {{
    e.preventDefault();
    var m = document.getElementById("signup-msg");
    if (!f.checkValidity()) {{ m.textContent = "Enter a valid email address."; return; }}
    if (!/(^|\\.){re.escape(DOMAIN)}$/.test(location.hostname)) {{
      m.className = "form-msg"; m.textContent = "Preview only. Signups go live on {DOMAIN}."; return;
    }}
    m.className = "form-msg"; m.textContent = "Signing you up…";
    fetch(f.action, {{ method: "POST", body: new FormData(f), mode: "no-cors" }})
      .then(function () {{ m.className = "form-msg ok"; m.textContent = "Thanks! Check your inbox to confirm."; f.reset(); }})
      .catch(function () {{ f.submit(); }});
  }});
  document.querySelectorAll("[data-copy]").forEach(function (b) {{
    b.addEventListener("click", function () {{
      var t = b.getAttribute("data-copy");
      var done = function () {{ b.textContent = "Copied"; setTimeout(function () {{ b.textContent = "Copy"; }}, 1800); }};
      try {{
        navigator.clipboard.writeText(t).then(done, function () {{ sel(); }});
      }} catch (err) {{ sel(); }}
      function sel() {{ var c = document.getElementById("support-email"); var r = document.createRange(); r.selectNodeContents(c); var s = getSelection(); s.removeAllRanges(); s.addRange(r); }}
    }});
  }});
}})();
</script>'''

HEADER = f'''<a class="skip" href="#main">Skip to content</a>
<header class="site-header">
  <div class="wrap">
    <a class="brand" href="/" aria-label="RapidRecall AI home">{LOGO}<span>RapidRecall AI</span></a>
    <nav class="nav" aria-label="Main">
      <a class="nav-wide" href="/#how">How it works</a>
      <a href="/#pricing">Pricing</a>
      <a class="nav-wide" href="/#faq">FAQ</a>{{{{BLOG_NAV}}}}
      <a href="/support">Support</a>{NAV_CTA}
    </nav>
  </div>
</header>'''

FOOTER = f'''<footer class="site-footer">
  <div class="wrap">
    <div class="foot-top">
      <a class="brand" href="/" aria-label="RapidRecall AI home">{LOGO}<span>RapidRecall AI</span></a>
      <nav class="foot-links" aria-label="Footer">
        {{{{BLOG_FOOT}}}}<a href="/privacy">Privacy</a><a href="/terms">Terms</a><a href="/support">Support</a>{MAILTO}
      </nav>
    </div>
    <p class="fine">RapidRecall AI is an independent study tool and is not affiliated with, endorsed by, or sponsored by Google or NVIDIA. Certification names are trademarks of their respective owners and are used only to describe exam content. Practice questions are not actual exam questions. Apple, the Apple logo, and iPhone are trademarks of Apple Inc., registered in the U.S. and other countries and regions. App Store is a service mark of Apple Inc.</p>
    <p class="fine">© {YEAR} Daniel Francis. RapidRecall AI. All rights reserved.</p>
  </div>
</footer>'''


def parse(page: Path):
    raw = page.read_text()
    m = re.match(r"<!--META\n(.*?)\n-->\n", raw, re.S)
    meta = dict(line.split(": ", 1) for line in m.group(1).splitlines())
    return meta, raw[m.end():]


def jsonld():
    data = {
        "@context": "https://schema.org", "@type": "MobileApplication", "name": "RapidRecall AI",
        "operatingSystem": "iOS", "applicationCategory": "EducationalApplication", "url": SITE + "/",
        "offers": [
            {"@type": "Offer", "name": "Free", "price": "0", "priceCurrency": "USD"},
            {"@type": "Offer", "name": "Premium (monthly)", "price": "12.99", "priceCurrency": "USD"},
            {"@type": "Offer", "name": "Premium (yearly)", "price": "79.99", "priceCurrency": "USD"},
            {"@type": "Offer", "name": "Exam Pass (60 days)", "price": "29.99", "priceCurrency": "USD"},
        ],
    }
    if APP_STORE_ID:
        data["downloadUrl"] = data["installUrl"] = APP_URL
    return '<script type="application/ld+json">' + json.dumps(data, separators=(",", ":")) + "</script>"


def head(meta, css, is_home):
    url = SITE + ("/" if meta["path"] == "/" else meta["path"])
    t, d = html.escape(meta["title"]), html.escape(meta.get("description", ""))
    parts = [
        f"<title>{t}</title>",
        f'<meta name="description" content="{d}">' if d else "",
        f'<link rel="canonical" href="{url}">',
        '<meta name="theme-color" content="#f4f6f9" media="(prefers-color-scheme: light)">',
        '<meta name="theme-color" content="#0b1320" media="(prefers-color-scheme: dark)">',
        '<link rel="icon" type="image/png" sizes="48x48" href="/assets/favicon-48.png">',
        '<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">',
        f'<meta property="og:image" content="{SITE}/assets/og.png">',
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        f'<meta property="og:type" content="{meta.get("og_type", "website")}">',
        '<meta property="og:site_name" content="RapidRecall AI">',
        f'<meta property="og:title" content="{t}">',
        f'<meta property="og:description" content="{d}">' if d else "",
        f'<meta property="og:url" content="{url}">',
        '<meta name="twitter:card" content="summary_large_image">',
    ]
    parts += meta.get("head_extra", [])
    if APP_STORE_ID and not PREVIEW:
        parts.append(f'<meta name="apple-itunes-app" content="app-id={APP_STORE_ID}">')  # Smart App Banner
    if meta["path"] == "/404" or meta.get("noindex"):
        parts.append('<meta name="robots" content="noindex">')
    if is_home:
        parts.append(jsonld())
    if PLAUSIBLE and not PREVIEW:
        parts.append(f'<script defer data-domain="{DOMAIN}" src="https://plausible.io/js/script.js"></script>')
    parts.append(f"<style>{css}</style>")
    return "\n".join(p for p in parts if p)


def fill(body):
    return (body.replace("{{CTA_HERO}}", CTA_HERO).replace("{{SIGNUP_SECTION}}", SIGNUP_SECTION)
                .replace("{{HERO_FLAG}}", HERO_FLAG).replace("{{CTA_PRICING}}", CTA_PRICING)
                .replace("{{BETA_SECTION}}", BETA_SECTION).replace("{{BETA_FAQ}}", BETA_FAQ)
                .replace("{{LAUNCH_SECTION}}", LAUNCH_SECTION)
                .replace("{{LAUNCH_FAQ_HOME}}", LAUNCH_FAQ_HOME).replace("{{LAUNCH_FAQ_SUPPORT}}", LAUNCH_FAQ_SUPPORT)
                .replace("{{SUPPORT_EMAIL_TEXT}}", MAILTO).replace("{{SUPPORT_EMAIL_BLOCK}}", EMAIL_BLOCK))


def preview_links(doc, name):
    on_home = name == "index"
    def rep(m):
        target = m.group(1)
        path, _, frag = target.partition("#")
        if path.startswith("/assets/"):
            return f'href="{path[1:]}"'
        if path == "/":
            return f'href="{"#" + frag if on_home and frag else "index.html" + ("#" + frag if frag else "")}"'
        return f'href="{path.strip("/")}.html{("#" + frag) if frag else ""}"'
    doc = re.sub(r'href="(/[^"]*)"', rep, doc)
    return doc.replace('src="/assets/', 'src="assets/').replace('poster="/assets/', 'poster="assets/')


def minify_css(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"\s+", " ", css)
    css = re.sub(r"\s*([{};:,>])\s*", r"\1", css)
    return css.replace(";}", "}").strip()


# ---------------- Blog pages (articles come from HeyCatch; see blog.py) ----------------
BLOG_TITLE = "Blog — RapidRecall AI"
BLOG_DESCRIPTION = ("Articles on studying, memory and exam prep from RapidRecall AI, "
                    "the AI study coach for iPhone.")


def blog_index_body(posts):
    if posts:
        rows = "\n".join(
            f'        <li class="post-row">\n'
            f'          <h2 class="post-title"><a href="/blog/{html.escape(a["slug"])}"{blog.lang_attrs(a)}>{html.escape(a["title"].strip(), quote=False)}</a></h2>\n'
            f'          <p class="post-meta">{blog.meta_line(a)}</p>\n'
            f'        </li>' for a in posts)
        listing = f'<ul class="post-list">\n{rows}\n      </ul>'
    else:
        listing = ('<p class="muted">No articles yet. Check back soon.</p>\n'
                   '      <p><a class="btn" href="/">Go to the home page</a></p>')
    return f"""<article class="doc">
  <div class="wrap">
    <header class="doc-head">
      <p class="eyebrow">Blog</p>
      <h1 class="doc-title">The RapidRecall AI blog</h1>
      <p class="muted">Articles on studying, memory and exam prep.</p>
    </header>
    <div class="doc-body blog-index">
      {listing}
    </div>
  </div>
</article>"""


def blog_post_body(a):
    attrs = blog.lang_attrs(a)
    site_lang = ' lang="en" dir="ltr"' if attrs else ""      # the site's own words stay English
    meta = blog.meta_line(a)
    cta = f"""
    <aside class="callout post-cta" aria-labelledby="rr-cta"{site_lang}>
      <h2 id="rr-cta">Turn your notes into practice questions</h2>
      <p class="muted">RapidRecall AI builds short practice sets from your own material and brings back every question you miss until it sticks.</p>
      <div class="cta-row">
        {DOWNLOAD_BTN}
        <span class="cta-note">{DEVICE_NOTE}</span>
      </div>
    </aside>""" if LAUNCHED else ""
    return f"""<article class="doc post"{attrs}>
  <div class="wrap">
    <header class="doc-head post-head">
      <p class="eyebrow"{site_lang}><a href="/blog">Blog</a></p>
      <h1 class="post-h1">{html.escape(a["title"].strip(), quote=False)}</h1>
      {f'<p class="post-meta"{site_lang}>{meta}</p>' if meta else ""}
    </header>
    <div class="doc-body prose">
{blog.render_content(a["content_html"], a["title"])}
    </div>{cta}
    <p class="post-back"{site_lang}><a href="/blog"><span aria-hidden="true">←</span> All articles</a></p>
  </div>
</article>"""


def blog_post_meta(a):
    path = f"/blog/{a['slug']}"
    extra = []
    desc = a.get("meta_description") if isinstance(a.get("meta_description"), str) else ""
    if desc.strip():
        extra.append(f'<meta name="twitter:description" content="{html.escape(desc.strip())}">')
    for prop, key in (("article:published_time", "published_at"), ("article:modified_time", "updated_at")):
        if isinstance(a.get(key), str) and a[key].strip():
            extra.append(f'<meta property="{prop}" content="{html.escape(a[key].strip())}">')
    ld = blog.jsonld_script(a, SITE + path)
    if ld:
        extra.append(ld)
    return {"title": a["title"].strip(), "description": desc.strip(), "path": path,
            "og_type": "article", "head_extra": extra}


def document(meta, body, css, is_home=False):
    return ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            f"{head(meta, css, is_home)}\n</head>\n<body>\n"
            f'{HEADER}\n<main id="main">\n{body}\n</main>\n{FOOTER}\n{SCRIPT}\n</body>\n</html>\n')


# ---------------- Scheduled builds: only publish when something changed ----------------
def gh_output(**pairs):
    """Tell the GitHub Actions workflow whether there is something to deploy."""
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.writelines(f"{k}={v}\n" for k, v in pairs.items())


def gh_summary(text):
    """A line on the workflow run's summary page."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a") as f:
            f.write(text + "\n")


def fingerprint(blog_state, articles):
    """Changes when the site's source, the article list, or the (UTC) day changes."""
    h = hashlib.sha256()
    for f in [ROOT / "build.py", ROOT / "blog.py"] + sorted(x for x in SRC.rglob("*") if x.is_file()):
        h.update(f.relative_to(ROOT).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    data = {"source": h.hexdigest(), "day": datetime.now(timezone.utc).date().isoformat(),
            "blog": blog_state, "articles": blog.list_signature(articles)}
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def live_fingerprint():
    try:
        req = urllib.request.Request(f"{SITE}/build.txt?t={int(time.time())}",
                                     headers={"User-Agent": "getrapidrecall-site-build", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=15) as res:
            return res.read(200).decode("ascii", "replace").strip()
    except Exception:
        return None     # nothing published yet, or the site could not be read: build


def blog_failed(err):
    """The articles could not be read. Publish nothing, so the site that is already live stays up."""
    hint = (" Fix the HEYCATCH_API_KEY secret, or delete it to publish the site without the blog."
            if err.kind == "auth" else " The next scheduled run will try again.")
    print(f"::{'error' if STRICT else 'warning'} title=Blog not updated::{err}{hint} Nothing was published.")
    gh_output(deploy="false")
    gh_summary(f"**Nothing was published.** {err}{hint}")
    if STRICT:
        sys.exit(1)


def main():
    global HEADER, FOOTER
    # ---- Articles (production only) ----
    articles, blog_state = [], "preview"
    if not PREVIEW:
        if not blog.API_KEY:
            blog_state = "no-key"
            print("Blog: HEYCATCH_API_KEY is not set. Building the site without articles.")
        else:
            try:
                articles = blog.list_articles()
                blog_state = "ok"
            except blog.BlogError as e:
                return blog_failed(e)
        fp = fingerprint(blog_state, articles)
        if IF_CHANGED and live_fingerprint() == fp:
            print("No changes since the last deployment. Nothing to publish.")
            return gh_output(deploy="false")

    posts = []
    for a in articles:
        try:
            full = blog.get_article(a["slug"])
        except blog.BlogError as e:
            return blog_failed(e)
        if full is None:                # unpublished between the two requests
            print(f"Blog: HeyCatch has no article at {a['slug']!r} any more (404). Left out.")
        else:
            title = full.get("title") if isinstance(full.get("title"), str) and full["title"].strip() else a["title"]
            posts.append({**a, **full, "slug": a["slug"], "title": title})
    has_blog = bool(posts)
    # The "Blog" link appears only when there is something to read; /blog itself always exists.
    HEADER = HEADER.replace("{{BLOG_NAV}}", '\n      <a class="nav-blog" href="/blog">Blog</a>' if has_blog else "")
    FOOTER = FOOTER.replace("{{BLOG_FOOT}}", '<a href="/blog">Blog</a>' if has_blog else "")

    css = minify_css((SRC / "styles.css").read_text())
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "assets").mkdir(parents=True)
    for a in (SRC / "assets").iterdir():
        shutil.copy(a, OUT / "assets" / a.name)

    tbd_report = []
    for page in sorted((SRC / "pages").glob("*.html")):
        name = page.stem
        meta, body = parse(page)
        body = fill(body)
        tbds = re.findall(r'class="tbd"[^>]*>(.*?)</', body)
        tbd_report += [(name, re.sub("<[^>]+>", "", t)) for t in tbds]
        if not PREVIEW and ALLOW_TBD:
            body = body.replace(' class="tbd"', "").replace('class="tbd"', "")
        if PREVIEW and name == "index":
            # Artifact page: the publisher supplies doctype/head/body
            doc = (f"<title>RapidRecall AI</title>\n"
                   f'<meta name="claude:viewport-fit-sides" content="cover">\n'
                   f'<style>{css}</style>\n{HEADER}\n<main id="main">\n{body}\n</main>\n{FOOTER}\n{SCRIPT}\n')
        else:
            doc = document(meta, body, css, name == "index")
        if PREVIEW:
            doc = preview_links(doc, name)
        (OUT / f"{name}.html").write_text(doc)

    if not PREVIEW:
        # ---- Blog: /blog (index) and /blog/{slug} ----
        index_meta = {"title": BLOG_TITLE, "description": BLOG_DESCRIPTION, "path": "/blog"}
        index_doc = document(index_meta, blog_index_body(posts), css)
        (OUT / "blog").mkdir()
        (OUT / "blog.html").write_text(index_doc)             # served at /blog
        (OUT / "blog" / "index.html").write_text(index_doc)   # served at /blog/
        for a in posts:
            (OUT / "blog" / f"{a['slug']}.html").write_text(document(blog_post_meta(a), blog_post_body(a), css))

        (OUT / "CNAME").write_text(DOMAIN + "\n")
        (OUT / ".nojekyll").write_text("")
        (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n")
        urls = [("/", None), ("/privacy", None), ("/terms", None), ("/support", None)]
        if has_blog:
            days = [d for d in map(blog.updated_day, posts) if d]
            urls.append(("/blog", max(days) if days else None))
            urls += [(f"/blog/{a['slug']}", blog.updated_day(a)) for a in posts]
        (OUT / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <url><loc>{SITE}{u}</loc>{f'<lastmod>{d.isoformat()}</lastmod>' if d else ''}</url>\n"
                      for u, d in urls) + "</urlset>\n")
        (OUT / "build.txt").write_text(fp + "\n")

    print(f"Built {OUT.name}/  (mode: {'launch' if LAUNCHED else 'beta' if BETA else 'coming soon'}"
          + ("" if PREVIEW else f"; blog: {len(posts)} article{'s' if len(posts) != 1 else ''}") + ")")
    if tbd_report:
        print(f"\n{len(tbd_report)} items still to confirm:")
        for n, t in tbd_report:
            print(f"  [{n}] {t}")
        if not PREVIEW and not ALLOW_TBD:
            shutil.rmtree(OUT)
            gh_output(deploy="false")
            sys.exit("\nProduction build stopped: confirm the items above (or pass --allow-tbd).")
    if not PREVIEW:
        gh_output(deploy="true")
        gh_summary(f"Site built with {len(posts)} blog article{'s' if len(posts) != 1 else ''}"
                   + (" (no HEYCATCH_API_KEY secret yet, so the blog is empty)." if blog_state == "no-key" else "."))


if __name__ == "__main__":
    main()
