# IVE: Illiquid Valuation Engine

IVE values fixed-income instruments that trade rarely or not at all, estimating a fair yield and price for every bond as of a date from sparse trade prints, the risk-free curve and issuer ratings. Each point estimate comes with calibrated prediction intervals, a confidence grade and explicit flags when the data is too thin to support a claim.

Run: `make run`

This builds the container and runs the end-to-end demo. Full documentation (architecture, execution flow, data contract and all run commands) follows in a later revision.
