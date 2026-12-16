# CostQuote accuracy experiment

Model: claude-haiku-5-5. Calls: 200 (100 learn, 100 test). Total cost: $0.0309. 

| template | effort | n | costquote_median_ape | naive_median_ape | coverage_p10_p90 | costquote_bias |
| --- | --- | --- | --- | --- | --- | --- |
| extract | high | 10 | 2.3 | 368.7 | 100.0 | 0.8 |
| extract | low | 10 | 7.1 | 368.7 | 60.0 | -7.1 |
| qa | high | 10 | 8.6 | 343.4 | 80.0 | 2.0 |
| qa | low | 10 | 13.4 | 319.6 | 80.0 | 4.4 |
| reasoning | high | 10 | 15.7 | 74.7 | 70.0 | -2.4 |
| reasoning | low | 10 | 17.0 | 72.3 | 80.0 | 9.1 |
| summarize | high | 10 | 37.8 | 138.6 | 60.0 | -7.9 |
| summarize | low | 10 | 20.8 | 122.4 | 70.0 | 20.1 |
| triage | high | 10 | 9.0 | 328.0 | 90.0 | 5.1 |
| triage | low | 10 | 6.3 | 359.5 | 60.0 | -6.3 |
| ALL | ALL | 100 | 11.6 | 293.0 | 75.0 | 0.8 |
