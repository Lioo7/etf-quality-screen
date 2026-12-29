# Review packet: a quality-growth stock screen

Thank you for reading this. It takes about 15 minutes and needs no technical knowledge.

This is a personal project that filters the companies in the Nasdaq-100 (through the QQQ
fund) and the S&P 500 down to a short list worth researching. So far only its author has
reviewed the rules. The aim of this packet is to find what they get wrong.

> **This is not investment advice.** The screen is not backtested, and there is no
> evidence yet that the companies that pass do better than the ones that don't.

## What to read

1. [The method on one page](methodology.md): what is checked, and in what order.
2. [The latest shortlist](shortlist.md): 11 companies out of 518, with the state of the data.
3. [Three worked examples](examples.md): one pass, one near miss, one rejection.
4. [Known limitations](limitations.md): what we already know is weak.
5. [The feedback form](feedback.md): copy it and fill in what you can.

![Quality-growth stock screen poster: four first checks (Rule of 40, price to
sales, PEG, stock pay), quality checks (net debt, goodwill, earnings quality), a
3-year check, the three results (PASS, WATCHLIST, REJECTED), and warnings that
never change a result.](../architecture.png)

The poster leaves out the separate route for loss-making companies.

## The five questions

1. Is stock-based compensation above 15% of revenue a reason to reject a company, or only
   a warning? Why that number? Does it matter whether the share is falling because revenue
   grows faster?
2. A company passes PEG but fails the price-to-sales limit, as Visa does. Should it be
   blocked?
3. A cyclical company passes near peak profits, as Sandisk does. Is a warning enough, or
   should it be kept off the list?
4. Which important check is missing?
5. Before buying a company from this list, what would you check first by hand?

Short answers are fine, and so is "I don't know". Disagreement is the most useful reply.
