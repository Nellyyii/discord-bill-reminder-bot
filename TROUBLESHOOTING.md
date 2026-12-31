# Troubleshooting

Start with the problem that matches what you see. To check a run, open your repository's **Actions** tab, choose **Daily bill reminder**, and click the latest run.

## I see `CERTIFICATE_VERIFY_FAILED`

Python couldn't confirm that its connection to Discord is secure. This happens when you run the bot on your own computer. Don't turn off certificate checks to get past it, because they protect your bot's token.

**On a Mac:** Python from python.org doesn't set up its security certificates by itself. Run this in the terminal, with your own Python version in place of `3.13`:

```
"/Applications/Python 3.13/Install Certificates.command"
```

Then run the bot again.

**On a Windows PC:** Python uses the certificates built into Windows.

- Install any Windows updates, restart your PC, and run the bot again.
- On a work or school computer, security software may be the cause. Try another computer or network, or ask your IT team.

## Python can't find `discord` or `gspread`

The packages aren't installed, or the install didn't finish. Run this from the project folder, and check that it ends without an error:

```
python3 -m pip install -r requirements.txt
```

On a Windows PC, use `py` in place of `python3`.

## I see a time zone error on a Windows PC

If the error mentions `ZoneInfoNotFoundError` or `tzdata`, Windows is missing the time zone list Python needs. Run `py -m pip install -r requirements.txt` again, which installs it.

## I changed the code, but the bot still does the old thing

- **On your computer:** save the file, then run the bot again.
- **On GitHub:** commit and push your change. GitHub runs the version in your repository, not the one on your computer.

## The bot didn't send a reminder

1. **Check that the schedule is on.** It's turned off until you uncomment it in `.github/workflows/daily-reminder.yml`.
2. **Check whether the run has started.** GitHub can start scheduled runs hours late.
3. **Read the run's log.** Make sure you're looking at a reminder run. Its log shows `SEND_REMINDERS: 1`. Runs that show `0` only check for replies. In a reminder run, "Nothing to send" means the bot worked, but had no reminders or replies to send.
4. **Look for an error in the log.** An error can stop the reminder, even if the run still looks like it's in progress.

## The bot can't message me

- Make sure you and the bot share a Discord server. If you don't have one, create a free private server and add the bot to it.
- Check that `DISCORD_USER_ID` is your user ID, not your username.
- If you reset the bot's token, update `DISCORD_TOKEN`.

## The bot can't open my spreadsheet

- Share the spreadsheet with the `client_email` address from your key file, as an editor.
- Check that `SHEET_ID` is the long ID from the spreadsheet's web address.
- Name the tab `Budget` plus the year, such as `Budget 2027`.
- Make sure the Google Sheets API is enabled in your Google Cloud project.

## A bill is missing from my reminders

- Reminders only cover bills due today and tomorrow.
- Remove any blank rows between the headings and the bill. The bot stops at the first one.
- Make sure `Due Day` is only a number, such as `15`, not `15th`.
- Check that the `Monthly Bills` heading hasn't changed, and that the due days are in the very next column.

## I replied "paid" and nothing happened

The bot isn't always running. It reads your replies the next time GitHub starts it, which can take hours, and the first scheduled run can be slow to start. Wait for a ✅ or ❓ on your message before you send it again, or the payment may be recorded twice.

If nothing appears by the next day:

1. **Check where you sent it.** Reply in your direct messages with the bot, not in a server channel.
2. **Check how it starts.** The line has to begin with "paid". The bot ignores messages like "I paid internet".
3. **Check that the bot has run since you replied.** Open the **Actions** tab and look for a run that started after your message. If there isn't one, make sure the schedule is on.
4. **Read that run's log.** Open the run, click **remind**, then **Run python bot.py**. "Nothing to send" means the bot didn't find a new "paid" reply. If you see an error instead, start with its last line.

**Want faster replies?** GitHub Actions starts the bot on a schedule, and it can run late, so checking more often may not help. For instant replies, the bot would need to run all the time on an always-on computer or hosting service, and the code would need to change to listen for new messages. This project doesn't include that, but you're welcome to build it. Good places to start are "how to host a Discord bot" and `on_message` in the [discord.py guide](https://discordpy.readthedocs.io/).

## The bot reacted with ❓

At least one part of your message wasn't recorded. Read the bot's reply to see what went wrong, make the change, and send it as a new message:

- **"doesn't match any bill":** check the bill's name in your spreadsheet.
- **"could be" more than one bill:** type more of the name.
- **"no amount":** add the amount, like `paid visa 120`.

Don't edit your old message, because the bot won't read it again. Send only the part that didn't work, since repeating a bill that was already recorded can add it twice.

## The bot says it couldn't find a payday

Row 1 needs a payday on or before the day you replied, starting in column F. In early January, that may be your last payday in the previous year's tab.

## A bill says "Already paid," but I haven't paid it

Make sure you have the latest `bot.py`. Older versions could count a late payment toward the next month.

If you have the latest version, check that bill's row for a payment under a recent paycheck. The bot can still get it wrong if:

- You've paid that bill late more than 3 months in a row.
- The bill has no `Amount`, and you paid it in parts. Adding an amount fixes this.
- You're paid once a month.

## A bill says it's due, but I already paid it

Check that bill's row for a missing payment in the last 3 months. The bot fills the oldest unpaid month first, so one missing payment can cause extra reminders. Adding it to the spreadsheet fixes this.

This can also happen for up to 3 months after you add a new bill or raise its amount partway through the year. Until it stops, don't use `paid all` for that bill, or it may be recorded twice.

## Still stuck?

[Open an issue](https://github.com/Nellyyii/discord-bill-reminder-bot/issues) and include what you expected, what happened, and any error message. Issues are public, so leave out your real bills, tokens, and account details.
