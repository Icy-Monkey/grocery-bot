"""Services layer: one method per use case (join, add items, pay, settle...).

Calls core/ for rules and money math and storage/ for saving and loading.
Never Discord, never SQL. Any chat adapter (bot/ today) calls these methods.
See docs/decisions/0006-services-layer.md.
"""
