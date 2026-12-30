# Test scripts of the swing rules

The scripts behind `research/swing_*_2026-12-30.md` and the last lines of `research/ideas_log.md`, as they were run: short, written once, kept so that a
result can be checked again. The program itself does not use them.

- `swing_rules/`: how the rule "own strength", the two brakes, the gold and the overnight fund were chosen. `swing_loss/`: ideas against swing losses, sectors,
  falls with and without news, the stop-loss in the whole setup (`full.py`, `full2.py`, `full3.py`).
- They read price tables of 2005 to 2026 from the folder in the environment variable `LAB_TESTS` (`swhy/wide_names.pkl`, `swhy/nifty_long.pkl`, ...). The tables are
  made from NSE's daily files, about 600 MB, and are not in the repository.
- Left out: scripts that name our own trades or private people.
