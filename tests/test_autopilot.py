import json
from pathlib import Path
from PIL import Image

from doudian_auto import autopilot, visual_review
from doudian_auto.errors import DoudianError


def _confirmed(pid):
    return {'stage': 'copy_confirmed', 'warehouse_selected': True,
            'platform_review_status': '已下架',
            'verification': {'stage': 'copy_confirmed', 'product_id': pid}}


def _make_pack(packs_dir: Path, offer_id: str, *, title: str = '宠物四季保暖毛绒猫窝防滑可拆洗舒适睡垫', price: float = 18.5, mains_count: int = 5, details_count: int = 2) -> Path:
    dy_dir = packs_dir / f'ali-{offer_id}' / 'doudian'
    assets = dy_dir / 'assets'
    assets.mkdir(parents=True, exist_ok=True)
    mains = []
    for i in range(1, mains_count + 1):
        p = assets / f'main_{i}.jpg'
        Image.new('RGB', (800, 800), color=(i * 20, 100, 150)).save(p, format='JPEG')
        mains.append(str(p))
    details = []
    for i in range(1, details_count + 1):
        p = assets / f'detail_{i}.jpg'
        Image.new('RGB', (750, 900), color=(50, i * 30, 120)).save(p, format='JPEG')
        details.append(str(p))
    manifest = {
        'product_id': f'NEW-{offer_id}',
        'shop': '销霁百货',
        'title': title,
        'mains': mains,
        'details': details,
        'pricing_breakdown': {'purchase_price_cny': price},
        'source_job_id': f'ali-{offer_id}',
        'source_offer_id': offer_id,
    }
    (dy_dir / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
    return dy_dir / 'manifest.json'


def test_discover_eligible_packs_filters_invalid_and_terminal(tmp_path):
    packs = tmp_path / 'packs'
    _make_pack(packs, '1001')
    _make_pack(packs, '1002', mains_count=4)
    _make_pack(packs, '1003', details_count=0)
    _make_pack(packs, '1004')
    _make_pack(packs, '1005')

    state = {
        'items': {
            '1004': {'stage': 'warehouse_verified'},
            '1005': {'stage': 'manual_attributes_required'},
        }
    }
    eligible = autopilot.discover_eligible_packs(packs, state)
    assert [p['offer_id'] for p in eligible] == ['1001']


def test_dry_run_makes_no_writes_and_skips_browser(tmp_path):
    packs = tmp_path / 'packs'
    state_dir = tmp_path / 'state'
    _make_pack(packs, '2001')
    cfg = autopilot.AutopilotConfig(
        state_dir=state_dir,
        dropship_root=tmp_path / 'dropship',
        jobs_root=tmp_path / 'jobs',
        distribution_packs_dir=packs,
        dry_run=True,
        skip_refresh_packs=True,
    )
    res = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: (_ for _ in ()).throw(AssertionError('browser must not be called')),
    )
    assert res['dry_run'] is True
    assert res['eligible_pack_count'] == 1
    assert res['eligible_offer_ids'] == ['2001']
    assert not (state_dir / 'state.json').exists()


def test_tb_auto_busy_yields_immediately(tmp_path):
    packs = tmp_path / 'packs'
    _make_pack(packs, '3001')
    cfg = autopilot.AutopilotConfig(
        state_dir=tmp_path / 'state',
        distribution_packs_dir=packs,
        skip_refresh_packs=True,
    )
    res = autopilot.run_tick(
        cfg,
        busy_checker=lambda: True,
        session_probe=lambda _s: (_ for _ in ()).throw(AssertionError('must not probe browser when busy')),
    )
    assert res['exit_code'] == autopilot.EXIT_LOCK_BUSY
    assert res['reason'] == 'tb_auto_busy'


