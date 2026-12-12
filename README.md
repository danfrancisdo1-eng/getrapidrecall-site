# getrapidrecall.com

Website for RapidRecall AI, the AI study coach for iPhone.

- `src/` page content, styles, and assets
- `build.py` builds the site into `dist/` (`python3 build.py`). `dist/` is not committed.
- `.github/workflows/deploy.yml` runs the build and publishes `dist/` to GitHub Pages on every push
  to `main`, and every few minutes so new blog articles appear by themselves
- Launch mode is on: `APP_STORE_ID` in `build.py` turns on the App Store badge, the Smart App Banner,
  the launch announcement and the download section (the app went live Nov 26, 2026; the beta is closed)
- `src/assets/app-store-qr.svg` is a QR code for https://apps.apple.com/app/id6822512202

## Blog

`/blog` lists every article (newest first); `/blog/{slug}` shows one. Articles are written and
published in HeyCatch and read from its API each time the site is built (`blog.py`, following
https://heycatch.ai/blog-agents.md). They are never saved in this repository, and there is no
admin screen here.

- The key is the publishable `hck_lv_...` key, stored as the repository secret `HEYCATCH_API_KEY`
  (Settings > Secrets and variables > Actions).
- No secret: the site is published without articles and without the "Blog" link.
- HeyCatch unreachable or the key rejected: nothing is published, so the live site stays as it is.
  Scheduled runs only leave a warning; a push or manual run fails with the reason.
- New or edited articles show up within about 10 to 20 minutes (GitHub's scheduler can run late).
  To publish right away: Actions > Publish site > Run workflow.
- Article HTML is sanitised before it goes on a page (`blog.py`): scripts, styles, iframes, images,
  event handlers and `javascript:` links are removed.

Try it without a key:

    python3 tests/mock_heycatch.py 8765 &
    HEYCATCH_API_BASE=http://127.0.0.1:8765/v1 HEYCATCH_API_KEY=hck_lv_test python3 build.py
    python3 -m unittest discover tests

## One-time setup (GitHub settings)

1. Settings > Pages > Build and deployment > Source: **GitHub Actions**
2. Settings > Secrets and variables > Actions > New repository secret: `HEYCATCH_API_KEY`

`docs/` is the last hand-built copy of the site from before the blog. GitHub Pages serves it until
step 1 is done; delete the folder after that.
