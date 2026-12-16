# CostQuote accuracy experiment

Model: claude-sonnet-5-5. Calls: 400 (200 learn, 200 test). Total cost: $0.9113. 

| template | effort | n | costquote_median_ape | naive_median_ape | prompt_mean_median_ape | interval_coverage | costquote_bias | interval_width_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| extract | high | 20 | 1.6 | 264.4 | 1.6 | 85.0 | 0.8 | 8 |
| extract | low | 20 | 3.1 | 264.4 | 3.8 | 95.0 | -0.0 | 10 |
| qa | high | 20 | 22.5 | 148.1 | 63.9 | 90.0 | 22.5 | 264 |
| qa | low | 20 | 32.3 | 73.9 | 34.1 | 80.0 | 23.1 | 134 |
| reasoning | high | 20 | 7.1 | 74.1 | 7.2 | 90.0 | -3.7 | 64 |
| reasoning | low | 20 | 24.1 | 51.2 | 26.9 | 60.0 | -19.2 | 57 |
| summarize | high | 20 | 20.3 | 54.9 | 19.3 | 80.0 | 9.0 | 63 |
| summarize | low | 20 | 17.0 | 77.9 | 20.8 | 80.0 | -12.0 | 60 |
| triage | high | 20 | 28.8 | 178.1 | 40.7 | 60.0 | -27.0 | 83 |
| triage | low | 20 | 5.9 | 186.5 | 10.7 | 90.0 | 0.6 | 66 |
| ALL | ALL | 200 | 11.8 | 135.6 | 16.8 | 81.0 | -1.1 | 64 |
