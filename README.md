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

Open the local address printed in the terminal. Click the balance buttons to add funds, then click chip denominations to build a bet. **Clear bet** removes an undealt wager without changing your balance; **Deal cards** deducts it. Wins pay 1:1, natural blackjack pays 3:2, and pushes return the stake. The result appears after the dealer's final card is dealt. The collapsible transaction history lists each dealer and player hand with its result and can be cleared. The current bet and table chips clear after each hand. Balance changes flash beside the balance; after the flashes, cards sweep off the table before the next bet. Aces count as 1 or 11, and the dealer stands on 17.

## Tests

```powershell
python -m unittest discover -s tests
```
