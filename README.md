# Paid That

**A Discord bill reminder bot**

A Python bot that helps you pay your bills on time and keep track of what you've paid. It reads your budget from Google Sheets and sends you a Discord message the day before and the day each bill is due.

When you pay a bill, reply "paid" with its name, and the bot records it in your spreadsheet. You can also record several bills at once or enter a different amount. See [Replies you can send](#replies-you-can-send) for all the options.

If you'd rather type payments into the spreadsheet yourself, that works too. The bot checks your paycheck columns before it reminds you.

I designed this for my own monthly bills and use it myself. The schedule is turned off in this public copy, so nothing runs until you set it up.

## Example

These bills are made up.

> **Bot:** Internet ($60.00) is due today\
> Phone ($45.00) is due tomorrow
>
> **Me:** paid internet
>
> **Bot:** Recorded: Internet $60.00 on the Jan 8 paycheck

## What it does

- Sends reminders for bills due today and tomorrow
- Checks the spreadsheet first, and shows bills you've already paid as "Already paid"
- Records payments under the paycheck they came from
- Records several bills at once with `paid all` or `paid both`, skipping any already paid
- Asks which bills you mean if you just reply `paid`
- Accepts part of a bill's name, and asks for more if it matches several bills
- Moves bills due on the 29th, 30th, or 31st to the last day of shorter months
- Switches to the new year's budget tab for bills due January 1

## Replies you can send

| Reply | What the bot does |
|---|---|
| `paid internet` | Records the bill's usual amount from the spreadsheet |
| `paid internet 60` | Records $60 |
| `paid all` | Records the unpaid bills from the latest reminder. If you've already replied with part of a bill, send the rest by name, like `paid internet 40`. |
| `paid both` | Does the same when exactly two are unpaid. Otherwise, it asks which you mean. |
| `paid` | Asks which bills you paid |

You can shorten a bill's name, and you can put several replies in one message, each on its own line. The bot adds a ✅ to your message when everything was recorded, or a ❓ when something needs another look. After a ❓, send a new reply, because it won't try the same message again.

## How it decides a bill is already paid

The bot looks at the bill's payments in your spreadsheet, going back 3 months. It puts each payment toward the oldest unpaid month first. If the current month's total is at least the bill's `Amount`, it counts as paid. It works whether you typed the payment into the spreadsheet yourself or the bot recorded it.

- **Partial payments:** you'll still get the reminder until the full amount is covered.
- **Late payments:** if you pay January's rent late, that payment counts for January, so you'll still be reminded about February. If you pay the same bill late more than 3 months in a row, the bot can still get it wrong.
- **Missing payments:** if an earlier payment isn't in your spreadsheet, you may get extra reminders for up to 3 months. This can also happen when you add a new bill or its price goes up partway through the year. Check your spreadsheet before replying `paid all`, so you don't record a payment twice.
- **No amount listed:** any payment counts, and one payment covers one month. If you split a bill, the second part can count toward the next month.
- **Paydays just after a due date:** a payday up to 5 days later still counts toward that bill, because a paycheck can arrive early.

## Good to know

- **Replies aren't instant.** The bot reads messages only when it runs, so an answer can take hours.
- **Naming a bill always records it.** Sending `paid internet` twice adds two payments, so you can pay a bill in parts. `paid all` and `paid both` skip bills that are already paid.
- **A number at the end is read as the amount.** `paid visa 1234` records $1,234, even if 1234 is part of the card's name.
- **Old replies are ignored.** The bot looks back 14 days.

## Built with

- Python
- [discord.py](https://discordpy.readthedocs.io/) for messages
- [gspread](https://docs.gspread.org/) for Google Sheets
- GitHub Actions to run it on a schedule

## How it was built

This project is AI-assisted. I designed and directed it while learning Python, and used Claude Code to help build, review, and test it.

## Run your own copy

**1. Set up the spreadsheet.** Start with [budget-template.csv](budget-template.csv), which has made-up bills:

1. Download the file, then create a blank spreadsheet in Google Sheets.
2. Choose File > Import > Upload, and pick the file. Keep the option to convert text to numbers and dates turned on.
3. Rename the tab at the bottom to `Budget` plus the year, such as `Budget 2027`.
4. Replace the example bills with your own. `Due Day` is just the day of the month, from 1 to 31.
5. Replace the dates across row 1 with your own paydays, starting in column F. The bot works with weekly, biweekly (every two weeks), or twice-a-month paychecks. If you're paid once a month, reminders and "Already paid" messages can be wrong.

Keep the headings as they are, with the due days in the column right after `Monthly Bills`, and don't leave blank rows between bills. The bot uses the headings to find your list, and it stops at the first blank row.

**2. Create a Discord bot.**

1. In the [Discord Developer Portal](https://discord.com/developers/applications), create an app and give it a name.
2. On the **Bot** page, click **Reset Token** and save the token somewhere private. Discord shows it only once.
3. On the **Installation** page, under **Guild Install**, add the `bot` scope. Then open the **Install Link** and add the bot to a server you're in. It can only message you if you share a server.
4. To find your own user ID, turn on **Developer Mode** in Discord's settings, then right-click your name and choose **Copy User ID**.

**3. Create a Google service account.** This is a separate Google account for the bot, so it can open your spreadsheet without your password.

1. In the [Google Cloud console](https://console.cloud.google.com/), create a project, then enable the **Google Sheets API**.
2. Create a service account. Open its **Keys** tab, choose **Add key > Create new key**, and pick **JSON**. The key file downloads once, so keep it somewhere safe.
3. Open the key file and copy the `client_email` address. Share your spreadsheet with that address as an editor.

Some work and school Google accounts block service account keys. If yours does, try a personal account. The [gspread guide](https://docs.gspread.org/en/latest/oauth2.html) covers these steps in more detail.

**4. Add four secrets.** Use a private repository for your own copy, and add these under Settings > Secrets and variables > Actions:

| Secret | What it is |
|---|---|
| `DISCORD_TOKEN` | Your Discord bot's token |
| `GOOGLE_CREDENTIALS` | The full contents of the service account's JSON key file |
| `DISCORD_USER_ID` | Your Discord user ID |
| `SHEET_ID` | The long ID in your spreadsheet's web address |

**5. Turn on the schedule** by uncommenting it in `.github/workflows/daily-reminder.yml`. GitHub can start scheduled runs hours late, so choose a time earlier than you need.

### Preview it on your computer

Preview mode shows what the bot would do without sending anything or changing your spreadsheet.

1. Download your copy of the project, and open a terminal in its folder. On a Windows PC, use PowerShell.
2. In that folder, save your Discord token in a plain text file named `token.txt`.
3. Move your Google key file into the same folder, and rename it `credentials.json`.
4. Run the commands for your computer, using your own Discord user ID and spreadsheet ID.

On a Mac or Linux:

```
export DISCORD_USER_ID="your-user-id"
export SHEET_ID="your-spreadsheet-id"
python3 -m pip install -r requirements.txt
DRY_RUN=1 python3 bot.py
```

On a Windows PC, in PowerShell:

```
$env:DISCORD_USER_ID="your-user-id"
$env:SHEET_ID="your-spreadsheet-id"
py -m pip install -r requirements.txt
$env:DRY_RUN="1"; py bot.py
```

In PowerShell, preview mode stays on until you close that window.

Git ignores both files, so they won't be committed by accident. Don't upload them to GitHub yourself.

Never commit your token or key file.

Something not working? See [Troubleshooting](TROUBLESHOOTING.md).

## Settings you can change

These are near the top of `bot.py`:

| Setting | What it does |
|---|---|
| `MY_TIMEZONE` | Decides when "today" starts. Change this if you aren't in US Pacific time. |
| `PAID_DEFAULTS` | The amount to record for certain bills when you don't give one, in place of the spreadsheet's `Amount` |
| `GRACE_DAYS` | How many days after a due date a payday still counts toward that bill |
| `DAYS_TO_LOOK_BACK` | How many days of replies the bot reads |
| `FIRST_PAYCHECK_COLUMN` | Where your paydays start. Column F is 6. |

## Feedback

If you try this bot, I'd love to hear how it went. Questions, suggestions, and bug reports are all welcome: [open an issue](https://github.com/Nellyyii/discord-bill-reminder-bot/issues). Issues are public, so please leave out your real bills, tokens, and account details.

## Updates

**December 2026**

- Fixed late payments making the next month's bill show as "Already paid"
- Fixed `paid all` skipping a new bill after a recent late payment
- Added tests that use made-up bills
- Renamed the bot to Paid That
- Added a troubleshooting guide
- Added Windows support
- Bills you've already paid now show as "Already paid" instead of due
- Added `paid all`, `paid both`, and plain `paid`
- Added a budget template
- Fixed a crash when a reply ended with a comma, like `paid phone,`
- Fixed bills due January 1 being read from the old year's budget
