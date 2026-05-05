#!/usr/bin/env python3
"""Verified browser upgrade engine for legacy Youdao normal .note files.

This file is derived from the conversion runner that was exercised during the
2026-05 Youdao export project. Keep this module focused on the verified visible
Playwright + persistent-profile workflow. It is imported by youdao_export_all.py
for cloud-mutation upgrade phases.

Safety notes:
- Cloud mutation is only allowed when the orchestrator passes explicit approval.
- Do not use low-level MCP rename for final cleanup; high-level CLI rename is used.
- Read success does not require non-empty text.

Safely convert legacy Youdao normal .note files to readable collaborative notes.

Safety model:
- Build candidates from the historical failed-read index.
- Skip sensitive titles/paths and known processed items.
- For every note, snapshot the parent folder before conversion.
- Complete the Youdao post-upgrade dialog by clicking exact 删除 so the old note moves to recycle bin.
- Accept a converted result when it is a newly appeared/different id in the same parent
  and has the same strict title base as the original after removing conversion counters.
- Save text raw content when available; empty text is diagnostic, not a universal failure.
- Use CLI delete only as a fallback if the old note is still present; never clear recycle bin.
- Normalize the converted title after old deletion; keep .clip extension.
"""
import asyncio
import json
import re
import subprocess
from pathlib import Path
from datetime import datetime
from playwright.async_api import async_playwright

# Portable defaults. The unified orchestrator overrides these at runtime from config.
PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_ROOT = Path.home() / '.youdao-notes-export'
REPORT = DEFAULT_ROOT / 'inventory.jsonl'
PROFILE_DIR = DEFAULT_ROOT / 'browser-profile'
OUT_BASE = DEFAULT_ROOT / 'runs' / ('safe_batch10_' + datetime.now().strftime('%Y%m%d-%H%M%S'))
RAW_DIR = OUT_BASE / 'raw'
SHOT_DIR = OUT_BASE / 'screenshots'
LEDGER = OUT_BASE / 'conversion_ledger.jsonl'
RAW_DIR.mkdir(parents=True, exist_ok=True)
SHOT_DIR.mkdir(parents=True, exist_ok=True)
CLI = 'youdaonote'
BATCH_SIZE = 10

SENSITIVE = re.compile(r'(密码|账号|账户|身份证|银行卡|照片|图片库|root\s*密码|root密码|证件|token|secret|api\s*key|apikey)', re.I)
NON_NOTE_ATTACH = re.compile(r'\.(pdf|docx?|xlsx?|pptx?|png|jpe?g|gif|zip|rar|7z|mp4|mov)$', re.I)

# Optional local skip list for standalone/manual runs. The unified orchestrator
# handles resume/dedup through per-run ledgers, so public defaults must be empty.
PROCESSED_TITLES = set()


def sh_json(args, timeout=60):
    p = subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    if p.returncode != 0:
        return None, p.stdout + p.stderr
    try:
        return json.loads(p.stdout), None
    except Exception as e:
        return None, f'json parse error: {e}; out={p.stdout[:500]}'


def sh_text(args, timeout=60):
    p = subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def strip_ext(name):
    return re.sub(r'\.(note|clip|md|markdown)$', '', name or '', flags=re.I)


def ext_of(name):
    m = re.search(r'(\.(note|clip|md|markdown))$', name or '', re.I)
    return m.group(1) if m else ''


def title_base(name):
    s = strip_ext(name).strip()
    # Only remove final conversion counter. Do not allow prefix-only matching.
    s = re.sub(r'\(\d+\)$', '', s).strip()
    return s


def normalize_name(original_title, converted_name):
    # Keep Youdao's converted extension; .clip means web-clip/internal type.
    return title_base(original_title) + (ext_of(converted_name) or ext_of(original_title) or '')


def safe_name(name):
    return re.sub(r'[^0-9A-Za-z_\-]+', '_', name or '')[:90]


