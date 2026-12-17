# AGENTS.md

- Build: `python3 build.py --data ../Lotto-Live-Data --out _preview --site-url http://localhost:8765`
- Tests: `python3 -m unittest discover -s tests`, `node --test tests/site_js.test.mjs` and `node --test tests/wheel_rules.test.mjs`
  (`node --test tests/` does not work — pass the file).
- Never modify the Lotto-Live-Data repo or the iOS app from here; this repo only reads the data.
- `lotto/interpreter.py` and `static/js/site.js` (match/quickPick) are ports of the iOS app's
  RemoteGameConfigInterpreter / NumberMatchingService / QuickPickGenerator — keep behavior identical.
- Never display `payoutNote` from config.json: it holds internal data-verification notes.
- Backend (AWS SAM, ap-southeast-2, stack `lottery-live-usa`): `backend/deploy.sh` (reads secrets from the
  git-ignored `backend/.secrets.env`). Test: `node --test backend/tests/wheel.test.js`.
- Abbreviated wheel tables (pools up to 20): `python3 backend/scripts/build_wheels.py [--only K,K]` (~95 min on 4 cores for
  everything: greedy + simulated annealing via cover_sa.c, needs a C compiler) regenerates `backend/src/api/wheels-data.json`;
  `--only` rebuilds just those line sizes (k 4-7 lotto incl. Pick 7, 8-10 Keno) and keeps every other table untouched.
  Every table is exhaustively verified before writing.
- Weak-guarantee tables (pools 25 up to a game's whole field): `backend/scripts/build_weak_wheels.py`, built by partition and
  proven by `weak_verify.c`. Runs in GitHub Actions (`weak-wheels.yml`, manual), one table per job; each finished table is
  committed to main and the Lambda code is updated with `.github/scripts/deploy-lambda-code.sh` (needs the
  AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY secrets). `git pull` before running `backend/deploy.sh`, or a stale local
  wheels-data.json would take those tables back out.
- Guarantee classes, wheel cost and the Budget Wheel Finder's option list live in `static/js/wheel-rules.js` (`STRONG`), shared by wheels.js and budget-finder.js: every "t if t" plus the listed prize-level tiers are recommended; the rest
  are in the "More guarantees" catalog with total cost and minimum prize ("$0" only when the game's prize table pays nothing).
- Shrinking existing tables (pools ≤ 20): `backend/scripts/improve_wheels.py`, run by the manual `improve-wheels.yml` workflow.
  "t if t" tables can come from the La Jolla Covering Repository (Daniel M. Gordon; Zenodo doi:10.5281/zenodo.19735294,
  CC BY 4.0 - attribution required); "t if m" tables get long annealing runs.
  A table is replaced only when verified and strictly smaller. `backend/wheels-provenance.json` lists the tables taken from
  La Jolla (credit them; the wheels page gets a credit line automatically when the first one is merged).
- PayPal plans + webhook: `backend/scripts/setup-paypal.sh sandbox|live` (prompts for credentials).
- Paid features are enforced only in `backend/src/api/wheel.js` (server side); the browser just shows lock labels.
- Paddle rejected the domain (lottery = gambling category); payments use PayPal subscriptions instead.
