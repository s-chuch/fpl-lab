# Outside timer

GitHub often runs scheduled workflows hours late. This small Cloudflare Worker asks GitHub every 15 minutes to run `timer.yml`, which starts a refresh or the live loop only when one is due. It is free, and GitHub's own schedule stays on as a backup.

## 1. Make the GitHub token

1. Open <https://github.com/settings/personal-access-tokens/new?name=FPL+Lab+timer&target_name=s-chuch&expires_in=366&actions=write>.
2. Repository access: choose **Only select repositories**, then `fpl-lab`.
3. Permissions: check that **Actions** is **Read and write**. Add nothing else (GitHub adds Metadata itself).
4. Tap **Generate token** and copy it. Do not paste it in a chat, an issue or a file.

## 2. Put the timer on Cloudflare

1. Make a free account at <https://dash.cloudflare.com/sign-up>.
2. Open <https://deploy.workers.cloudflare.com/?url=https://github.com/s-chuch/fpl-lab/tree/main/timer>.
3. Connect GitHub when asked. Cloudflare makes a small new repository in your account for its copy of the timer.
4. Paste the token in the `GITHUB_TOKEN` box and deploy.

If the page does not ask for the token: open the Worker in Cloudflare, then **Settings > Variables and Secrets > Add**, type **Secret**, name `GITHUB_TOKEN`, paste it, **Deploy**.

## 3. Check it

Within about 30 minutes a **Timer** run appears at <https://github.com/s-chuch/fpl-lab/actions/workflows/timer.yml>. If not, Cloudflare shows the reason: the Worker > **Settings > Trigger Events > View events**. `GitHub answered 401` means the token is wrong or expired, `403` or `404` that it lacks the repository or the permission.

The token lasts a year. When it expires the watchdog opens a `timer-stopped` issue; make a new token and replace the secret.

To stop the timer, delete the Worker and the token.
