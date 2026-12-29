# Powerball and Mega Millions Winning Numbers (current rules)

Every Powerball drawing since the current format began on October 7, 2015 (5 white balls from 1–69, Powerball 1–26) and every Mega Millions drawing since its current format began on April 8, 2025 (5 white balls from 1–70, Mega Ball 1–24), with number-frequency tables. Every scheduled drawing date in those ranges is checked against the drawing schedule; none is missing.

Findings, frequency tables and randomness tests on the source pages:

- https://lotteryliveusa.com/powerball-number-frequency/
- https://lotteryliveusa.com/mega-millions-number-frequency/

## Files

| File | Contents |
|---|---|
| powerball-number-frequency-draws.csv | draw_date, white_1…white_5 (sorted), powerball |
| powerball-number-frequency.csv | ball (white / Powerball), number, times_drawn, expected, last_drawn, draws_since |
| mega-millions-number-frequency-draws.csv | draw_date, white_1…white_5 (sorted), mega_ball |
| mega-millions-number-frequency.csv | ball (white / Mega Ball), number, times_drawn, expected, last_drawn, draws_since |

Dates are drawing dates (YYYY-MM-DD). Drawings before each format change are left out because their number ranges differ.

## Sources

New York State's open data on data.ny.gov (the official results it republishes for both games), with the latest drawings from powerball.com and megamillions.com. Unofficial: confirm winning numbers with the official lottery before relying on them.

## Updates

Rebuilt from https://lotteryliveusa.com as new drawings arrive.

## License and citation

CC BY 4.0. Please cite: *Lottery Live USA, "Powerball number frequency since October 7, 2015" / "Mega Millions number frequency since April 8, 2025"*, with the page address above and the data date of the version you used.
