# Submission Schema

Files in this folder follow this schema:

```yaml
# Required fields
repo_url: https://github.com/owner/repo  # Must be a public GitHub repo
category: economy  # Main category id, see data/taxonomy.json

# Optional fields
extra_categories: [gameplay]    # up to 2 more category ids
subcategories: [shops, crates]  # up to 5, each from your main or an extra category
icon_path: assets/icon.png  # Path to icon in repo (optional)
keywords:  # Max 10 keywords for search
  - economy
  - shop
  - money
```

## Required Fields

| Field | Type | Description |
|-------|------|-------------|
| `repo_url` | string | Full GitHub URL to the plugin repository |
| `category` | string | Main category id (one id from `data/taxonomy.json`) |

## Optional Fields

| Field | Type | Description |
|-------|------|-------------|
| `extra_categories` | array | Up to 2 other category ids, for plugins that span several areas |
| `subcategories` | array | Up to 5 subcategory ids; each must belong to `category` or to one of `extra_categories` |
| `icon_path` | string | Relative path to icon in repo (e.g., `assets/icon.png`) |
| `keywords` | array | List of keywords for search (max 10) |

## Categories and subcategories

The accepted ids are listed in [`../data/taxonomy.json`](../data/taxonomy.json), the single source of truth (categories, their subcategories, and labels). They are not repeated here so this file cannot go out of date. See [CONTRIBUTING.md](../CONTRIBUTING.md#categories-and-subcategories) for how to choose them.

## Notes

- This file will be **deleted** after your plugin is approved
- You can submit again later for version updates
- Complex fields (version, author, etc.) are auto-generated from GitHub API
