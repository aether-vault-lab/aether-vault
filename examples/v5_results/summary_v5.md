# Aether Vault v5 results (data through 2026-11-26, 478 Coinbase assets incl. delisted)
N=400 random candidates per variant per seed; seeds [42, 1, 2]. $10k start. Fees 0.40%+0.10%; tax ST 37%/LT 23.8%.

## Walk-forward, 2019-01-01..end, mean over seeds
| variant | cagr_after_tax | max_drawdown | trades | btc_equiv_after_tax | obj |
|---|---|---|---|---|---|
| cycle_only (BTC<->cash) | 0.4119 | 0.6994 | 4.6667 | 2.5515 | 0.2715 |
| cycle+alts (Coinbase incl. delisted) | 0.2825 | 0.7772 | 218.3333 | 1.2374 | 0.0995 |
| cycle+alts (early: Binance.US before Coinbase listing) | 0.287 | 0.8249 | 265.0 | 1.8387 | 0.0885 |
| alts_only on BTC hold (no cycle) | 0.203 | 0.8525 | 196.6667 | 0.7171 | 0.0076 |

## Walk-forward per seed
| variant | seed | cagr_after_tax | max_drawdown | trades | end_value_after_tax | btc_equiv_after_tax | pct_days_no_trade |
|---|---|---|---|---|---|---|---|
| cycle_only (BTC<->cash) | 42 | 0.4214 | 0.6591 | 6 | 160908.07 | 2.6598 | 99.8 |
| cycle+alts (Coinbase incl. delisted) | 42 | 0.2115 | 0.76 | 193 | 45533.23 | 0.7527 | 97.3 |
| cycle+alts (early: Binance.US before Coinbase listing) | 42 | 0.1941 | 0.867 | 308 | 40629.49 | 0.6716 | 95.9 |
| alts_only on BTC hold (no cycle) | 42 | 0.2068 | 0.8279 | 154 | 44160.98 | 0.73 | 98.0 |
| cycle_only (BTC<->cash) | 1 | 0.372 | 0.7667 | 1 | 121668.88 | 2.0112 | 100.0 |
| cycle+alts (Coinbase incl. delisted) | 1 | 0.343 | 0.8254 | 257 | 102791.75 | 1.6992 | 96.7 |
| cycle+alts (early: Binance.US before Coinbase listing) | 1 | 0.5117 | 0.7671 | 225 | 261825.73 | 4.328 | 96.9 |
| alts_only on BTC hold (no cycle) | 1 | 0.1772 | 0.8866 | 257 | 36300.42 | 0.6001 | 96.6 |
| cycle_only (BTC<->cash) | 2 | 0.4422 | 0.6723 | 7 | 180490.52 | 2.9835 | 99.8 |
| cycle+alts (Coinbase incl. delisted) | 2 | 0.2931 | 0.7463 | 205 | 76233.7 | 1.2602 | 97.3 |
| cycle+alts (early: Binance.US before Coinbase listing) | 2 | 0.1551 | 0.8405 | 262 | 31250.23 | 0.5166 | 96.5 |
| alts_only on BTC hold (no cycle) | 2 | 0.2249 | 0.8429 | 179 | 49669.94 | 0.8211 | 97.6 |