def test_breaker_blocks_until_reset_and_login_required_alerts_once(tmp_path):
    packs = tmp_path / 'packs'
    state_dir = tmp_path / 'state'
    _make_pack(packs, '4001')
    notifier = tmp_path / 'notify.py'
    log_file = tmp_path / 'alerts.log'
    notifier.write_text(
        'import sys, pathlib\n'
        f'pathlib.Path({repr(str(log_file))}).open("a", encoding="utf-8").write(sys.stdin.read() + "\\n---\\n")\n',
        encoding='utf-8',
    )
    cfg = autopilot.AutopilotConfig(
        state_dir=state_dir,
        distribution_packs_dir=packs,
        skip_refresh_packs=True,
        feishu_notifier=notifier,
    )

    res1 = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: {'login_required': True, 'login_marker': '扫码登录', 'page_url': 'https://fxg.jinritemai.com/login/common'},
    )
    assert res1['exit_code'] == autopilot.EXIT_CIRCUIT_BREAKER
    assert res1['circuit_breaker']['reason'] == 'doudian_auth_required'
    assert log_file.is_file()

    # Subsequent tick hits tripped breaker without calling session_probe or sending a second alert.
    before_len = len(log_file.read_text(encoding='utf-8'))
    res2 = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: (_ for _ in ()).throw(AssertionError('must stay tripped')),
    )
    assert res2['exit_code'] == autopilot.EXIT_CIRCUIT_BREAKER
    assert len(log_file.read_text(encoding='utf-8')) == before_len

    reset = autopilot.reset_breaker(cfg, 'user_scanned_qr')
    assert reset['circuit_breaker']['tripped'] is False


def test_unknown_item_only_verifies_never_reapplies(tmp_path):
    packs = tmp_path / 'packs'
    state_dir = tmp_path / 'state'
    _make_pack(packs, '5001')
    state_dir.mkdir(parents=True)
    (state_dir / 'state.json').write_text(
        json.dumps({
            'items': {
                '5001': {
                    'source_offer_id': '5001',
                    'job_id': 'ali-5001',
                    'dropship_task_id': 'dropship-5001-0123456789abcdef',
                    'stage': 'unknown',
                    'title': '宠物四季保暖毛绒猫窝防滑可拆洗舒适睡垫',
                }
            }
        }),
        encoding='utf-8',
    )
    cfg = autopilot.AutopilotConfig(
        state_dir=state_dir,
        dropship_root=tmp_path / 'dropship',
        jobs_root=tmp_path / 'jobs',
        distribution_packs_dir=packs,
        skip_refresh_packs=True,
    )
    calls = []

    def fake_run_task(args):
        calls.append(('verify' if getattr(args, 'readback_only', False) else 'apply', args.task_id))
        if len(calls) == 2:
            return _confirmed('3857999999999999999')
        return {
            'task_id': args.task_id,
            'stage': 'copied',
            'target_product_id': '3857999999999999999',
        }

    pub_calls = []

    def fake_publish(**kwargs):
        pub_calls.append(kwargs['product_id'])
        return {'stage': 'saved', 'verified': True, 'job_dir': str(tmp_path / 'jobs' / 'done')}

    res = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: {'login_required': False},
        run_task_fn=fake_run_task,
        media_publisher=fake_publish,
    )
    assert res['exit_code'] == autopilot.EXIT_OK
    assert calls == [('verify', 'dropship-5001-0123456789abcdef')] * 2
    assert pub_calls == ['3857999999999999999']
    saved = autopilot.load_state(state_dir)
    assert saved['items']['5001']['stage'] == 'warehouse_verified'
    assert saved['daily_quotas']['warehouse_verified'] == 1


def test_full_flow_and_validation_park_do_not_fabricate(tmp_path):
    packs = tmp_path / 'packs'
    state_dir = tmp_path / 'state'
    _make_pack(packs, '6001')
    _make_pack(packs, '6002')
    cfg = autopilot.AutopilotConfig(
        state_dir=state_dir,
        dropship_root=tmp_path / 'dropship',
        jobs_root=tmp_path / 'jobs',
        distribution_packs_dir=packs,
        skip_refresh_packs=True,
        max_per_tick=2,
    )

    stages = {}

    def fake_prepare(**kwargs):
        oid = kwargs['source_product_id']
        tid = f'dropship-{oid}-0123456789abcdef'
        if oid == '6001':
            return {
                'task_id': tid,
                'stage': 'prepared',
                'category_precheck': {'risk': 'high', 'allow_risk': False},
            }
        stages[tid] = 'prepared'
        return {
            'task_id': tid,
            'stage': 'prepared',
            'category_precheck': {'risk': 'low', 'allow_risk': True},
        }

    def fake_run_task(args):
        tid = args.task_id
        if getattr(args, 'readback_only', False):
            return _confirmed('3857888888888888888')
        cur = stages[tid]
        if cur == 'prepared':
            stages[tid] = 'settings_verified'
            return {'task_id': tid, 'stage': 'settings_verified'}
        if cur == 'settings_verified':
            stages[tid] = 'unknown'
            return {'task_id': tid, 'stage': 'unknown'}
        raise AssertionError(f'unexpected stage {cur}')

    def fail_validation(**_kwargs):
        raise DoudianError('platform_validation', '缺少必填属性：生产企业名称')

    res = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: {'login_required': False},
        sleep_fn=lambda _sec: None,
        prepare_fn=fake_prepare,
        run_task_fn=fake_run_task,
        media_publisher=fail_validation,
    )
    assert res['exit_code'] == autopilot.EXIT_OK
    saved = autopilot.load_state(state_dir)
    assert saved['items']['6001']['stage'] == 'blocked_high_risk'
    assert saved['items']['6002']['stage'] == 'manual_attributes_required'
    assert 'platform_validation' in saved['items']['6002']['last_error']


