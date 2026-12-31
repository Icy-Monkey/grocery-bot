"""Turning service results into Discord message text. No math, no rules:
anything computed here was already computed by core/ or services/."""

from collections.abc import Mapping, Sequence
from datetime import datetime

from discord.utils import escape_markdown

from core.balances import PersonTotals, outstanding_cents, totals_for
from core.items import same_name
from core.models import Item, Person, SplitType
from core.money import format_cents
from core.reminders import DAYS, Reminder
from core.store import StoreLocation, StoreProduct, unit_price
from services.grocery import (
    BalanceReport,
    DueReminder,
    HistoryReport,
    JoinResult,
    LeaveResult,
    PaybackResult,
    SettleResult,
    StatsReport,
    ShoppingList,
    TripReport,
)
from services.cart import LINK_MINUTES, CartResult
from services.store import Estimate, FindResult

MAX_MESSAGE_LENGTH = 2000  # Discord's limit for one message


def fit_message(text: str) -> str:
    """Trim a message to Discord's length limit."""
    if len(text) <= MAX_MESSAGE_LENGTH:
        return text
    return text[: MAX_MESSAGE_LENGTH - 2] + " …"


def local_date(utc_text: str, style: str = "d") -> str:
    """A Discord timestamp: each reader sees the date in their own timezone.
    'd' is short (12/20/2026 in the US), 'D' is long (December 20, 2026)."""
    try:
        moment = datetime.fromisoformat(utc_text.replace("Z", "+00:00"))
    except ValueError:
        return utc_text[:10]
    return f"<t:{int(moment.timestamp())}:{style}>"


def name(person: Person) -> str:
    """A person's name, safe to put in a message (no accidental **bold** etc.)."""
    return escape_markdown(person.display_name)


def item_name(item: Item) -> str:
    return escape_markdown(item.name)


def names(people: Sequence[Person]) -> str:
    """'Sam', 'Sam and Alex', or 'Jackson, Sam and Alex'."""
    parts = [name(person) for person in people]
    if len(parts) <= 2:
        return " and ".join(parts)
    return f"{', '.join(parts[:-1])} and {parts[-1]}"


def describe_split(item: Item, people: Mapping[int, Person]) -> str:
    """'everyone', 'Jackson only', or 'Sam and Alex'."""
    sharing = [people[person_id] for person_id in item.split_among if person_id in people]
    covers_everyone = set(item.split_among) == set(people)
    if covers_everyone and (item.split_type is SplitType.EVERYONE or len(sharing) > 1):
        return "everyone"
    if len(sharing) == 1:
        return f"{name(sharing[0])} only"
    return names(sharing)


def price_text(item: Item, last_price: int | None = None) -> str:
    if item.price_cents is not None:
        return format_cents(item.price_cents)
    if last_price is not None:
        return f"no price yet (last time {format_cents(last_price)})"
    return "no price yet"


def item_line(item: Item, people: Mapping[int, Person], last_price: int | None = None) -> str:
    return (
        f"`#{item.id}` **{item_name(item)}** · {price_text(item, last_price)} · "
        f"{describe_split(item, people)}"
    )


# --- Replies for specific commands ---


def joined(result: JoinResult, pretend: bool = False) -> str:
    who = name(result.person)
    size = f"The group now has {result.group_size} {'person' if result.group_size == 1 else 'people'}."
    first = f"Added pretend roommate {who} (test mode)." if pretend else f"Welcome, {who}!"
    lines = [f"{first} {size}"]
    if result.added_to:
        item_names = ", ".join(f"**{item_name(item)}**" for item in result.added_to)
        example = result.added_to[0].name
        lines.append(
            f"{who} is now part of the split for: {item_names}. "
            f"To leave {who} out of one, use `/exclude {example} {result.person.display_name}`."
        )
    return "\n".join(lines)


