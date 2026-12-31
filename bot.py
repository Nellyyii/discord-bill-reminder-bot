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


# ---------- Reminders ----------

def describe(name, amount):
    if amount is None:
        return name
    if amount == "check":
        return name + " (check statement)"
    return f"{name} (${amount:,.2f})"


def get_reminders():
    today = datetime.now(MY_TIMEZONE).date()
    tomorrow = today + timedelta(days=1)
    last_day = calendar.monthrange(today.year, today.month)[1]

    bills, note = load_bills(today.year)
    tomorrow_bills, tomorrow_note = load_bills(tomorrow.year)

    messages = []
    for name, (day, amount) in bills.items():
        due = min(day, last_day)
        if today.day == due:
            messages.append(describe(name, amount) + " is due today")
    for name, (day, amount) in tomorrow_bills.items():
        due = min(day, last_day)
        if tomorrow.day == due:
            messages.append(describe(name, amount) + " is due tomorrow")
    if tomorrow_note:
        messages.append(tomorrow_note)
    return messages


# ---------- Recording "paid" replies ----------

def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def parse_paid_line(line):
    """'paid phone 120.50' -> ('phone', 120.5). 'paid internet' -> ('internet', None). Otherwise None."""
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
        return False, f"couldn't find a payday on or before {paid_on:%b %-d} for \"{query}\""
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
    note = " (added to the payment already there)" if existing not in (None, "") else ""
    return True, f"{name} ${amount:,.2f} on the {payday:%b %-d} paycheck{note}"


async def process_paid_messages(channel):
    """Look at your recent DMs to the bot and record any 'paid' lines it hasn't handled yet."""
    sheet = None
    replies = []
    cutoff = datetime.now(MY_TIMEZONE) - timedelta(days=DAYS_TO_LOOK_BACK)
    async for message in channel.history(limit=50, after=cutoff):
        if message.author.id != MY_ID:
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
            ok, text = record_payment(sheet, paid_on, query, amount)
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
            parts.append("When you pay one, reply like: paid phone  (or paid phone 120 for a different amount)")

    if not parts:
        print("Nothing to send")
    elif DRY_RUN:
        print("Dry run, would send:\n" + "\n".join(parts))
    else:
        await channel.send("\n".join(parts))
        print("Sent a message with", len(parts), "lines")  # no bill details in the logs
    await client.close()


client.run(TOKEN)
