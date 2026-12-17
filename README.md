# Small College Bracket Watch data

Data feed for the **Small College Bracket Watch** app on the Glance Developer Network
(192x32): NCAA Division II men's and women's basketball, the projected field of 64
(8 regions of 8).

- `model/` computes each team's NPI exactly the NCAA way from final scores
  (ncaa.com scoreboards), then simulates the rest of the season 2,500 times:
  remaining games, every conference tournament in its 2027 format, then the
  NPI-only selection (automatic bids + at-large).
- Builds run when there are new or corrected finals, a schedule or rules-file
  change, or on the first run after 6 AM ET. Final scores only, no live scores.
- Output (branch `feed`, latest only):
  - `feed_m.json`, `feed_w.json`: the app feed (odds, field lists, LED logos).
  - `d2-men.json`, `d2-women.json`: the full boards.

`tools/make_logos.py` (run locally) renders the LED logos into `model/logos.json`
(replacement art for a few schools is kept locally in `tools/logo_alt/`, not in this repo).
