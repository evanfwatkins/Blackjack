# Blackjack

A small, browser-based blackjack game built with Plotly Dash.

Requires Python 3.8 or newer.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open the local address printed in the terminal. You start with a $0 balance and the funding modal stays closed until you choose **Add to balance**. The button is available when your balance is below $10; funding rewards are added to any remaining balance. Choose a reward tier ($10 for little coding experience, $25 for junior developers, $50 for experienced junior developers, $100 for senior developers, or $1,000 for subject-matter experts), and answer a matching Java, Python, or SQL multiple-choice question to earn it. Each tier has at least 18 questions with hints. Incorrect guesses keep the same question; after two wrong guesses, a hint appears. After a correct answer, a quick learning summary shows the answer and context; close it to unlock betting. The amount selector also appears after a hand settles with a balance below $10. Questions do not interrupt a hand. Click chip denominations to build a bet; the total wager must be a positive multiple of $10 so payouts remain whole dollars. **All In** selects the largest valid wager up to your balance (for example, $20 from a $25 balance), and leaves any remainder unbet. **Clear bet** removes an undealt wager without changing your balance; **Deal cards** deducts it. Wins pay 1:1, natural blackjack pays 3:2, and pushes return the stake. Split is available for an opening pair of matching ranks when your balance can cover a second wager equal to the first. You can split once per round; split Aces receive one card each and then stand. Split hands settle independently, and a 21 after splitting is paid as a regular win. The result appears after the dealer's final card is dealt. The collapsible transaction history lists each dealer and player hand with its result and can be cleared. The current bet and table chips clear after each hand. Balance changes flash beside the balance; after the flashes, cards sweep off the table before the next bet. Aces count as 1 or 11, and the dealer stands on 17.

In hosted lobbies, other players can donate up to $5 per transfer to players below the $10 minimum bet while a round is accepting bets. Donations appear in Global Chat.

Split-testing logic remains available for development only; it is intentionally not exposed in the UI. Developers can activate it by setting `state["split_testing_mode"] = True` before dealing, or by calling `start_round(..., split_testing=True)`. It deals a pair of 8s, keeps Hit and Stand disabled until the split, and then uses the normal split-hand controls and rules. Bets are limited so the balance can cover both wagers.

## Tests

```powershell
python -m unittest discover -s tests
```

## Update the PythonAnywhere app

After pushing your local changes to the GitHub branch used by your PythonAnywhere app, run these commands in the **PythonAnywhere Bash console** (not Windows PowerShell):

```bash
cd ~/Blackjack
workon codeblackjack
git pull
python -m pip install -r requirements.txt
python -m unittest discover -s tests
```

Then open the **Web** tab in PythonAnywhere and click **Reload** for the app. Make sure the web app's virtualenv path is set to the same `codeblackjack` environment; otherwise packages installed above may not be available to the WSGI app.