def test_stage_media_assets_names_match_prepare(tmp_path):
    packs = tmp_path / 'packs'
    manifest_path = _make_pack(packs, '7001', mains_count=5, details_count=3)
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    staging = autopilot._stage_media_assets(tmp_path / 'staging', manifest['mains'], manifest['details'])
    names = sorted(p.name for p in staging.iterdir())
    assert names == [
        'detail_1.jpg', 'detail_2.jpg', 'detail_3.jpg',
        'main_01.jpg', 'main_02.jpg', 'main_03.jpg', 'main_04.jpg', 'main_05.jpg',
    ]


def test_miaoshou_oauth_redirect_trips_breaker_and_alerts_once(tmp_path):
    packs = tmp_path / 'packs'
    state_dir = tmp_path / 'state'
    _make_pack(packs, '8001')
    notifier = tmp_path / 'notify.py'
    log_file = tmp_path / 'alerts.log'
    notifier.write_text(
        'import sys, pathlib\n'
        f'pathlib.Path({repr(str(log_file))}).open("a", encoding="utf-8").write(sys.stdin.read() + "\\n---\\n")\n',
        encoding='utf-8',
    )
    cfg = autopilot.AutopilotConfig(
        state_dir=state_dir,
        distribution_packs_dir=packs,
        skip_refresh_packs=True,
        feishu_notifier=notifier,
    )
    res = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: {
            'status': 'ok',
            'page_url': 'https://fuwu.jinritemai.com/authorize?service_id=234&from=isv.authorize',
            'host': 'fuwu.jinritemai.com',
            'path': '/authorize',
            'login_required': False,
            'channel': 'other',
        },
    )
    assert res['exit_code'] == autopilot.EXIT_CIRCUIT_BREAKER
    assert res['circuit_breaker']['reason'] == 'miaoshou_oauth_required'
    assert log_file.is_file()


def test_vertex_nano_banana_3_is_accepted_generator():
    assert 'vertex-nano-banana-3' in visual_review.GENERATORS


def test_session_cleanup_runs_after_task_steps_not_before(tmp_path):
    packs = tmp_path / 'packs'
    _make_pack(packs, '9001')
    events = []
    cfg = autopilot.AutopilotConfig(
        state_dir=tmp_path / 'state',
        dropship_root=tmp_path / 'dropship',
        jobs_root=tmp_path / 'jobs',
        distribution_packs_dir=packs,
        skip_refresh_packs=True,
        apply_media=False,
    )

    def fake_probe(_s):
        events.append('probe')
        return {'login_required': False, 'channel': 'miaoshou'}

    def fake_prepare(**_kw):
        return {'task_id': 'dropship-9001-0123456789abcdef', 'stage': 'prepared', 'category_precheck': {'risk': 'low'}}

    def fake_run_task(args):
        events.append('verify' if getattr(args, 'readback_only', False) else 'apply')
        if getattr(args, 'readback_only', False):
            return _confirmed('3857777777777777777')
        return {'task_id': args.task_id, 'stage': 'unknown'}

    res = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=fake_probe,
        session_cleanup=lambda _s: events.append('cleanup'),
        sleep_fn=lambda _sec: None,
        prepare_fn=fake_prepare,
        run_task_fn=fake_run_task,
    )
    assert res['exit_code'] == autopilot.EXIT_OK
    assert events[0] == 'probe'
    assert events[-1] == 'cleanup'
    assert events.index('verify') < events.index('cleanup')


