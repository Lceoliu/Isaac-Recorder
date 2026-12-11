"""仓库路径与本机配置（录制、回放、查看器、测试、DLL 构建共用）。

仓库内的东西（mod、engine、查看器 static）一律从仓库根相对定位。仓库外的路径按下面的顺序解析
（命令行参数如 --copy / --out-root / --assets 由各入口自己处理，优先级最高）：

  环境变量  >  仓库根 local.json 里的字段  >  内置默认（只有 data_root 有：<仓库>/data）

  字段（local.json）     环境变量                 用途
  data_root              IRR_DATA_ROOT            数据目录：game-rec-*、sessions、assets、phase* 夹具
  local_resources        IRR_LOCAL_RESOURCES      游戏副本 resources 联接应指向的目录（只用于报错信息）
  names_resources        IRR_NAMES_RESOURCES      查看器名称表/道具图标（analysis/resources；可选）
  zig                    IRR_ZIG                  构建 DLL 用的 zig.exe（0.16）
  zig_global_cache       IRR_ZIG_GLOBAL_CACHE     zig 全局缓存目录（可选）
  minhook                IRR_MINHOOK              MinHook 源码目录（含 include/、src/）

local.json 不进 git，样例见 local.example.json。相对路径按仓库根解析。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCAL_JSON = REPO_ROOT / 'local.json'
MOD_SRC = REPO_ROOT / 'mod' / 'isaac_run_recorder'
ENGINE_SRC = REPO_ROOT / 'engine' / 'j746_rec'

_ENV = dict(data_root='IRR_DATA_ROOT', local_resources='IRR_LOCAL_RESOURCES', names_resources='IRR_NAMES_RESOURCES',
            zig='IRR_ZIG', zig_global_cache='IRR_ZIG_GLOBAL_CACHE', minhook='IRR_MINHOOK')


def local_config():
    """读仓库根 local.json；不存在返回 {}，格式坏了抛出清楚的错误。"""
    if not LOCAL_JSON.is_file():
        return {}
    try:
        cfg = json.loads(LOCAL_JSON.read_text(encoding='utf-8-sig'))
    except ValueError as e:
        raise RuntimeError(f'{LOCAL_JSON} 不是合法 JSON：{e}') from e
    if not isinstance(cfg, dict):
        raise RuntimeError(f'{LOCAL_JSON} 顶层应是对象')
    return cfg


def _abs(p):
    p = Path(os.path.expandvars(os.path.expanduser(str(p))))
    return p if p.is_absolute() else (REPO_ROOT / p)


def setting(key, default=None):
    """环境变量 > local.json > default。返回 Path 或 None（未配置且无默认）。"""
    v = os.environ.get(_ENV[key]) if key in _ENV else None
    if not v:
        v = local_config().get(key)
    if not v:
        return Path(default) if default is not None else None
    return _abs(v)


def source_of(key):
    """配置来源说明（env / local.json / default），用于打印。"""
    if key in _ENV and os.environ.get(_ENV[key]):
        return 'env ' + _ENV[key]
    if local_config().get(key):
        return 'local.json'
    return 'default'


def require(key, what):
    """必须的仓库外路径：未配置或不存在时抛出带配置方法的错误。"""
    p = setting(key)
    if p is None:
        raise RuntimeError(f'未配置{what}：设置环境变量 {_ENV[key]}，或在 {LOCAL_JSON} 里写 "{key}"（样例见 local.example.json）')
    if not p.exists():
        raise RuntimeError(f'{what}不存在：{p}（来源 {source_of(key)}；改环境变量 {_ENV[key]} 或 local.json 的 "{key}"）')
    return p


def data_root():
    return setting('data_root', REPO_ROOT / 'data')
