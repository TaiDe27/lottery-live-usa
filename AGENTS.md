# AGENTS.md

- Build: `python3 build.py --data ../Lotto-Live-Data --out _preview --site-url http://localhost:8765`
- Tests: `python3 -m unittest discover -s tests` and `node --test tests/site_js.test.mjs`
  (`node --test tests/` does not work — pass the file).
- Never modify the Lotto-Live-Data repo or the iOS app from here; this repo only reads the data.
- `lotto/interpreter.py` and `static/js/site.js` (match/quickPick) are ports of the iOS app's
  RemoteGameConfigInterpreter / NumberMatchingService / QuickPickGenerator — keep behavior identical.
- Never display `payoutNote` from config.json: it holds internal data-verification notes.
- Backend (AWS SAM, ap-southeast-2, stack `lottery-live-usa`): `backend/deploy.sh` (reads secrets from the
  git-ignored `backend/.secrets.env`). Test: `node --test backend/tests/wheel.test.js`.
- Abbreviated wheel tables: `python3 backend/scripts/build_wheels.py` (~95 min on 4 cores: greedy + simulated annealing via cover_sa.c, needs a C compiler) regenerates
  `backend/src/api/wheels-data.json`; every table is exhaustively verified before writing.
- PayPal plans + webhook: `backend/scripts/setup-paypal.sh sandbox|live` (prompts for credentials).
- Paid features are enforced only in `backend/src/api/wheel.js` (server side); the browser just shows lock labels.
- Paddle rejected the domain (lottery = gambling category); payments use PayPal subscriptions instead.
