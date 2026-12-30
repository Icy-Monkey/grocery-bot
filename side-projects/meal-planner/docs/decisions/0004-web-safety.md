# 0004: Keeping a local web app safe

Date: 2026-12-20 · Status: accepted

A local app with no login is still reachable by every website you open in
your browser: a page can submit a form to `http://127.0.0.1:8770/...`, and
the browser will send it. So:

| Risk | Protection | Where |
|---|---|---|
| Another site submits a form (CSRF) | A random secret token in every form; POSTs without it are refused (403). Other sites can't read our pages, so they can't learn it. `Origin` and `Sec-Fetch-Site` are checked too | `web/app.py` `_from_this_app` |
| A site points its domain at 127.0.0.1 (DNS rebinding) | The `Host` header must be `127.0.0.1:port` or `localhost:port` | `App.handle` |
| A link changes data | Only POST changes data; GET never does | the route table |
| Reload resubmits a form | Post/Redirect/Get: success answers with 303 | each POST handler |
| A recipe name contains HTML | Everything shown goes through `html.escape` | `web/html.py` `e()` |
| Scripts | There are none, and the Content-Security-Policy forbids them | `SECURITY_HEADERS` |
| Huge or odd requests | 200 KB body limit, 50 fields, form encoding only, UTF-8 only, ids at most 9 digits | `web/server.py`, routes |
| Invisible control characters (NUL...) | Removed from everything typed: SQLite's `length()` stops at a NUL, so a name of "\x00" looked empty to the database and crashed the save | `services/planner.py` `_visible` |
| Numbers too big for SQLite | Form ids must be 1–9 plain digits; storage treats ids ≥ 2^63 as not found | `plan_meal`, `Storage.get_recipe` |
| Dates near year 1 or 9999 | Only 1900–2200 accepted ("previous week" of year 1 overflowed) | `parse_day` |
| Others on the network | Listens on 127.0.0.1 unless `--host` says otherwise (then it warns) | `__main__.py` |

The token is compared with `hmac.compare_digest`, which takes the same time
no matter how many characters match, so timing can't leak it.

**Threads:** each connection gets a thread (a browser's idle spare
connections never block the app), but a lock lets only one request at a time
use the database connection.

**Not done:** logins and HTTPS. They only matter if it's ever opened to other
devices; that would be its own decision.

**How these were found:** `tests/test_fuzz.py` sends thousands of random
requests (random pages, fields and junk values) and fails on any 500. Half of
its POSTs start from a valid form with one or two fields swapped for junk, so
they get past the first checks and reach the database ("structure-aware"
fuzzing). A one-off run of 150,000 such requests found nothing more.

