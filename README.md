# Discord Bill Reminder Bot

A Python bot that reads a budget from Google Sheets and sends a Discord message the day before and the day each bill is due. Reply "paid" with the bill's name, and it records the payment in the spreadsheet.

I designed this for my own monthly bills and run it from a private repository. This public copy has my personal details removed and its schedule turned off.

## Example

These bills are made up.

> **Bot:** Internet ($60.00) is due today
> Phone ($45.00) is due tomorrow
>
> **Me:** paid internet
>
> **Bot:** Recorded: Internet $60.00 on the Jan 8 paycheck

## What it does

- Sends reminders for bills due today and tomorrow
- Records payments under the paycheck they came from
- Accepts part of a bill's name, and asks for more if it matches several bills
- Moves bills due on the 29th, 30th, or 31st to the last day of shorter months
- Switches to the new year's budget tab for bills due January 1

## Built with

- Python
- [discord.py](https://discordpy.readthedocs.io/) for messages
- [gspread](https://docs.gspread.org/) for Google Sheets
- GitHub Actions to run it on a schedule

## How it was built

This project is AI-assisted. I designed and directed it while learning Python, and used Claude Code to help build, review, and test it.

One fix I worked through: on December 31, the bot looked up bills due January 1 in the old year's budget. I edited the code to load tomorrow's bills using tomorrow's year, tested it with pretend dates, and deployed the update.

## Run your own copy

**1. Set up the spreadsheet.** Name a tab `Budget` plus the year, such as `Budget 2027`. The bot looks for:

- A header row with `Monthly Bills`, `Due Day`, and `Amount`, in that order
- One bill per row below it, with the due day as a number from 1 to 31
- Payday dates across row 1, starting in column F, such as `Jan 8, 2027`

**2. Create the accounts.** You need a Discord bot that shares a server with you, and a Google service account. Share the spreadsheet with the service account's email address as an editor.

**3. Add four secrets** to your GitHub repository, under Settings > Secrets and variables > Actions:

| Secret | What it is |
|---|---|
| `DISCORD_TOKEN` | Your Discord bot's token |
| `GOOGLE_CREDENTIALS` | The full contents of the service account's JSON key file |
| `DISCORD_USER_ID` | Your Discord user ID |
| `SHEET_ID` | The long ID in your spreadsheet's web address |

**4. Turn on the schedule** by uncommenting it in `.github/workflows/daily-reminder.yml`. GitHub can start scheduled runs hours late, so choose a time earlier than you need.

To preview messages without sending anything or changing the spreadsheet, run it on your computer with those same four values set as environment variables:

```
pip install -r requirements.txt
DRY_RUN=1 python bot.py
```

Never commit your token or key file.
