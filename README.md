# Isaac Recorder

Windows x64 下的《以撒的结合》离线单人整局录制与回放查看工具。可将录制结果保存为压缩的结构化数据（`.jsonl.zst`）并完整重建整局过程，非视频录屏。

## 支持版本

| 游戏版本 | 支持情况 |
| --- | --- |
| Repentance `v1.7.8a.J746`（GOG） | ✅ |
| Repentance+ `v1.9.7.17.J460`（Steam） | ✅ |
| Repentance+ `v1.9.7.20.J514`（Steam） | WIP |

仅支持离线单人模式，暂不支持 REPENTOGON 或在录制副本中混用其它改变游戏操作的 Mod。

## 使用方法

从 [Releases](https://github.com/Lceoliu/Isaac-Recorder/releases) 下载 Windows ZIP，解压到本地可写目录（不要放在游戏安装目录或同步盘中，并预留数 GB 空间）。

1. **启动录制**：双击 `Start Recorder.cmd`（自动查找 Steam 安装，也可将游戏目录或 `.exe` 拖到脚本上），回车确认。首次运行会从本地游戏复制必要文件并建立独立隔离副本，使用空白存档，不影响原存档和其它 Mod。
2. **开始游戏**：在副本中开始单人普通局，画面左上角出现红色 `REC` 表示正在录制。录制期间保持命令行窗口打开；如需完全离线，请先手动将 Steam 切到离线模式。
3. **保存与查看**：正常退出游戏并等待命令行完成归档，录像保存在 `Recordings/sessions/<会话名>/runs/run-0001.jsonl.zst`。将 `.jsonl.zst` 拖到 `View Recording.cmd` 即可在本地浏览器逐帧查看。
4. **异常恢复**：若启动窗口意外关闭，先退出游戏，再将未完成的会话目录拖到 `Recover Recording.cmd` 进行收尾。

> 所有数据仅保存在本地。如需分享录像，请只发送 `run-*.jsonl.zst` 文件，不要打包整个 `Recordings/` 目录（其中包含本机路径日志与存档快照）。校验归档成功后，原始未压缩文件默认移至回收站。

## 从源码构建

### 环境要求

- Windows x64
- Python 3.11+（`pip install -r requirements.txt`）
- Zig 0.16.0 与 MinHook（`c3fcafd`），通过环境变量 `IRR_ZIG`、`IRR_MINHOOK` 或仓库根目录的 `local.json` 指定路径（格式见 `local.example.json`）

### 构建与打包

```powershell
python engine/j746_rec/build.py --out dist/native
python tools/package.py --native dist/native --cache dist/cache --out dist/Isaac-Recorder-windows-x64.zip --minhook-license "$env:IRR_MINHOOK/LICENSE.txt"
```

### 测试与开发工具

- 运行测试：`python -m pytest python -q`
- 开发启动入口：`record_run.ps1`（如 `-Build j460 -Copy <隔离副本目录>`）
- 引擎回放比对：`python python/replay_run.py --help`
- 离线读帧与检查：`python python/load_run.py --help`
- 本地帧查看器：`python -m run_viewer <run.jsonl.zst>`（在 `python/` 目录下运行）
