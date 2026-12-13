"""Unattended Douyin Shop ("抖店") listing autopilot reusing tb-auto packs.

Flow (fail-closed, one item per tick by default):
1. Acquire exclusive autopilot.lock and yield immediately if tb-auto holds its
   Windows single-instance mutex (Local\\TbAutoSingleInstance).
2. If circuit_breaker is tripped, exit EXIT_CIRCUIT_BREAKER without opening a browser.
3. Optionally refresh doudian distribution packs via tb-auto pipeline_business_ops.py,
   then discover eligible ali-*/doudian/manifest.json packs.
4. Check Douyin / Miaoshou browser session read-only before mutating anything.
   On login_required / risk_control / ego_not_connected, trip breaker + alert Feishu.
5. For any existing `unknown` dropship task, run read-only `dropship verify` ONLY
   (never re-apply a copy whose outcome is unknown).
6. For the next eligible pack, run Miaoshou `dropship` (prepare -> settings_verified ->
   copy intent -> verify), park on missing required category attributes, or replace
   title + 5 mains + details via official `Workflow` (`upload` -> `submit` -> `verify`)
   keeping `shelf_mode` = `放入仓库`.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Callable

from . import dropship
from .dropship_pages import DropshipPages, OPPORTUNITY_PATH
from .ego_bridge import EgoBridge
from .errors import DoudianError
from .jobs import DATA_ROOT, Lock, read_json, write_json, prepare as prepare_media_job
from .title import MAX_UNITS, title_units, validate_title
from .workflow import Workflow, unresolved_siblings
from .editor import Editor

EXIT_OK = 0
EXIT_LOCK_BUSY = 10
EXIT_RETRYABLE = 20
EXIT_ALL_BLOCKED = 25
EXIT_CIRCUIT_BREAKER = 30
EXIT_CONFIG_ERROR = 40

TERMINAL_OR_HOLD_STAGES = frozenset({
    'warehouse_verified',
    'blocked',
    'blocked_high_risk',
    'manual_attributes_required',
    'bundle_review_required',
    'media_review_required',
    'unknown_stale_review',
})

BREAKER_ERROR_CODES = frozenset({
    'dropship_login_required',
    'ego_not_installed',
    'ego_not_connected',
    'ego_control_required',
    'ego_operation_unsettled',
    'ego_session_finished',
    'verification_required',
    'shop_not_confirmed',
    'browser_not_connected',
    'browser_action_needed',
})

DEFAULT_FEISHU_NOTIFIER = Path(r'C:\ProgramData\e5-guardian\notify_feishu.py')


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _today_str() -> str:
    return datetime.now().strftime('%Y-%m-%d')


def _normalize_formula_number(value: str) -> str:
    """Format whole numbers without '.0' (e.g. '2.0' -> '2') to match Miaoshou persistence."""
    text = str(value).strip()
    try:
        dec = Decimal(text)
    except InvalidOperation:
        return text
    if not dec.is_finite():
        return text
    normalized = format(dec.normalize(), 'f')
    if '.' in normalized:
        normalized = normalized.rstrip('0').rstrip('.')
    return normalized or '0'


def is_tb_auto_busy() -> bool:
    """Return True if another process on Windows holds tb-auto's single-instance mutex."""
    if os.name != 'nt':
        return False
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.OpenMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL

    SYNCHRONIZE = 0x00100000
    handle = kernel.OpenMutexW(SYNCHRONIZE, False, r'Local\TbAutoSingleInstance')
    if handle:
        kernel.CloseHandle(handle)
        return True
    return False


def _default_tb_auto_dir() -> Path | None:
    env_dir = os.environ.get('TB_AUTO_DIR', '').strip()
    candidates = [Path(env_dir)] if env_dir else []
    candidates.extend([
        Path.home() / 'tb-auto',
        Path(r'C:\Users\Administrator\tb-auto'),
    ])
    for cand in candidates:
        if (cand / 'scripts' / 'pipeline_business_ops.py').is_file():
            return cand
    return None


@dataclass
class AutopilotConfig:
    shop: str = '销霁百货'
    session: str = 'e5-doudian-autopilot'
    state_dir: Path = DATA_ROOT / 'autopilot'
    dropship_root: Path = DATA_ROOT / 'dropship'
    jobs_root: Path = DATA_ROOT / 'jobs'
    tb_auto_dir: Path | None = None
    distribution_packs_dir: Path = Path.home() / '.tb-auto' / 'distribution-packs'
    max_daily: int = 10
    max_per_tick: int = 1
    multiplier: str = '2'
    addition: str = '7'
    apply_media: bool = True
    dry_run: bool = False
    skip_refresh_packs: bool = False
    feishu_notifier: Path | None = None
    unknown_max_age_hours: float = 4.0

    def resolved_tb_auto_dir(self) -> Path | None:
        return self.tb_auto_dir if self.tb_auto_dir is not None else _default_tb_auto_dir()

    def resolved_notifier(self) -> Path | None:
        if self.feishu_notifier is not None:
            return self.feishu_notifier
        return DEFAULT_FEISHU_NOTIFIER if DEFAULT_FEISHU_NOTIFIER.is_file() else None


def _default_state() -> dict[str, Any]:
    return {
        'schema_version': 1,
        'circuit_breaker': {
            'tripped': False,
            'reason': '',
            'detail': '',
            'tripped_at': '',
        },
        'daily_quotas': {
            'day': _today_str(),
            'copied': 0,
            'warehouse_verified': 0,
            'media_updated': 0,
        },
        'items': {},
        'last_run_at': '',
        'last_run_status': '',
        'last_alert_key': '',
    }


def load_state(state_dir: Path) -> dict[str, Any]:
    path = Path(state_dir) / 'state.json'
    if not path.is_file():
        state = _default_state()
    else:
        data = read_json(path)
        state = _default_state()
        if isinstance(data, dict):
            state.update(data)
    today = _today_str()
    quotas = state.get('daily_quotas') or {}
    if quotas.get('day') != today:
        state['daily_quotas'] = {
            'day': today,
            'copied': 0,
            'warehouse_verified': 0,
            'media_updated': 0,
        }
    return state


