# Lottery Live USA

Static website with live US lottery results, generated from the public
[TaiDe27/Lotto-Live-Data](https://github.com/TaiDe27/Lotto-Live-Data) repository (read-only — this
repo never writes to it). Companion site of the Lottery Live iOS app.

## What it generates

- Results page per game (latest numbers, jackpot, next-draw countdown, recent draws)
- Past 100 draws, drawing time (by time zone), prizes & odds, hot & cold statistics per game
- State pages, multi-state games, jackpot ranking, where to play, draw times
- Browser-side number checker and quick-pick generator (ports of the app's `NumberMatchingService`
  and `QuickPickGenerator`)
- "Buy online" links using the same state → courier routing as the app (`routedCourierPlatform`)
- `sitemap.xml`, `robots.txt`, canonical URLs, breadcrumb / FAQ structured data

## Local build

```
pip install -r requirements.txt
python3 build.py --data ../Lotto-Live-Data --out _preview --site-url http://localhost:8765
cd _preview && python3 -m http.server 8765
```

`--data` points at a Lotto-Live-Data checkout. `--site-url` controls canonical URLs and link
prefixes (a path such as `/lottery-live-usa` is supported for GitHub Pages project sites).

## Tests

```
python3 -m unittest discover -s tests
node --test tests/site_js.test.mjs
```

## Deployment

`.github/workflows/build.yml` clones Lotto-Live-Data, runs the tests, builds and deploys to GitHub
Pages on every push and every 30 minutes. Pages must be set to **Source: GitHub Actions**.

### Custom domain

Set the repository variable `SITE_URL` (Settings → Secrets and variables → Actions → Variables) to
e.g. `https://lotteryliveusa.com`. The build then writes a `CNAME` file automatically. Point the
domain's DNS at GitHub Pages (A records `185.199.108.153`, `185.199.109.153`, `185.199.110.153`,
`185.199.111.153`, or a `CNAME` for `www` → `taide27.github.io`) before setting the variable.

### Google Search Console

Set the repository variable `GOOGLE_SITE_VERIFICATION` to the `content` value of the
"HTML tag" verification method; the home page then carries the
`<meta name="google-site-verification">` tag. Keep the variable after verifying — Google rechecks it.

## Memberships backend

`backend/` is an AWS SAM app (HTTP API + one Lambda + DynamoDB, region ap-southeast-2):
email magic-link login (SES), membership status, PayPal subscriptions (activate / cancel / webhook) and the
wheel generator, which enforces the Free / Gold / Platinum feature split server side.

- Deploy: `backend/deploy.sh` (secrets in git-ignored `backend/.secrets.env`)
- PayPal: `backend/scripts/setup-paypal.sh sandbox` creates the product, 4 plans and the webhook
- Wheel tables: `python3 backend/scripts/build_wheels.py`
- The site reads the API URL from the `API_URL` env var (defaults to the deployed stack)

## Data notes

- `lotto/interpreter.py` mirrors the app's `RemoteGameConfigInterpreter.swift`; keep them in sync.
- `lotto/model.py` `MONEY_SCALE` corrects known upstream unit bugs on the website only — fix the
  scraper in Lotto-Live-Data and remove the entry.
- `data/states.json` is copied from the app's bundled `states.json` (state names).
