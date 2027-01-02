// FPL Lab timer (Cloudflare Worker). Every 15 minutes it asks GitHub to run timer.yml, which decides whether anything needs starting.
// GITHUB_TOKEN is a Worker secret: a fine-grained token for this one repository with only "Actions: read and write".
export default {
  async scheduled(controller, env) {
    const res = await fetch(`https://api.github.com/repos/${env.REPO}/actions/workflows/timer.yml/dispatches`, {
      method: "POST",
      headers: {
        "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "fpl-lab-timer",
      },
      body: JSON.stringify({ ref: "main" }),
    });
    // Thrown on purpose: Cloudflare then lists the run as failed under Cron Events (401 = token expired or wrong).
    if (!res.ok) throw new Error(`GitHub answered ${res.status}`);
  },
  // Opening the Worker's address starts nothing.
  async fetch() {
    return new Response("FPL Lab timer is installed.");
  },
};