def save_state(state_dir: Path, state: dict[str, Any]) -> None:
    write_json(Path(state_dir) / 'state.json', state)


def _send_feishu_alert(
    cfg: AutopilotConfig,
    state: dict[str, Any],
    *,
    alert_key: str,
    title: str,
    color: str,
    markdown: str,
    dedupe: bool = True,
) -> bool:
    if dedupe and state.get('last_alert_key') == alert_key:
        return False
    notifier = cfg.resolved_notifier()
    if notifier is None or not Path(notifier).is_file():
        return False
    try:
        proc = subprocess.run(
            [sys.executable, str(notifier), '--title', title, '--color', color, '--markdown-stdin'],
            input=markdown,
            text=True,
            encoding='utf-8',
            errors='replace',
            capture_output=True,
            timeout=25,
        )
        if proc.returncode == 0:
            if dedupe:
                state['last_alert_key'] = alert_key
            return True
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def refresh_distribution_packs(cfg: AutopilotConfig) -> dict[str, Any]:
    """Invoke tb-auto's exporter to refresh ~/.tb-auto/distribution-packs read-only into packs."""
    tb_dir = cfg.resolved_tb_auto_dir()
    if tb_dir is None:
        return {'refreshed': False, 'reason': 'tb_auto_dir_not_found'}
    tb_py = tb_dir / '.venv' / 'Scripts' / 'python.exe'
    if not tb_py.is_file():
        tb_py = Path(sys.executable)
    script = tb_dir / 'scripts' / 'pipeline_business_ops.py'
    if not script.is_file():
        return {'refreshed': False, 'reason': 'pipeline_business_ops_missing'}
    try:
        child_env = dict(os.environ)
        child_env.setdefault('TB_AUTO_IMAGE_CHANNEL', 'vertex')
        child_env.setdefault('TB_AUTO_VERTEX_MODEL', 'gemini-nano-banana-3')
        proc = subprocess.run(
            [str(tb_py), str(script), 'distribute', '--all-published', '--targets', 'doudian', '--no-draft'],
            cwd=str(tb_dir),
            env=child_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=90,
        )
        return {'refreshed': proc.returncode == 0, 'returncode': proc.returncode}
    except (OSError, subprocess.SubprocessError) as exc:
        return {'refreshed': False, 'reason': str(exc)[:200]}


def _fit_title_units(title: str, max_units: int = MAX_UNITS) -> str:
    text = (title or '').strip()
    while text and title_units(text) > max_units:
        text = text[:-1].strip()
    return text


_BUNDLE = re.compile(r'(?:[0-9一二三四五六七八九十两多]+件(?:套装|套|装)|套装|全套|整套|套组|组合装?|礼盒装?)')


def _listing_title(manifest):
    title = str(manifest.get('title') or '')
    # 分发包可能只包含有货的子集，不能用它证明最低价规格也是套装。
    if _BUNDLE.search(title):
        specs = list(manifest.get('sku_price_map') or {})
        title = _BUNDLE.sub('', title)
        if '可选' not in title and len(specs) > 1:
            candidate = title + '多款可选'
            if title_units(candidate) > MAX_UNITS:
                for filler in ('四季通用', '装饰用品', '饰品'):
                    if title_units(candidate) <= MAX_UNITS:
                        break
                    candidate = candidate.replace(filler, '')
            if title_units(candidate) <= MAX_UNITS:
                title = candidate
    return _fit_title_units(title)


def _detect_bundle_sku_risk(expected_skus: dict[str, Any] | None) -> dict[str, Any] | None:
    """Detect lowest-price single SKU vs expensive bundle SKU disparity even if title omits 套装."""
    if not isinstance(expected_skus, dict) or len(expected_skus) < 2:
        return None
    parsed: list[tuple[str, Decimal]] = []
    for name, raw_val in expected_skus.items():
        raw_price = (
            raw_val.get('purchase_price') if raw_val.get('purchase_price') is not None else raw_val.get('price')
        ) if isinstance(raw_val, dict) else raw_val
        try:
            price = Decimal(str(raw_price))
        except (InvalidOperation, ValueError, TypeError):
            continue
        if price.is_finite() and price > 0:
            parsed.append((str(name), price))
    if len(parsed) < 2:
        return None
    min_p = min(p for _, p in parsed)
    max_p = max(p for _, p in parsed)
    if max_p < min_p * Decimal('1.8'):
        return None
    lowest = [n for n, p in parsed if p == min_p]
    bundles = [n for n, p in parsed if p > min_p and (_BUNDLE.search(n) or '+' in n)]
    if not bundles or any(_BUNDLE.search(n) or '+' in n for n in lowest):
        return None
    return {
        'min_price': format(min_p, '.2f'),
        'max_price': format(max_p, '.2f'),
        'lowest_skus': lowest[:5],
        'bundle_skus': bundles[:5],
        'note': '最低价为单件且与套装价差较大，仅改标题可能仍被主图拦截',
    }