def added(items: Sequence[Item], shopping: ShoppingList) -> str:
    split = describe_split(items[0], shopping.people)
    if len(items) == 1:
        item = items[0]
        price = f" ({format_cents(item.price_cents)})" if item.price_cents is not None else ""
        text = f"Added **{item_name(item)}**{price} `#{item.id}`, split among {split}."
        last = shopping.last_price(item)
        if item.price_cents is None and last is not None:
            text += f" Last time it was {format_cents(last)}: `/price {item.name} last` to reuse it."
    else:
        listed = ", ".join(f"**{item_name(item)}**" for item in items)
        text = f"Added {len(items)} items: {listed}. Each is split among {split}."
    return text + _already_listed(items, shopping)


def _already_listed(new_items: Sequence[Item], shopping: ShoppingList) -> str:
    """A heads-up when something added was already on the list (duplicates are allowed)."""
    new_ids = {item.id for item in new_items}
    notes = []
    for item in new_items:
        earlier = [other for other in same_name(shopping.items, item) if other.id not in new_ids]
        if earlier:
            listed = ", ".join(f"`#{other.id}` ({describe_split(other, shopping.people)})" for other in earlier)
            notes.append(f"**{item_name(item)}** {listed}")
    if not notes:
        return ""
    return (
        f"\nAlready on the list: {'; '.join(notes)}. That's fine for separate items; "
        "if it was a mistake, `/remove` the new one by its number."
    )


def shopping_list(shopping: ShoppingList, estimate: Estimate | None = None) -> str:
    if not shopping.items:
        return "The list is empty. Add something with `/add milk`."
    count = len(shopping.items)
    lines = [f"🛒 **Grocery list** ({count} item{'s' if count != 1 else ''})"]
    lines += [item_line(item, shopping.people, shopping.last_price(item)) for item in shopping.items]
    footer = f"Total so far: **{format_cents(shopping.total_cents)}**"
    missing = len(shopping.unpriced)
    if missing:
        footer += f" · {missing} item{'s' if missing != 1 else ''} still need{'s' if missing == 1 else ''} a price (`/price`)"
    lines.append(footer)
    if estimate is not None and estimate.found:
        lines.append(estimate_line(estimate))
    return "\n".join(lines)


def estimate_line(estimate: Estimate) -> str:
    """'💡 About $14.27 more at QFC - University Village for 4 unpriced items (store prices, best matches).'"""
    count = len(estimate.found)
    text = (f"💡 About **{format_cents(estimate.cents)}** more at {escape_markdown(estimate.store.short_name)} "
            f"for {count} unpriced item{'s' if count != 1 else ''} (store prices, best matches; `/find` to check)")
    if estimate.not_found:
        missing = ", ".join(escape_markdown(name) for name in estimate.not_found[:5])
        more = f" and {len(estimate.not_found) - 5} more" if len(estimate.not_found) > 5 else ""
        text += f". Not found: {missing}{more}"
    return text + "."


def _person(report_people: Mapping[int, Person], person_id: int) -> str:
    person = report_people.get(person_id)
    return name(person) if person else "someone who left"


def paid(report: TripReport) -> str:
    trip, people = report.trip, report.people
    payer = _person(people, trip.paid_by)
    count = len(trip.items)
    lines = [
        f"🧾 **{payer} paid {format_cents(trip.total_cents)}** for {count} "
        f"item{'s' if count != 1 else ''}. The list is now empty."
    ]
    if report.breakdown.debts:
        lines += [
            f"• {_person(people, debtor)} owes {payer} **{format_cents(cents)}**"
            for debtor, cents in report.breakdown.debts.items()
        ]
    else:
        lines.append(f"Nobody owes {payer} anything for this trip.")
    own_share = report.breakdown.shares.get(trip.paid_by, 0)
    if own_share:
        lines.append(f"{payer}'s own share was {format_cents(own_share)}.")
    lines.append("Details: `/trip` · Running totals: `/balance` · Mistake? `/undo-paid`")
    return "\n".join(lines)


