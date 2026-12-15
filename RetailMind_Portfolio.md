# RetailMind AI | Portfolio materials

## Project summary

I built a local analytics application that turns retail questions into validated SQL, checks the results against the transaction ledger and exports management reports. I used the UCI Online Retail dataset to investigate why a sales increase coincided with a lower average order value. I also compared two local language models and measured how often the application corrected their plans.

## Résumé bullets

- Built a Python and LangGraph analytics application for 541,909 retail transaction lines, combining local Qwen inference, parameterised SQL, multi-turn comparisons and reconciled PDF, PowerPoint and Excel reports.
- Benchmarked Qwen 2.5 1.5B and 7B on eight rule-covered queries. Measured 5/8 and 6/8 correct initial plans respectively, with all eight final answers matching independent aggregations after validation and correction.
- Evaluated five forecasting methods using chronological validation and holdout periods. Added a backtest view reporting a 40.8% shortfall in the selected baseline’s 13-week forecast.

## LinkedIn draft

What happens when sales rise by 30.7% but the average order gets smaller?

That question became my starting point for RetailMind AI, a local analytics project built with Python, LangGraph, SQLite and Qwen.

I used 541,909 transaction lines from UCI’s Online Retail dataset. From October to November 2011, invoice count increased by 35.7% while average order value fell by 3.7%. The application lets you inspect the calculation, compare markets and export a management report.

One lesson came from testing the forecasting models. A four-week average won on validation and still underestimated the next 13 weeks by 40.8%. I kept the backtest visible alongside the forecast so anyone reading the dashboard can see how much confidence to place in it.

I’m interested in applying the same approach to manufacturing analytics, particularly questions about inspection quality and changes in rejection rates across shifts.

#AppliedAI #AgenticAI #Python #LangGraph #DataScience

## Suggested repository description

Local retail analytics with Qwen, LangGraph, validated SQL, forecasting backtests, report exports and model monitoring.

## Interview opener

“My background is in computer vision and AI. I built RetailMind to practise the part of AI engineering that comes after a model gives an answer. How do we know it used the right filters, whether the numbers add up, and when a baseline is the better choice? I can demonstrate all three using one historical retail dataset.”
