# Isaac Recorder

Windows 10/11 x64 的《以撒的结合》离线单人整局录制器。每局生成一个可压缩读取的 JSONL 文件，不是录屏。**只从 [Releases](https://github.com/Lceoliu/Isaac-Recorder/releases) 下载 Windows ZIP**，不要下载 GitHub 自动生成的 Source code。无需安装 Python、编译器或工坊 Mod；需要自己合法安装对应版本的游戏，Steam 版本仍需要正常可用的 Steam 客户端。

## 开始录制

1. 将 ZIP **完整解压**到可写的本地文件夹，不要放进 Steam、游戏安装或同步盘内。为游戏副本和录像预留几 GB 空间。请勿只运行 ZIP 预览里的文件。
2. 双击 **Start Recorder.cmd**；默认查找 Steam 安装。也可以把游戏目录或 EXE 拖到该文件上（普通忏悔请选择 J746）。回车确认。首次会从你的安装复制必要文件，不复制其它 Mod、存档或账号配置。
3. 在副本里开始**单人普通局**。左上角出现红色 **REC** 表示正在录制；没有 REC 不要把这一局当作已录。保持启动窗口打开。副本使用独立空白存档，之后可在同一副本继续游戏。不要使用在线大厅；需要完全离线时先将 Steam 切换到离线模式。不会自动切换 Steam 的网络或账号状态。
4. 正常关游戏，等待启动窗口完成收尾。录像在包旁的 **Recordings/sessions/会话名/runs/run-0001.jsonl.zst**。把录像拖到 **View Recording.cmd** 离线逐帧查看。窗口意外关闭时，先退出游戏，再把未完成的**会话文件夹**拖到 **Recover Recording.cmd**；异常退出末尾可能不完整。

| 本地游戏 | 能力 |
|---|---|
| Repentance v1.7.8a.J746（GOG） | 记录输入、状态和 RNG；在匹配的隔离副本中可做引擎回放比对。 |
| Repentance+ v1.9.7.17.J460（Steam） | 记录输入、状态和 RNG；支持单人引擎回放比对。在线或无法确定在线状态时拒绝精确模式。 |
| Repentance+ v1.9.7.20.J514（Steam） | **被动记录**输入和逐帧状态，可离线重建；不读写引擎 RNG，不支持引擎精确回放。 |
| 其它构建 | 拒绝启动，不猜地址，不降级游戏。 |

J460 是 Rep+ 的一个具体构建，不是第三种 DLC。玩家入口默认用 full 观测。精确模式会在开局重设游戏 RNG；“精确”是对特定录像的比对结果，不是对所有局的保证。只支持离线单人，暂不支持 REPENTOGON 或把其它 Mod 混入录制副本。若 Windows 提示文件没有签名，请先核对下载来源；不要关闭系统防护。软件不随包分发游戏、存档或美术素材。

## 隐私

录制器不上传数据。**不要分享整个 Recordings 目录**：会话诊断中有本机路径、进程信息，快照中有存档和选项；游戏录像本身也包含该局操作和游戏状态。默认查看器仅在本机打开。归档校验成功后原始大文件可能被送入 Windows 回收站；请按需管理空间。移动或删除本包前请先备份自己的录像和副本存档。

## 从源码开发

发行 ZIP 自带运行时。源码开发需 Windows、Python 3.11+、`pip install -r requirements.txt`。测试：`python -m pytest python -q`。原生组件用 Zig 0.16.0 与 MinHook（c3fcafd）构建。设置 IRR_ZIG、IRR_MINHOOK 指向本机工具；不提交 local.json。示例：

```powershell
python engine/j746_rec/build.py --out dist/native
python tools/package.py --native dist/native --cache dist/cache --out dist/Isaac-Recorder-windows-x64.zip --minhook-license "$env:IRR_MINHOOK/LICENSE.txt"
```

包内仅播放器所需的 CPython 嵌入版、zstandard、MinHook 许可与项目文件。源码开发入口 `record_run.ps1` 可显式指定 `-Build j460 -Copy <隔离副本>`；玩家请用 CMD 入口自动准备副本。开发用精确回放见 `python/replay_run.py --help`，离线读帧见 `python/load_run.py --help`。开发入口的启动许可环境变量仅对当前进程设置；不要绕过版本检查。

