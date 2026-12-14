#!/usr/bin/env python3
"""Categories and subcategories (ARCHITECTURE section 5.5).

`data/taxonomy.json` is the single source of truth. This module has the two checks everything else relies on:

  check_taxonomy(data)                           is the taxonomy file itself well formed?
  classification_errors(taxonomy, category, ...) is a submission's category / extra_categories /
                                                 subcategories valid against it?

Both return a list of plain-English error strings (empty = fine).

Trust: whatever calls classification_errors must load the taxonomy from the BASE branch of the registry,
never from a pull request's head, otherwise a submitter could add a subcategory in the same PR that uses it.

CLI:
  taxonomy.py check TAXONOMY_JSON                  exit 1 and print errors if the file is malformed
  taxonomy.py submission TAXONOMY_JSON SUBMISSION  exit 1 and print errors if the submission's classification is invalid
"""
import json
import re
import sys

ID_RE = re.compile(r'^[a-z][a-z0-9]*(-[a-z0-9]+)*$')
MAX_EXTRA_CATEGORIES = 2
MAX_SUBCATEGORIES = 5


def check_taxonomy(data):
    errors = []
    if not isinstance(data, dict):
        return ['taxonomy must be a JSON object']
    if not isinstance(data.get('version'), int):
        errors.append('"version" must be an integer')
    cats = data.get('categories')
    if not isinstance(cats, list) or not cats:
        return errors + ['"categories" must be a non-empty list']

    seen = {}

    def register(kind, item, where):
        if not isinstance(item, dict):
            errors.append(f'{where}: must be an object')
            return False
        ident = item.get('id')
        if not isinstance(ident, str) or not ID_RE.match(ident):
            errors.append(f'{where}: id {ident!r} must be lowercase kebab-case (letters, digits, single hyphens)')
            return False
        if ident in seen:
            errors.append(f'{where}: id "{ident}" is already used by {seen[ident]} (ids are unique across the whole file)')
        seen[ident] = f'{kind} at {where}'
        if not isinstance(item.get('label'), str) or not item['label'].strip():
            errors.append(f'{where}: "{ident}" needs a non-empty label')
        if 'deprecated' in item and not isinstance(item['deprecated'], bool):
            errors.append(f'{where}: "deprecated" of "{ident}" must be true or false')
        return True

    for i, cat in enumerate(cats):
        where = f'categories[{i}]'
        if not register('category', cat, where):
            continue
        subs = cat.get('subcategories')
        if not isinstance(subs, list):
            errors.append(f'{where}: "{cat["id"]}" needs a "subcategories" list (it can be empty)')
            continue
        for j, sub in enumerate(subs):
            register('subcategory', sub, f'{where}.subcategories[{j}]')
    return errors


def _index(taxonomy):
    cats, sub_parent, deprecated = {}, {}, set()
    for cat in taxonomy.get('categories', []):
        cats[cat['id']] = cat
        if cat.get('deprecated'):
            deprecated.add(cat['id'])
        for sub in cat.get('subcategories', []):
            sub_parent[sub['id']] = cat['id']
            if sub.get('deprecated') or cat.get('deprecated'):
                deprecated.add(sub['id'])
    return cats, sub_parent, deprecated


def _id_list(value, name, errors, limit):
    """Normalise an optional list field. Returns a list, or None when it is unusable."""
    if value is None:
        return []
    if not isinstance(value, list):
        errors.append(f'{name} must be a list, e.g. {name}: [a, b]')
        return None
    if not all(isinstance(v, str) for v in value):
        errors.append(f'{name} must only contain ids written as plain text')
        return None
    if len(value) > limit:
        errors.append(f'{name} can have at most {limit} entries (found {len(value)})')
    dups = sorted({v for v in value if value.count(v) > 1})
    if dups:
        errors.append(f'{name} lists {", ".join(dups)} more than once')
    return value


def classification_errors(taxonomy, category, extra_categories=None, subcategories=None):
    errors = []
    cats, sub_parent, deprecated = _index(taxonomy)
    offered = [c for c in cats if c not in deprecated]

    def bad_category(value, label):
        if value not in cats:
            errors.append(f'{label} "{value}" is not a known category. Valid categories: {", ".join(offered)}')
        elif value in deprecated:
            errors.append(f'{label} "{value}" is deprecated and no longer offered. Valid categories: {", ".join(offered)}')
        else:
            return False
        return True

    if not category:
        errors.append(f'category is required. Valid categories: {", ".join(offered)}')
        main_ok = False
    elif not isinstance(category, str):
        errors.append('category must be a single id written as plain text')
        main_ok = False
    else:
        main_ok = not bad_category(category, 'category')

    extras = _id_list(extra_categories, 'extra_categories', errors, MAX_EXTRA_CATEGORIES)
    extras_ok = []
    for value in extras or []:
        if value == category:
            errors.append(f'extra_categories repeats the main category "{value}"; list only the other categories')
        elif not bad_category(value, 'extra_categories entry'):
            extras_ok.append(value)

    subs = _id_list(subcategories, 'subcategories', errors, MAX_SUBCATEGORIES)
    allowed = ([category] if main_ok else []) + extras_ok
    for value in subs or []:
        if value not in sub_parent:
            errors.append(f'subcategory "{value}" is not known')
        elif value in deprecated:
            errors.append(f'subcategory "{value}" is deprecated and no longer offered')
        elif sub_parent[value] not in allowed and (main_ok or extras is not None):
            parent = sub_parent[value]
            errors.append(
                f'subcategory "{value}" belongs to "{parent}", which is not one of this plugin\'s categories '
                f'({", ".join(allowed) or "none valid"}). Add "{parent}" to extra_categories or remove "{value}"'
            )
    if subs and errors and any('is not known' in e for e in errors):
        known = [s for s, p in sub_parent.items() if s not in deprecated and p in (allowed or list(cats))]
        errors.append(f'Subcategories available for this plugin: {", ".join(known) or "none"}')
    return errors


def _load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def main(argv):
    if len(argv) == 3 and argv[1] == 'check':
        errors = check_taxonomy(_load_json(argv[2]))
        for e in errors:
            print(f'error: {e}')
        if not errors:
            data = _load_json(argv[2])
            print(f"taxonomy ok: {len(data['categories'])} categories, "
                  f"{sum(len(c['subcategories']) for c in data['categories'])} subcategories")
        return 1 if errors else 0
    if len(argv) == 4 and argv[1] == 'submission':
        import yaml
        with open(argv[3], encoding='utf-8') as f:
            sub = yaml.safe_load(f) or {}
        errors = classification_errors(_load_json(argv[2]), sub.get('category'), sub.get('extra_categories'), sub.get('subcategories'))
        for e in errors:
            print(f'error: {e}')
        return 1 if errors else 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
