"""Tests for bot.py. The bills are made up, and nothing connects to Discord or Google.

Run them from this folder with: python3 -m unittest
"""
import asyncio
import os
import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

# Use fake settings, so the tests never read real ones
os.environ.update(DISCORD_TOKEN="fake", DISCORD_USER_ID="1", SHEET_ID="fake", GOOGLE_CREDENTIALS="{}", DRY_RUN="0")

import discord
import gspread

with patch.object(discord.Client, "run"):  # load the bot without starting it
    import bot

FIRST_PAYDAY = date(2027, 1, 8)
ALL_PAYDAYS = [FIRST_PAYDAY + timedelta(days=14 * i) for i in range(-26, 26)]  # every two weeks, 2026 and 2027


class FakeTab:
    """A pretend budget tab, laid out like budget-template.csv."""

    def __init__(self, year, bills):
        self.title = f"Budget {year}"
        self.paydays = [day for day in ALL_PAYDAYS if day.year == year]
        header = ["", "", "", "", ""] + [f"{day:%b} {day.day}, {day.year}" for day in self.paydays]
        blanks = [""] * len(self.paydays)
        self.rows = [header, ["", "Monthly Bills", "Due Day", "Amount", ""] + blanks]
        for name, due_day, amount in bills:
            self.rows.append(["", name, str(due_day), amount, ""] + blanks)

    def pay(self, name, payday, amount):
        row = next(row for row in self.rows if row[1] == name)
        row[5 + self.paydays.index(payday)] = str(amount)

    def get_all_values(self, value_render_option=None):
        return [list(row) for row in self.rows]

    def row_values(self, number, value_render_option=None):
        return list(self.rows[number - 1])

    def update_acell(self, cell, value):
        row, column = gspread.utils.a1_to_rowcol(cell)
        self.rows[row - 1][column - 1] = str(value)


class FakeSheet:
    def __init__(self, bills, years=(2026, 2027)):
        self.tabs = {f"Budget {year}": FakeTab(year, bills) for year in years}

    def worksheet(self, title):
        if title not in self.tabs:
            raise gspread.WorksheetNotFound(title)
        return self.tabs[title]

    def pay(self, name, payday, amount):
        self.tabs[f"Budget {payday.year}"].pay(name, payday, amount)


class FakeMessage:
    def __init__(self, day, text, from_me=False):
        self.content = text
        self.author = SimpleNamespace(id=bot.MY_ID if from_me else 2)
        self.created_at = datetime(day.year, day.month, day.day, 12, tzinfo=bot.MY_TIMEZONE)
        self.reactions = []

    async def add_reaction(self, emoji):
        self.reactions.append(SimpleNamespace(me=True, emoji=emoji))


class FakeChannel:
    def __init__(self, messages):
        self.messages = messages

    async def history(self, limit=None, after=None):
        for message in self.messages:
            yield message


class BotTest(unittest.TestCase):
    def setUp(self):
        bot._tab_cache.clear()
        blocked = patch.object(bot, "open_sheet", side_effect=AssertionError("tests must not open a real sheet"))
        blocked.start()
        self.addCleanup(blocked.stop)

    def make_sheet(self, payments, due_day=1, amount="1000", years=(2026, 2027)):
        sheet = FakeSheet([("Rent", due_day, amount)], years)
        for payday, paid in payments:
            sheet.pay("Rent", payday, paid)
        return sheet

    def reminder(self, sheet, due_date, due_day=1, amount=1000):
        bot._tab_cache.clear()
        return bot.get_bill_message(sheet, "Rent", due_day, amount, due_date, "today")

    def assert_due(self, message):
        self.assertIn("is due today", message)

    def assert_paid(self, message):
        self.assertTrue(message.startswith("Already paid: "), message)

    def send(self, sheet, messages):
        bot._tab_cache.clear()
        with patch.object(bot, "open_sheet", return_value=sheet):
            return asyncio.run(bot.process_paid_messages(FakeChannel(messages)))


