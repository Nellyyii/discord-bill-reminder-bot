import calendar
import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import discord
import gspread
from gspread.utils import rowcol_to_a1

HERE = Path(__file__).parent
MY_TIMEZONE = ZoneInfo("America/Los_Angeles")

# On GitHub, secrets arrive as environment variables. On your Mac, read the files.
TOKEN = os.environ.get("DISCORD_TOKEN") or (HERE / "token.txt").read_text().strip()

# Your own Discord user ID and Google Sheet ID, set as environment variables (see README)
MY_ID = int(os.environ["DISCORD_USER_ID"])
SHEET_ID = os.environ["SHEET_ID"]

# Settings that GitHub passes in. Running "python3 bot.py" on your Mac uses the defaults.
SEND_REMINDERS = os.environ.get("SEND_REMINDERS", "1") == "1"  # "0" = only check for "paid" replies
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"  # "1" = show what would happen, change nothing

# When you reply "paid <bill>" with no amount, use this instead of the Amount column.
PAID_DEFAULTS = {"Example Car Loan": 200}

FIRST_PAYCHECK_COLUMN = 6  # column F
DAYS_TO_LOOK_BACK = 14  # ignore "paid" messages older than this
GRACE_DAYS = 5  # a payday this many days after a due date still counts for that bill
MONTHS_TO_LOOK_BACK = 3  # how many earlier months to check for a late payment

# ---------- Reading the sheet ----------


def open_sheet():
    google_creds = os.environ.get("GOOGLE_CREDENTIALS")
    if google_creds:
        gc = gspread.service_account_from_dict(json.loads(google_creds))
    else:
        gc = gspread.service_account(filename=HERE / "credentials.json")
    return gc.open_by_key(SHEET_ID)


def bill_rows(values):
    """Find the Monthly Bills list in a tab's values.

    Returns a list of (row_number, name, due_day, amount_text), reading down to the first blank row.
    """
    rows = []
    col = None
    amount_col = None
    for row_number, row in enumerate(values, start=1):
        if col is None:
            headers = [cell.strip() for cell in row]
            if "Monthly Bills" in headers:
                col = headers.index("Monthly Bills")
                if "Amount" in headers:
                    amount_col = headers.index("Amount")
            continue
        name = row[col].strip()
        if name == "":
            break
        day_text = row[col + 1].strip()
        if day_text.isdigit():
            amount_text = row[amount_col] if amount_col is not None else None
            rows.append((row_number, name, int(day_text), amount_text))
    return rows


def load_bills(year):
    sheet = open_sheet()
    note = None
    try:
        tab = sheet.worksheet("Budget " + str(year))
    except gspread.WorksheetNotFound:
        tab = sheet.worksheet("Budget " + str(year - 1))
        note = "Heads up: no Budget " + str(year) + " tab yet, so I used Budget " + str(year - 1) + "."

    bills = {}
    for _, name, day, amount_text in bill_rows(tab.get_all_values()):
        amount = None  # stays None when the tab has no Amount column
        if amount_text is not None:
            amount = parse_money(amount_text)
            if amount is None:
                amount = "check"  # Amount column exists, but this bill's cell is blank
        bills[name] = (day, amount)
    return bills, note


def parse_money(text):
    """Turn sheet text like '$ 1,234.56' into the number 1234.56, or None if blank."""
    cleaned = text.replace("$", "").replace(",", "").strip()
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    try:
        return float(cleaned)
    except ValueError:
        return None


def to_date(cell):
    """Turn a payday header into a date. Sheets sends dates as day counts since Dec 30, 1899."""
    if isinstance(cell, (int, float)):
        return date(1899, 12, 30) + timedelta(days=int(cell))
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(str(cell).strip(), fmt).date()
        except ValueError:
            pass
    return None


def paydays(tab):
    """List of (date, column_number) for every payday header in row 1."""
    header = tab.row_values(1, value_render_option="UNFORMATTED_VALUE")
    result = []
    for column_number in range(FIRST_PAYCHECK_COLUMN, len(header) + 1):
        day = to_date(header[column_number - 1])
        if day:
            result.append((day, column_number))
    return result


def get_previous_due_date(due_date, due_day):
    """The date this bill was due one month earlier."""
    first_of_month = due_date.replace(day=1)
    end_of_last_month = first_of_month - timedelta(days=1)
    return end_of_last_month.replace(day=min(due_day, end_of_last_month.day))


