from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[3] / 'src'
LEGACY_NAMES = ('deepseek-chat', 'deepseek-reasoner', 'deepseek-v4-flash')
SUFFIXES = {'.py', '.js', '.jsx', '.mjs', '.ts', '.tsx'}
SKIPPED_DIRS = {'node_modules', 'dist', 'build', '__pycache__', '.vite'}
# 兼容集合：已存的旧配置照常识别与计费
ALLOWED_FILES = {'model_prices.py', 'server_model_balance.py'}


def test_legacy_deepseek_names_only_in_compat_sets():
    assert SRC_ROOT.is_dir()
    offenders = []
    for path in SRC_ROOT.rglob('*'):
        if not path.is_file() or path.suffix not in SUFFIXES:
            continue
        if SKIPPED_DIRS & set(path.relative_to(SRC_ROOT).parts):
            continue
        if path.name in ALLOWED_FILES:
            continue
        text = path.read_text(encoding='utf-8', errors='replace')
        for name in LEGACY_NAMES:
            if name in text:
                offenders.append(f'{path.relative_to(SRC_ROOT)}: {name}')
    assert offenders == []


def test_defaults_use_deepseek_flash():
    import dataclasses

    from core.product_core.openai_compatible_four_layer_provider import OpenAICompatibleFourLayerProviderSettings

    fields = {f.name: f for f in dataclasses.fields(OpenAICompatibleFourLayerProviderSettings)}
    assert fields['model'].default == 'deepseek-flash'
