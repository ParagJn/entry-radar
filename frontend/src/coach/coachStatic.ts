// Standard explanations used when the live Coach has not arrived (or cannot): the slot is never blank.
// Written for a smart 21-year-old who has never traded. They teach how to read the screen; they never advise.
import type { Note, NoteNumber } from '../types'
import { ALL_IDS, type SectionId } from './sections'

interface Spec {
  headline: string
  body: string
  numbers?: NoteNumber[]
  takeaway: string
  quiz?: { question: string; answer: string }
  terms?: string[]
}

const n = (label: string, meaning: string): NoteNumber => ({ label, value: '', meaning })

const SPECS: Record<SectionId, Spec> = {
  verdict: {
    headline: 'What the top strip is telling you',
    body:
      'This strip is a quick summary of where the stock stands today. The big label (WAIT, STARTER, BUY TRIGGERED or SELL ZONE) is the stance. It describes what the rules see right now. It is not an instruction. WAIT simply means no entry rule has fired, and doing nothing is a normal result.',
    numbers: [
      n('Last close', 'The price at the end of the latest trading day. Everything on this page is built from closing prices.'),
      n('From 20-day high', 'How far the last close sits below the highest close of the past 20 trading days. A big negative number means the stock has dropped a lot recently.'),
      n('Volume vs average', "Today's number of shares traded divided by the usual daily number. 1.0x is a normal day, 3.0x is three times busier."),
      n('Pattern risk', 'A score from 0 to 100 for how often this stock has behaved in sudden, pump-style ways. Higher means rougher, not better.'),
    ],
    takeaway: 'Read the stance as a description of today, then look at the numbers beside it to see why.',
    quiz: { question: 'The stance says WAIT. Does that mean the stock is about to fall?', answer: 'No. It only means none of the entry rules has been triggered today. It says nothing about what happens next.' },
    terms: ['Close', 'From 20-day high', 'Volume vs average', 'WAIT', 'Pattern risk (0 to 100)'],
  },
  chart_story: {
    headline: 'The story this chart tells',
    body:
      'A price chart is a diary of what buyers and sellers did, one day at a time. Read it from left to right. Look for long quiet stretches, sudden jumps with tall volume bars, sharp drops, and where the price sits now compared with where it has been. Each of those is a chapter in the stock\'s story.',
    takeaway: 'Start at the left edge, follow the line to the right, and ask what happened at each big move.',
    quiz: { question: 'What does a sudden jump with a very tall volume bar suggest?', answer: 'Many more shares than usual changed hands that day. Something drew attention to the stock, but the chart cannot say why.' },
    terms: ['Volume', 'Ignition', 'Flush', 'Quiet base'],
  },
  chart_reading: {
    headline: 'How to read the pieces of the chart',
    body:
      'The chart layers several things on top of each other. Candles show each day\'s price move. The lines show the recent average price. The bars at the bottom show how busy trading was. The shaded bands and dashed lines mark price levels the plan cares about.',
    takeaway: 'One piece alone says little. The picture comes from how price, average lines and volume line up together.',
    terms: ['Candle', 'Moving average (MA20 / MA50)', 'Volume bars', 'Buy zone / Sell zone', 'Horizontal level', 'Drawdown shading'],
  },
  swing_map: {
    headline: 'Swings: how far the stock runs up and falls back',
    body:
      'A swing is one stretch where the price moved clearly in one direction before turning. Green bars are rallies and red bars are declines. The number is how far it moved. Bars that are tall and close together mean a bumpy, fast-moving stock.',
    takeaway: 'Big swings in both directions mean big surprises are normal for this stock, in both directions.',
    terms: ['Support', 'Resistance'],
  },
  risk: {
    headline: 'What the risk score is built from',
    body:
      'The score adds up points for behaviours that often show up in sharp, short-lived runs: volume piling into a few days, sudden jumps that fade, and wild day-to-day swings. More points mean a rougher stock. It describes the past behaviour. It does not predict anything.',
    takeaway: 'Look at which row adds the most points. That is the main reason the score is where it is.',
    terms: ['Pattern risk (0 to 100)', 'Ignition', 'Pump fade'],
  },
  delivery_deals: {
    headline: 'Delivery and bulk deals',
    body:
      'Delivery % is the share of traded shares that buyers actually kept, instead of selling again the same day. Low delivery means a lot of quick in-and-out trading. Bulk deals are very large trades the exchange publishes. This card appears only when that data is available for the stock.',
    takeaway: 'These are clues about who is trading, not proof of what anyone intends.',
    terms: ['Delivery %', 'Low-delivery spike', 'Bulk / block deal'],
  },
  position_size: {
    headline: 'What "1/3" means, with pretend money',
    body:
      'Position size is how much money goes into one trade. Here, 1/3 means one third of the money you have set aside for this idea. Splitting it this way keeps two thirds back, so one wrong guess cannot use up everything. The card below walks through the arithmetic in order: entry, stop, target, then size.',
    takeaway: 'Decide how much you could lose before you think about how much you could gain.',
    quiz: { question: 'If you set aside 30,000 pretend rupees, how much is a one-third position?', answer: '10,000. Then you divide that by the share price to see how many shares it buys.' },
    terms: ['Position size (1/3)', 'Stop-loss (stop)', 'Target', 'Entry'],
  },
  entries: {
    headline: 'How to read the entry rules table',
    body:
      'Each row is one rule for when a trader might consider buying. Status says whether the rule is live (its condition is met now), waiting (not yet) or not applicable (the data it needs is missing). Trigger is the price level involved. Stop is where the trade would be closed to cap the loss. Size says how much of the planned money to use. The last columns show how that rule would have done on this stock\'s own past.',
    numbers: [
      n('Trades', 'How many times the rule would have fired in this stock\'s history. Few trades means little evidence.'),
      n('Win rate', 'The share of those trades that ended with a profit.'),
      n('Median', 'The middle result when the trades are lined up from worst to best.'),
      n('Worst', 'The biggest loss among those trades.'),
      n('Thin sample', 'Fewer than 8 trades. Treat the numbers as anecdotes, not evidence.'),
    ],
    takeaway: 'Check the number of trades first. A good-looking win rate from two trades means almost nothing.',
    quiz: { question: 'A rule shows a 100% win rate from 2 trades. Should that be trusted?', answer: 'Not much. Two trades is far too few. A couple of lucky results can look perfect.' },
    terms: ['Trades', 'Win rate', 'Median', 'Worst', 'Thin sample', 'Back-test'],
  },
  entry_E1: {
    headline: 'Rule E1: Support starter',
    body:
      'This rule looks for a stock that has fallen a long way and is now sitting close to a support level, a price where it has stopped falling before. A trader following it would start with a small first position of one third and place a stop just under the support. If the floor breaks, the stop closes the trade.',
    takeaway: 'The idea is to buy near a floor with a clear place to be wrong. Floors can still break.',
    terms: ['Support', 'Stop-loss (stop)', 'Position size (1/3)'],
  },
  entry_E2: {
    headline: 'Rule E2: Flush add',
    body:
      'A flush is a sharp drop on heavy volume, as if everyone who wanted out sold at once. This rule waits for the next close after a flush and only goes ahead if the price holds above the flush day\'s low. The thinking is that the panic selling may be over. Sometimes it is not.',
    takeaway: 'It needs two things: a panic day, then a calmer day that holds the low.',
    terms: ['Flush', 'Volume'],
  },
  entry_E3: {
    headline: 'Rule E3: Quiet base, then spark',
    body:
      'A quiet base is a stretch of low volume with the price sitting near its lows. This rule waits for the stock to wake up: the price closes clearly above the quiet range, and volume is higher than usual. It tries to catch the start of a move after a calm period.',
    takeaway: 'Calm first, then a push with volume behind it. A push without volume is easier to fake.',
    terms: ['Quiet base', 'Volume vs average'],
  },
  entry_E4: {
    headline: 'Rule E4: Campaign start',
    body:
      'This rule needs delivery % and bulk-deal data. It looks for a big jump day backed by large buying or very low delivery. Many stock sources, including Yahoo, do not provide that data. When it is missing the rule cannot be tested, so it shows as not applicable instead of guessing.',
    takeaway: 'No data means no test. That is more honest than making up a result.',
    terms: ['Ignition', 'Delivery %', 'Bulk / block deal'],
  },
  exits: {
    headline: 'Exit rules: deciding how a trade ends',
    body:
      'Exit rules are chosen before buying. Targets are prices where a third of the position is sold to take profit, one third at a time. The stop-loss closes the whole trade if the price falls to it. A trailing stop follows the price up and never moves down. A time stop closes the trade if nothing has happened after a set number of days.',
    takeaway: 'Beginners often plan the entry and forget the exit. The exit is what limits the damage.',
    quiz: { question: 'What is the difference between a stop and a trailing stop?', answer: 'A stop stays at one price. A trailing stop moves up as the price rises, so it protects profit that has already built up.' },
    terms: ['Target', 'Stop-loss (stop)', 'Trailing stop', 'Time stop', 'Ceiling'],
  },
  trade_log: {
    headline: 'Reading the back-test trade log',
    body:
      'Each row is one pretend trade the rules would have made in this stock\'s past. Entry and Exit show the dates and prices. Why it ended says whether it hit a target, the stop, the trailing stop or the time limit. Return is the gain or loss as a percent of the entry price. Costs and slippage are not included, so real results would be a little worse.',
    takeaway: 'Look at why trades ended, not only the returns. Many stop exits in a row tells you something.',
    terms: ['Back-test', 'Return', 'Why it ended', 'Trailing stop'],
  },
  lab_numbers: {
    headline: 'What the stat cards mean',
    body:
      'These cards summarise every trade the lab took, after costs. Trades is how many. Win rate is how many made money. Median is the middle result. Worst and Best are the extremes. Max drop is the biggest fall from a peak while the pretend money was invested. Everything here describes the past.',
    takeaway: 'Read the number of trades first. With fewer than 8, every other card can be luck.',
    terms: ['Trades', 'Win rate', 'Median', 'Drawdown / max drop', 'Expectancy', 'Profit factor'],
  },
  lab_equity: {
    headline: 'The story of the money-over-time chart',
    body:
      'Both lines start at 100. The coloured line is the pretend money if the rules had been followed. The grey dashed line is simply buying on day one and holding. Where the coloured line sits above the grey one, the rules did better. The pink area underneath is the drop from the best level so far: the deeper it goes, the more painful the ride.',
    takeaway: 'A rule is only worth the effort if it beats doing nothing, without a ride too rough to stomach.',
    terms: ['Equity curve', 'Buy and hold', 'Drawdown / max drop'],
  },
  lab_costs: {
    headline: 'What costs and slippage do',
    body:
      'Every buy and sell has a fee, and the price you actually get is often slightly worse than the one you saw. Those are brokerage and slippage. Each trade is charged both ways, so a small gain can shrink to nothing. The lab lets you add costs to see how much of the result survives.',
    takeaway: 'If a rule only works with zero costs, it probably does not work.',
    terms: ['Brokerage and costs', 'Slippage'],
  },
  lab_trades: {
    headline: 'Reading the trade list',
    body:
      'Every signal the rules produced is listed, even ones that were not taken. A grey row was skipped, usually because the pretend money was already in another trade. Bought and Sold are the dates, Days is how long it was held, and Return is after costs. Why it ended tells you which exit closed it.',
    takeaway: 'Skim the grey rows too. Skipped trades are part of the honest picture.',
    terms: ['Why it ended', 'Return', 'Position size'],
  },
  lab_real: {
    headline: 'Is this real, or just luck?',
    body:
      'A good-looking back-test can still be luck. The earlier-versus-later split checks whether the rule worked in both halves of the history. The random-luck check asks how often random entry days did as well. The fragility grid asks whether the result survives small changes to the settings. Trying many settings makes a lucky result more likely to appear, so the tries counter keeps count.',
    takeaway: 'Passing these checks is encouraging. It is never proof.',
    quiz: { question: 'Why does trying 50 different settings make the best result less trustworthy?', answer: 'With enough tries, some combination will look great by chance. You picked it because it looked best, not because it is reliably good.' },
    terms: ['Overfitting (curve fitting)', 'Earlier vs later (out-of-sample)', 'Random-luck check', 'Sensitivity'],
  },
}

