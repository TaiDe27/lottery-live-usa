# US Pick 3 Lottery Drawings (1980–present), 79 games

Every Pick 3-style drawing (Pick 3, Cash 3, Daily 3, Play 3, DC 3, Pega 3, Numbers) we hold for 79 games run by 40 US lotteries, with a per-game randomness test. New York's Numbers goes back to September 1980 and Texas Pick 3 to 1993; most other games start in 2026 and grow with every drawing.

The findings, method and charts are on the source page: **Are Pick 3 drawings random?** https://lotteryliveusa.com/pick-3-randomness-test/

## Files

**pick-3-draws.csv**: one row per drawing.

| Column | Meaning |
|---|---|
| game | Game and session, e.g. "Texas Pick 3 Day" |
| state | Lottery that runs it |
| draw_date | Local drawing date (YYYY-MM-DD) |
| draw_time | Local drawing time (HH:MM, scheduled) |
| digit_1, digit_2, digit_3 | The three main digits in drawn order (add-on digits such as Fireball are not included) |

**pick-3-randomness-by-game.csv**: one row per game: drawings, first and latest drawing, chi-square statistic of the 30 digit-by-position counts (27 degrees of freedom), p-value, and triples drawn vs expected.

## Sources

New York's Numbers from New York State's open data (data.ny.gov); Texas Pick 3 from the Texas Lottery's published CSV files; every other game from its lottery's own website, with a few recent drawings from lotteryusa.com and lottery.net where an official page was unavailable. Drawings of the same game found in more than one file are counted once. Unofficial: confirm winning numbers with the official lottery before relying on them.

## Updates

Rebuilt from https://lotteryliveusa.com as new drawings arrive. Each version's data date and data version are shown on the source page.

## License and citation

CC BY 4.0. Please cite: *Lottery Live USA, "US Pick 3 Lottery Drawings", https://lotteryliveusa.com/pick-3-randomness-test/* (add the data date of the version you used).
