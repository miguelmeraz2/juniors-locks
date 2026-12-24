# v0.21.38: college football refreshes work again

- **Why they failed:** CollegeFootballData's free key allows 1,000 requests a month. The 30-minute refresh asked it twice every time and the full refresh asked about 19 more times, so December's requests ran out late on December 23. Every request after that was refused (HTTP 429).
- **What it broke:** team and player updates, and also the sportsbook lines, kickoff times and our numbers on the college games.
- **Far fewer requests:** a file is downloaded only when it can have changed. Finished weeks and finished seasons are never asked for again. In season that is fewer than 10 requests a day instead of about 110.
- **ESPN is the backup:** kickoffs, matchups and DraftKings lines for coming games now come from ESPN's free scoreboard on every refresh.
- **A refused download no longer wipes the page.** The saved copy is used if it has every finished game. If games are missing, the job still fails.
- **The refresh history shows the real reason** a job failed instead of "CalledProcessError".

Files: `model/cfbd.py` (new), `model/cfb.py`, `model/cfb_players.py`, `model/cfb_picks.py`, `model/refresh_all.py`, `tests/test_cfb_refresh.py`.