FINAL_LEDGER_STATUSES = {
    'success',
    'already_converted_readable',
    'skipped_sensitive',
    'skipped_non_note',
    'skipped_processed_title',
    'ambiguous_same_title_unreadable',
    'before_snapshot_failed',
    'page_target_mismatch',
    'exception_empty_clip_duplicates_deleted',
    'manual_exception_skip',
}


def candidate_key(item):
    return (item.get('fileId') or item.get('id') or '') + '|' + (item.get('title') or item.get('name') or '') + '|' + (item.get('path') or '')


def append_ledger(event):
    event = dict(event)
    event.setdefault('ts', datetime.now().isoformat(timespec='seconds'))
    event.setdefault('out_dir', str(OUT_BASE))
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open('a', encoding='utf-8') as f:
        f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + '\n')


def load_ledger_done_keys():
    done = set()
    if not LEDGER.exists():
        return done
    for line in LEDGER.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        if row.get('status') not in FINAL_LEDGER_STATUSES:
            continue
        cand = row.get('candidate') or {}
        key = candidate_key(cand)
        if key:
            done.add(key)
    return done


def read_note(fid):
    code, out, err = sh_text([CLI, 'read', fid], timeout=90)
    text = out.strip()
    ok = code == 0 and '获取笔记内容失败' not in text
    return {'ok': ok, 'returncode': code, 'chars': len(text), 'preview': text[:180], 'stderr': err[:180], 'text': text if ok else ''}


def list_parent(parent_id):
    data, err = sh_json([CLI, 'call', 'listNotes', '--args', json.dumps({'parentId': parent_id}, ensure_ascii=False), '--json'], timeout=90)
    if err:
        return {'err': err, 'entries': []}
    return {'entries': data.get('entries', [])}


def load_candidates():
    data = json.loads(REPORT.read_text(encoding='utf-8'))
    cands = []
    done = load_ledger_done_keys()
    for item in data.get('errors', []):
        title = item.get('title') or item.get('name') or ''
        path = item.get('path') or ''
        fid = item.get('fileId') or item.get('id') or ''
        cand = {'title': title, 'path': path, 'fileId': fid}
        if not title or title in PROCESSED_TITLES:
            continue
        if SENSITIVE.search(title) or SENSITIVE.search(path):
            continue
        if NON_NOTE_ATTACH.search(title) and not title.lower().endswith('.note'):
            continue
        if not title.lower().endswith('.note'):
            continue
        if candidate_key(cand) in done:
            continue
        cands.append(cand)
    return cands[:BATCH_SIZE]


def resolve_note(cand):
    parent_id = cand.get('parentId')
    fid = cand.get('fileId')
    if parent_id and fid:
        parent = list_parent(parent_id)
        if parent.get('err'):
            return None, {'error': 'parent lookup failed', 'parentId': parent_id, 'err': parent.get('err')}
        for e in parent.get('entries', []):
            if e.get('id') == fid:
                return e, None
        return None, {'error': 'fileId not found in provided parentId', 'parentId': parent_id, 'fileId': fid}

    queries = []
    base = title_base(cand['title'])
    # Youdao search can fail on punctuation-heavy titles such as "MMU(Memory...)".
    # Try exact forms first, then punctuation-split tokens / space-normalized variants.
    query_candidates = [cand['title'], base, base[:16], base[:8]]
    import re as _re
    tokens = [t for t in _re.split(r'[^0-9A-Za-z\u4e00-\u9fff]+', base) if len(t.strip()) >= 2]
    if tokens:
        query_candidates.extend(tokens[:4])
        query_candidates.append(' '.join(tokens[:4]))
    for q in query_candidates:
        q = q.strip()
        if q and q not in queries:
            queries.append(q)
    entries = []
    seen = set()
    errs = []
    for q in queries:
        data, err = sh_json([CLI, 'call', 'searchNotes', '--args', json.dumps({'keyword': q}, ensure_ascii=False), '--json'], timeout=90)
        if err:
            errs.append({'query': q, 'err': err})
            continue
        for e in data.get('entries', []):
            eid = e.get('id')
            if eid and eid not in seen:
                seen.add(eid)
                entries.append(e)
    for e in entries:
        if e.get('id') == cand.get('fileId'):
            return e, None
    exact = [e for e in entries if e.get('name') == cand['title'] and not e.get('dir')]
    # If the historical old fileId is gone but the same title now resolves to a readable
    # different fileId, it was already converted and normalized. Do not re-convert it.
    readable_exact = []
    for e in exact:
        if e.get('id') != cand.get('fileId'):
            rr = read_note(e.get('id'))
            rr.pop('text', None)
            if rr.get('ok'):
                readable_exact.append({'entry': e, 'read': rr})
    if readable_exact:
        return None, {'already_converted_readable': readable_exact[0]}
    # If the historical old fileId is absent but a same-title unreadable item exists,
    # this is ambiguous: it may be a restored duplicate or stale index drift. Do not guess.
    if exact:
        return None, {'ambiguous_same_title_unreadable': [{k: e.get(k) for k in ['id', 'name', 'version', 'parentId', 'dir']} for e in exact]}
    return None, {'error': 'not found in searchNotes', 'queries': queries, 'errs': errs, 'entry_sample': entries[:5]}