/** The standard note for a section. Always complete: it never has an empty headline or body. */
export function staticNote(id: SectionId): Note {
  const s = SPECS[id]
  return {
    id, origin: 'template', headline: s.headline, body: s.body, numbers: s.numbers ?? [], story: [],
    takeaway: s.takeaway, quiz: s.quiz ?? null, terms: s.terms ?? [],
  }
}

export const STATIC_IDS: readonly SectionId[] = ALL_IDS

/** "How to read this chart": one line per piece of the main chart. Static, so it is always there. */
export interface LegendItem { key: string; name: string; text: string }
export const CHART_LEGEND: LegendItem[] = [
  { key: 'candle', name: 'Candles', text: 'One candle is one trading day. Green means the price closed higher than it opened. Red means it closed lower. The thin lines show the day\'s highest and lowest price.' },
  { key: 'ma20', name: 'MA20 (blue line)', text: 'The average closing price of the last 20 days. It smooths out noise. Price above it means recent buyers are ahead.' },
  { key: 'ma50', name: 'MA50 (grey dashed line)', text: 'The same idea over 50 days, so it moves more slowly. When price is above both, the stock has been rising lately. Below both, falling.' },
  { key: 'vol', name: 'Volume bars', text: 'The bars at the bottom show how many shares traded each day. A tall bar is an unusually busy day. Big moves on tall bars carry more weight than big moves on tiny ones.' },
  { key: 'flags', name: 'Flags', text: 'Small letters and shapes mark days with a pattern, such as a sudden jump or a sharp drop. Hover one to read what it means. They are patterns, not proof of anything.' },
  { key: 'zones', name: 'Buy zone and sell zone', text: 'The green band is where the rules would consider a small first buy. The red band is where past rallies stalled. Both move day by day as new prices arrive.' },
  { key: 'levels', name: 'Dashed horizontal lines', text: 'Support lines (green) are prices where the stock stopped falling before. Resistance lines (red) are prices where it stopped rising. The dotted red STOP line is where a trade would be closed.' },
  { key: 'replay', name: 'Replay', text: 'Press Replay to watch the chart build day by day, as it looked then. It shows only what was known on each day, which is the fair way to judge a rule.' },
]