def get_reminded_due_date(paid_on, due_day):
    """The due date a reply is about: the most recent one, up to the day after the reply."""
    latest_date = paid_on + timedelta(days=1)
    days_in_month = calendar.monthrange(latest_date.year, latest_date.month)[1]
    due_date = latest_date.replace(day=min(due_day, days_in_month))
    if due_date > latest_date:
        due_date = get_previous_due_date(due_date, due_day)
    return due_date


def get_total_paid(sheet, bill_name, due_day, due_date, amount):
    """Add up what was paid toward one due date. Payments cover the oldest unpaid month first."""
    grace = timedelta(days=GRACE_DAYS)

    # Collect this bill's payments, and its amount in each year's tab
    payments = []
    amounts = {}
    for year in (due_date.year - 1, due_date.year, due_date.year + 1):
        budget_tab = read_tab(sheet, year)
        if budget_tab is None:
            continue
        _, values, _, payday_columns = budget_tab
        for row_number, name, _, amount_text in bill_rows(values):
            if name == bill_name:
                amounts[year] = parse_money(amount_text or "")
                for payday, column_number in payday_columns:
                    payment = parse_money(values[row_number - 1][column_number - 1])
                    if payment is not None and payday <= due_date + grace:
                        payments.append((payday, payment))
    payments.sort()

    # List the due dates to fill, oldest first. Skip years that don't have this bill.
    due_dates = [due_date]
    for _ in range(MONTHS_TO_LOOK_BACK):
        earlier_date = get_previous_due_date(due_dates[0], due_day)
        if earlier_date.year not in amounts:
            break
        due_dates.insert(0, earlier_date)

    # Put each payment toward the oldest month that still needs money
    paid = {day: 0 for day in due_dates}
    for payday, payment in payments:
        for day in due_dates:
            if payday <= get_previous_due_date(day, due_day) + grace:
                break  # too early to be for this month
            needed = amounts.get(day.year)
            if needed is None:
                needed = amount
            if day == due_date:
                used = payment  # the month we're asking about gets whatever is left
            elif needed is None or needed == "check":
                used = payment if paid[day] == 0 else 0  # no amount listed, so one payment covers it
            else:
                used = min(payment, needed - paid[day])
            paid[day] = round(paid[day] + used, 2)
            payment = round(payment - used, 2)
            if payment <= 0:
                break
    return paid[due_date]


# ---------- Reminders ----------


def describe(name, amount):
    if amount is None:
        return name
    if amount == "check":
        return name + " (check statement)"
    return f"{name} (${amount:,.2f})"


def is_paid(total_paid, amount):
    """True if enough has been paid. With no amount in the sheet, any payment counts."""
    if total_paid == 0:
        return False
    if amount is None or amount == "check":
        return True
    return total_paid >= amount


def get_bill_message(sheet, bill_name, due_day, amount, due_date, when):
    """One line of the reminder: either already paid, or due today or tomorrow."""
    total_paid = get_total_paid(sheet, bill_name, due_day, due_date, amount)
    if is_paid(total_paid, amount):
        return f"Already paid: {bill_name} (${total_paid:,.2f})"
    return describe(bill_name, amount) + " is due " + when


def get_reminders():
    today = datetime.now(MY_TIMEZONE).date()
    tomorrow = today + timedelta(days=1)
    last_day = calendar.monthrange(today.year, today.month)[1]

    bills, note = load_bills(today.year)
    tomorrow_bills, tomorrow_note = load_bills(tomorrow.year)

    sheet = open_sheet()
    messages = []
    for name, (day, amount) in bills.items():
        due = min(day, last_day)
        if today.day == due:
            messages.append(get_bill_message(sheet, name, day, amount, today, "today"))
    for name, (day, amount) in tomorrow_bills.items():
        due = min(day, last_day)
        if tomorrow.day == due:
            messages.append(get_bill_message(sheet, name, day, amount, tomorrow, "tomorrow"))
    if tomorrow_note:
        messages.append(tomorrow_note)
    return messages


# ---------- Recording "paid" replies ----------


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def parse_paid_line(line):
    """'paid phone 120.50' -> ('phone', 120.5). 'paid internet' -> ('internet', None). Otherwise None."""
    if words(line) == ["paid"]:
        return "", None
    match = re.match(r"\s*paid\s+(.+?)\s*(?:\$\s*)?(\d[\d,]*(?:\.\d{1,2})?)?\s*$", line, re.IGNORECASE)
    if not match:
        return None
    amount = float(match.group(2).replace(",", "")) if match.group(2) else None
    return match.group(1), amount


def find_bill(rows, query):
    """Match what you typed against bill names. Every word you type must start a word in the name."""
    query_words = words(query)
    exact = [r for r in rows if words(r[1]) == query_words]
    if exact:
        return exact
    return [r for r in rows if all(any(w.startswith(q) for w in words(r[1])) for q in query_words)]