def trip_details(report: TripReport) -> str:
    trip, people, breakdown = report.trip, report.people, report.breakdown
    payer = _person(people, trip.paid_by)
    lines = [
        f"🧾 **Last trip:** {payer} paid **{format_cents(trip.total_cents)}** "
        f"on {local_date(trip.created_at, 'D')}"
    ]
    for item in trip.items:
        shares = ", ".join(
            f"{_person(people, person_id)} {format_cents(cents)}"
            for person_id, cents in breakdown.item_shares[item.id].items()
        )
        lines.append(f"`#{item.id}` **{item_name(item)}** · {format_cents(item.price_cents)} · {shares}")
    totals = " · ".join(
        f"{_person(people, person_id)} {format_cents(cents)}" for person_id, cents in breakdown.shares.items()
    )
    lines.append(f"**Each person's share:** {totals}")
    if breakdown.debts:
        owed = " · ".join(
            f"{_person(people, debtor)} {format_cents(cents)}" for debtor, cents in breakdown.debts.items()
        )
        lines.append(f"**Owed to {payer}:** {owed}")
    return "\n".join(lines)


def undone(report: TripReport) -> str:
    payer = _person(report.people, report.trip.paid_by)
    count = len(report.trip.items)
    return (
        f"↩️ Undid {payer}'s {format_cents(report.trip.total_cents)} payment. "
        f"{count} item{'s are' if count != 1 else ' is'} back on the list and its debts are gone."
    )


def balances(report: BalanceReport, viewer: Person | None = None) -> str:
    if not report.balances:
        return "✅ Everyone's square. Nobody owes anything."
    lines = ["💰 **Who owes whom**"]
    lines += [
        f"• {_person(report.people, balance.debtor_id)} owes "
        f"{_person(report.people, balance.creditor_id)} **{format_cents(balance.amount_cents)}**"
        for balance in report.balances
    ]
    if viewer is not None:
        lines.append(_your_totals(totals_for(report.balances, viewer.id)))
    lines.append("After paying someone back, run `/settle` with their name.")
    return "\n".join(lines)


def _your_totals(totals: PersonTotals) -> str:
    parts = []
    if totals.owes_cents:
        parts.append(f"you owe **{format_cents(totals.owes_cents)}**")
    if totals.owed_cents:
        parts.append(f"you're owed **{format_cents(totals.owed_cents)}**")
    return "**You:** " + (" and ".join(parts) if parts else "you're square") + "."


def settled(result: SettleResult, actor: Person) -> str:
    other = name(result.other)
    balance = result.balance
    if balance is None:
        return f"✅ You and {other} were even, so I marked your old debts as settled."
    amount = format_cents(balance.amount_cents)
    if balance.debtor_id == actor.id:
        return f"✅ Settled up: {name(actor)} paid {other} back {amount}."
    return f"✅ Settled up: {other} paid {name(actor)} back {amount}."


QUICK_START = (
    "**Quick start:** 1) everyone runs `/join` · 2) `/add milk` (prices optional) · "
    "3) whoever shops runs `/paid` · 4) `/balance` shows who owes whom, `/settle` clears it"
)


def exported(trip_count: int) -> str:
    trips = "your 1 trip" if trip_count == 1 else f"all {trip_count} trips"
    return f"Here are {trips}, one row per person per item."


def help_text(commands: Sequence[tuple[str, str]]) -> str:
    """The /help message, from (name, description) pairs of every registered command."""
    lines = ["🛒 **Grocery Bot**", QUICK_START, ""]
    lines += [f"`/{command}` · {description}" for command, description in commands]
    lines.append("")
    lines.append(
        "Tips: name several items with commas (`/add milk, eggs`). "
        "In `split`, use `me`, `everyone`, or names (`split:Sam, Alex`)."
    )
    lines.append("Or just @ me and say it in your own words: `@Grocery Bot add milk for 4.99, split evenly`.")
    return "\n".join(lines)


