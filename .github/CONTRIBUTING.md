# Contributing

Thanks for helping improve WebNovel Downloader & Translator!

## Reporting a problem
Open an issue with the **Bug report** template. Include the app version (shown under the app name), the site or file you used, and what happened. Please do **not** paste chapter text or API keys into issues.

## Asking for a new site
Use the **Site request** template and give a link to the novel's main page. Sites that block automated access (Cloudflare challenges, encrypted or paywalled chapters) can't be supported.

## Code changes
1. Fork the repo and create a branch.
2. Set up: `python -m venv .venv`, then `pip install -r requirements.txt pytest`.
3. Run the tests: `python -m pytest -q`. They run offline and must stay green.
4. For a new site, add `novel_epub/sources/<site>.py` and an offline test with made-up ("Lorem ipsum") HTML in `tests/test_sources_sites.py`. Never commit real chapter text.
5. Write commit titles in English, describing the change for users.

By contributing you agree that your work is released under the repository's MIT license.
