export interface Term {
  term: string
  meaning: string
  /** Optional "for example" line, using plain numbers. */
  example?: string
}

export interface TermGroup {
  title: string
  blurb: string
  terms: Term[]
}

/** Why a simulated back-test trade ended. Keys match `exit_reason` from the API. */
export const EXIT_REASON_HELP: Record<string, { label: string; meaning: string }> = {
  target: {
    label: 'Target',
    meaning: 'The price climbed to the sell level we planned in advance, so the trade was closed to lock in the profit.',
  },
  stop: {
    label: 'Stop',
    meaning: 'The price fell to the stop-loss level, so the trade was closed to keep the loss small. This is the safety net.',
  },
  trail: {
    label: 'Trailing stop',
    meaning:
      'The price rose, then dropped 7% from the highest close since buying. The trade was closed to keep most of the gain that had built up.',
  },
  time: {
    label: 'Time stop',
    meaning: 'Ten trading days passed and the trade had not worked, so it was closed. Money stuck in a going-nowhere trade is better used elsewhere.',
  },
}

export const GLOSSARY: TermGroup[] = [
  {
    title: 'The basics',
    blurb: 'Words you will see everywhere in the app.',
    terms: [
      { term: 'Close', meaning: 'The last price a share traded at on a given day. Charts and rules here use the closing price.' },
      { term: 'Volume', meaning: 'How many shares changed hands in a day. High volume means a lot of buying and selling activity.' },
      {
        term: 'Volume vs average',
        meaning: "Today's volume divided by the average of the last 20 days.",
        example: '3.0x means three times busier than usual. 0.5x means half as busy.',
      },
      {
        term: 'From 20-day high',
        meaning: 'How far today\'s price is below the highest close of the last 20 trading days.',
        example: '-15% means the price is 15% under its recent peak.',
      },
      { term: 'Support', meaning: 'A price where the stock has stopped falling before, because buyers stepped in. It can act like a floor, but floors can break.' },
      { term: 'Resistance', meaning: 'A price where the stock has stopped rising before, because sellers appeared. It can act like a ceiling.' },
      {
        term: 'Breakout',
        meaning: 'A close that finishes above the top of a recent trading range (the resistance). It is shown as a marker on the chart.',
        example: 'If the last 20 days closed between 90 and 100 and today closes at 102, that is a breakout above 100. Many breakouts fail, so the app also tells you whether it held.',
      },
      { term: 'Ceiling', meaning: 'A resistance level the stock has been rejected from more than once. The plan never holds through it.' },
    ],
  },
  {
    title: 'Protecting your money',
    blurb: 'Rules you decide before buying, so emotion does not decide for you.',
    terms: [
      {
        term: 'Stop-loss (stop)',
        meaning: 'A price at which you sell no matter what, to limit a loss.',
        example: 'Buy at 100 with a stop at 94: the most you plan to lose is about 6%.',
      },
      { term: 'Target', meaning: 'A price at which you sell to take a profit. The plan uses the nearby resistance levels as targets.' },
      { term: 'Trailing stop', meaning: 'A stop that moves up as the price rises but never moves down. Here it sits 7% below the highest close since you bought.' },
      { term: 'Time stop', meaning: 'Leaving a trade after a set number of days (10 here) if nothing has happened.' },
      { term: 'Position size (1/3)', meaning: 'How much of your planned money to put in. 1/3 means a third now, keeping the rest back in case you are wrong.' },
    ],
  },
  {
    title: 'Patterns the app looks for',
    blurb: 'These describe what the price and volume did. They are patterns, not proof that anyone is manipulating the stock.',
    terms: [
      { term: 'Ignition', meaning: 'A sudden jump of 7% or more on volume at least 4 times normal. Often the start of a sharp short-lived run.' },
      { term: 'Flush', meaning: 'A sharp drop on heavy volume, as if everyone who wanted out sold at once. Sometimes marks a bottom, sometimes not.' },
      { term: 'Quiet base', meaning: 'Several days of low volume with the price sitting near its lows. Often the calm before a move in either direction.' },
      { term: 'Pump fade', meaning: 'A jump that fizzles: five days later the price is back below where the jump closed.' },
      { term: 'Ceiling rejection', meaning: 'The price reached a known ceiling and quickly fell 5% or more.' },
      { term: 'Delivery %', meaning: 'Of all shares traded, the share actually kept by buyers instead of sold again the same day. Low delivery means mostly quick in-and-out trading.' },
      { term: 'Low-delivery spike', meaning: 'A day of very heavy volume where under 20% of shares were actually kept. Looks like churn, not real investors buying.' },
      { term: 'Bulk / block deal', meaning: 'A very large purchase or sale that the exchange publishes. Repeated large buying by the same parties can signal a campaign.' },
    ],
  },
  {
    title: 'What the app is telling you',
    blurb: 'The headline labels at the top of the page.',
    terms: [
      { term: 'WAIT', meaning: 'No entry rule is triggered right now. Doing nothing is a valid choice.' },
      { term: 'STARTER', meaning: 'The price is in the buy zone near support. Only a small first position (a third) fits.' },
      { term: 'BUY TRIGGERED', meaning: 'One of the stronger entry rules has fired. The stop-loss still applies.' },
      { term: 'SELL ZONE', meaning: 'The price is near resistance or the ceiling. Time to think about taking profit, not adding.' },
      { term: 'Buy zone / Sell zone', meaning: 'The shaded green and red bands on the chart. They move day by day as new prices arrive.' },
      { term: 'Pattern risk (0 to 100)', meaning: 'How often this stock has behaved in pump-style ways. Higher means rougher and riskier, not better.' },
    ],
  },
  {
    title: 'Reading the back-test',
    blurb: 'A back-test pretends to follow a rule through the past to see how it would have done. It does not predict the future.',
    terms: [
      { term: 'Back-test', meaning: 'Re-playing a rule on old prices, using only what was known on each day.' },
      { term: 'Trades', meaning: 'How many times the rule would have triggered in this window. Few trades means little evidence.' },
      { term: 'Win rate', meaning: 'The share of those trades that ended in profit.' },
      { term: 'Median', meaning: 'The middle result when the trades are lined up from worst to best. Less distorted by one lucky trade than an average.' },
      { term: 'Worst', meaning: 'The biggest loss among the trades. Ask yourself whether you could live with it.' },
      { term: 'Thin sample', meaning: 'Fewer than 8 trades. The numbers are anecdotes, not evidence.' },
      { term: 'Why it ended', meaning: 'The reason a simulated trade was closed: target, stop, trailing stop or time stop. See the key under the trade log.' },
    ],
  },
  {
    title: 'Practice journal',
    blurb: 'Pretend trades, so you can learn how buying and selling feels without risking real money.',
    terms: [
      {
        term: 'Paper trade',
        meaning: 'A pretend trade. You write down what you would buy, at what price and when, and watch what happens. No money moves and nothing is bought.',
        example: 'You note "I would buy 10 shares at 100 today". Later you note where you would sell. The difference is your practice result.',
      },
      { term: 'Entry', meaning: 'The moment and price you would buy at. Your entry price is the starting point every gain or loss is measured from.' },
      { term: 'Exit', meaning: 'The moment and price you would sell at, which ends the trade. Every trade needs a plan for how it ends before it begins.' },
      {
        term: 'Return',
        meaning: 'How much a trade gained or lost, as a percent of the entry price.',
        example: 'Entry 100, exit 108 is +8%. Entry 100, exit 94 is -6%.',
      },
      { term: 'Open trade', meaning: 'A practice trade you have entered but not yet closed. Its return is only on paper until you close it, and it can still change.' },
      { term: 'Closed trade', meaning: 'A practice trade you have exited. Its return is final and counts in your win rate and results.' },
      { term: 'Why paper trading helps', meaning: 'Real money makes people rush and panic. Practising first lets you see whether your rules work, and how it feels to hold a loser, before anything real is at stake. A good habit is to write down why you entered, then check later whether you were right.' },
      { term: 'Thin sample', meaning: 'Fewer than 8 closed trades. A handful of results can be luck, so treat your win rate as a hint, not proof.' },
    ],
  },
  {
    title: 'Back-testing',
    blurb: 'Words for the Backtest Lab. A back-test looks at the past. It cannot tell you what happens next.',
    terms: [
      {
        term: 'Back-test',
        meaning: 'Replaying a rule on old prices to see what it would have done, using only what was known on each day. It describes the past. It does not predict the future.',
        example: 'You ask "what if I had bought every time this signal appeared last year?" and the lab replays it.',
      },
      {
        term: 'Equity curve',
        meaning: 'A line showing how your money would have grown or shrunk day by day if you had followed the rules. It starts at 100.',
        example: 'A line that ends at 120 means 100 turned into 120. A line that ends at 90 means a 10% loss.',
      },
      {
        term: 'Buy and hold',
        meaning: 'Buying the stock on the first day and just keeping it. It is the simple plan every rule has to beat to be worth the effort.',
        example: 'If buy and hold made +15% and the rule made +10%, doing nothing would have been better.',
      },
      {
        term: 'Drawdown / max drop',
        meaning: 'How far your money fell from its highest point before it recovered. The max drop is the worst of these falls. It shows how painful the ride was.',
        example: 'Your money grew to 120, then slid to 96. That is a 20% drop from the peak.',
      },
      {
        term: 'Expectancy',
        meaning: 'What one trade is worth on average, after costs. Above zero means the rule made money per trade on this history; below zero means it lost.',
        example: '+1.5% means the average trade gained one and a half percent.',
      },
      {
        term: 'Profit factor',
        meaning: 'All the money won divided by all the money lost. Above 1 means winners were bigger than losers in total. It is blank if there were no losing trades.',
        example: 'Won 30 in total and lost 10 in total gives 3.0.',
      },
      {
        term: 'Slippage',
        meaning: 'The gap between the price you expected and the price you really got. Small, thinly traded stocks have a bigger gap.',
        example: 'You expected to buy at 100 but the fill was 100.40. That 0.4% is slippage.',
      },
      {
        term: 'Brokerage and costs',
        meaning: 'The fees you pay every time you buy or sell. They are charged on both the buy and the sell, and they quietly eat into small gains.',
        example: 'A 0.2% cost per side takes 0.4% off every finished trade.',
      },
      {
        term: 'Overfitting (curve fitting)',
        meaning: 'Tuning the settings until they look great on the past, so they only work on that exact history. The more settings you try, the easier it is to fool yourself.',
        example: 'Trying 50 combinations and keeping the best one will almost always look good, even if it is just luck.',
      },
      {
        term: 'Earlier vs later (out-of-sample)',
        meaning: 'Splitting the trades into an earlier part and a later part. If the rule only worked in the earlier part, it may have been fitted to the past.',
        example: 'Won 7 of 10 early but 2 of 10 later: be careful.',
      },
      {
        term: 'Random-luck check',
        meaning: 'The lab picks the same number of entry days at random many times and compares them with the rule. If random picks often do as well, the rule may not add anything.',
        example: '"Better than 9 out of 10 random runs" is a good sign, but it is not proof.',
      },
      {
        term: 'Sensitivity',
        meaning: 'How much the result changes when a setting moves a little. A good result should survive small changes. A result that vanishes when a setting moves slightly was probably luck.',
        example: 'If a 7% trailing stop wins but 6% and 8% both lose, be suspicious.',
      },
      {
        term: 'Time in the market',
        meaning: 'The share of days you had money invested. The rest of the time your money sat in cash. Less time in the market can mean less risk.',
        example: '30% means you were invested on 3 days out of every 10.',
      },
      {
        term: 'Position size',
        meaning: 'How much of your money goes into one trade. A smaller share means one bad trade hurts less.',
        example: '33% of 10,000 puts 3,300 into each trade.',
      },
      {
        term: 'Survivorship bias',
        meaning: 'Only looking at stocks that are still around today. Stocks that failed or got delisted vanish from the history, which makes the past look better than it was.',
        example: 'Testing only on today\'s winners hides all the companies that went to zero.',
      },
      { term: 'Average return', meaning: 'The sum of all trade results divided by the number of trades, after costs. One big win can pull it up, so look at the median too.' },
      { term: 'Best trade', meaning: 'The biggest gain among the trades. One lucky trade can make a rule look better than it is.' },
    ],
  },
  {
    title: 'Reading the charts',
    blurb: 'The pieces of the main price chart, one by one.',
    terms: [
      {
        term: 'Candle',
        meaning: 'One trading day drawn as a small box. Green means the price closed higher than it opened, red means lower. The thin lines (wicks) reach the day\'s highest and lowest price.',
        example: 'A tall red candle means the price fell a lot that day.',
      },
      {
        term: 'Moving average (MA20 / MA50)',
        meaning: 'The average closing price of the last 20 days (MA20) or 50 days (MA50), redrawn every day. It smooths out the day-to-day noise so you can see the direction.',
        example: 'Price above both lines usually means it has been rising lately. Below both means falling.',
      },
      { term: 'Volume bars', meaning: 'The bars along the bottom of the chart. Each shows how many shares traded that day. A tall bar is an unusually busy day.' },
      { term: 'Horizontal level', meaning: 'A flat dashed line across the chart at one price: a support, a resistance, a ceiling or the stop. They mark prices the plan cares about.' },
      { term: 'Drawdown shading', meaning: 'A shaded area showing how far the money (or price) sits below its best level so far. Deeper shading means a bigger fall from the peak.' },
    ],
  },
  {
    title: 'Live money and tax',
    blurb: 'Real money you spent at your broker, and an India tax estimate. These are the rules as the author knew them. Confirm them for this year with your CA.',
    terms: [
      {
        term: 'Live vs Practice',
        meaning: 'Practice is pretend money for learning. Live is a record of shares you really bought and sold somewhere else. Live never places an order: it only writes down what you did.',
        example: 'You buy 10 shares in your broker app, then record it here. Nothing is bought by this app.',
      },
      {
        term: 'Cost basis (incl. fees)',
        meaning: 'What the shares really cost you: price times shares, plus the fees you paid to buy (brokerage, exchange charges, GST on those, stamp duty). Your profit is measured from this number.',
        example: 'Buy 100 shares at Rs 500 with Rs 20 of fees: cost basis is Rs 50,020, not Rs 50,000.',
      },
      {
        term: 'FIFO',
        meaning: 'First in, first out. When you sell some shares, the oldest ones you bought are treated as the ones sold.',
        example: 'Buy 100 at Rs 500, then 100 at Rs 600. Sell 150: the first 100 come from the Rs 500 lot and 50 from the Rs 600 lot.',
      },
      {
        term: 'Short-term vs long-term (12 months)',
        meaning: 'Listed shares held for 12 months or less are short-term. Held for more than 12 months is long-term. Exactly 12 months is still short-term. The period is an editable setting.',
        example: 'Bought 10 Jan 2025: a sale on 10 Jan 2026 is short-term, a sale on 11 Jan 2026 is long-term.',
      },
      {
        term: 'STCG',
        meaning: 'Short-term capital gain: profit on shares sold within 12 months. The default rate here is 20% (an editable setting, to be confirmed for this year).',
        example: 'A short-term gain of Rs 6,000 at 20% is Rs 1,200 of tax before cess.',
      },
      {
        term: 'LTCG',
        meaning: 'Long-term capital gain: profit on shares sold after more than 12 months. The default rate here is 12.5% on the gain above the yearly tax-free amount (editable, to be confirmed for this year).',
        example: 'A long-term gain of Rs 1,50,000: the first Rs 1,25,000 is tax-free, 12.5% of the other Rs 25,000 is Rs 3,125.',
      },
      {
        term: 'Exemption (Rs 1.25 lakh)',
        meaning: 'Long-term gains up to a yearly limit are not taxed. The default here is Rs 1,25,000 a year, counted across all your shares together, not per share.',
        example: 'Long-term gains of Rs 1,00,000 in a year: nothing to pay on them.',
      },
      {
        term: 'Set-off',
        meaning: 'Using a loss to cancel a gain before tax is worked out. A loss cancels gains of its own kind first. A leftover short-term loss can also cancel long-term gain, but a long-term loss can never cancel a short-term gain.',
        example: 'Short-term loss of Rs 30,000 and long-term gain of Rs 1,50,000 leaves a long-term gain of Rs 1,20,000, which is under the tax-free limit.',
      },
      {
        term: 'Carry-forward',
        meaning: 'A loss you could not use this year can be carried to later years, so it can cancel future gains. It needs your return to be filed on time, and it can be carried for up to 8 years. Check with your CA.',
        example: 'A net short-term loss of Rs 30,000 this year can reduce a gain next year.',
      },
      {
        term: 'STT',
        meaning: 'Securities Transaction Tax: a small tax taken on every buy and sell of listed shares. It is real money out of your pocket, but it is not deducted when working out your taxable gain.',
        example: 'A gain of Rs 10,000 with Rs 40 of STT: the taxable gain stays Rs 10,000, your net cash result is Rs 9,960.',
      },
      {
        term: 'Financial year',
        meaning: 'The tax year in India runs from 1 April to 31 March. It is named by the year it starts in. A gain belongs to the financial year of the day you sold.',
        example: 'A sale on 31 March 2027 is in FY 2026-27. A sale on 1 April 2027 is in FY 2027-28.',
      },
      {
        term: 'Cess',
        meaning: 'A small extra charge added on top of the tax. The default here is 4% of the tax plus any surcharge.',
        example: 'Tax of Rs 1,200 plus cess of Rs 48 is Rs 1,248.',
      },
      {
        term: 'Intraday vs delivery',
        meaning: 'Delivery means you keep the shares overnight or longer. Intraday means you buy and sell the same day. Same-day trades are taxed differently, so this app lists them separately and leaves them out of the totals.',
        example: 'Buy at 10 am and sell at 2 pm on the same date: shown as a Same-day trade, not in the tax estimate.',
      },
      {
        term: 'Realized vs unrealized',
        meaning: 'Realized is profit or loss on shares you have already sold, so it is final. Unrealized is the paper profit or loss on shares you still hold, and it changes with the price.',
        example: 'Bought 10 at Rs 100, sold 4 at Rs 120: Rs 80 realized. The other 6 are unrealized until you sell them.',
      },
      {
        term: 'Net cash P&L',
        meaning: 'What you really gained or lost in money terms: the gain after fees, minus the STT you paid. It can differ from the taxable gain, because STT does not reduce the taxable gain.',
        example: 'Taxable gain Rs 10,000, STT Rs 40: net cash P&L is Rs 9,960.',
      },
      {
        term: 'Why prices need refreshing',
        meaning: 'The app does not watch the market live. A share\'s price is the latest close fetched when you press Refresh prices, or a price you set yourself. Until a share has a price, its value and profit show as a dash.',
        example: 'A price "as of 19 Dec" is a few days old by the 22nd. Refresh to update it.',
      },
    ],
  },
]

/** Plain-English meaning of a glossary term, for the little ? help buttons. Empty string when unknown. */
export function termMeaning(term: string): string {
  for (const g of GLOSSARY) for (const t of g.terms) if (t.term === term) return t.meaning
  return ''
}