def strict_new_converted_candidates(entries, cand, old_id, before_ids):
    """Return only strict conversion candidates.

    Required:
    - same parent list already guaranteed by caller;
    - non-dir;
    - id is not old_id;
    - id was not in before snapshot (newly appeared after conversion);
    - title base equals original title base after removing a final numeric counter.

    Text readability is diagnostic only; media-heavy notes may have empty text bodies.
    """
    original_base = title_base(cand['title'])
    rows = []
    for e in entries:
        eid = e.get('id')
        if e.get('dir') or eid == old_id or eid in before_ids:
            continue
        converted_base = title_base(e.get('name') or '')
        if converted_base != original_base:
            continue
        rr = read_note(eid)
        text = rr.pop('text', '')
        raw_path = None
        if rr['ok']:
            raw_path = RAW_DIR / (eid.replace('/', '_') + '.txt')
            raw_path.write_text(text, encoding='utf-8')
        rows.append({**{k: e.get(k) for k in ['id', 'name', 'version', 'parentId', 'dir']},
                     'name_base': converted_base,
                     'is_new_id': True,
                     'read': rr,
                     'raw_path': str(raw_path) if raw_path else None})
    rows.sort(key=lambda r: (-(r.get('version') or 0), not r['read']['ok']))
    return rows


def verify_entry(fid, parent_id):
    entries = list_parent(parent_id)['entries']
    entry = next((e for e in entries if e.get('id') == fid), None)
    rr = read_note(fid)
    rr.pop('text', None)
    return entry, rr


async def click_if_text(page, text, timeout=5000):
    loc = page.get_by_text(text, exact=True)
    cnt = await loc.count()
    for i in range(cnt):
        item = loc.nth(i)
        try:
            if await item.is_visible(timeout=500):
                await item.click(force=True, timeout=timeout)
                return True
        except Exception:
            continue
    return False


async def click_visible_dialog_delete(page, timeout=8000):
    """Click the visible post-upgrade dialog's delete button, not hidden menu items."""
    candidates = [
        page.locator('.ant-modal:visible').get_by_text('删除', exact=True),
        page.locator('.ant-modal:visible button').filter(has_text='删除'),
        page.locator('[role="dialog"]:visible').get_by_text('删除', exact=True),
        page.locator('[role="dialog"]:visible button').filter(has_text='删除'),
    ]
    for loc in candidates:
        cnt = await loc.count()
        for i in range(cnt):
            item = loc.nth(i)
            try:
                if await item.is_visible(timeout=500):
                    await item.click(force=True, timeout=timeout)
                    return True
            except Exception:
                continue
    return await click_if_text(page, '删除', timeout=timeout)


def is_login_page(url, body_text):
    hay = ((url or '') + '\n' + (body_text or '')).lower()
    return any(token in hay for token in [
        'signin/index.html',
        '/signin/',
        '扫码登录',
        '登录',
        'login',
    ]) and 'note.youdao.com' in (url or '')


