# Junior's Locks on the web (v0.21.10)

The site runs on **GitHub Pages** at **https://juniorslocks.com** (and `www.juniorslocks.com`).
The custom domain is set in the repo under **Settings → Pages → Custom domain**, with **Enforce HTTPS** on.
Because the site is published by a GitHub Actions workflow, no `CNAME` file is needed; the setting lives on GitHub.
The old `github.io` address redirects to the new domain.
A GitHub Actions workflow (`.github/workflows/site.yml`) refreshes the data and republishes the site, so your Mac doesn't need to be on.

| When (Pacific) | What refreshes | Time |
|---|---|---|
| Every day around 5 AM | Everything: NFL, NBA, CFB and CDL models, players, projections, Kalshi picks | about 3 min |
| Every 30 min, 6 AM to midnight | Kalshi prices, injuries, picks and parlays (every job named `picks…`) | about 1 min |
| Any time you want | Open GitHub, go to **Actions → Refresh and publish site → Run workflow**, and choose quick or full | |

The scores and game cards on the Games pages still load live from ESPN in your browser, as they do now.

## What is published and what isn't
- Published: the pages, scripts, styles and the model result files (`model/*_results.json`).
- Never published: Python code, `.command` scripts, tests, caches, private logs, your CFBD key and your Liquipedia contact. The key and the contact are stored as GitHub **secrets**. The CDL team logos aren't published either (the logo downloader says they're for local use only), so the hosted CDL pages show the three-letter team badges.
- Every page tells search engines not to index it, and robots.txt blocks crawlers. Anyone who has the link can still open the site, though.
- You can add it to your phone's home screen: in Safari, tap Share, then **Add to Home Screen**.

## Your secrets
| Secret name | Value | Without it |
|---|---|---|
| `CFBD_API_KEY` | your CollegeFootballData key | College football data isn't refreshed |
| `CDL_CONTACT` | the email or URL you gave Liquipedia | CDL data isn't refreshed |

If either secret is missing or a source is down, that one job keeps its last good data and the rest still publish. The run's **Summary** page on GitHub lists each job and any error, and so does the site's **Data status** page.

## Where the data lives
Each refresh saves the newest result files to a branch called `site-data`, so the next run starts from them. That branch always holds a single commit, so it never grows.

## Running it on the Mac still works
Nothing changed locally. `bash serve.command` and the `refresh_*.command` scripts work exactly as before.