def get_reminder_bills(message_text):
    """Get the bill names out of one of the bot's reminder messages."""
    bill_names = []
    for line in message_text.splitlines():
        if " is due " in line:
            bill_name = line.split(" is due ")[0]
            bill_name = bill_name.split(" ($")[0]
            bill_name = bill_name.split(" (check statement)")[0]
            bill_names.append(bill_name)
    return bill_names


def get_recorded_bills(message_text):
    """Get the bill names out of the bot's "Recorded" messages."""
    bill_names = []
    for line in message_text.splitlines():
        if line.startswith("Recorded: "):
            bill_name = line.split("Recorded: ")[1]
            bill_name = bill_name.split(" $")[0]
            bill_names.append(bill_name)
    return bill_names


def get_unpaid_bills(bot_messages):
    """Bills from the latest reminder that haven't been recorded yet. Messages go oldest to newest."""
    latest_reminder_bills = []
    recorded_bills = []
    for message_text in bot_messages:
        reminder_bills = get_reminder_bills(message_text)
        if reminder_bills:
            # A bill that wasn't in the last reminder has a new due date, so forget its older payments
            new_bills = [name for name in reminder_bills if name not in latest_reminder_bills]
            recorded_bills = [name for name in recorded_bills if name not in new_bills]
            latest_reminder_bills = reminder_bills
        recorded_bills += get_recorded_bills(message_text)

    unpaid_bills = []
    for bill_name in latest_reminder_bills:
        if bill_name not in recorded_bills:
            unpaid_bills.append(bill_name)
    return unpaid_bills


def remove_paid_bills(sheet, bill_names, paid_on):
    """Keep only the bills with nothing paid toward them in the sheet yet."""
    tomorrow = paid_on + timedelta(days=1)
    budget_tab = read_tab(sheet, tomorrow.year) or read_tab(sheet, tomorrow.year - 1)
    if budget_tab is None:
        return bill_names

    paid_bills = []
    for _, name, due_day, amount_text in bill_rows(budget_tab[1]):
        if name in bill_names:
            amount = parse_money(amount_text or "")
            due_date = get_reminded_due_date(paid_on, due_day)
            if get_total_paid(sheet, name, due_day, due_date, amount) > 0:
                paid_bills.append(name)
    return [name for name in bill_names if name not in paid_bills]


def get_bills_to_pay(typed_bill, unpaid_bills):
    """Turn what you typed into a list of bills. "all" and "both" mean the unpaid ones."""
    typed_words = words(typed_bill)
    if typed_words == ["all"]:
        return unpaid_bills
    if typed_words == ["both"] and len(unpaid_bills) == 2:
        return unpaid_bills
    if typed_words == [] or typed_words == ["both"]:
        return []
    return [typed_bill]


def get_paid_question(unpaid_bills):
    """Build the question the bot asks when it isn't sure which bills you paid."""
    bill_list = " and ".join(unpaid_bills)
    return "Should I record " + bill_list + ' as paid on your sheet? Reply "paid all", or name one, like: paid internet'


_tab_cache = {}  # Google limits reads per minute, so read each tab only once per run


def read_tab(sheet, year):
    """Returns (tab, values, formulas, paydays) for 'Budget <year>', or None if there's no such tab."""
    if year not in _tab_cache:
        try:
            tab = sheet.worksheet("Budget " + str(year))
            _tab_cache[year] = (
                tab,
                tab.get_all_values(),
                tab.get_all_values(value_render_option="FORMULA"),
                paydays(tab),
            )
        except gspread.WorksheetNotFound:
            _tab_cache[year] = None
    return _tab_cache[year]


