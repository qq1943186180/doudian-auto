# -*- coding: utf-8 -*-
"""Douyin Shop Nano Banana 3 image generation CLI via tb-auto Vertex AI channel."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys


DEFAULT_VERTEX_MODEL = 'gemini-nano-banana-3'
DEFAULT_VERTEX_PROJECT = 'project-3d31c906-2b35-4b4c-81d'
DEFAULT_VERTEX_LOCATION = 'global'
DEFAULT_VERTEX_IMAGE_SIZE = '1K'
PROVENANCE_GENERATOR = 'vertex-nano-banana-3'


def _configure_stdout() -> None:
    try:
        sys.stdout = io.TextIOWrapper(
            sys.stdout.buffer, encoding='utf-8', errors='replace', line_buffering=True
        )
    except (AttributeError, ValueError):
        pass


def _find_tb_auto_dir() -> Path | None:
    env_dir = os.environ.get('TB_AUTO_DIR', '').strip()
    candidates = [Path(env_dir)] if env_dir else []
    candidates.extend([
        Path.home() / 'tb-auto',
        Path(r'C:\Users\19431\tb-auto'),
        Path(r'C:\Users\Administrator\tb-auto'),
    ])
    for cand in candidates:
        if (cand / 'src' / 'services' / 'vertex_image_channel.py').is_file():
            return cand
    return None


def _apply_vertex_env_defaults(tb_dir: Path | None) -> None:
    os.environ.setdefault('TB_AUTO_IMAGE_CHANNEL', 'vertex')
    os.environ.setdefault('TB_AUTO_VERTEX_MODEL', DEFAULT_VERTEX_MODEL)
    os.environ.setdefault('TB_AUTO_VERTEX_PROJECT', DEFAULT_VERTEX_PROJECT)
    os.environ.setdefault('TB_AUTO_VERTEX_LOCATION', DEFAULT_VERTEX_LOCATION)
    os.environ.setdefault('TB_AUTO_VERTEX_IMAGE_SIZE', DEFAULT_VERTEX_IMAGE_SIZE)
    if 'TB_AUTO_VERTEX_CREDENTIALS' not in os.environ:
        adc = Path.home() / 'AppData' / 'Roaming' / 'gcloud' / 'application_default_credentials.json'
        if adc.is_file():
            os.environ['TB_AUTO_VERTEX_CREDENTIALS'] = str(adc)
    if tb_dir is not None:
        env_file = tb_dir / '.env'
        if env_file.is_file():
            for line in env_file.read_text(encoding='utf-8', errors='replace').splitlines():
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, _, v = line.partition('=')
                k = k.strip()
                if k.startswith('TB_AUTO_VERTEX_') or k == 'TB_AUTO_IMAGE_CHANNEL':
                    os.environ.setdefault(k, v.strip())


def _maybe_reexec_tb_venv(tb_dir: Path | None) -> None:
    try:
        from google import genai  # noqa: F401
        return
    except ImportError:
        pass
    if tb_dir is None or os.environ.get('BANANA3_REEXECED') == '1':
        return
    tb_py = tb_dir / '.venv' / 'Scripts' / 'python.exe'
    if not tb_py.is_file():
        return
    env = dict(os.environ)
    env['BANANA3_REEXECED'] = '1'
    env.setdefault('TB_AUTO_DIR', str(tb_dir))
    proc = subprocess.run([str(tb_py), __file__, *sys.argv[1:]], env=env)
    raise SystemExit(proc.returncode)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='抖店 Vertex AI Nano Banana 3 生图入口')
    parser.add_argument('--health', action='store_true', help='仅检查 Vertex AI Banana 3 通道与凭据就绪状态')
    parser.add_argument('--prompt', default='', help='生图提示词')
    parser.add_argument('--prompt-file', type=Path, default=None, help='从文本文件读取提示词')
    parser.add_argument('--reference', default='', help='参考图路径（可选）')
    parser.add_argument('--dest', type=Path, default=None, help='输出图片路径')
    parser.add_argument('--aspect-ratio', default='1:1', help='长宽比，默认 1:1')
    parser.add_argument('--image-size', default=DEFAULT_VERTEX_IMAGE_SIZE, help='分辨率档位，默认 1K')
    parser.add_argument('--model', default=DEFAULT_VERTEX_MODEL, help='Vertex 模型，默认 gemini-nano-banana-3')
    parser.add_argument('--timeout', type=float, default=120.0, help='硬超时秒数，默认 120')
    args = parser.parse_args(argv)

    tb_dir = _find_tb_auto_dir()
    _apply_vertex_env_defaults(tb_dir)
    _maybe_reexec_tb_venv(tb_dir)

    if tb_dir is None:
        print(json.dumps({
            'ok': False,
            'generator': PROVENANCE_GENERATOR,
            'error': 'tb_auto_dir_not_found',
            'message': '未找到 tb-auto/src/services/vertex_image_channel.py',
        }, ensure_ascii=False))
        return 2

    if str(tb_dir) not in sys.path:
        sys.path.insert(0, str(tb_dir))

    from src.services.vertex_image_channel import (
        VertexImageError,
        generate_image,
        resolve_vertex_config,
        vertex_channel_health,
    )

    if args.health:
        ok, message = vertex_channel_health()
        cfg = resolve_vertex_config()
        print(json.dumps({
            'ok': ok,
            'generator': PROVENANCE_GENERATOR,
            'model': args.model or cfg.get('model') or DEFAULT_VERTEX_MODEL,
            'project': cfg.get('project'),
            'location': cfg.get('location'),
            'message': message,
        }, ensure_ascii=False))
        return 0 if ok else 1

    prompt = args.prompt.strip()
    if args.prompt_file is not None:
        prompt = args.prompt_file.read_text(encoding='utf-8').strip()
    if not prompt or args.dest is None:
        print(json.dumps({
            'ok': False,
            'generator': PROVENANCE_GENERATOR,
            'error': 'invalid_arguments',
            'message': '需要 --prompt/--prompt-file 和 --dest（或使用 --health）。',
        }, ensure_ascii=False))
        return 2

    dest = Path(args.dest).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    ref = str(Path(args.reference).resolve()) if args.reference else None
    try:
        res = generate_image(
            prompt,
            reference=ref,
            dest=str(dest),
            model=args.model,
            aspect_ratio=args.aspect_ratio,
            image_size=args.image_size,
            hard_timeout=args.timeout,
        )
    except VertexImageError as exc:
        print(json.dumps({
            'ok': False,
            'generator': PROVENANCE_GENERATOR,
            'error': exc.code,
            'message': str(exc),
        }, ensure_ascii=False))
        return 1

    print(json.dumps({
        'ok': True,
        'generator': PROVENANCE_GENERATOR,
        'model': res.get('model', args.model),
        'dest': str(dest),
        'sha256': _sha256(dest),
        'result': res,
    }, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    _configure_stdout()
    raise SystemExit(main())
