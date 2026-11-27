# yumio-status-probe

External uptime probe of the [Yumio](https://yumio.food) network. Public on purpose: GitHub Actions minutes are free
for public repositories, and nothing here is secret (it checks public URLs).

- `.github/workflows/probe.yml` - every ~10 minutes: reads the host list from
  [status.yumio.food/targets.json](https://status.yumio.food/targets.json) (falls back to the previous list when the
  server is down), checks each public URL through Cloudflare like a visitor, and publishes to GitHub Pages:
  - [`external.json`](https://yumio-food.github.io/yumio-status-probe/external.json) - last check + 90 days of daily
    aggregates per host (read by status.yumio.food),
  - [a minimal fallback status page](https://yumio-food.github.io/yumio-status-probe/) that works even when the
    whole server is down.
- No commits per run - each run downloads the previous `external.json` and publishes the merged one.
- GitHub pauses scheduled workflows after 60 days without commits in the repo: re-enable it in the Actions tab.

Internal probe (on the server, asks each app at its origin): `yumio-status` repo, `probe/probe.py`.