def test_normalize_formula_number():
    assert autopilot._normalize_formula_number('2.0') == '2'
    assert autopilot._normalize_formula_number('7.00') == '7'
    assert autopilot._normalize_formula_number('2.50') == '2.5'
    assert autopilot._normalize_formula_number('100') == '100'
    assert autopilot._normalize_formula_number('0.0') == '0'


def test_task_conflict_marks_blocked_and_advances_to_next_pack(tmp_path):
    packs = tmp_path / 'packs'
    _make_pack(packs, '9101')
    _make_pack(packs, '9102')
    cfg = autopilot.AutopilotConfig(
        state_dir=tmp_path / 'state',
        dropship_root=tmp_path / 'dropship',
        jobs_root=tmp_path / 'jobs',
        distribution_packs_dir=packs,
        skip_refresh_packs=True,
        apply_media=False,
    )

    def fake_prepare(**kwargs):
        oid = kwargs['source_product_id']
        if oid == '9101':
            raise DoudianError('dropship_task_conflict', '已有任务计划与当前输入不一致。')
        assert kwargs['multiplier'] == '2'
        assert kwargs['addition'] == '7'
        return {
            'task_id': f'dropship-{oid}-0123456789abcdef',
            'stage': 'prepared',
            'category_precheck': {'risk': 'low'},
        }

    def fake_run_task(args):
        if getattr(args, 'readback_only', False):
            return _confirmed('3857666666666666666')
        return {'task_id': args.task_id, 'stage': 'unknown'}

    res = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: {'login_required': False, 'channel': 'miaoshou'},
        session_cleanup=lambda _s: None,
        sleep_fn=lambda _sec: None,
        prepare_fn=fake_prepare,
        run_task_fn=fake_run_task,
    )
    assert res['exit_code'] == autopilot.EXIT_OK
    saved = autopilot.load_state(tmp_path / 'state')
    assert saved['items']['9101']['stage'] == 'blocked'
    assert saved['items']['9102']['stage'] == 'warehouse_verified'


def test_copied_state_persisted_before_media_failure_and_resumed_cleanly(tmp_path):
    packs = tmp_path / 'packs'
    state_dir = tmp_path / 'state'
    _make_pack(packs, '9201')
    cfg = autopilot.AutopilotConfig(
        state_dir=state_dir,
        dropship_root=tmp_path / 'dropship',
        jobs_root=tmp_path / 'jobs',
        distribution_packs_dir=packs,
        skip_refresh_packs=True,
    )

    def fake_prepare(**_kw):
        return {'task_id': 'dropship-9201-0123456789abcdef', 'stage': 'prepared', 'category_precheck': {'risk': 'low'}}

    def fake_run_task(args):
        if getattr(args, 'readback_only', False):
            return _confirmed('3859000000000000001')
        return {'task_id': args.task_id, 'stage': 'unknown'}

    def fail_media_once(**_kw):
        raise DoudianError('delete_incomplete', '详情图仍有残留')

    res1 = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: {'login_required': False, 'channel': 'miaoshou'},
        session_cleanup=lambda _s: None,
        sleep_fn=lambda _sec: None,
        prepare_fn=fake_prepare,
        run_task_fn=fake_run_task,
        media_publisher=fail_media_once,
    )
    assert res1['exit_code'] == autopilot.EXIT_RETRYABLE
    saved1 = autopilot.load_state(state_dir)
    assert saved1['items']['9201']['stage'] == 'copied'
    assert saved1['items']['9201']['target_product_id'] == '3859000000000000001'
    assert saved1['daily_quotas']['copied'] == 1

    res2 = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: {'login_required': False, 'channel': 'miaoshou'},
        session_cleanup=lambda _s: None,
        sleep_fn=lambda _sec: None,
        prepare_fn=lambda **_kw: (_ for _ in ()).throw(AssertionError('must not re-prepare copied item')),
        run_task_fn=fake_run_task,
        media_publisher=lambda **kw: {'stage': 'saved', 'verified': True, 'job_dir': str(tmp_path / kw['product_id'])},
    )
    assert res2['exit_code'] == autopilot.EXIT_OK
    saved2 = autopilot.load_state(state_dir)
    assert saved2['items']['9201']['stage'] == 'warehouse_verified'
    assert saved2['daily_quotas']['copied'] == 1
    assert saved2['daily_quotas']['warehouse_verified'] == 1


