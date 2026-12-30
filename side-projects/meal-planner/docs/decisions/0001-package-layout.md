# 0001: Everything in one `mealplan/` package

Date: 2026-12-20 · Status: accepted

**Context:** grocery-bot puts its layers at the top level (`core/`,
`storage/`...). This app might one day import grocery-bot (roadmap task 10),
and two top-level `core` packages on the same `sys.path` would clash: Python
would load whichever it finds first.

**Decision:** the same layers, inside one package: `mealplan.core`,
`mealplan.storage`, `mealplan.services`, `mealplan.web`. Imports are always
absolute (`from mealplan.core.units import ...`).

**Trade-off:** slightly longer imports, in exchange for never clashing.
