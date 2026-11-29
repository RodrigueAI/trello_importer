#!/usr/bin/env python3
"""Import JSON cards/checklists into Trello. Python 3.9+, requests."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

import requests

BASE = 'https://api.trello.com/1'
PRIORITIES = {'niedrig', 'mittel', 'hoch', 'kritisch'}
LOGGING_FORMAT = '%(asctime)s - %(levelname)s - %(message)s'


def setup_logging(level: int = logging.INFO) -> None:
    """Set up logging configuration."""
    logging.basicConfig(format=LOGGING_FORMAT, level=level)


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, val = line.split('=', 1)
        key = key.strip()
        if key not in os.environ:
            os.environ[key] = val.strip().strip('"').strip("'")


def _is_nonempty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def _is_nonempty_str_list(val: Any) -> bool:
    return isinstance(val, list) and all(_is_nonempty_str(x) for x in val)


def _validate_checkpoints(card_idx: int, cps: Any) -> None:
    if not isinstance(cps, list):
        raise ValueError(f'card {card_idx}: checkpoints must be array')
    for cp in cps:
        if not isinstance(cp, dict) or not _is_nonempty_str(cp.get('name')):
            raise ValueError(f'card {card_idx}: checkpoint name missing')
        if not _is_nonempty_str_list(cp.get('items')):
            raise ValueError(f'card {card_idx}: checkpoint items must be strings')


def _validate_card(card_idx: int, card: Any, seen_ids: set[str]) -> None:
    if not isinstance(card, dict):
        raise ValueError(f'card {card_idx}: must be object')
    for key in ('id', 'title', 'description', 'list'):
        if not _is_nonempty_str(card.get(key)):
            raise ValueError(f'card {card_idx}: {key} must be nonempty string')
    card_id = card['id']
    if card_id in seen_ids:
        raise ValueError(f'duplicate id in JSON: {card_id}')
    seen_ids.add(card_id)

    if card.get('priority', 'mittel') not in PRIORITIES:
        raise ValueError(f'card {card_idx}: invalid priority')
    if not _is_nonempty_str_list(card.get('labels', [])):
        raise ValueError(f'card {card_idx}: labels must be strings')
    _validate_checkpoints(card_idx, card.get('checkpoints', []))
    if not _is_nonempty_str_list(card.get('definition_of_done', [])):
        raise ValueError(f'card {card_idx}: definition_of_done must be strings')


def validate(data: Any) -> list[dict[str, Any]]:
    """Validate the input JSON data."""
    if not isinstance(data, dict) or data.get('schema_version') != '1.0':
        raise ValueError('schema_version must be "1.0"')
    cards = data.get('cards')
    if not isinstance(cards, list) or not cards:
        raise ValueError('cards must be a nonempty array')
    seen_ids: set[str] = set()
    for i, card in enumerate(cards, 1):
        _validate_card(i, card, seen_ids)
    return cards


class Trello:
    def __init__(self, key: str, token: str):
        self.s = requests.Session()
        self.auth = {'key': key, 'token': token}

    def _send_once(self, method: str, endpoint: str, params: dict[str, Any], **kwargs: Any) -> requests.Response:
        try:
            return self.s.request(method, BASE + endpoint, params=params, timeout=25, **kwargs)
        except requests.RequestException as exc:
            raise RuntimeError(f'network error: {exc}') from exc

    def request(self, method: str, endpoint: str, **kwargs: Any) -> Any:
        params = {**self.auth, **kwargs.pop('params', {})}
        for attempt in range(4):
            try:
                r = self._send_once(method, endpoint, params, **kwargs)
            except RuntimeError:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
                continue

            is_retryable = r.status_code == 429 or 500 <= r.status_code < 600
            if is_retryable and attempt < 3:
                time.sleep(2 ** attempt)
                continue
            if not r.ok:
                raise RuntimeError(f'Trello {r.status_code}: {r.text[:400]}')
            return r.json() if r.content else {}
        raise RuntimeError('Trello request failed')


def create_card(api: Trello, list_id: str, card_data: dict[str, Any], label_ids: list[str] | None = None) -> dict[str, Any]:
    """Create a new card in Trello."""
    priority = card_data.get('priority', 'mittel')
    description = f"{card_data['description']}\n\nPriorität: {priority}\nImport-ID: {card_data['id']}"
    params = {
        'idList': list_id,
        'name': card_data['title'],
        'desc': description,
    }
    if label_ids:
        params['idLabels'] = ','.join(label_ids)
    return api.request('POST', '/cards', params=params)


def create_checklist(api: Trello, card_id: str, name: str, items: list[str]) -> dict[str, Any]:
    """Create a new checklist and its items in Trello."""
    cl = api.request('POST', f'/cards/{card_id}/checklists', params={'name': name})
    for item in items:
        api.request('POST', f'/checklists/{cl["id"]}/checkItems', params={'name': item})
    return cl


def extract_import_ids(cards: list[dict[str, Any]]) -> set[str]:
    """Extract existing Import-ID values from card descriptions."""
    existing_ids = set()
    for c in cards:
        for line in c.get('desc', '').splitlines():
            if line.startswith('Import-ID: '):
                existing_ids.add(line[11:].strip())
    return existing_ids


def resolve_label_ids(card_id: str, label_names: list[str], label_map: dict[str, str]) -> list[str]:
    """Map label names to Trello label IDs and warn on missing labels."""
    label_ids = []
    for name in label_names:
        if lid := label_map.get(name.casefold()):
            label_ids.append(lid)
        else:
            logging.warning(f'WARN {card_id}: label "{name}" not found on board')
    return label_ids


def import_card_checklists(api: Trello, trello_card_id: str, card_data: dict[str, Any]) -> None:
    """Create all checkpoint and Definition of Done checklists for a card."""
    card_id = card_data['id']
    for cp in card_data.get('checkpoints', []):
        try:
            create_checklist(api, trello_card_id, cp['name'], cp['items'])
        except RuntimeError:
            logging.exception(f'ERROR creating checklist "{cp["name"]}" for card {card_id}')

    if dod := card_data.get('definition_of_done'):
        try:
            create_checklist(api, trello_card_id, 'Definition of Done', dod)
        except RuntimeError:
            logging.exception(f'ERROR creating Definition of Done checklist for card {card_id}')


def process_card(
    api: Trello,
    card_data: dict[str, Any],
    list_map: dict[str, str],
    label_map: dict[str, str],
    existing_ids: set[str],
    dry_run: bool,
) -> None:
    """Import a single card and its checklists into Trello."""
    card_id = card_data['id']
    if card_id in existing_ids:
        logging.info(f'SKIP existing: {card_id}')
        return

    target_list_id = list_map.get(card_data['list'].casefold())
    if not target_list_id:
        logging.error(f'ERROR {card_id}: list "{card_data["list"]}" not found')
        return

    label_ids = resolve_label_ids(card_id, card_data.get('labels', []), label_map)
    if dry_run:
        logging.info(f'[DRY-RUN] Would create card {card_id} ("{card_data["title"]}") in list "{card_data["list"]}"')
        return

    try:
        card = create_card(api, target_list_id, card_data, label_ids)
        existing_ids.add(card_id)
        logging.info(f'CREATED {card_id}: {card.get("shortUrl", card["id"])}')
    except RuntimeError:
        logging.exception(f'ERROR creating card {card_id} in list {target_list_id}')
        return

    import_card_checklists(api, card['id'], card_data)


def main() -> None:
    setup_logging()
    p = argparse.ArgumentParser(description='Import Trello cards from JSON')
    p.add_argument('json_file', type=Path)
    p.add_argument('--board-id', help='Trello board ID (or TRELLO_BOARD_ID in .env)')
    p.add_argument('--dry-run', action='store_true', help='Validate and simulate import without creating cards')
    p.add_argument('--env', type=Path, default=Path('.env'))
    args = p.parse_args()

    load_env(args.env)
    cards = validate(json.loads(args.json_file.read_text(encoding='utf-8')))

    board_id = args.board_id or os.getenv('TRELLO_BOARD_ID')
    if not board_id:
        logging.error('set --board-id or TRELLO_BOARD_ID')
        sys.exit(1)

    key, token = os.getenv('TRELLO_API_KEY'), os.getenv('TRELLO_TOKEN')
    if not key or not token:
        logging.error('TRELLO_API_KEY and TRELLO_TOKEN required in .env or environment')
        sys.exit(1)

    api = Trello(key, token)
    lists = api.request('GET', f'/boards/{board_id}/lists', params={'filter': 'open', 'fields': 'name'})
    list_map = {x['name'].casefold(): x['id'] for x in lists}

    board_labels = api.request('GET', f'/boards/{board_id}/labels', params={'limit': 1000})
    label_map = {x['name'].casefold(): x['id'] for x in board_labels if x.get('name')}

    existing_cards = api.request('GET', f'/boards/{board_id}/cards', params={'filter': 'open', 'fields': 'name,desc'})
    existing_ids = extract_import_ids(existing_cards)

    for card_data in cards:
        process_card(api, card_data, list_map, label_map, existing_ids, args.dry_run)

    if args.dry_run:
        logging.info('Dry run complete. No changes were made.')
    else:
        logging.info('Import finished.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, OSError):
        logging.exception('Import failed')
        sys.exit(1)