# Rent paid on time for the end of 2026: Oct 1, Nov 1, Dec 1, and Jan 1
PAID_ON_TIME_2026 = [
    (date(2026, 9, 18), 1000),
    (date(2026, 10, 30), 1000),
    (date(2026, 11, 27), 1000),
]
PAID_JANUARY = PAID_ON_TIME_2026 + [(date(2026, 12, 25), 1000)]
PAID_FEBRUARY = PAID_JANUARY + [(date(2027, 1, 22), 1000)]
PAID_MARCH = PAID_FEBRUARY + [(date(2027, 2, 19), 1000)]


class LatePaymentTests(BotTest):
    def test_january_rent_paid_january_8(self):
        sheet = self.make_sheet([(date(2027, 1, 8), 1000)], years=(2027,))
        self.assert_due(self.reminder(sheet, date(2027, 2, 1)))

    def test_march_rent_paid_march_20(self):
        sheet = self.make_sheet(PAID_FEBRUARY + [(date(2027, 3, 19), 1000)])
        self.assert_due(self.reminder(sheet, date(2027, 4, 1)))

    def test_late_two_months_in_a_row(self):
        sheet = self.make_sheet(PAID_ON_TIME_2026 + [(date(2027, 1, 8), 1000), (date(2027, 2, 19), 1000)])
        self.assert_due(self.reminder(sheet, date(2027, 3, 1)))

    def test_late_three_months_in_a_row(self):
        late = [(date(2027, 1, 8), 1000), (date(2027, 2, 19), 1000), (date(2027, 3, 19), 1000)]
        sheet = self.make_sheet(PAID_ON_TIME_2026 + late)
        self.assert_due(self.reminder(sheet, date(2027, 4, 1)))

    def test_december_bill_paid_late_in_january(self):
        on_time = [(date(2026, 9, 4), 1000), (date(2026, 10, 2), 1000), (date(2026, 11, 13), 1000)]
        sheet = self.make_sheet(on_time + [(date(2027, 1, 8), 1000)], due_day=15)
        self.assert_due(self.reminder(sheet, date(2027, 1, 15), due_day=15))

    def test_one_late_payment_does_not_move_later_months(self):
        payments = [(date(2027, 1, 8), 1000), (date(2027, 1, 22), 1000), (date(2027, 2, 19), 1000), (date(2027, 3, 19), 1000)]
        sheet = self.make_sheet(payments, years=(2027,))
        self.assert_paid(self.reminder(sheet, date(2027, 4, 1)))
        self.assert_due(self.reminder(sheet, date(2027, 5, 1)))

    def test_late_payment_with_no_amount_listed(self):
        payments = [(day, 80) for day, _ in PAID_FEBRUARY] + [(date(2027, 3, 19), 70)]
        sheet = self.make_sheet(payments, amount="")
        self.assertIn("is due", self.reminder(sheet, date(2027, 4, 1), amount="check"))


