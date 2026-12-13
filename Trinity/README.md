# Trinity

Posts every new post from the **New Beats** blog on prodbymorpheus.com to a Discord channel, with a link back to the site.

Feed: `https://www.prodbymorpheus.com/new-beats?format=rss`

## Setup (about 10 minutes)

1. **Create the webhook in Discord**
   Server Settings → Integrations → Webhooks → New Webhook
   - Name: `Trinity`, upload an avatar
   - Choose the channel (e.g. `#new-drops`)
   - Click **Copy Webhook URL**. Keep it secret, because anyone who has it can post in the channel.

2. **Create a GitHub repo** called `trinity` and upload `trinity.py`, `README.md` and the folder `.github/workflows/trinity.yml`.
   - **Public** repo: Actions are free with no limit.
   - **Private** repo: the free plan includes 2,000 Actions minutes a month. Every 20 min uses about 2,200, so change the cron to `*/30`.

3. **Add the secret**
   Repo → Settings → Secrets and variables → Actions → *New repository secret*
   - `DISCORD_WEBHOOK_URL` = the webhook URL

   Optional, under the *Variables* tab:
   - `TRINITY_AVATAR_URL` = link to an avatar image (otherwise the webhook avatar is used)
   - `FEED_URL` = a different feed

4. **First run**: Actions tab → *Trinity* → **Run workflow**.
   The first run only remembers the posts that already exist and posts nothing.
   After that, publish a test post in Squarespace and either wait up to 20 min or start the workflow by hand.

## Notes
- GitHub turns off scheduled workflows after **60 days with no repo activity**. Each new post creates a commit, which counts as activity. If you don't post for two months, re-enable the workflow in the Actions tab.
- Posts that are only scheduled in Squarespace show up once they go live.
- If you want to repost all existing posts once, run it with the env var `ANNOUNCE_EXISTING=1` and delete `seen.json` first.
