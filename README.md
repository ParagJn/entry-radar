# Entry Radar

> **This is not a trading app. It is a learning tool.**
>
> Entry Radar exists to help you understand the basic terminology and ideas of the equity market: what a
> swing, a stop, a target, delivery %, volume or a back-test actually means. It **does not place orders**, it
> does **not connect to any broker**, and **nothing in it is investment advice or a recommendation to buy or
> sell anything.**

## What it is for

Pick a stock (or upload a CSV of prices) and Entry Radar shows its price and volume history, explains in plain
language what patterns it finds, and lets you try out ideas with pretend money. The goal is that you come away
knowing what the words mean and how the numbers are worked out, not that you get a "signal" to act on.

## What you can do in it

- **Analyze**: study one stock's history. See swings, volume and risk flags, with each term explained.
- **Watchlist**: keep a list of stocks you want to follow, with a note, the latest close and a small hourly chart for the latest trading day.
- **History**: look back at analyses you saved.
- **Journal**: practise with pretend ("paper") trades and see how they would have turned out. A Live mode can also record real trades you made elsewhere, with a rough India tax estimate. It only records; it never places anything.
- **Backtest Lab**: test a simple rule against past prices and see how often it would have worked, and how thin the evidence is.
- **Coach**: short beginner-level notes that explain the numbers on screen.

## Please keep in mind

- Prices and volume cannot prove that a stock is being manipulated. The app reports **patterns** and a **risk score**, never a verdict.
- Past results do not predict future results. A back-test on a small number of trades is weak evidence, and the app says so.
- Market data comes from Yahoo Finance and is **delayed**, not live. Do not use it to time a real trade.
- The optional AI notes only explain numbers the app has already computed. They can still be wrong.

If you decide to trade real money, do your own research or speak to a registered adviser.

## Running it

You need Python 3.12+ and Node.js.

```bash
cp .env.example .env     # then, optionally, add your IBM ICA key for the AI notes
python3 -m venv .venv    # first time only
./start.sh
```

- App: http://localhost:5310
- API docs: http://127.0.0.1:8110/docs

The AI notes are optional. With no key set, the app shows standard written explanations instead. Your data
(watchlist, journal, saved analyses) is stored in a local SQLite file at `data/entry_radar.db`, which is not
part of the repository.

## More detail

[PLAN.md](PLAN.md) · [BACKTEST.md](BACKTEST.md) · [COACH.md](COACH.md) · [LIVE.md](LIVE.md) · [DATABASE.md](DATABASE.md)
