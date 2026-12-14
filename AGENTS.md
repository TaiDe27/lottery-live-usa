# AGENTS.md

- Build: `python3 build.py --data ../Lotto-Live-Data --out _preview --site-url http://localhost:8765`
- Tests: `python3 -m unittest discover -s tests` and `node --test tests/site_js.test.mjs`
  (`node --test tests/` does not work — pass the file).
- Never modify the Lotto-Live-Data repo or the iOS app from here; this repo only reads the data.
- `lotto/interpreter.py` and `static/js/site.js` (match/quickPick) are ports of the iOS app's
  RemoteGameConfigInterpreter / NumberMatchingService / QuickPickGenerator — keep behavior identical.
- Never display `payoutNote` from config.json: it holds internal data-verification notes.