class OnTimePaymentTests(BotTest):
    def test_paid_early(self):
        sheet = self.make_sheet(PAID_MARCH + [(date(2027, 3, 19), 1000)])
        self.assert_paid(self.reminder(sheet, date(2027, 4, 1)))

    def test_paid_on_time(self):
        sheet = self.make_sheet(PAID_FEBRUARY)
        self.assert_paid(self.reminder(sheet, date(2027, 2, 1)))
        self.assert_due(self.reminder(sheet, date(2027, 3, 1)))

    def test_partly_paid(self):
        sheet = self.make_sheet(PAID_JANUARY + [(date(2027, 1, 22), 400)])
        self.assert_due(self.reminder(sheet, date(2027, 2, 1)))

    def test_paid_in_two_parts(self):
        sheet = self.make_sheet(PAID_JANUARY + [(date(2027, 1, 8), 400), (date(2027, 1, 22), 600)])
        self.assert_paid(self.reminder(sheet, date(2027, 2, 1)))

    def test_due_on_the_31st_in_a_shorter_month(self):
        on_time = PAID_ON_TIME_2026 + [(date(2026, 12, 25), 1000), (date(2027, 1, 22), 1000)]
        unpaid = self.make_sheet(on_time, due_day=31)
        self.assert_due(self.reminder(unpaid, date(2027, 2, 28), due_day=31))
        paid = self.make_sheet(on_time + [(date(2027, 2, 19), 1000)], due_day=31)
        self.assert_paid(self.reminder(paid, date(2027, 2, 28), due_day=31))

    def test_one_missing_record_stops_mattering_after_three_months(self):
        payments = [p for p in PAID_MARCH if p[0] != date(2026, 12, 25)]  # January was never recorded
        payments += [(date(2027, 3, 19), 1000), (date(2027, 4, 30), 1000)]
        sheet = self.make_sheet(payments)
        self.assert_due(self.reminder(sheet, date(2027, 4, 1)))  # an extra reminder
        self.assert_paid(self.reminder(sheet, date(2027, 5, 1)))

    def test_new_price_in_the_new_year(self):
        sheet = self.make_sheet([(day, 900) for day, _ in PAID_ON_TIME_2026] + [(date(2026, 12, 25), 1000)])
        sheet.tabs["Budget 2026"].rows[2][3] = "900"
        self.assert_paid(self.reminder(sheet, date(2027, 1, 1)))

    def test_bill_that_is_new_this_year(self):
        sheet = self.make_sheet([(date(2027, 1, 8), 1000)], due_day=15)
        sheet.tabs["Budget 2026"].rows[2][1] = "Old bill"
        self.assert_paid(self.reminder(sheet, date(2027, 1, 15), due_day=15))


class PaidAllTests(BotTest):
    def late_march_messages(self, reply="paid all"):
        return [
            FakeMessage(date(2027, 3, 20), "Recorded: Rent $1,000.00 on the Mar 19 paycheck"),
            FakeMessage(date(2027, 3, 31), "Rent ($1,000.00) is due tomorrow"),
            FakeMessage(date(2027, 4, 1), "Rent ($1,000.00) is due today"),
            FakeMessage(date(2027, 4, 2), reply, from_me=True),
        ]

    def test_paid_all_after_a_late_payment(self):
        sheet = self.make_sheet(PAID_FEBRUARY + [(date(2027, 3, 19), 1000)])
        replies = self.send(sheet, self.late_march_messages())
        self.assertEqual(replies, ["Recorded: Rent $1,000.00 on the Apr 2 paycheck"])

    def test_paid_all_twice_records_once(self):
        sheet = self.make_sheet(PAID_FEBRUARY + [(date(2027, 3, 19), 1000)])
        again = FakeMessage(date(2027, 4, 2), "paid all", from_me=True)
        replies = self.send(sheet, self.late_march_messages() + [again])
        self.assertEqual(sum(reply.startswith("Recorded: ") for reply in replies), 1)

    def test_paid_all_skips_a_partly_paid_bill(self):
        sheet = self.make_sheet(PAID_MARCH + [(date(2027, 3, 19), 400)])
        messages = self.late_march_messages()
        messages[0].content = "Recorded: Rent $400.00 on the Mar 19 paycheck"
        replies = self.send(sheet, messages)
        self.assertFalse(any(reply.startswith("Recorded: ") for reply in replies), replies)

    def test_paid_all_does_not_repeat_a_payment_after_an_extra_reminder(self):
        # February was never recorded, so the bot still says April's rent is due after it's paid
        sheet = self.make_sheet(PAID_JANUARY + [(date(2027, 2, 19), 1000), (date(2027, 3, 19), 1000)])
        messages = self.late_march_messages()
        messages[0], messages[1] = messages[1], FakeMessage(date(2027, 3, 31), "Recorded: Rent $1,000.00 on the Mar 19 paycheck")
        replies = self.send(sheet, messages)
        self.assertFalse(any(reply.startswith("Recorded: ") for reply in replies), replies)


if __name__ == "__main__":
    unittest.main()