## Static split (train 2016-03..2021, validate 2022-23, holdout 2024..)
| period | variant | seed | cagr_after_tax | max_drawdown | trades | end_value_after_tax | btc_equiv_after_tax |
|---|---|---|---|---|---|---|---|
| train | cycle_only (BTC<->cash) | 42 | 1.6178 | 0.6243 | 7 | 2744281.51 | 45.3633 |
| validation | cycle_only (BTC<->cash) | 42 | -0.0636 | 0.6715 | 1 | 8770.93 | 0.145 |
| holdout | cycle_only (BTC<->cash) | 42 | 0.0859 | 0.5308 | 1 | 12701.82 | 0.21 |
| train | cycle+alts (Coinbase incl. delisted) | 42 | 1.6937 | 0.6359 | 80 | 3241940.03 | 53.5897 |
| validation | cycle+alts (Coinbase incl. delisted) | 42 | 0.192 | 0.7126 | 42 | 14198.31 | 0.2347 |
| holdout | cycle+alts (Coinbase incl. delisted) | 42 | -0.0308 | 0.672 | 75 | 9130.78 | 0.1509 |
| train | cycle+alts (early: Binance.US before Coinbase listing) | 42 | 1.5041 | 0.6359 | 74 | 2117937.95 | 35.0098 |
| validation | cycle+alts (early: Binance.US before Coinbase listing) | 42 | 0.192 | 0.7126 | 42 | 14198.31 | 0.2347 |
| holdout | cycle+alts (early: Binance.US before Coinbase listing) | 42 | -0.0308 | 0.672 | 75 | 9130.78 | 0.1509 |
| train | alts_only on BTC hold (no cycle) | 42 | 1.2129 | 0.8676 | 88 | 1029435.66 | 17.0167 |
| validation | alts_only on BTC hold (no cycle) | 42 | 0.192 | 0.7126 | 42 | 14198.31 | 0.2347 |
| holdout | alts_only on BTC hold (no cycle) | 42 | -0.0308 | 0.672 | 75 | 9130.78 | 0.1509 |
| train | cycle_only (BTC<->cash) | 1 | 1.6369 | 0.6243 | 7 | 2862657.79 | 47.3201 |
| validation | cycle_only (BTC<->cash) | 1 | -0.0636 | 0.6715 | 1 | 8770.93 | 0.145 |
| holdout | cycle_only (BTC<->cash) | 1 | 0.0859 | 0.5308 | 1 | 12701.82 | 0.21 |
| train | cycle+alts (Coinbase incl. delisted) | 1 | 1.4045 | 0.6227 | 75 | 1671376.76 | 27.6281 |
| validation | cycle+alts (Coinbase incl. delisted) | 1 | 0.0352 | 0.6826 | 41 | 10714.91 | 0.1771 |
| holdout | cycle+alts (Coinbase incl. delisted) | 1 | -0.0874 | 0.6238 | 55 | 7668.49 | 0.1268 |
| train | cycle+alts (early: Binance.US before Coinbase listing) | 1 | 1.4045 | 0.6227 | 75 | 1671376.76 | 27.6281 |
| validation | cycle+alts (early: Binance.US before Coinbase listing) | 1 | 0.0352 | 0.6826 | 41 | 10714.91 | 0.1771 |
| holdout | cycle+alts (early: Binance.US before Coinbase listing) | 1 | -0.0874 | 0.6238 | 55 | 7668.49 | 0.1268 |
| train | alts_only on BTC hold (no cycle) | 1 | 1.2516 | 0.8764 | 81 | 1139186.82 | 18.8309 |
| validation | alts_only on BTC hold (no cycle) | 1 | -0.0607 | 0.7314 | 41 | 8825.55 | 0.1459 |
| holdout | alts_only on BTC hold (no cycle) | 1 | -0.3955 | 0.8691 | 54 | 2320.6 | 0.0384 |
| train | cycle_only (BTC<->cash) | 2 | 1.6196 | 0.6243 | 11 | 2755025.62 | 45.5409 |
| validation | cycle_only (BTC<->cash) | 2 | -0.0636 | 0.6715 | 1 | 8770.93 | 0.145 |
| holdout | cycle_only (BTC<->cash) | 2 | 0.0859 | 0.5308 | 1 | 12701.82 | 0.21 |
| train | cycle+alts (Coinbase incl. delisted) | 2 | 1.4626 | 0.6205 | 85 | 1920865.12 | 31.7522 |
| validation | cycle+alts (Coinbase incl. delisted) | 2 | -0.0068 | 0.7942 | 59 | 9865.5 | 0.1631 |
| holdout | cycle+alts (Coinbase incl. delisted) | 2 | -0.2225 | 0.7417 | 82 | 4817.32 | 0.0796 |
| train | cycle+alts (early: Binance.US before Coinbase listing) | 2 | 1.5278 | 0.6205 | 91 | 2237462.19 | 36.9856 |
| validation | cycle+alts (early: Binance.US before Coinbase listing) | 2 | -0.0068 | 0.7942 | 59 | 9865.5 | 0.1631 |
| holdout | cycle+alts (early: Binance.US before Coinbase listing) | 2 | -0.2225 | 0.7417 | 82 | 4817.32 | 0.0796 |
| train | alts_only on BTC hold (no cycle) | 2 | 1.287 | 0.8628 | 69 | 1247762.75 | 20.6257 |
| validation | alts_only on BTC hold (no cycle) | 2 | -0.0001 | 0.6859 | 43 | 9997.44 | 0.1653 |
| holdout | alts_only on BTC hold (no cycle) | 2 | -0.2209 | 0.755 | 55 | 4845.67 | 0.0801 |

