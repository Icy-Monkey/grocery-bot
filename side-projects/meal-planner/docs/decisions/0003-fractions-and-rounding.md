# 0003: Exact fractions, and rounding up only for shopping

Date: 2026-12-20 · Status: accepted

**Decision:** amounts are `fractions.Fraction` everywhere. Unit sizes use
their exact legal definitions (1 US fl oz = 29.5735295625 ml, 1 lb =
453.59237 g), also as Fractions, so 3 tsp is exactly 1 tbsp.

**Showing amounts:** kitchen fractions (halves, thirds, quarters, sixths,
eighths) as fractions; metric units as decimals ("1.5 kg"); anything else
as a decimal with up to two places.

**Shopping list rounding:** always **up**, to something you can buy or
measure: whole items and count units (eggs, cans) to whole numbers; g/ml to
whole numbers; kg/l to two decimals; US units to the nearest quarter unless
already a kitchen fraction. Recipe pages are never rounded.

**Why up:** running out halfway through cooking is worse than a little left
over. Same reasoning as using a range's upper bound ("2-3 cloves" → 3).
