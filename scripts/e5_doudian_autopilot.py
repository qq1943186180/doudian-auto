# -*- coding: utf-8 -*-
"""Unattended E5 Douyin Shop autopilot CLI entrypoint."""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from doudian_auto.autopilot import (  # noqa: E402
    AutopilotConfig,
    EXIT_OK,
    build_status,
    reset_breaker,
    run_tick,
    set_breaker,
)
from doudian_auto.jobs import DATA_ROOT  # noqa: E402


def _configure_stdout() -> None:
    try:
        sys.stdout = io.TextIOWrapper(
            sys.stdout.buffer, encoding='utf-8', errors='replace', line_buffering=True
        )
    except (AttributeError, ValueError):
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='E5 抖店无人值守自动入仓 CLI')
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_run = sub.add_parser('run', help='执行一轮抖店铺货与图文替换入仓')
    p_run.add_argument('--shop', default='销霁百货')
    p_run.add_argument('--session', default='e5-doudian-autopilot')
    p_run.add_argument('--state-dir', type=Path, default=DATA_ROOT / 'autopilot')
    p_run.add_argument('--dropship-root', type=Path, default=DATA_ROOT / 'dropship')
    p_run.add_argument('--jobs-root', type=Path, default=DATA_ROOT / 'jobs')
    p_run.add_argument('--tb-auto-dir', type=Path, default=None)
    p_run.add_argument('--packs-dir', type=Path, default=Path.home() / '.tb-auto' / 'distribution-packs')
    p_run.add_argument('--max-daily', type=int, default=10)
    p_run.add_argument('--max-per-tick', type=int, default=1)
    p_run.add_argument('--multiplier', default='2.0')
    p_run.add_argument('--addition', default='7.0')
    p_run.add_argument('--no-apply-media', action='store_true')
    p_run.add_argument('--dry-run', action='store_true')
    p_run.add_argument('--skip-refresh-packs', action='store_true')
    p_run.add_argument('--feishu-notifier', type=Path, default=None)

    p_status = sub.add_parser('status', help='只读查看当前抖店挂机状态')
    p_status.add_argument('--shop', default='销霁百货')
    p_status.add_argument('--state-dir', type=Path, default=DATA_ROOT / 'autopilot')
    p_status.add_argument('--packs-dir', type=Path, default=Path.home() / '.tb-auto' / 'distribution-packs')
    p_status.add_argument('--max-daily', type=int, default=10)

    p_reset = sub.add_parser('reset-breaker', help='扫码登录或处理阻塞后复位熔断器')
    p_reset.add_argument('--reason', required=True)
    p_reset.add_argument('--state-dir', type=Path, default=DATA_ROOT / 'autopilot')

    p_trip = sub.add_parser('trip-breaker', help='手动置为熔断（如等待首次扫码登录，不发告警）')
    p_trip.add_argument('--reason', required=True)
    p_trip.add_argument('--detail', default='')
    p_trip.add_argument('--state-dir', type=Path, default=DATA_ROOT / 'autopilot')

    args = parser.parse_args(argv)

    if args.cmd == 'status':
        cfg = AutopilotConfig(
            shop=args.shop,
            state_dir=args.state_dir,
            distribution_packs_dir=args.packs_dir,
            max_daily=args.max_daily,
        )
        print(json.dumps(build_status(cfg), ensure_ascii=False, indent=2))
        return EXIT_OK

    if args.cmd == 'reset-breaker':
        out = reset_breaker(AutopilotConfig(state_dir=args.state_dir), args.reason)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return EXIT_OK

    if args.cmd == 'trip-breaker':
        out = set_breaker(AutopilotConfig(state_dir=args.state_dir), args.reason, args.detail)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return EXIT_OK

    cfg = AutopilotConfig(
        shop=args.shop,
        session=args.session,
        state_dir=args.state_dir,
        dropship_root=args.dropship_root,
        jobs_root=args.jobs_root,
        tb_auto_dir=args.tb_auto_dir,
        distribution_packs_dir=args.packs_dir,
        max_daily=args.max_daily,
        max_per_tick=args.max_per_tick,
        multiplier=args.multiplier,
        addition=args.addition,
        apply_media=not args.no_apply_media,
        dry_run=args.dry_run,
        skip_refresh_packs=args.skip_refresh_packs,
        feishu_notifier=args.feishu_notifier,
    )
    report = run_tick(cfg)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return int(report.get('exit_code', EXIT_OK))


if __name__ == '__main__':
    _configure_stdout()
    raise SystemExit(main())
