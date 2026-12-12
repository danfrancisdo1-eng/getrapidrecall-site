#!/usr/bin/env python3
"""A stand-in for the HeyCatch API, for trying the blog without a real key.

    python3 tests/mock_heycatch.py [port] [mode]
    HEYCATCH_API_BASE=http://127.0.0.1:8765/v1 HEYCATCH_API_KEY=hck_lv_test python3 build.py

Modes: ok (default), empty, 401, 403, 500, 429 (rate-limits the first request, then answers).
The articles below are made-up samples for layout tests. They are never published.
"""
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

KEY = "hck_lv_test"

LONG = """<h2>Key takeaways</h2>
<ul>
<li>Testing yourself beats rereading, even when it feels harder.</li>
<li>Short sessions spread across the day <strong>stick better</strong> than one long block.</li>
<li>Go back to what you missed, not what you already know.</li>
</ul>
<p>Most people study by rereading. It feels productive because the page looks familiar, but familiar is not the same as remembered.</p>
<h2 id="why-rereading-fails">Why rereading fails</h2>
<p>Rereading builds recognition. Exams ask for <em>recall</em>. See <a href="https://example.org/research">the research</a>, or <a href="javascript:alert(1)">this bad link</a>, or <a href="/support" onclick="steal()">our support page</a>.</p>
<script>document.title = "hacked"</script>
<blockquote><p>If it feels easy, you are probably not learning much.</p></blockquote>
<h2 id="how-to-space-practice">How to space your practice</h2>
<p style="color:red" class="x">A simple schedule works for most exams:</p>
<table><thead><tr><th>When</th><th>What to do</th><th>How long</th></tr></thead>
<tbody><tr><td>Same day</td><td>10 questions on today's material</td><td>5 minutes</td></tr>
<tr><td>Next day</td><td>Repeat the ones you missed</td><td>5 minutes</td></tr>
<tr><td>One week later</td><td>Mixed set from every topic so far</td><td>10 minutes</td></tr></tbody></table>
<iframe src="https://evil.example"></iframe><img src="x" onerror="alert(1)">
<h3>What about cramming?</h3>
<p>Cramming works for tomorrow and fails for next month. Use <code>short sets</code> instead.</p>
<ol><li>Pick one topic.</li><li>Answer ten questions.</li><li>Review only your misses.</li></ol>
<h2 id="common-mistakes">Common mistakes &amp; how to avoid them</h2>
<p>Highlighting whole pages, studying with the answer visible, and skipping the questions you find annoying.</p>
<h2 id="faq">FAQ</h2>
<h3>How many questions a day?</h3>
<p>Enough to finish in a few minutes. Consistency matters more than volume.</p>
<h3>Does this work for certification exams?</h3>
<p>Yes. Scenario questions are the closest thing to the real exam.</p>"""

NO_TAKEAWAYS = """<p>An exam date turns a vague goal into a schedule.</p>
<h2 id="count-back">Count back from the date</h2><p>Divide the topics by the weeks you have.</p>
<h2 id="leave-a-buffer">Leave a buffer</h2><p>Keep the last week for mixed review only.</p>"""

RTL = """<h2>أهم النقاط</h2><ul><li>اختبر نفسك بدلاً من إعادة القراءة.</li><li>جلسات قصيرة ومتكررة.</li></ul>
<h2 id="lemadha">لماذا ينجح هذا</h2><p>الاسترجاع يقوّي الذاكرة أكثر من القراءة.</p>"""

def article(i, slug, title, html, **kw):
    a = {"id": f"art_{i}", "slug": slug, "title": title,
         "meta_description": kw.get("desc", f"Sample description for {title}."),
         "published": kw.get("published", "2026-11-%02d" % (1 + i % 28)), "updated": kw.get("updated", "2026-12-01"),
         "read_time": kw.get("read_time", 4 + i % 5), "keywords": ["study", "memory"],
         "featured_image": "", "language": kw.get("language", "en"),
         "published_at": kw.get("published", "2026-11-%02d" % (1 + i % 28)) + "T09:00:00Z",
         "updated_at": kw.get("updated", "2026-12-01") + "T10:30:00Z", "hero_image_url": ""}
    return a, {**a, "content_html": html, "content_markdown": "(markdown)", "jsonLd": kw.get("jsonld", {})}

ARTICLES = [
    article(1, "active-recall-vs-rereading", "Active recall vs. rereading: what actually makes facts stick", LONG,
            published="2026-12-08", updated="2026-12-10", read_time=6,
            jsonld={"@context": "https://schema.org", "@type": "BlogPosting", "headline": "Active recall </script><script>x"}),
    article(2, "plan-backwards-from-your-exam-date", "How to plan backwards from your exam date", NO_TAKEAWAYS,
            published="2026-12-03", read_time=3),
    article(3, "arabic-sample", "الاسترجاع النشط", RTL, published="2026-11-30", language="ar"),
] + [article(10 + n, f"sample-article-{n}", f"Sample article number {n}", f"<p>Body of sample {n}.</p>",
             published="2026-10-%02d" % (1 + n % 28)) for n in range(57)]

class Handler(BaseHTTPRequestHandler):
    mode, hits = "ok", 0

    def log_message(self, *a):
        pass

    def send(self, code, body, headers=None):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        Handler.hits += 1
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if self.headers.get("Authorization") or self.headers.get("X-API-Key"):
            return self.send(400, {"error": "send the key as ?key= only"})
        if Handler.mode in ("401", "403", "500"):
            return self.send(int(Handler.mode), {"error": Handler.mode})
        if Handler.mode == "429" and Handler.hits == 1:
            return self.send(429, {"error": "slow down"}, {"Retry-After": "1"})
        if q.get("key", [""])[0] != KEY:
            return self.send(401, {"error": "wrong key", "hint": "use the publishable key"})
        items = [] if Handler.mode == "empty" else ARTICLES
        if u.path == "/v1/articles":
            limit = max(1, min(50, int(q.get("limit", ["20"])[0])))
            offset = int(q.get("offset", ["0"])[0])
            return self.send(200, {"articles": [a for a, _ in items[offset:offset + limit]],
                                   "total": len(items), "limit": limit, "offset": offset})
        if u.path.startswith("/v1/articles/"):
            want = unquote(u.path.rsplit("/", 1)[1])
            for a, full in items:
                if want in (a["slug"], a["id"]):
                    return self.send(200, {"article": full})     # the real API wraps the article like this
        return self.send(404, {"error": "not found"})

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    Handler.mode = sys.argv[2] if len(sys.argv) > 2 else "ok"
    print(f"Mock HeyCatch API on http://127.0.0.1:{port}/v1  (mode: {Handler.mode}, key: {KEY})")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