def record_payment(sheet, paid_on, query, amount):
    """Write one payment into the sheet. Returns (ok, message)."""
    # The paycheck it came from: the latest payday on or before the day you replied.
    # Early January can belong to last year's Dec 25 paycheck, so check both years' tabs.
    choices = []
    for year in (paid_on.year, paid_on.year - 1):
        cached = read_tab(sheet, year)
        if cached:
            choices += [(day, column, cached) for day, column in cached[3] if day <= paid_on]
    if not choices:
        return False, f"couldn't find a payday on or before {paid_on:%b} {paid_on.day} for \"{query}\""
    payday, column, (tab, values, formulas, _) = max(choices, key=lambda c: c[0])

    rows = bill_rows(values)
    matches = find_bill(rows, query)
    if not matches:
        return False, f"\"{query}\" doesn't match any bill in {tab.title}"
    if len(matches) > 1:
        names = ", ".join(m[1] for m in matches)
        return False, f"\"{query}\" could be {names}. Reply again with more of the name."
    row_number, name, _, amount_text = matches[0]

    if amount is None:
        amount = PAID_DEFAULTS.get(name)
    if amount is None and amount_text is not None:
        amount = parse_money(amount_text)
    if amount is None:
        # This tab has no amount (like Budget 2026), so borrow it from the newest Budget tab
        for year in (paid_on.year + 1, paid_on.year):
            cached = read_tab(sheet, year)
            if cached:
                other = find_bill(bill_rows(cached[1]), query)
                if len(other) == 1 and other[0][3] is not None:
                    amount = parse_money(other[0][3])
                    if amount is not None:
                        break
    if amount is None:
        return False, f"no amount for {name}. Reply like: paid {query} 120"

    cell = rowcol_to_a1(row_number, column)
    row_formulas = formulas[row_number - 1] if row_number <= len(formulas) else []
    existing = row_formulas[column - 1] if column <= len(row_formulas) else ""
    if existing in (None, ""):
        new_value = amount
    else:
        # Keep what's there and add to it, e.g. =100+75
        new_value = "=" + str(existing).lstrip("=") + f"+{amount:g}"

    if not DRY_RUN:
        tab.update_acell(cell, new_value)
        # Remember the new value, in case another "paid" line hits the same cell this run
        while len(row_formulas) < column:
            row_formulas.append("")
        row_formulas[column - 1] = new_value
        already_there = parse_money(values[row_number - 1][column - 1]) or 0
        values[row_number - 1][column - 1] = str(already_there + amount)
    note = " (added to the payment already there)" if existing not in (None, "") else ""
    return True, f"{name} ${amount:,.2f} on the {payday:%b} {payday.day} paycheck{note}"


async def process_paid_messages(channel):
    """Look at your recent DMs to the bot and record any 'paid' lines it hasn't handled yet."""
    sheet = None
    replies = []
    bot_messages = []
    cutoff = datetime.now(MY_TIMEZONE) - timedelta(days=DAYS_TO_LOOK_BACK)
    async for message in channel.history(limit=200, after=cutoff):
        if message.author.id != MY_ID:
            bot_messages.append(message.content)
            continue
        if any(reaction.me for reaction in message.reactions):
            continue  # already handled (the bot reacted to it)
        lines = [parse_paid_line(line) for line in message.content.splitlines()]
        lines = [line for line in lines if line]
        if not lines:
            continue
        sheet = sheet or open_sheet()
        paid_on = message.created_at.astimezone(MY_TIMEZONE).date()
        all_ok = True
        for query, amount in lines:
            unpaid_bills = get_unpaid_bills(bot_messages + replies)
            unpaid_bills = remove_paid_bills(sheet, unpaid_bills, paid_on)
            bills_to_pay = get_bills_to_pay(query, unpaid_bills)
            if amount is not None and len(bills_to_pay) > 1:
                all_ok = False
                replies.append("Couldn't record: one amount can't cover several bills. Pay them one at a time, like: paid internet 60")
                continue
            if not bills_to_pay:
                all_ok = False
                if unpaid_bills:
                    replies.append(get_paid_question(unpaid_bills))
                else:
                    replies.append("Couldn't record: there are no unpaid bills to record at this time")
                continue
            for bill_name in bills_to_pay:
                ok, text = record_payment(sheet, paid_on, bill_name, amount)
                all_ok = all_ok and ok
                replies.append(("Recorded: " if ok else "Couldn't record: ") + text)
        if DRY_RUN:
            print("Dry run, would react", "✅" if all_ok else "❓", "to:", message.content)
        else:
            await message.add_reaction("✅" if all_ok else "❓")
    return replies


# ---------- The bot ----------

intents = discord.Intents.default()
client = discord.Client(intents=intents)


@client.event
async def on_ready():
    me = await client.fetch_user(MY_ID)
    channel = await me.create_dm()

    parts = await process_paid_messages(channel)

    if SEND_REMINDERS:
        reminders = get_reminders()
        if reminders:
            if parts:
                parts.append("")
            parts += reminders
            parts.append("")
            parts.append("When you pay, reply: paid all, or name one, like: paid phone  (or paid phone 120 for a different amount)")

    if not parts:
        print("Nothing to send")
    elif DRY_RUN:
        print("Dry run, would send:\n" + "\n".join(parts))
    else:
        await channel.send("\n".join(parts))
        print("Sent a message with", len(parts), "lines")  # no bill details in the logs
    await client.close()


client.run(TOKEN)