def history(report: HistoryReport) -> str:
    lines = ["📜 **Recent trips** (newest first)"]
    for trip in report.trips:
        count = len(trip.items)
        if not trip.debts:
            status = "nobody owed anything"
        elif (unpaid := outstanding_cents(trip.debts)) == 0:
            status = "all paid back ✅"
        else:
            status = f"{format_cents(unpaid)} still owed"
        lines.append(
            f"{local_date(trip.created_at)} · {_person(report.people, trip.paid_by)} paid "
            f"**{format_cents(trip.total_cents)}** · {count} item{'s' if count != 1 else ''} · {status}"
        )
    lines.append("The latest trip in detail: `/trip`")
    return "\n".join(lines)


def left(result: LeaveResult) -> str:
    who = name(result.person)
    text = f"👋 {who} left the group. Past trips still show their name."
    if result.removed_from:
        item_names = ", ".join(f"**{item_name(item)}**" for item in result.removed_from)
        text += f" They're no longer part of the split for: {item_names}."
    return text + " They can come back any time with `/join`."


def paid_back(result: PaybackResult, actor: Person) -> str:
    text = f"💸 {name(actor)} paid {name(result.other)} back {format_cents(result.amount_cents)}."
    if result.remaining is None:
        return text + " You're all square now ✅"
    return text + f" Still owed: **{format_cents(result.remaining.amount_cents)}**."


def repeated(items: Sequence[Item], shopping: ShoppingList) -> str:
    listed = ", ".join(f"**{item_name(item)}**" for item in items)
    return (
        f"🔁 Put {len(items)} item{'s' if len(items) != 1 else ''} from the last trip back on the list: "
        f"{listed}. Prices are empty; `/price <item> last` reuses last time's price."
    ) + _already_listed(items, shopping)


def stats(report: StatsReport) -> str:
    period = f"since {report.since:%B} {report.since.day}" if report.since else "all time"
    figures = report.stats
    if figures.trip_count == 0:
        return f"📊 No trips since {report.since:%B} {report.since.day}." if report.since else "📊 No trips yet."

    def by_person(amounts: Mapping[int, int]) -> str:
        return " · ".join(f"{_person(report.people, person)} {format_cents(cents)}" for person, cents in amounts.items())

    lines = [
        f"📊 **Spending {period}:** {format_cents(figures.total_cents)} over "
        f"{figures.trip_count} trip{'s' if figures.trip_count != 1 else ''}",
        f"**Paid at the store:** {by_person(figures.paid_by)}",
        f"**Each person's share:** {by_person(figures.shares)}",
        "**Top items:** " + " · ".join(f"{escape_markdown(n)} {format_cents(c)}" for n, c in figures.top_items),
    ]
    return "\n".join(lines)


# --- Weekly reminders ---


def hour_text(hour: int) -> str:
    """18 -> '6pm', 0 -> '12am'."""
    suffix = "am" if hour < 12 else "pm"
    return f"{hour % 12 or 12}{suffix}"


def reminder_schedule(reminder: Reminder) -> str:
    day = DAYS[reminder.schedule.weekday].capitalize()
    return f"every **{day} at {hour_text(reminder.schedule.hour)}** ({reminder.schedule.timezone}) in <#{reminder.channel_id}>"


def reminder_on(reminder: Reminder) -> str:
    return (
        f"🔔 Weekly check-in is on: {reminder_schedule(reminder)}. "
        "I'll post the shopping list and who owes whom. Turn it off with `/reminders off`."
    )


def reminder_status(reminder: Reminder | None) -> str:
    if reminder is None:
        return "🔕 Weekly check-ins are off. Turn them on with `/reminders on`."
    return f"🔔 Weekly check-in: {reminder_schedule(reminder)}. Change it with `/reminders on`, or `/reminders off`."


def reminder_off() -> str:
    return "🔕 Weekly check-ins are off. Turn them back on any time with `/reminders on`."


def weekly_reminder(due: DueReminder) -> str:
    parts = ["🗓️ **Weekly grocery check-in**"]
    if due.shopping.items:
        parts.append(shopping_list(due.shopping))
    else:
        parts.append("The list is empty. Add what you need with `/add`.")
    if due.balances.balances:
        parts.append(balances(due.balances))
    return "\n\n".join(parts)


# --- The group's store (/store, /find) ---