async def convert_one(page, cand):
    result = {'candidate': cand, 'status': 'started', 'events': []}
    resolved, err = resolve_note(cand)
    if err or not resolved:
        if err and 'already_converted_readable' in err:
            result.update(status='already_converted_readable', detail=err['already_converted_readable'])
        elif err and 'ambiguous_same_title_unreadable' in err:
            result.update(status='ambiguous_same_title_unreadable', error=err)
        else:
            result.update(status='resolve_failed', error=err)
        append_ledger({'status': result['status'], 'candidate': cand, 'result': result})
        return result

    old_id = resolved.get('id')
    parent_id = resolved.get('parentId')
    result['old'] = resolved
    before = list_parent(parent_id)
    if before.get('err') or not before.get('entries'):
        result.update(status='before_snapshot_failed', error=before.get('err') or 'empty parent snapshot')
        append_ledger({'status': result['status'], 'candidate': cand, 'result': result})
        return result
    before_ids = {e.get('id') for e in before.get('entries', [])}
    if old_id not in before_ids:
        result.update(status='before_snapshot_failed', error='old id not present in parent snapshot')
        append_ledger({'status': result['status'], 'candidate': cand, 'result': result})
        return result
    result['before_count'] = len(before.get('entries', []))

    from urllib.parse import quote

    def target_matches(current_url, body_text):
        target_base = title_base(cand['title'])
        note_ids = re.findall(r'/note/([^/?#]+)/?', current_url or '')
        if note_ids and old_id not in note_ids:
            # Youdao sometimes redirects a stale old-note URL to the last opened WEB note.
            # Do not accept left-list/body text alone in that case.
            return False
        return (old_id in (current_url or '')) or (cand['title'] in body_text) or (target_base and target_base in body_text and ('去升级' in body_text or '立即升级' in body_text or '升级完成' in body_text))

    async def open_and_check(url, label):
        result['events'].append({'goto': url, 'label': label})
        await page.goto(url, wait_until='domcontentloaded', timeout=60000)
        await page.wait_for_timeout(7000)
        body_text = await page.locator('body').inner_text(timeout=10000)
        current_url = page.url
        if is_login_page(current_url, body_text):
            result['events'].append({'page_url': current_url, 'browser_login_required': True, 'target_strategy': label})
            return 'LOGIN_REQUIRED', body_text
        ok = target_matches(current_url, body_text)
        result['events'].append({'page_url': current_url, 'target_check': ok, 'target_strategy': label})
        return ok, body_text

    async def click_parent_row_and_check(parent_url):
        result['events'].append({'goto': parent_url, 'label': 'parent_folder_fallback'})
        await page.goto(parent_url, wait_until='domcontentloaded', timeout=60000)
        await page.wait_for_timeout(5000)
        title = cand['title']
        base = title_base(title)
        clicked = False
        for text in [title, base]:
            if not text:
                continue
            loc = page.get_by_text(text, exact=True)
            cnt = await loc.count()
            for i in range(cnt):
                item = loc.nth(i)
                try:
                    if await item.is_visible(timeout=500):
                        await item.click(force=True, timeout=8000)
                        clicked = True
                        break
                except Exception:
                    continue
            if clicked:
                break
        await page.wait_for_timeout(7000)
        body_text = await page.locator('body').inner_text(timeout=10000)
        current_url = page.url
        if is_login_page(current_url, body_text):
            result['events'].append({'page_url': current_url, 'browser_login_required': True, 'target_strategy': 'parent_folder_fallback', 'clicked': clicked})
            return 'LOGIN_REQUIRED', body_text
        ok = target_matches(current_url, body_text)
        result['events'].append({'page_url': current_url, 'target_check': ok, 'target_strategy': 'parent_folder_fallback', 'clicked': clicked})
        return ok, body_text

    standard_url = f'https://note.youdao.com/web/#/file/{parent_id}/note/{old_id}/'
    safe = safe_name(cand['title'])
    on_target, body = await open_and_check(standard_url, 'standard_url')
    if on_target == 'LOGIN_REQUIRED':
        result.update(status='browser_login_required', error='persistent browser profile is not logged in')
        append_ledger({'status': result['status'], 'candidate': cand, 'result': result})
        return result
    await page.screenshot(path=str(SHOT_DIR / f'{safe}_01_standard_url.png'), full_page=True)

    if not on_target:
        # Only retry with ?search= when the standard URL redirects/jumps or fails target verification.
        search_title = quote(title_base(cand['title']), safe='')
        search_url = f'https://note.youdao.com/web/#/file/{parent_id}/note/{old_id}/?search={search_title}'
        on_target, body = await open_and_check(search_url, 'search_url_after_redirect')
        if on_target == 'LOGIN_REQUIRED':
            result.update(status='browser_login_required', error='persistent browser profile is not logged in')
            append_ledger({'status': result['status'], 'candidate': cand, 'result': result})
            return result
        await page.screenshot(path=str(SHOT_DIR / f'{safe}_01b_search_url.png'), full_page=True)

    if not on_target:
        # Some notes cannot be found by search text. Verified fallback: open parent folder and rely on
        # row selection/visible target evidence. This module keeps a conservative implementation: if
        # parent folder navigation still cannot expose the title/base text, record manual review.
        parent_url = f'https://note.youdao.com/web/#/file/{parent_id}/'
        on_target, body = await click_parent_row_and_check(parent_url)
        if on_target == 'LOGIN_REQUIRED':
            result.update(status='browser_login_required', error='persistent browser profile is not logged in')
            append_ledger({'status': result['status'], 'candidate': cand, 'result': result})
            return result
        await page.screenshot(path=str(SHOT_DIR / f'{safe}_01c_parent_folder.png'), full_page=True)

    if not on_target:
        result.update(status='page_target_mismatch', error='target title/id not found after standard/search/parent fallback')
        append_ledger({'status': result['status'], 'candidate': cand, 'result': result})
        return result
    result['events'].append({'before_has_go_upgrade': '去升级' in body, 'before_has_immediate': '立即升级' in body, 'before_has_done': '升级完成' in body})

    if '去升级' in body:
        ok = await click_if_text(page, '去升级', timeout=8000)
        result['events'].append({'click_go_upgrade': ok})
        await page.wait_for_timeout(3500)

    await page.screenshot(path=str(SHOT_DIR / f'{safe}_02_after_go_upgrade.png'), full_page=True)
    body = await page.locator('body').inner_text(timeout=10000)
    result['events'].append({'after_go_has_immediate': '立即升级' in body, 'after_go_has_done': '升级完成' in body, 'after_go_has_delete_old': '删除' in body, 'after_go_has_keep_old': '暂不删除' in body})

    if '立即升级' in body:
        try:
            await page.locator('.btn-upgrade').first.click(force=True, timeout=5000)
            result['events'].append({'click_immediate_upgrade': 'class_ok'})
        except Exception as e:
            result['events'].append({'click_immediate_upgrade_class_error': type(e).__name__ + ': ' + str(e)})
            await page.get_by_text('立即升级', exact=True).first.click(force=True, timeout=8000)
            result['events'].append({'click_immediate_upgrade': 'text_ok'})
        await page.wait_for_timeout(12000)
        await page.screenshot(path=str(SHOT_DIR / f'{safe}_03_after_immediate.png'), full_page=True)

    body = await page.locator('body').inner_text(timeout=10000)
    result['events'].append({'before_delete_has_done': '升级完成' in body, 'before_delete_has_delete_old': '删除' in body, 'before_delete_has_keep_old': '暂不删除' in body})
    if '升级完成' in body and '删除' in body:
        ok = await click_visible_dialog_delete(page, timeout=8000)
        result['events'].append({'click_delete_old_in_dialog': 'ok' if ok else 'not_found_visible'})
        await page.wait_for_timeout(15000)
        await page.screenshot(path=str(SHOT_DIR / f'{safe}_04_after_dialog_delete.png'), full_page=True)

    converted = None
    polls = []
    for i in range(12):
        after = list_parent(parent_id)
        entries = after.get('entries', [])
        cands = strict_new_converted_candidates(entries, cand, old_id, before_ids)
        old_read = read_note(old_id)
        old_read.pop('text', None)
        polls.append({'i': i, 'dir_count': len(entries), 'new_ids': [e.get('id') for e in entries if e.get('id') not in before_ids], 'strict_candidates': cands, 'old_read': old_read})
        if cands:
            converted = cands[0]
            break
        await page.wait_for_timeout(5000)
    result['polls'] = polls

    if not converted:
        result.update(status='converted_lookup_failed')
        return result

    result['new_before_rename'] = converted
    append_ledger({'status': 'pre_delete_journal', 'candidate': cand, 'old_id': old_id, 'new_id': converted['id'], 'new_name': converted['name'], 'raw_path': converted.get('raw_path'), 'result': result})
    old_still_present = any(e.get('id') == old_id for e in list_parent(parent_id).get('entries', []))
    result['old_still_present_after_dialog_delete'] = old_still_present
    if old_still_present:
        del_code, del_out, del_err = sh_text([CLI, 'delete', old_id], timeout=60)
        result['delete_old_fallback'] = {'returncode': del_code, 'stdout': del_out[:500], 'stderr': del_err[:500]}
        append_ledger({'status': 'post_delete_journal', 'candidate': cand, 'old_id': old_id, 'new_id': converted['id'], 'delete_old_fallback': result['delete_old_fallback']})
        if del_code != 0:
            result.update(status='delete_old_failed')
            return result

    target_name = normalize_name(cand['title'], converted['name'])
    result['normalized_name'] = target_name
    if converted['name'] != target_name:
        ren_code, ren_out, ren_err = sh_text([CLI, 'rename', converted['id'], target_name], timeout=60)
        result['rename'] = {'returncode': ren_code, 'stdout': ren_out[:500], 'stderr': ren_err[:500]}
        if ren_code != 0:
            result.update(status='rename_failed')
            return result
    else:
        result['rename'] = {'skipped': 'already_normalized'}

    final_entry, final_read = verify_entry(converted['id'], parent_id)
    result['final_entry'] = final_entry
    result['final_read'] = final_read
    old_present_final = any(e.get('id') == old_id for e in list_parent(parent_id).get('entries', []))
    result['old_present_final'] = old_present_final
    if final_entry and final_entry.get('name') == target_name and not old_present_final:
        result.update(status='success')
    else:
        result.update(status='verify_failed')
    append_ledger({'status': result['status'], 'candidate': cand, 'old_id': old_id, 'new_id': converted['id'], 'result': result})
    return result