def discover_eligible_packs(packs_dir: Path, state: dict[str, Any]) -> list[dict[str, Any]]:
    """Return validated doudian distribution manifests not already completed or parked."""
    root = Path(packs_dir)
    if not root.is_dir():
        return []
    items_state = state.get('items') or {}
    eligible: list[dict[str, Any]] = []
    for manifest_path in sorted(root.glob('ali-*/doudian/manifest.json')):
        try:
            manifest = read_json(manifest_path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        offer_id = str(manifest.get('source_offer_id') or '').strip()
        if not offer_id.isdigit():
            continue
        existing = items_state.get(offer_id) or {}
        if existing.get('stage') in TERMINAL_OR_HOLD_STAGES:
            continue
        title = _listing_title(manifest)
        _, title_errors = validate_title(title)
        if title_errors:
            continue
        mains = [Path(p) for p in (manifest.get('mains') or [])]
        details = [Path(p) for p in (manifest.get('details') or [])]
        if len(mains) < 5 or not all(p.is_file() for p in mains[:5]):
            continue
        if len(details) < 1 or not all(p.is_file() for p in details[:6]):
            continue
        pricing = manifest.get('pricing_breakdown') or {}
        purchase_price = pricing.get('purchase_price_cny')
        if not isinstance(purchase_price, (int, float)) or float(purchase_price) <= 0:
            continue
        eligible.append({
            'offer_id': offer_id,
            'job_id': str(manifest.get('source_job_id') or manifest_path.parent.parent.name),
            'title': title,
            'purchase_price': str(round(float(purchase_price), 2)),
            'mains': [str(p) for p in mains[:5]],
            'details': [str(p) for p in details[:6]],
            'manifest_path': str(manifest_path),
            'offer_url': f'https://detail.1688.com/offer/{offer_id}.html',
        })
    return eligible


def _stage_media_assets(staging_dir: Path, mains: list[str], details: list[str]) -> Path:
    """Copy pack images into a fresh staging directory using jobs.prepare()'s exact names."""
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    for idx, src in enumerate(mains[:5], start=1):
        src_path = Path(src)
        ext = src_path.suffix.lower() if src_path.suffix.lower() in ('.jpg', '.jpeg', '.png') else '.jpg'
        shutil.copy2(src_path, staging_dir / f'main_0{idx}{ext}')
    for idx, src in enumerate(details, start=1):
        src_path = Path(src)
        ext = src_path.suffix.lower() if src_path.suffix.lower() in ('.jpg', '.jpeg', '.png') else '.jpg'
        shutil.copy2(src_path, staging_dir / f'detail_{idx}{ext}')
    return staging_dir


def _close_owned_tabs(bridge: EgoBridge) -> None:
    """Close only agent-owned tabs in this autopilot's isolated Ego session."""
    try:
        listed = bridge.command('list_tabs') or {}
    except Exception:
        return
    for tab in listed.get('tabs') or []:
        if not tab.get('owned') or not tab.get('tabId'):
            continue
        try:
            bridge.command('attach_tab', {'tabId': tab['tabId']})
            bridge.command('close_tab')
        except Exception:
            pass


def _default_session_probe(session: str) -> dict[str, Any]:
    """Open Miaoshou in `session` and keep the tab active for downstream steps."""
    bridge = EgoBridge(session=session)
    try:
        bridge.require_ready()
        pages = DropshipPages(bridge)
        pages.navigate_miaoshou(OPPORTUNITY_PATH)
        time.sleep(10)
        return pages.check_session()
    except Exception:
        _close_owned_tabs(bridge)
        raise


def _default_session_cleanup(session: str) -> None:
    _close_owned_tabs(EgoBridge(session=session))


class _WarehouseEditor(Editor):
    def check(self, manifest):
        result = super().check(manifest)
        self.require_warehouse(manifest)
        return result

    def require_warehouse(self, manifest):
        status = DropshipPages(self.bridge).read_review_status(product_id=manifest['product_id'])
        if status.get('warehouse_selected') is not True:
            raise DoudianError('warehouse_unconfirmed', '未明确选中商品状态「下架」，禁止提交。')


def _default_media_publisher(
    *,
    cfg: AutopilotConfig,
    offer_id: str,
    product_id: str,
    title: str,
    mains: list[str],
    details: list[str],
) -> dict[str, Any]:
    if not mains or not details:
        raise DoudianError('distribution_pack_missing', '缺少分发包素材，无法上传图文。')
    staging = _stage_media_assets(
        Path(cfg.state_dir) / 'media-staging' / offer_id,
        mains,
        details,
    )
    edit_url = f'https://fxg.jinritemai.com/ffa/g/create?product_id={product_id}'
    prep = prepare_media_job(staging, title, edit_url, cfg.shop, jobs_root=cfg.jobs_root)
    job_dir = Path(prep['job_dir'])
    bridge = EgoBridge(session=cfg.session)
    try:
        editor = _WarehouseEditor(bridge)
        wf = Workflow(job_dir, editor)
        if prep['state'].get('stage') == 'prepared':
            wf.upload(apply=True)
            result = wf.submit(apply=True)
        else:
            wf.reload()
            stage = wf.state.get('stage')
            if stage == 'uploaded' and not wf.state.get('last_error'):
                result = wf.submit(apply=True)
            elif stage in ('submitting', 'submitted', 'saved'):
                result = wf.verify()
            else:
                raise DoudianError('media_incomplete', f'保留原图文任务，当前阶段 {stage}')
        if result.get('verified') is not True or result.get('stage') != 'saved':
            raise DoudianError('media_incomplete', '未独立读回完整图文，不能记为入仓。')
        editor.require_warehouse(wf.manifest)
        list_check = DropshipPages(bridge).read_target_review_status(str(product_id))
        plat_state = list_check.get('platform_state')
        if plat_state in ('售卖中', '审核驳回', '已封禁'):
            raise DoudianError('warehouse_unconfirmed', f'提交后列表状态异常：{plat_state}')
        return result
    finally:
        _close_owned_tabs(bridge)


def _record_item(
    state: dict[str, Any],
    offer_id: str,
    **fields: Any,
) -> dict[str, Any]:
    items = state.setdefault('items', {})
    entry = dict(items.get(offer_id) or {'source_offer_id': offer_id})
    entry.update(fields)
    entry['updated_at'] = _now_iso()
    items[offer_id] = entry
    return entry


def _size_from_skus(names):
    """只提取每个款式明示的尺寸。颜色可合并，同款异尺寸或缺失时交人工。"""
    sizes = {}
    for name in names:
        m = re.fullmatch(r'[\u4e00-\u9fff]{0,6}?(围巾|帽子带球)(\d+(?:\.\d+)?cm(?:宽|\*|×)\d+(?:\.\d+)?cm[长高])', name)
        if not m:
            return None
        kind, size = m.groups()
        if any(Decimal(x) <= 0 for x in re.findall(r'\d+(?:\.\d+)?', size)):
            return None
        if sizes.setdefault(kind, size) != size:
            return None
    return '，'.join(k + v for k, v in sizes.items()) or None


def _verify_copy(cfg, task_id, run_task):
    """历史行只能证明复制，必须在原任务上继续核对官方商品。"""
    args = argparse.Namespace(task_id=task_id, apply=True, readback_only=True,
                              data_root=str(cfg.dropship_root), session=cfg.session)
    first = run_task(args)
    if first.get('stage') == 'copied' and first.get('target_product_id'):
        target = str(first['target_product_id'])
        checklist = first.get('manual_attributes')
        need_second = True
    elif (first.get('stage') == 'copy_confirmed'
          and (first.get('target_product_id') or (first.get('verification') or {}).get('product_id'))
          and first.get('manual_attributes')):
        target = str(first.get('target_product_id') or (first.get('verification') or {}).get('product_id'))
        checklist = first.get('manual_attributes')
        need_second = False
    else:
        return first
    job = Path(cfg.dropship_root) / task_id
    expected = {}
    size = None
    if checklist:
        if str(checklist.get('target_product_id')) != target or checklist.get('missing_count') != 1:
            return first
        fields = [x.get('attribute') for x in checklist.get('items', [])]
        if fields != ['尺寸'] or not cfg.apply_media:
            return first
        ds = read_json(job / 'state.json')
        expected = ds.get('expected_skus') or {}
        size = _size_from_skus(expected)
        if not size or str(ds.get('target_product_id')) != target:
            return first
        checklist['sku_size_candidate'] = size
    result = run_task(args) if need_second else dict(first)
    report = result.get('verification') or {}
    if str(report.get('product_id') or result.get('target_product_id') or target) != target:
        return {'stage': 'blocked', 'target_product_id': target, 'copy_outcome': 'target_id_changed'}
    result['target_product_id'] = target
    if not checklist:
        return result
    # 只有同店、同一草稿、明示的缺项、官方完整 SKU 与来源一致才允许补值。
    if (result.get('stage') != 'copy_confirmed' or report.get('stage') != 'copy_confirmed'
            or str(report.get('product_id')) != target or report.get('blockers')
            or result.get('platform_review_source') != 'doudian_draft_box'
            or result.get('platform_review_status') != '待提交' or result.get('warehouse_selected') is not True
            or sorted(r['sku'] for r in report.get('sku_rows', [])) != sorted(expected)):
        return first
    from .attribute_workflow import publish_attributes
    identity = {'product_id': target, 'shop': cfg.shop,
                'edit_url': f'https://fxg.jinritemai.com/ffa/g/create?product_id={target}'}
    editor = _WarehouseEditor(EgoBridge(session=cfg.session))
    try:
        saved = publish_attributes(editor, identity, {'尺寸': size}, root=Path(cfg.jobs_root).parent)
    except DoudianError as exc:
        if exc.waiting or exc.code in BREAKER_ERROR_CODES:
            raise
        checklist['resolution_error'] = exc.code
        return first
    if saved.get('stage') != 'saved' or not saved.get('persisted'):
        return first
    # 补属性已单独提交，待下一轮只读核验，禁止立即二次提交。
    return {'stage': 'attributes_saved', 'target_product_id': target, 'attributes': {'尺寸': size}}


def _handle_verify_result(
    cfg: AutopilotConfig,
    state: dict[str, Any],
    pack: dict[str, Any],
    verify_res: dict[str, Any],
    media_publisher: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    offer_id = pack['offer_id']
    verification = verify_res.get('verification') if isinstance(verify_res.get('verification'), dict) else {}
    task_id = verify_res.get('task_id') or (state.get('items') or {}).get(offer_id, {}).get('dropship_task_id')
    dropship_target_id = None
    if task_id:
        ds_state_path = Path(cfg.dropship_root) / str(task_id) / 'state.json'
        if ds_state_path.is_file():
            try:
                dropship_target_id = read_json(ds_state_path).get('target_product_id')
            except (OSError, ValueError):
                pass
    target_id = (
        verify_res.get('target_product_id')
        or verify_res.get('product_id')
        or verification.get('product_id')
        or (state['items'].get(offer_id) or {}).get('target_product_id')
        or dropship_target_id
    )
    stage = verify_res.get('stage')
    manual_attrs = verify_res.get('manual_attributes')

    if stage == 'attributes_saved':
        entry = _record_item(state, offer_id, stage='copied', target_product_id=target_id,
                             attributes=verify_res['attributes'], last_error='')
        state['daily_quotas']['copied'] += 1
        return {'offer_id': offer_id, 'outcome': stage, 'item': entry}

    if manual_attrs:
        entry = _record_item(
            state,
            offer_id,
            job_id=pack.get('job_id'),
            title=pack.get('title'),
            target_product_id=target_id,
            stage='manual_attributes_required',
            missing_attributes=manual_attrs,
            last_error=manual_attrs.get('resolution_error') or 'manual_attributes_required',
        )
        _send_feishu_alert(
            cfg,
            state,
            alert_key=f'doudian-manual-attrs:{offer_id}',
            title='抖店新品待人工补必填属性',
            color='orange',
            markdown=(
                f'- 商品：{pack.get("title")}\n'
                f'- 1688 ID：`{offer_id}` / 抖店 ID：`{target_id}`\n'
                f'- 缺项：{[i.get("attribute") for i in manual_attrs.get("items", [])]}\n'
                f'- SKU 尺寸参考：{manual_attrs.get("sku_size_candidate") or "无完整证据"}\n'
                f'- 状态：{manual_attrs.get("resolution_error") or "待核实"}，保留原商品。'
            ),
        )
        return {'offer_id': offer_id, 'outcome': 'manual_attributes_required', 'item': entry}

    if stage == 'verification_pending':
        entry = _record_item(
            state,
            offer_id,
            job_id=pack.get('job_id'),
            title=pack.get('title'),
            target_product_id=target_id,
            stage='blocked',
            last_error=verification.get('reason') or 'verification_pending',
        )
        return {'offer_id': offer_id, 'outcome': 'blocked', 'item': entry}

    if stage == 'blocked':
        entry = _record_item(
            state,
            offer_id,
            job_id=pack.get('job_id'),
            title=pack.get('title'),
            stage='blocked',
            target_product_id=target_id,
            last_error=verify_res.get('copy_outcome') or 'copy_failed',
        )
        return {'offer_id': offer_id, 'outcome': 'blocked', 'item': entry}

    if not target_id:
        entry = _record_item(
            state,
            offer_id,
            job_id=pack.get('job_id'),
            title=pack.get('title'),
            stage='unknown',
        )
        return {'offer_id': offer_id, 'outcome': 'unknown', 'item': entry}

    if (stage == 'copy_confirmed' and verification.get('stage') == 'copy_confirmed'
            and str(verification.get('product_id')) == str(target_id)
            and not verification.get('blockers')
            and verify_res.get('platform_review_status') in ('审核中', '待审核')
            and (not dropship_target_id or str(dropship_target_id) == str(target_id))):
        entry = _record_item(
            state,
            offer_id,
            job_id=pack.get('job_id'),
            title=pack.get('title'),
            target_product_id=target_id,
            stage='copied',
            last_error=f"platform_review_pending:{verify_res.get('platform_review_status')}",
        )
        return {'offer_id': offer_id, 'outcome': 'review_pending', 'item': entry}

    prev_recorded_tid = (state['items'].get(offer_id) or {}).get('target_product_id')
    if (stage != 'copy_confirmed' or verification.get('stage') != 'copy_confirmed'
            or str(verification.get('product_id')) != str(target_id)
            or verification.get('blockers') or verify_res.get('warehouse_selected') is not True
            or verify_res.get('platform_review_status') not in ('已下架', '审核通过')
            or (dropship_target_id and str(dropship_target_id) != str(target_id))
            or (prev_recorded_tid is not None and str(prev_recorded_tid) != str(target_id))):
        entry = _record_item(state, offer_id, target_product_id=target_id, stage='blocked',
                             last_error='官方价格、商品身份或下架状态未确认，禁止提交图文')
        return {'offer_id': offer_id, 'outcome': 'blocked', 'item': entry}

    prev_stage = (state.get('items') or {}).get(offer_id, {}).get('stage')
    if prev_stage not in ('copied', 'warehouse_verified'):
        state['daily_quotas']['copied'] = int(state['daily_quotas'].get('copied', 0)) + 1
    _record_item(
        state,
        offer_id,
        job_id=pack.get('job_id'),
        title=pack.get('title'),
        target_product_id=target_id,
        stage='copied',
        last_error='',
    )
    save_state(cfg.state_dir, state)
    if not cfg.apply_media:
        entry = _record_item(
            state,
            offer_id,
            job_id=pack.get('job_id'),
            title=pack.get('title'),
            target_product_id=target_id,
            stage='warehouse_verified',
            last_error='',
        )
        state['daily_quotas']['warehouse_verified'] = int(state['daily_quotas'].get('warehouse_verified', 0)) + 1
        return {'offer_id': offer_id, 'outcome': 'warehouse_verified', 'item': entry}

    try:
        pub = media_publisher(
            cfg=cfg,
            offer_id=offer_id,
            product_id=str(target_id),
            title=pack['title'],
            mains=pack['mains'],
            details=pack['details'],
        )
    except DoudianError as exc:
        if exc.code in ('platform_validation', 'platform_rejected', 'warehouse_unconfirmed',
                        'media_incomplete', 'distribution_pack_missing'):
            hold = 'manual_attributes_required'
            if '套装' in str(exc) and '单件' in str(exc):
                hold = 'bundle_review_required'
            elif exc.code != 'platform_validation':
                hold = 'media_review_required'
            entry = _record_item(
                state,
                offer_id,
                job_id=pack.get('job_id'),
                title=pack.get('title'),
                target_product_id=target_id,
                stage=hold,
                last_error=f'{exc.code}: {exc}',
            )
            _send_feishu_alert(
                cfg,
                state,
                alert_key=f'doudian-validation:{offer_id}',
                title='抖店新品图文发布受阻（需补必填/处理驳回）',
                color='orange',
                markdown=(
                    f'- 商品：{pack.get("title")}\n'
                    f'- 1688 ID：`{offer_id}` / 抖店 ID：`{target_id}`\n'
                    f'- 原因：`{exc.code}` — {exc}'
                ),
            )
            return {'offer_id': offer_id, 'outcome': hold, 'item': entry}
        raise

    if pub.get('verified') is not True or pub.get('stage') != 'saved':
        entry = _record_item(state, offer_id, stage='media_review_required', last_error='media_unverified')
        return {'offer_id': offer_id, 'outcome': 'media_review_required', 'item': entry}
    state['daily_quotas']['media_updated'] = int(state['daily_quotas'].get('media_updated', 0)) + 1
    state['daily_quotas']['warehouse_verified'] = int(state['daily_quotas'].get('warehouse_verified', 0)) + 1
    entry = _record_item(
        state,
        offer_id,
        job_id=pack.get('job_id'),
        title=pack.get('title'),
        target_product_id=target_id,
        media_job_dir=pub.get('job_dir'),
        stage='warehouse_verified',
        last_error='',
    )
    _send_feishu_alert(
        cfg,
        state,
        alert_key=f'doudian-verified:{target_id}',
        title='E5 抖店新品已自动入仓（待上架）',
        color='green',
        markdown=(
            f'- 店铺：{cfg.shop}\n'
            f'- 商品：{pack.get("title")}\n'
            f'- 抖店 ID：`{target_id}`（货架：`放入仓库`）\n'
            f'- 源 1688：`{offer_id}` | 主图 5/5 + 详情 {len(pack["details"])} 张已核验'
        ),
        dedupe=False,
    )
    return {'offer_id': offer_id, 'outcome': 'warehouse_verified', 'item': entry}


def _audit_warehouse_verified(cfg: AutopilotConfig, items: dict[str, Any]) -> list[dict[str, Any]]:
    """Read-only audit of warehouse_verified entries to surface historical media or price readback gaps."""
    gaps: list[dict[str, Any]] = []
    for offer_id, item in items.items():
        if item.get('stage') != 'warehouse_verified':
            continue
        product_id = item.get('target_product_id')
        task_id = item.get('dropship_task_id')
        media_dir = item.get('media_job_dir')
        reasons: list[str] = []
        media_stage = None
        if cfg.apply_media:
            if not media_dir:
                reasons.append('media_job_missing')
            else:
                ms_path = Path(str(media_dir)) / 'state.json'
                if not ms_path.is_file():
                    reasons.append('media_state_missing')
                else:
                    try:
                        media_stage = read_json(ms_path).get('stage')
                    except (OSError, ValueError):
                        media_stage = 'unreadable'
                    if media_stage != 'saved':
                        reasons.append('media_not_saved')
        if task_id:
            tr_path = cfg.dropship_root / str(task_id) / 'target-readback.json'
            if not tr_path.is_file():
                reasons.append('price_readback_missing')
        else:
            reasons.append('dropship_task_missing')
        if reasons:
            gaps.append({
                'offer_id': offer_id,
                'product_id': product_id,
                'media_stage': media_stage,
                'gaps': reasons,
            })
    return gaps


def _pending_fixes(cfg, items):
    # 旧版把各种驳回都归到了缺属性。只读列出可复核的修订，不重置任务或覆盖商品。
    fixes = []
    for offer, item in items.items():
        if item.get('stage') not in TERMINAL_OR_HOLD_STAGES - {'warehouse_verified'}:
            continue
        error = str(item.get('last_error') or '')
        row = {'offer_id': offer, 'product_id': item.get('target_product_id')}
        ds = None
        if item.get('dropship_task_id'):
            ds_path = cfg.dropship_root / str(item.get('dropship_task_id')) / 'state.json'
            if ds_path.is_file():
                try:
                    ds = read_json(ds_path)
                except (OSError, ValueError):
                    ds = None
        if row['product_id'] and cfg.jobs_root.is_dir():
            blockers = unresolved_siblings(cfg.jobs_root, str(row['product_id']))
            if blockers:
                row['blocking_media_jobs'] = [
                    {'job': Path(b['job_dir']).name, 'stage': b.get('stage')}
                    for b in blockers
                ]
        if '套装' in error and '单件' in error:
            row['reason'] = 'bundle_review_required'
            row['needs_image_or_sku_action'] = True
            path = cfg.distribution_packs_dir / f'ali-{offer}' / 'doudian' / 'manifest.json'
            if path.is_file():
                manifest = read_json(path)
                if str(manifest.get('source_offer_id')) == offer:
                    title = _listing_title(manifest)
                    if not validate_title(title)[1]:
                        row['title_candidate'] = title
                    expected = (ds or {}).get('expected_skus') or {}
                    pack_skus = manifest.get('sku_price_map') or {}
                    if expected and len(expected) < len(pack_skus):
                        row['expected_skus_incomplete'] = True
                        row['expected_sku_count'] = len(expected)
                        row['pack_sku_count'] = len(pack_skus)
                    risk = _detect_bundle_sku_risk(expected) or _detect_bundle_sku_risk(pack_skus)
                    if risk:
                        row['bundle_sku_risk'] = risk
        elif '尾数' in error or '运费' in error:
            row['reason'] = 'price_readback_required'
        elif any(x.get('attribute') == '尺寸' for x in (item.get('missing_attributes') or {}).get('items', [])):
            row['reason'] = 'size_review_required'
            if ds and ds.get('target_product_id') == row['product_id'] and ds.get('source_product_id') == offer:
                row['size_candidate'] = _size_from_skus(ds.get('expected_skus') or {})
        else:
            continue
        fixes.append(row)
    return fixes


def build_status(cfg: AutopilotConfig, *, busy_checker: Callable[[], bool] | None = None) -> dict[str, Any]:
    state = load_state(cfg.state_dir)
    eligible = discover_eligible_packs(cfg.distribution_packs_dir, state)
    items = state.get('items') or {}
    stage_counts: dict[str, int] = {}
    for item in items.values():
        st = str(item.get('stage') or 'unknown')
        stage_counts[st] = stage_counts.get(st, 0) + 1
    tb_busy = (busy_checker or is_tb_auto_busy)()
    return {
        'ok': True,
        'shop': cfg.shop,
        'tb_auto_busy': tb_busy,
        'circuit_breaker': state['circuit_breaker'],
        'daily_quotas': state['daily_quotas'],
        'max_daily': cfg.max_daily,
        'eligible_pack_count': len(eligible),
        'eligible_offer_ids': [p['offer_id'] for p in eligible[:20]],
        'stage_counts': stage_counts,
        'pending_fixes': _pending_fixes(cfg, items),
        'warehouse_audit_gaps': _audit_warehouse_verified(cfg, items),
        'unknown_items': [k for k, v in items.items() if v.get('stage') == 'unknown'],
        'manual_attributes_items': [
            {'offer_id': k, 'product_id': v.get('target_product_id'), 'error': v.get('last_error')}
            for k, v in items.items()
            if v.get('stage') == 'manual_attributes_required'
        ],
        'warehouse_verified_ids': [
            v.get('target_product_id') for v in items.values() if v.get('stage') == 'warehouse_verified'
        ],
        'last_run_at': state.get('last_run_at'),
        'last_run_status': state.get('last_run_status'),
    }


def _unknown_age_seconds(cfg: AutopilotConfig, task_id: str, item: dict[str, Any]) -> float | None:
    ds_path = cfg.dropship_root / str(task_id) / 'state.json'
    if ds_path.is_file():
        try:
            ds = read_json(ds_path)
            started = ds.get('copy_intent_at')
            if isinstance(started, (int, float)) and started > 0:
                return max(0.0, time.time() - float(started))
        except (OSError, ValueError):
            pass
    updated = item.get('updated_at')
    if updated:
        try:
            ts = datetime.fromisoformat(str(updated)).timestamp()
            return max(0.0, time.time() - ts)
        except ValueError:
            pass
    return None


def reset_breaker(cfg: AutopilotConfig, reason: str) -> dict[str, Any]:
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    with Lock(cfg.state_dir / 'autopilot.lock'):
        state = load_state(cfg.state_dir)
        state['circuit_breaker'] = {
            'tripped': False,
            'reason': f'reset:{reason}',
            'detail': '',
            'tripped_at': '',
        }
        state['last_alert_key'] = ''
        save_state(cfg.state_dir, state)
    return {'ok': True, 'circuit_breaker': state['circuit_breaker']}


def set_breaker(cfg: AutopilotConfig, reason: str, detail: str = '') -> dict[str, Any]:
    """Manually trip circuit_breaker without sending alerts (e.g. initial login gate)."""
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    with Lock(cfg.state_dir / 'autopilot.lock'):
        state = load_state(cfg.state_dir)
        state['circuit_breaker'] = {
            'tripped': True,
            'reason': reason,
            'detail': detail[:400],
            'tripped_at': _now_iso(),
        }
        save_state(cfg.state_dir, state)
    return {'ok': True, 'circuit_breaker': state['circuit_breaker']}


def run_tick(
    cfg: AutopilotConfig,
    *,
    busy_checker: Callable[[], bool] | None = None,
    session_probe: Callable[[str], dict[str, Any]] | None = None,
    session_cleanup: Callable[[str], None] | None = None,
    media_publisher: Callable[..., dict[str, Any]] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    prepare_fn: Callable[..., dict[str, Any]] = dropship.prepare_task,
    run_task_fn: Callable[[Any], dict[str, Any]] = dropship.run_task,
) -> dict[str, Any]:
    """Execute one fail-closed Douyin Shop listing tick."""
    check_busy = busy_checker or is_tb_auto_busy
    probe_session = session_probe or _default_session_probe
    cleanup_session = session_cleanup if session_cleanup is not None else (
        _default_session_cleanup if session_probe is None else None
    )
    publish_media = media_publisher or _default_media_publisher

    if cfg.dry_run:
        status = build_status(cfg, busy_checker=check_busy)
        status['dry_run'] = True
        status['exit_code'] = EXIT_CIRCUIT_BREAKER if status['circuit_breaker'].get('tripped') else EXIT_OK
        return status

    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    with Lock(cfg.state_dir / 'autopilot.lock'):
        state = load_state(cfg.state_dir)
        if state['circuit_breaker'].get('tripped'):
            return {
                'ok': False,
                'exit_code': EXIT_CIRCUIT_BREAKER,
                'reason': 'circuit_breaker_tripped',
                'circuit_breaker': state['circuit_breaker'],
            }
        if check_busy():
            return {
                'ok': False,
                'exit_code': EXIT_LOCK_BUSY,
                'reason': 'tb_auto_busy',
            }
        if int(state['daily_quotas'].get('warehouse_verified', 0)) >= cfg.max_daily:
            state['last_run_at'] = _now_iso()
            state['last_run_status'] = 'daily_quota_reached'
            save_state(cfg.state_dir, state)
            return {
                'ok': True,
                'exit_code': EXIT_OK,
                'reason': 'daily_quota_reached',
                'daily_quotas': state['daily_quotas'],
            }

        refresh_info = {'refreshed': False, 'skipped': True}
        if not cfg.skip_refresh_packs:
            refresh_info = refresh_distribution_packs(cfg)

        eligible = discover_eligible_packs(cfg.distribution_packs_dir, state)
        pack_by_offer = {p['offer_id']: p for p in eligible}
        unknown_entries = [
            (offer_id, item)
            for offer_id, item in (state.get('items') or {}).items()
            if item.get('stage') in ('unknown', 'copied') and item.get('dropship_task_id')
        ]

        if not unknown_entries and not eligible:
            state['last_run_at'] = _now_iso()
            state['last_run_status'] = 'nothing_to_do'
            save_state(cfg.state_dir, state)
            return {
                'ok': True,
                'exit_code': EXIT_OK,
                'reason': 'nothing_to_do',
                'refresh': refresh_info,
            }

        outcomes: list[dict[str, Any]] = []
        try:
            try:
                sess = probe_session(cfg.session)
            except DoudianError as exc:
                if exc.code in BREAKER_ERROR_CODES or exc.waiting:
                    return _trip_breaker(
                        cfg,
                        state,
                        reason=exc.code,
                        detail=str(exc),
                    )
                raise

            if sess.get('login_required'):
                return _trip_breaker(
                    cfg,
                    state,
                    reason='doudian_auth_required',
                    detail=f"{sess.get('login_marker') or '登录失效'} ({sess.get('page_url') or ''})",
                )
            if (
                sess.get('host') == 'fuwu.jinritemai.com'
                or str(sess.get('path') or '').startswith('/authorize')
                or (sess.get('channel') and sess.get('channel') != 'miaoshou')
            ):
                return _trip_breaker(
                    cfg,
                    state,
                    reason='miaoshou_oauth_required',
                    detail=f"妙手未完成服务市场授权跳转（{sess.get('page_url') or ''}），请在 E5 Ego 浏览器点击确认进入妙手后再复位",
                )

            # 1) Never re-apply unknown tasks: verify read-only first.
            for offer_id, item in unknown_entries[: cfg.max_per_tick]:
                task_id = item['dropship_task_id']
                verify_res = _verify_copy(cfg, task_id, run_task_fn)
                pack = pack_by_offer.get(offer_id) or {
                    'offer_id': offer_id,
                    'job_id': item.get('job_id', f'ali-{offer_id}'),
                    'title': item.get('title', ''),
                    'mains': [],
                    'details': [],
                }
                outcome_row = _handle_verify_result(cfg, state, pack, verify_res, publish_media)
                if outcome_row.get('outcome') == 'unknown' and cfg.unknown_max_age_hours > 0:
                    age = _unknown_age_seconds(cfg, task_id, outcome_row['item'])
                    if age is not None and age >= float(cfg.unknown_max_age_hours) * 3600.0:
                        stale_entry = _record_item(
                            state,
                            offer_id,
                            stage='unknown_stale_review',
                            last_error='unknown_timeout_manual_check',
                        )
                        outcome_row = {'offer_id': offer_id, 'outcome': 'unknown_stale_review', 'item': stale_entry}
                        _send_feishu_alert(
                            cfg,
                            state,
                            alert_key=f'doudian-unknown-stale:{offer_id}',
                            title='E5 抖店铺货超时未查到历史（转人工核查，禁重铺）',
                            color='orange',
                            markdown=(
                                f'- 商品：{pack.get("title")}\n'
                                f'- 1688 ID：`{offer_id}` / 任务：`{task_id}`\n'
                                '- 处理：只读核查超时仍无复制历史记录，已暂停排队避免阻塞后续商品；请人工在妙手历史核实，禁止重铺。'
                            ),
                        )
                outcomes.append(outcome_row)
                save_state(cfg.state_dir, state)

            # 2) Process new eligible packs up to max_per_tick total actions.
            remaining_slots = max(0, cfg.max_per_tick - len(outcomes))
            for pack in eligible:
                if remaining_slots <= 0:
                    break
                offer_id = pack['offer_id']
                if (state.get('items') or {}).get(offer_id, {}).get('stage') in ('unknown', 'copied'):
                    continue
                try:
                    prep = prepare_fn(
                        source_product_id=offer_id,
                        offer_url=pack['offer_url'],
                        shop=cfg.shop,
                        source_price=pack['purchase_price'],
                        multiplier=_normalize_formula_number(cfg.multiplier),
                        addition=_normalize_formula_number(cfg.addition),
                        root=cfg.dropship_root,
                        source_title=pack['title'],
                        allow_risk=False,
                    )
                except DoudianError as exc:
                    if exc.code == 'dropship_task_conflict':
                        conflict_fields: dict[str, Any] = {
                            'job_id': pack['job_id'],
                            'title': pack['title'],
                            'stage': 'blocked',
                            'last_error': f'{exc.code}: {exc}',
                        }
                        if cfg.dropship_root.is_dir():
                            for ds_dir in sorted(cfg.dropship_root.glob(f'dropship-{offer_id}-*')):
                                st_file = ds_dir / 'state.json'
                                if st_file.is_file():
                                    try:
                                        ds = read_json(st_file)
                                        conflict_fields['dropship_task_id'] = ds_dir.name
                                        if ds.get('target_product_id'):
                                            conflict_fields['target_product_id'] = ds.get('target_product_id')
                                        if ds.get('stage') in ('unknown', 'copied'):
                                            conflict_fields['last_error'] = f'{exc.code} (existing={ds.get("stage")}): {exc}'
                                    except (OSError, ValueError):
                                        pass
                                    break
                        entry = _record_item(state, offer_id, **conflict_fields)
                        outcomes.append({'offer_id': offer_id, 'outcome': 'blocked', 'item': entry})
                        save_state(cfg.state_dir, state)
                        continue
                    raise
                task_id = prep['task_id']
                if prep.get('stage') == 'blocked':
                    entry = _record_item(
                        state,
                        offer_id,
                        job_id=pack['job_id'],
                        dropship_task_id=task_id,
                        title=pack['title'],
                        stage='blocked',
                        last_error='dropship_task_blocked',
                    )
                    outcomes.append({'offer_id': offer_id, 'outcome': 'blocked', 'item': entry})
                    save_state(cfg.state_dir, state)
                    continue
                precheck = prep.get('category_precheck') or {}
                if precheck.get('risk') == 'high' and not precheck.get('allow_risk'):
                    entry = _record_item(
                        state,
                        offer_id,
                        job_id=pack['job_id'],
                        dropship_task_id=task_id,
                        title=pack['title'],
                        stage='blocked_high_risk',
                        last_error='category_precheck_high_risk',
                    )
                    outcomes.append({'offer_id': offer_id, 'outcome': 'blocked_high_risk', 'item': entry})
                    save_state(cfg.state_dir, state)
                    continue

                stage = prep.get('stage')
                _record_item(
                    state,
                    offer_id,
                    job_id=pack['job_id'],
                    dropship_task_id=task_id,
                    title=pack['title'],
                    stage=stage,
                )
                save_state(cfg.state_dir, state)

                if stage == 'prepared':
                    res1 = run_task_fn(argparse.Namespace(
                        task_id=task_id,
                        apply=True,
                        data_root=str(cfg.dropship_root),
                        session=cfg.session,
                    ))
                    stage = res1.get('stage', stage)
                    _record_item(state, offer_id, stage=stage)
                    save_state(cfg.state_dir, state)

                if stage == 'settings_verified':
                    res2 = run_task_fn(argparse.Namespace(
                        task_id=task_id,
                        apply=True,
                        data_root=str(cfg.dropship_root),
                        session=cfg.session,
                    ))
                    stage = res2.get('stage', 'unknown')
                    _record_item(state, offer_id, stage=stage)
                    save_state(cfg.state_dir, state)
                    sleep_fn(float(dropship.SETTLE_SECONDS))

                verify_res = _verify_copy(cfg, task_id, run_task_fn)
                outcomes.append(_handle_verify_result(cfg, state, pack, verify_res, publish_media))
                save_state(cfg.state_dir, state)
                remaining_slots -= 1

            state['last_run_at'] = _now_iso()
            state['last_run_status'] = 'ok'
            save_state(cfg.state_dir, state)
            return {
                'ok': True,
                'exit_code': EXIT_OK,
                'refresh': refresh_info,
                'outcomes': outcomes,
                'daily_quotas': state['daily_quotas'],
            }
        except DoudianError as exc:
            if exc.code in BREAKER_ERROR_CODES or exc.waiting:
                return _trip_breaker(cfg, state, reason=exc.code, detail=str(exc))
            state['last_run_at'] = _now_iso()
            state['last_run_status'] = f'error:{exc.code}'
            save_state(cfg.state_dir, state)
            return {
                'ok': False,
                'exit_code': EXIT_RETRYABLE,
                'error_code': exc.code,
                'error': str(exc),
                'outcomes': outcomes,
            }
        finally:
            if cleanup_session is not None:
                cleanup_session(cfg.session)


def _trip_breaker(
    cfg: AutopilotConfig,
    state: dict[str, Any],
    *,
    reason: str,
    detail: str,
) -> dict[str, Any]:
    state['circuit_breaker'] = {
        'tripped': True,
        'reason': reason,
        'detail': detail[:400],
        'tripped_at': _now_iso(),
    }
    state['last_run_at'] = _now_iso()
    state['last_run_status'] = f'breaker:{reason}'
    _send_feishu_alert(
        cfg,
        state,
        alert_key=f'doudian-breaker:{reason}',
        title='E5 抖店挂机已熔断（需要处理登录/环境）',
        color='red',
        markdown=(
            f'- 原因：`{reason}`\n'
            f'- 详情：{detail[:300]}\n'
            f'- 解除：处理完毕后在 E5 运行 `e5_doudian_autopilot.py reset-breaker --reason fixed`'
        ),
    )
    save_state(cfg.state_dir, state)
    return {
        'ok': False,
        'exit_code': EXIT_CIRCUIT_BREAKER,
        'reason': 'circuit_breaker_tripped',
        'circuit_breaker': state['circuit_breaker'],
    }
