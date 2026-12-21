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
| Others on the network | Listens on 127.0.0.1 unless `--host` says otherwise (then it warns) | `__main__.py` |

The token is compared with `hmac.compare_digest`, which takes the same time
no matter how many characters match, so timing can't leak it.

**Threads:** each connection gets a thread (a browser's idle spare
connections never block the app), but a lock lets only one request at a time
use the database connection.

**Not done:** logins and HTTPS. They only matter if it's ever opened to other
devices; that would be its own decision.
