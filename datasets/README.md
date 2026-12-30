# Dataset distribution and listings

Where the site's data and the product are published outside lotteryliveusa.com, and how each copy is kept current.
Started December 2026 to earn citations and links for the citable data pages
(`/pick-3-randomness-test/`, `/powerball-number-frequency/`, `/mega-millions-number-frequency/`, built by `lotto/flagship.py`).

## Kaggle and Hugging Face: weekly

| Dataset | Kaggle | Hugging Face |
|---|---|---|
| US Pick 3 drawings (1980–present, 79 games) | https://www.kaggle.com/datasets/lotteryliveusa/us-pick-3-lottery-drawings-1980-present | https://huggingface.co/datasets/lotteryliveusa/us-pick-3-draws |
| Powerball and Mega Millions (current rules) | https://www.kaggle.com/datasets/lotteryliveusa/powerball-and-mega-millions-winning-numbers | https://huggingface.co/datasets/lotteryliveusa/powerball-mega-millions-draws |

- First uploaded by hand on 2026-12-29 from the folders `datasets/package.py` builds (`us-pick-3-draws/`, `powerball-mega-millions-draws/`, each with a README and Kaggle metadata). Licence CC BY 4.0.
- **Updates:** `.github/workflows/publish-datasets.yml` runs every Monday (14:23 UTC, or by hand). It builds the site, then `tools/publish_datasets.py` compares the CSVs with Hugging Face's copy, skips datasets that did not change, and otherwise publishes the CSVs as a new Hugging Face commit and a new Kaggle version ("Drawings up to YYYY-MM-DD").
- Only the CSV files are replaced. The dataset cards on Hugging Face (YAML header, description) and Kaggle's description were written on the platforms and are never overwritten.
- Secrets: `KAGGLE_API_TOKEN` (Kaggle's new single-token format, read by kaggle CLI 2.x) and `HF_TOKEN` (write token).
- The data pages show "Also on Kaggle · Hugging Face" and list both copies as `sameAs` in their schema.org `Dataset` markup (`DATASET_COPIES` in `lotto/flagship.py`). Change both places if a dataset URL changes.

## Zenodo: not set up (optional)

Zenodo gives each version a permanent DOI for formal citation. If added, publish a snapshot quarterly or yearly, not weekly (every version is a new, undeletable DOI; researchers cite the concept DOI that always points to the latest). Needs a token with `deposit:write` and `deposit:actions` stored as `ZENODO_TOKEN`.

## data.world: closed

data.world's free community was shut down on 2026-07-13 after the ServiceNow acquisition; there is no public upload. Not used.

## AlternativeTo: product listing, update only when the product changes

Listing copy (submit at alternativeto.net, moderated):

- **Name:** Lottery Live USA · **Website:** https://lotteryliveusa.com/ · **Platforms:** Online, iPhone (https://apps.apple.com/us/app/lotto-results-and-scanner/id6827471850)
- **Pricing:** Freemium (results, checker and quick picks free; paid memberships for advanced wheels and filters; the iPhone app has ads with a paid remove-ads option)
- **Tags:** lottery, lottery-results, powerball, mega-millions, number-checker, ticket-scanner, statistics
- **One line:** Live US lottery results for every state, with a number checker, ticket scanner and drawing statistics.
- **Description:** Lottery Live USA shows the latest winning numbers for Powerball, Mega Millions and the games of every US state lottery, usually within minutes of each drawing. Check your numbers against past drawings, scan a paper ticket with the iPhone app, and see drawing times, prizes and odds for each game. Statistics pages show how often each number has been drawn, and the data pages publish full drawing histories as CSV, including a randomness test of 56,000+ Pick 3 drawings from 79 US games.
- **Features:** Free, No registration required (website). Do not tick "Ad-free" (the app shows ads) or "Dark mode".
- **Alternative to:** Lucky Picks, Lottery, and US lottery-results apps AlternativeTo suggests.

## Press outreach

`.github/workflows/press-alerts.yml` (`tools/jackpot_alerts.py`) opens an issue, which emails the owner, when a Powerball or Mega Millions jackpot reaches $500M or $1B, after a $300M+ jackpot is won, and on Dec 20 / Jan 2. Each alert fires once. The journalist contact list and pitch template are kept off this public repository on purpose.
