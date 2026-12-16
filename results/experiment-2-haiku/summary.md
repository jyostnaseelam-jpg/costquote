# CostQuote accuracy experiment

Model: claude-haiku-5-5. Calls: 400 (200 learn, 200 test). Total cost: $0.0620. 

| template | effort | n | costquote_median_ape | naive_median_ape | prompt_mean_median_ape | interval_coverage | costquote_bias | interval_width_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| extract | high | 20 | 1.6 | 393.8 | 1.6 | 100.0 | 0.8 | 14 |
| extract | low | 20 | 5.1 | 386.4 | 4.6 | 95.0 | -0.8 | 17 |
| qa | high | 20 | 26.1 | 246.1 | 48.5 | 75.0 | 13.5 | 149 |
| qa | low | 20 | 35.5 | 266.5 | 34.6 | 90.0 | -6.1 | 158 |
| reasoning | high | 20 | 12.4 | 75.2 | 9.0 | 85.0 | 3.1 | 65 |
| reasoning | low | 20 | 26.1 | 63.6 | 25.2 | 50.0 | -18.6 | 53 |
| summarize | high | 20 | 16.0 | 104.2 | 9.7 | 90.0 | 10.2 | 187 |
| summarize | low | 20 | 15.2 | 132.2 | 15.9 | 90.0 | -3.3 | 54 |
| triage | high | 20 | 24.9 | 350.6 | 34.4 | 95.0 | -6.7 | 135 |
| triage | low | 20 | 8.6 | 358.2 | 9.8 | 90.0 | 2.2 | 45 |
| ALL | ALL | 200 | 13.3 | 243.3 | 15.8 | 86.0 | 0.5 | 62 |
