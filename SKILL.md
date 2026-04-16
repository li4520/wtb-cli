---
name: wtb-cli
description: Use the generic where-to-buy CLI to inspect product pages or direct EAN/GTIN identifiers for online retailers and nearby store availability. Use when an agent needs structured availability data without browser automation.
---

# Generic Where-To-Buy CLI

Use this skill when a task needs where-to-buy or buy-now availability from a product page or direct identifier. Prefer this CLI over browser automation because it queries the widget APIs directly and returns structured JSON.

If `wtb` is not available, install it from GitHub:

```bash
python3 -m pip install git+https://github.com/<owner>/wtb-cli.git
```

## Help

```bash
wtb --help
```

## Lookup From A Product Page

```bash
wtb lookup \
  --url "https://example.com/products/example-product" \
  --zip 10001 \
  --format json
```

Use this when the user gives you a product page URL.

## Lookup From A Product Code

```bash
wtb lookup --ean 35000979087 --zip 10001 --format json
wtb lookup --gtin 0035000979087 --zip 10001 --format json
```

Use this when the user already has a direct product identifier and you want to skip page fetching.

## Diagnostics

```bash
wtb diag config --format json
```

Use this to validate the configured app and widget inputs for the current environment.

## Configuration Notes

The CLI reads site configuration from environment variables or explicit overrides:

- `WTB_HOST`
- `WTB_PATH_PREFIX`
- `WTB_LANG`
- `WTB_COUNTRY`
- `WTB_APP_ID`
- `WTB_WTBID`

Use `--app-id` or `--wtbid` only when you need to override the configured values for a specific task.