def test_second_pass_copy_confirmed_product_id_is_recognized(tmp_path):
    packs = tmp_path / 'packs'
    state_dir = tmp_path / 'state'
    _make_pack(packs, '9301')
    state_dir.mkdir(parents=True)
    (state_dir / 'state.json').write_text(
        json.dumps({
            'items': {
                '9301': {
                    'source_offer_id': '9301',
                    'job_id': 'ali-9301',
                    'dropship_task_id': 'dropship-9301-0123456789abcdef',
                    'stage': 'unknown',
                }
            }
        }),
        encoding='utf-8',
    )
    cfg = autopilot.AutopilotConfig(
        state_dir=state_dir,
        dropship_root=tmp_path / 'dropship',
        jobs_root=tmp_path / 'jobs',
        distribution_packs_dir=packs,
        skip_refresh_packs=True,
    )
    res = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: {'login_required': False, 'channel': 'miaoshou'},
        session_cleanup=lambda _s: None,
        run_task_fn=lambda args: {
            'task_id': args.task_id,
            'stage': 'copy_confirmed', 'warehouse_selected': True, 'platform_review_status': '已下架',
            'verification': {'stage': 'copy_confirmed', 'product_id': '3859069605016371293'},
        },
        media_publisher=lambda **kw: {'stage': 'saved', 'verified': True, 'job_dir': str(tmp_path / kw['product_id'])},
    )
    assert res['exit_code'] == autopilot.EXIT_OK
    saved = autopilot.load_state(state_dir)
    assert saved['items']['9301']['stage'] == 'warehouse_verified'
    assert saved['items']['9301']['target_product_id'] == '3859069605016371293'


def test_shifted_tail_needs_same_freight_and_verified_mode():
    expected = {str(i): str(v) for i, v in enumerate([3.5, 5, 4.5, 4.5, 4.5, 4.5, 4.5])}
    prices = {str(i): str(v) for i, v in enumerate([19.68, 22.68] + [21.68] * 5)}
    mode = dict(priceDecimalType='priceDecimal', priceDecimal='手动设置', postFeePrice1688AddType='1',
                postFeePrice1688AddPercent='120.00', freightToProvince='北京市')

    def check(policy):
        return autopilot.dropship._check_price_formula(
            prices, expected, {'multiplier': 2, 'addition': 7}, decimal_tail='88', pricing_mode=policy)

    assert not check(None)['ok']
    assert not check(dict(mode, postFeePrice1688AddType='0'))['ok']
    assert check(mode)['freight_inference']['source_fee_inferred'] == '4.00'
    prices['0'] = '19.67'
    assert not check(mode)['ok']
    prices['0'] = '13.68'
    assert not check(mode)['ok']


def test_mixed_bundle_titles_use_neutral_copy_even_with_partial_pack():
    for title, skus in [('宠物生日帽围兜套装猫咪狗狗派对饰品多款可选四季通用', ['帽子', '生日7件套']),
                        ('宠物生日帽套装围兜猫咪狗狗公主派对装饰用品均码四季通用机织', ['红色套装', '黄色套装'])]:
        result = autopilot._listing_title({'title': title, 'sku_price_map': dict.fromkeys(skus)})
        assert '套装' not in result and '多款可选' in result
        if '机织' in title:
            assert '机织' in result
        assert not autopilot.validate_title(result)[1]


def test_incomplete_readbacks_and_bundle_rejection_never_count_as_saved(tmp_path):
    cfg = autopilot.AutopilotConfig(state_dir=tmp_path, dropship_root=tmp_path)
    pack = dict(offer_id='123', title='宠物生日帽围兜猫咪狗狗派对饰品多款可选', mains=[], details=[])
    state = autopilot._default_state()

    def run(result, pub):
        return autopilot._handle_verify_result(cfg, state, pack, result, pub)['outcome']

    def never(**kw):
        raise AssertionError('不能提交')

    for result in [dict(stage='copied', target_product_id='456'),
                   dict(_confirmed('456'), warehouse_selected=False),
                   dict(_confirmed('456'), platform_review_status='售卖中'),
                   dict(_confirmed('456'), target_product_id='457')]:
        assert run(result, never) == 'blocked'
    state['items'].clear()
    assert run(_confirmed('456'), lambda **kw: {'stage': 'submitted', 'verified': False}) == 'media_review_required'

    def reject(**kw):
        raise DoudianError('platform_validation', '宣传套装商品但最低价sku为单件')

    assert run(_confirmed('456'), reject) == 'bundle_review_required'
    assert state['daily_quotas']['warehouse_verified'] == state['daily_quotas']['media_updated'] == 0