def store_line(store: StoreLocation) -> str:
    return f"**{escape_markdown(store.short_name)}** ({escape_markdown(store.address)})"


def store_chosen(store: StoreLocation, nearby: Sequence[StoreLocation], zip_code: str) -> str:
    lines = [f"🏪 Your store is now {store_line(store)}. Try `/find eggs`."]
    others = [(number, other) for number, other in enumerate(nearby, start=1) if other != store]
    if others:
        lines.append("\nOther stores nearby:")
        lines += [f"{number}. {store_line(other)}" for number, other in others]
        lines.append(f"Switch with `/store zip:{zip_code} number:2` (or another number).")
    return "\n".join(lines)


def store_status(store: StoreLocation | None) -> str:
    if store is None:
        return "No store picked yet. Pick one with `/store zip:98105 chain:QFC` (your zip code, and Fred Meyer or QFC)."
    return f"🏪 Your store is {store_line(store)}. Change it with `/store zip:<your zip>`."


def unit_price_text(product: StoreProduct) -> str | None:
    """Like a shelf tag: '7.8¢/fl oz', '$5.49/lb', '$0.67 each'. None if the size is unclear."""
    unit = unit_price(product)
    if unit is None:
        return None
    cents, kind = unit
    if kind == "volume":
        return f"{float(cents):.1f}¢/fl oz"
    per = cents * 16 if kind == "weight" else cents  # per lb, or per item
    text = format_cents(round(per))
    return f"{text}/lb" if kind == "weight" else f"{text} each"


def product_line(product: StoreProduct, show_unit_price: bool = False) -> str:
    """'**QFC 1% Lowfat Milk Half Gallon** (1/2 gal): $2.89 · Aisle 100'"""
    text = f"**{escape_markdown(product.description)}**"
    if product.size:
        text += f" ({escape_markdown(product.size)})"
    best = product.best_price_cents
    if best is None:
        price = "price not listed"
    elif best != product.price_cents and product.price_cents is not None:
        price = f"**{format_cents(best)}** on sale (usually {format_cents(product.price_cents)})"
    else:
        price = f"**{format_cents(best)}**"
    details = [price]
    per_unit = unit_price_text(product) if show_unit_price else None
    if per_unit:
        details.append(per_unit)
    if product.aisle:
        details.append(escape_markdown(product.aisle))
    if product.out_of_stock:
        details.append("⚠️ out of stock")
    elif (product.stock or "").upper() == "LOW":
        details.append("only a few left")
    return f"{text}: " + " · ".join(details)


def found(result: FindResult) -> str:
    where = escape_markdown(result.store.short_name)
    query = escape_markdown(result.query)
    if not result.products:
        return f"I couldn't find **{query}** at {where}. Try other words, like a brand or a simpler name."
    heading = "cheapest first, by price per amount" if result.cheapest else None
    if result.on_sale and result.products:
        sales = sum(1 for product in result.products if product.best_price_cents != product.price_cents)
        heading = "on sale now" if sales else "nothing on sale right now"
    lines = [f"🔎 **{query}** at {where}" + (f" ({heading}):" if heading else ":")]
    lines += [f"{number}. {product_line(product, show_unit_price=result.cheapest)}"
              for number, product in enumerate(result.products, start=1)]
    return "\n".join(lines)


def price_hints(results: Sequence[FindResult]) -> str:
    """A nudge for items without a price: what the group's store charges for the best match."""
    hits = [result for result in results if result.products]
    if not hits:
        return ""
    where = escape_markdown(hits[0].store.short_name)
    at = f"Cheapest at {where}" if hits[0].cheapest else f"At {where}"

    def line(hit: FindResult) -> str:
        return product_line(hit.products[0], show_unit_price=hit.cheapest)

    if len(hits) == 1:
        return f"💡 {at}: {line(hits[0])}"
    lines = [f"💡 {at}:"]
    lines += [f"• {escape_markdown(hit.query)}: {line(hit)}" for hit in hits]
    return "\n".join(lines)


