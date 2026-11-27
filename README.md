# Chrisrous portfolio

Source of [chrisrous.github.io](https://chrisrous.github.io/).

A small, static portfolio with links to published game mods and Foundry VTT modules, and brief approved descriptions of projects in development. The site uses HTML, CSS and the existing Chrisrous banner. No client-side JavaScript, external fonts or analytics are used.

## Maintenance

- Edit project content in `index.html`.
- Edit the visual presentation in `styles.css`.
- Keep the existing banner in `banner.png`.
- Open `index.html` in a browser to preview locally.

GitHub Pages publishes the root of `main`. Only information intended for public release belongs in this repository.

## Quality and release information

Run `python3 tools/check_portfolio.py` for local structural checks and `python3 tools/check_portfolio.py --remote` for optional public link and GitHub release checks. No API credentials are required. The weekly and manually triggered quality workflow reports public release changes without publishing them automatically; push checks run locally within the workflow, without requesting external websites. The displayed versions are snapshots, and the latest-release links always lead to the official release listings. Nexus version snapshots must be reviewed manually because no Nexus API key is configured. Do not fetch private project content or automatically copy new release text into this public site. Temporary access restrictions and timeouts are inconclusive, not proof of broken links. A visual browser review is a separate check.