def test_size_requires_every_sku_and_down_shelf_draft(tmp_path, monkeypatch):
    from doudian_auto import attribute_workflow
    cfg = autopilot.AutopilotConfig(dropship_root=tmp_path, jobs_root=tmp_path / 'jobs')
    names = ['红色围巾1cm宽20cm长', '红绿围巾1cm宽20cm长', '红白围巾1cm宽20cm长', '红色帽子带球3.5cm*5cm高']
    assert autopilot._size_from_skus(names + ['蓝色围巾2cm宽21cm长']) is None
    assert autopilot._size_from_skus(names + ['未知']) is None
    ds = tmp_path / 'test'
    ds.mkdir()
    autopilot.write_json(ds / 'state.json', {'target_product_id': '456', 'expected_skus': dict.fromkeys(names, '1')})
    writes = []

    def publish(editor, identity, values, **kw):
        writes.append(values)
        return {'stage': 'saved', 'persisted': True}

    monkeypatch.setattr(attribute_workflow, 'publish_attributes', publish)
    for down, rows in [(False, names), (True, names[:-1]), (True, names)]:
        history = dict(stage='copied', target_product_id='456', manual_attributes={
            'target_product_id': '456', 'items': [{'attribute': '尺寸'}], 'missing_count': 1})
        official = dict(_confirmed('456'), warehouse_selected=down, platform_review_status='待提交',
                        platform_review_source='doudian_draft_box')
        official['verification']['sku_rows'] = [{'sku': s} for s in rows]
        results = iter([history, official])
        result = autopilot._verify_copy(cfg, 'test', lambda args: next(results))
        assert result['stage'] == ('attributes_saved' if down and rows == names else 'copied')
    assert writes == [{'尺寸': '围巾1cm宽20cm长，帽子带球3.5cm*5cm高'}]


def test_review_pending_and_missing_pack_do_not_permanently_block(tmp_path):
    cfg = autopilot.AutopilotConfig(state_dir=tmp_path, dropship_root=tmp_path, jobs_root=tmp_path / 'jobs')
    pack = dict(offer_id='123', title='宠物围巾猫咪狗狗可爱装饰多款可选', mains=[], details=[])
    state = autopilot._default_state()
    pending = autopilot._handle_verify_result(
        cfg, state, pack,
        dict(_confirmed('456'), platform_review_status='审核中'),
        lambda **kw: (_ for _ in ()).throw(AssertionError('审核中不能提交图文')),
    )
    assert pending['outcome'] == 'review_pending'
    assert state['items']['123']['stage'] == 'copied'

    # Recovery with missing pack assets should park cleanly via _default_media_publisher error path.
    missing = autopilot._handle_verify_result(
        cfg, state, pack, _confirmed('456'), autopilot._default_media_publisher,
    )
    assert missing['outcome'] == 'media_review_required'
    assert state['items']['123']['last_error'].startswith('distribution_pack_missing:')