def compared(results: Sequence[FindResult]) -> str:
    """'almond milk or oat milk': the cheapest of each, by price per amount, and which wins."""
    where = escape_markdown(results[0].store.short_name)
    lines = [f"⚖️ At {where}, cheapest of each by price per amount:"]
    priced = []
    for result in results:
        name = escape_markdown(result.query)
        if not result.products:
            lines.append(f"• {name}: not found")
            continue
        best = result.products[0]
        lines.append(f"• {name}: {product_line(best, show_unit_price=True)}")
        unit = unit_price(best)
        if unit:
            priced.append((unit, name))
    kinds = {unit[1] for unit, _ in priced}
    if len(priced) == len(results) and len(kinds) == 1:
        ranked = sorted(priced, key=lambda pair: pair[0][0])  # two, three... any number
        if ranked[0][0][0] == ranked[-1][0][0]:
            lines.append("They cost the same per amount.")
        elif len(ranked) > 2:
            lines.append(f"**{ranked[0][1]}** is the cheapest per amount.")
        else:
            lines.append(f"**{ranked[0][1]}** is cheaper per amount.")
    elif len(priced) == len(results):
        lines.append("They're sold in different ways (by weight vs. by volume), so I can't compare them directly.")
    return "\n".join(lines)


# --- A shopper's Kroger cart ---

MAX_CART_LINES = 15  # lines shown in /cart's reply; the rest are counted


def kroger_link(url: str) -> str:
    return (
        "🔗 **Link your Kroger account** (only you can see this message)\n"
        f"1. [Log in to Kroger]({url}) and allow Grocery Bot. It can only add to your cart: "
        "it can't order, pay, or see your card.\n"
        "2. Your browser then opens a page that won't load (`localhost:8000`). That's expected! "
        "Copy the whole address from the address bar.\n"
        "3. Run `/kroger finish` and paste it in.\n"
        f"The link works once, for {LINK_MINUTES} minutes."
    )


def kroger_linked() -> str:
    return "✅ Your Kroger account is linked. Run `/cart` to put the list in your Kroger cart."


def kroger_unlinked(was_linked: bool) -> str:
    if not was_linked:
        return "Your Kroger account wasn't linked, so there was nothing to remove."
    return "Done: I forgot your Kroger login. (You can also remove Grocery Bot in your Kroger account settings.)"


def cart_filled(result: CartResult) -> str:
    """What /cart put in the shopper's Kroger cart, what it couldn't, and what to do next."""
    where = escape_markdown(result.store.short_name)
    count = len(result.lines)
    lines = []
    if count:
        lines.append(f"🛒 Put {count} item{'s' if count != 1 else ''} in your Kroger cart for {where} "
                     f"(about **{format_cents(result.total_cents)}**):")
        for line in result.lines[:MAX_CART_LINES]:
            amount = f"{line.quantity} × " if line.quantity > 1 else ""
            price = f": {format_cents(line.price_cents)}" if line.price_cents is not None else ""
            lines.append(f"• {item_name(line.item)} → {amount}{escape_markdown(line.product.description)}{price}")
        if count > MAX_CART_LINES:
            lines.append(f"…and {count - MAX_CART_LINES} more.")
    else:
        lines.append(f"🛒 I couldn't find anything on the list at {where}, so your cart is unchanged.")
    if result.not_found:
        missing = ", ".join(f"**{item_name(item)}**" for item in result.not_found)
        lines.append(f"Not found at {where} (add these yourself in the app, or rename them): {missing}")
    if result.skipped:
        lines.append(f"The list is long, so I left out the last {len(result.skipped)}. Run `/cart` again after this trip.")
    if result.priced:
        lines.append(f"💲 Gave {len(result.priced)} item{'s' if len(result.priced) != 1 else ''} the store price. "
                     "If anything rings up differently, fix it with `/price` before `/paid`.")
    if count:
        lines.append("Next: check the cart and pay in the Kroger app (the bot never pays), then run `/paid` "
                     "so everyone knows what they owe you.")
    return "\n".join(lines)
