# Isaac Recorder

Windows x64 下的《以撒的结合》离线单人整局录制与回放查看工具。可将录制结果保存为压缩的结构化数据（`.jsonl.zst`）并完整重建整局过程，非视频录屏。

## 支持版本

| 游戏版本 | 支持情况 |
| --- | --- |
| Repentance `v1.7.8a.J746`（GOG） | ✅ |
| Repentance+ `v1.9.7.17.J460`（Steam） | ✅ |
| Repentance+ `v1.9.7.20.J514`（Steam） | 离线录制、逐帧查看；支持普通和困难难度单人种子局的引擎重放。 |

仅支持离线单人模式，暂不支持 REPENTOGON 或在录制副本中混用其它改变游戏操作的 Mod。

## 使用方法

从 [Releases](https://github.com/Lceoliu/Isaac-Recorder/releases) 下载 Windows ZIP，解压到本地可写目录（不要放在游戏安装目录或同步盘中，并预留数 GB 空间）。

1. **启动录制**：双击 `Start Recorder.cmd`（自动查找 Steam 安装，也可将游戏目录或 `.exe` 拖到脚本上），回车确认。首次运行会从本地游戏复制必要文件并建立独立隔离副本，使用空白存档，不影响原存档和其它 Mod。
2. **开始游戏**：在副本中开始单人局，画面左上角出现红色 `REC` 表示正在录制。录制期间保持命令行窗口打开；如需完全离线，请先手动将 Steam 切到离线模式。
3. **保存与查看**：正常退出游戏并等待命令行完成归档，录像保存在 `Recordings/sessions/<会话名>/runs/run-0001.jsonl.zst`。将 `.jsonl.zst` 拖到 `View Recording.cmd` 即可在本地浏览器逐帧查看。
4. **异常恢复**：若启动窗口意外关闭，先退出游戏，再将未完成的会话目录拖到 `Recover Recording.cmd` 进行收尾。

### J514：让游戏重新跑一遍

用本版启动录制，在选角界面选择普通（Normal）或困难（Hard）、输入游戏种子并从头开始，用键盘移动和射击。正常退出并等待归档后，将本包 `Recordings/sessions/<会话>/runs/` 中的 `.jsonl.zst` 拖到 **`Exact Replay.cmd`**。保留同一会话的开局存档快照：副本从快照恢复难度；播放输入前会核对游戏实际难度，不符则停止，不会把困难局当普通局播放。

首次回放会另建一个独立的游戏副本（需额外数 GB 空间），用同一存档快照、种子、开局 RNG 状态和输入重跑。结束后报告逐帧比较玩家与房间、非装饰实体、含特效的完整状态，以及输入和 RNG；任何一项不符都会报告未通过。比对报告保存在 `Recordings/Playback/sessions/<会话>/comparison.json`。

自然局、续局、旧版被动录像及单独收到的录像仍可用 `View Recording.cmd` 查看；这不等于引擎重算。当前引擎重放不支持鼠标射击、挑战、贪婪、多人、控制台命令或其它 Mod。

即使只用键盘，严格校验仍比较录制到的鼠标位置。若光标位置不同，工具会报告首次不同的帧，而不会把它标为精确一致。

> 录制器不上传数据。不要公开整个 `Recordings/`：其中有存档、游戏副本和本机日志。分享单个录像前也请检查其元数据；尤其是旧录像可能含主机名和绝对路径。归档校验成功后，原始未压缩文件默认移至回收站。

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