## References
| period | strategy | cagr_after_tax | max_drawdown | trades | end_value_after_tax | btc_equiv_after_tax |
|---|---|---|---|---|---|---|
| wf2019 | Buy&hold BTC | 0.372 | 0.7667 | 1 | 121668.88 | 2.0112 |
| wf2019 | Fixed textbook cycle rule (no fitting) | 0.3119 | 0.8159 | 6 | 85440.14 | 1.4123 |
| wf2019 | PERFECT HINDSIGHT BTC tops/bottoms (unattainable) | 0.8924 | 0.5418 | 9 | 1544731.98 | 25.5346 |
| wf2020 | Buy&hold BTC | 0.3144 | 0.7667 | 1 | 65995.83 | 1.0909 |
| wf2020 | Fixed textbook cycle rule (no fitting) | 0.2509 | 0.8116 | 6 | 46878.34 | 0.7749 |
| wf2020 | PERFECT HINDSIGHT BTC tops/bottoms (unattainable) | 0.8391 | 0.3912 | 7 | 670419.96 | 11.0821 |
| full | Buy&hold BTC | 0.5434 | 0.838 | 1 | 1056316.51 | 17.4611 |
| full | Fixed textbook cycle rule (no fitting) | 0.4086 | 0.8068 | 13 | 395969.6 | 6.5454 |
| full | PERFECT HINDSIGHT BTC tops/bottoms (unattainable) | 1.2368 | 0.554 | 12 | 56785431.5 | 938.6709 |
| train | Buy&hold BTC | 1.1226 | 0.838 | 1 | 807459.0 | 13.3474 |
| train | Fixed textbook cycle rule (no fitting) | 0.8118 | 0.8035 | 12 | 320508.66 | 5.2981 |
| train | PERFECT HINDSIGHT BTC tops/bottoms (unattainable) | 2.2182 | 0.554 | 9 | 9154006.34 | 151.317 |
| validation | Buy&hold BTC | -0.0636 | 0.6715 | 1 | 8770.93 | 0.145 |
| validation | Fixed textbook cycle rule (no fitting) | -0.0636 | 0.6715 | 1 | 8770.93 | 0.145 |
| validation | PERFECT HINDSIGHT BTC tops/bottoms (unattainable) | 0.4919 | 0.2008 | 2 | 22221.78 | 0.3673 |
| holdout | Buy&hold BTC | 0.0859 | 0.5308 | 1 | 12701.82 | 0.21 |
| holdout | Fixed textbook cycle rule (no fitting) | 0.0859 | 0.5308 | 1 | 12701.82 | 0.21 |
| holdout | PERFECT HINDSIGHT BTC tops/bottoms (unattainable) | 0.3545 | 0.2817 | 2 | 24121.78 | 0.3987 |

## Cycle signal event study (textbook thresholds)
| rule | kind | data_from | events_with_data | flagged | episodes | false_alarm_episodes | published |
|---|---|---|---|---|---|---|---|
| mvrv_z>7 | top | 2011-07-18 | 8 | 5 | 4 | 0 | 2019 |
| mvrv>3.7 | top | 2011-01-01 | 8 | 5 | 5 | 0 | 2018 |
| mayer>2.4 | top | 2011-02-03 | 8 | 6 | 6 | 1 | 2017 |
| pi_cycle_cross | top | 2011-07-03 | 8 | 5 | 4 | 0 | 2019 |
| puell>4 | top | 2011-07-18 | 8 | 4 | 4 | 1 | 2019 |
| fng>=90 | top | 2018-02-01 | 4 | 2 | 4 | 2 | 2018 |
| funding_ann>50% | top | 2019-05-05 | 4 | 2 | 4 | 2 | 2019 |
| halving+365..560d | top | 2012-11-28 | 8 | 5 | 4 | 0 | 2020 |
| mvrv_z<0 | bottom | 2011-07-18 | 7 | 4 | 7 | 2 | 2019 |
| mvrv<1 | bottom | 2011-01-01 | 7 | 4 | 7 | 2 | 2018 |
| mayer<0.8 | bottom | 2011-02-03 | 7 | 5 | 15 | 8 | 2017 |
| price<200wMA | bottom | 2014-05-18 | 5 | 3 | 8 | 5 | 2017 |
| puell<0.5 | bottom | 2011-07-18 | 7 | 5 | 10 | 5 | 2019 |
| fng<=10 | bottom | 2018-02-01 | 4 | 3 | 12 | 9 | 2018 |
| funding_ann<-10% | bottom | 2019-05-05 | 3 | 3 | 9 | 6 | 2019 |
| drawdown>75% | bottom | 2011-01-01 | 7 | 3 | 4 | 1 | 2015 |
| halving-600..-450d | bottom | 2011-01-01 | 7 | 3 | 4 | 1 | 2020 |

## Sample run 2020-01-01..2026-11-26: cycle_only (BTC<->cash), seed 42
| strategy | start | end | years | end_value_pretax | end_value_after_tax | cagr_pretax | cagr_after_tax | max_drawdown | sharpe | trades | trades_per_year | pct_days_no_trade | taxes_total | fees_and_slippage | btc_equiv_pretax | btc_equiv_after_tax | taxes_paid_during | tax_due_if_liquidated_today |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Sample: cycle_only (BTC<->cash) (seed 42, WF refit yearly) | 2020-01-01 | 2026-11-26 | 6.9 | 104763.66 | 85940.62 | 0.4054 | 0.3657 | 0.6617 | 0.908 | 6 | 0.9 | 99.8 | 23729.91 | 293.55 | 1.7318 | 1.4206 | 5430.37 | 18299.54 |
| Buy&hold BTC | 2020-01-01 | 2026-11-26 | 6.9 | 83904.45 | 65995.83 | 0.3609 | 0.3144 | 0.7667 | 0.819 | 1 | 0.1 | 100.0 | 17489.59 | 49.95 | 1.387 | 1.0909 | 0.16 | 17489.43 |