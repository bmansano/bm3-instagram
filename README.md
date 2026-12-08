# bm3-instagram

Posts the new stories and videos of [bm3racing.com](https://bm3racing.com) on Instagram, and the Formula 1 session results as Stories.

Every 5 minutes, GitHub Actions asks the site what is missing, draws the images with Pillow and sends them back to the site,
which posts them. The site keeps the queue and makes sure nothing is posted twice.

- Secret `BM3_WRITER_TOKEN`: the site's writer key (Settings > Secrets and variables > Actions).
- Pause: the site's `ig:pause` switch, or disable the workflow here.
- The scripts are copied from the site's repository (`tools/sync_runner.py`); change them there.

Fonts: Reddit Sans (SIL Open Font License, `fonts/OFL-RedditSans.txt`).
