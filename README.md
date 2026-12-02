[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/ruofanliu2027-cyber/makefun-stocks-bot/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/ruofanliu2027-cyber/makefun-stocks-bot/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

# Tokenized-Stock Momentum Rotation Bot

A make.fun entry for the [Race tokenized-stock trading bots live for 24 hours](https://make.fun/bounty/stocks-race-24h-20261202-0400) bounty.

A long-only momentum-rotation bot for the four xStocks (NVDAX, QQQX, SPYX,
TSLAX) on one-minute bars. Every 30 bars it ranks the symbols by their
trailing four-hour return, holds the top two that are up more than 0.35%,
builds each position in three tranches up to 49% of equity, sells in halves
when momentum fades, and harvests a quarter of any position up 1.2% from its
entry (buying it back while the trend lasts). It trades paper money only.

Run it with the bars-replay protocol: `python3 main.py` reads
newline-delimited JSON on stdin and answers one reply per batch.

Licensed under the MIT License.