def test_unknown_stale_timeout_parks_without_reapplying(tmp_path):
    packs = tmp_path / 'packs'
    state_dir = tmp_path / 'state'
    dropship_root = tmp_path / 'dropship'
    _make_pack(packs, '6001')
    ds_dir = dropship_root / 'dropship-6001-0123456789abcdef'
    ds_dir.mkdir(parents=True)
    autopilot.write_json(ds_dir / 'state.json', {'stage': 'unknown', 'copy_intent_at': 1.0})
    state_dir.mkdir(parents=True)
    autopilot.write_json(state_dir / 'state.json', {
        'items': {
            '6001': {
                'source_offer_id': '6001',
                'job_id': 'ali-6001',
                'dropship_task_id': 'dropship-6001-0123456789abcdef',
                'stage': 'unknown',
            }
        }
    })
    cfg = autopilot.AutopilotConfig(
        state_dir=state_dir,
        dropship_root=dropship_root,
        jobs_root=tmp_path / 'jobs',
        distribution_packs_dir=packs,
        skip_refresh_packs=True,
        unknown_max_age_hours=1.0,
    )
    res = autopilot.run_tick(
        cfg,
        busy_checker=lambda: False,
        session_probe=lambda _s: {'login_required': False, 'channel': 'miaoshou'},
        session_cleanup=lambda _s: None,
        run_task_fn=lambda args: {'task_id': args.task_id, 'stage': 'unknown'},
    )
    assert res['outcomes'][0]['outcome'] == 'unknown_stale_review'
    assert autopilot.load_state(state_dir)['items']['6001']['stage'] == 'unknown_stale_review'


def test_warehouse_audit_gaps_and_enriched_pending_fixes(tmp_path):
    packs = tmp_path / 'packs'
    state_dir = tmp_path / 'state'
    dropship_root = tmp_path / 'dropship'
    jobs_root = tmp_path / 'jobs'
    manifest_path = _make_pack(packs, '8318')
    m = json.loads(manifest_path.read_text(encoding='utf-8'))
    m['sku_price_map'] = {'红帽': {'purchase_price': 1.0}, '红套装': {'purchase_price': 4.0}}
    manifest_path.write_text(json.dumps(m, ensure_ascii=False), encoding='utf-8')

    media_editing = jobs_root / '111-hash'
    media_editing.mkdir(parents=True)
    autopilot.write_json(media_editing / 'state.json', {'stage': 'editing'})

    media_uploaded = jobs_root / '222-hash'
    media_uploaded.mkdir(parents=True)
    autopilot.write_json(media_uploaded / 'manifest.json', {'product_id': '222'})
    autopilot.write_json(media_uploaded / 'state.json', {'stage': 'uploaded'})

    ds_verified = dropship_root / 'dropship-1036-abcd'
    ds_verified.mkdir(parents=True)
    autopilot.write_json(ds_verified / 'state.json', {'stage': 'copied', 'target_product_id': '111'})

    ds_bundle = dropship_root / 'dropship-8318-abcd'
    ds_bundle.mkdir(parents=True)
    autopilot.write_json(ds_bundle / 'state.json', {
        'stage': 'copied', 'target_product_id': '222', 'expected_skus': {'均码': '1'},
    })

    state_dir.mkdir(parents=True)
    autopilot.write_json(state_dir / 'state.json', {
        'items': {
            '1036': {
                'source_offer_id': '1036',
                'dropship_task_id': 'dropship-1036-abcd',
                'target_product_id': '111',
                'media_job_dir': str(media_editing),
                'stage': 'warehouse_verified',
            },
            '8318': {
                'source_offer_id': '8318',
                'dropship_task_id': 'dropship-8318-abcd',
                'target_product_id': '222',
                'stage': 'bundle_review_required',
                'last_error': 'platform_validation: 宣传套装商品但最低价sku为单件',
            },
        }
    })
    cfg = autopilot.AutopilotConfig(
        state_dir=state_dir,
        dropship_root=dropship_root,
        jobs_root=jobs_root,
        distribution_packs_dir=packs,
    )
    status = autopilot.build_status(cfg, busy_checker=lambda: False)
    assert status['warehouse_audit_gaps'] == [{
        'offer_id': '1036', 'product_id': '111', 'media_stage': 'editing',
        'gaps': ['media_not_saved', 'price_readback_missing'],
    }]
    fix = status['pending_fixes'][0]
    assert fix['expected_skus_incomplete'] is True
    assert fix['needs_image_or_sku_action'] is True
    assert fix['blocking_media_jobs'] == [{'job': '222-hash', 'stage': 'uploaded'}]
    assert fix['bundle_sku_risk'] is not None


def test_expanded_bundle_title_variants():
    assert '两件装' not in autopilot._listing_title({'title': '宠物生日礼盒两件装猫咪狗狗帽子围兜', 'sku_price_map': {'a': 1, 'b': 2}})
    assert '组合' not in autopilot._listing_title({'title': '宠物生日装扮围兜+帽子组合猫咪狗狗派对', 'sku_price_map': {'a': 1, 'b': 2}})