async def main():
    candidates = load_candidates()
    results = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR), headless=True, viewport={'width': 1440, 'height': 1000},
            args=['--disable-blink-features=AutomationControlled', '--no-first-run', '--no-default-browser-check']
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        for i, cand in enumerate(candidates, 1):
            print(json.dumps({'progress': f'{i}/{len(candidates)}', 'title': cand['title']}, ensure_ascii=False), flush=True)
            try:
                res = await convert_one(page, cand)
            except Exception as e:
                res = {'candidate': cand, 'status': 'exception', 'error': type(e).__name__ + ': ' + str(e)}
            results.append(res)
            if res.get('status') in FINAL_LEDGER_STATUSES and res.get('status') not in {'success', 'already_converted_readable', 'ambiguous_same_title_unreadable', 'before_snapshot_failed', 'page_target_mismatch'}:
                append_ledger({'status': res['status'], 'candidate': cand, 'result': res})
            (OUT_BASE / 'results.json').write_text(json.dumps({'out_dir': str(OUT_BASE), 'ledger': str(LEDGER), 'candidates': candidates, 'results': results}, ensure_ascii=False, indent=2), encoding='utf-8')
        await ctx.close()
    summary = {'out_dir': str(OUT_BASE), 'ledger': str(LEDGER), 'total': len(results), 'by_status': {}}
    for r in results:
        summary['by_status'][r['status']] = summary['by_status'].get(r['status'], 0) + 1
    (OUT_BASE / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    asyncio.run(main())
