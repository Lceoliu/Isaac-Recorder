# Developer entry point. Players: use Start Recorder.cmd from the release ZIP.
param(
    [ValidateSet("j746","j460","j514")][string]$Build = "j746",
    [string]$Copy,
    [string]$SessionName = '',
    [string]$Recover = '',     # 收尾一个没收尾的会话目录（见上面第 7 条）
    [string]$InitSaveFrom = '',
    [string]$OutRoot = '',
    [ValidateSet('recycle', 'stage', 'keep')][string]$Raw = 'recycle',  # 校验通过后原始文件去向（见上面第 6 条）
    [int]$Attempts = 6,
    [double]$AutoSeconds = 0,  # >0：脚本自动按键进游戏、随机玩、按住 R 重开、关窗口（只用于测试）
    [switch]$NoDll,            # 不注入 rr_mt.dll（第二阶段行为）
    [ValidateSet('full', 'keyframe', 'fxkey')][string]$Obs = 'fxkey',  # 观测模式：fxkey = 装饰性特效只在关键帧写（默认，phase15；digest 不变，README §4.11）；full = 每帧完整；keyframe = 实体只在关键帧写
    [switch]$AllowConsole,     # 允许调试控制台：不强制 EnableDebugConsole=0，控制台命令逐条记录（需要 DLL）
    [string]$Affinity = 'auto'  # 游戏进程 CPU 亲和：auto = 逻辑 CPU 0 一个核（默认，录下的局才可能精确回放）；0 = 不限制；0x… = 掩码
)
$ErrorActionPreference = 'Stop'
$OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new()
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = "$PSScriptRoot\python"
if (-not $OutRoot) {   # 默认 <数据目录>\sessions（与 run_recording.py 的 --out-root 默认值同一来源）
    $OutRoot = (& python -c 'import run_recording as rr; print(rr.DEFAULT_OUT_ROOT)')
    if ($LASTEXITCODE -ne 0 -or -not $OutRoot) { throw '解析默认输出目录失败（检查 python、zstandard 与 local.json）' }
}
$OutRoot = [IO.Path]::GetFullPath($OutRoot)
if ($Recover) {
    & python -m run_recording --recover ([IO.Path]::GetFullPath($Recover))
    exit $LASTEXITCODE
}
if (-not $SessionName) { throw '需要 -SessionName（或用 -Recover <会话目录> 收尾旧会话）' }
if ($InitSaveFrom -and -not (Test-Path -LiteralPath $InitSaveFrom -PathType Container)) {
    throw "InitSaveFrom 不是目录：$InitSaveFrom"
}
$Arguments = @('-m', 'run_recording', '--session', $SessionName, '--out-root', $OutRoot,
    '--raw', $Raw, '--attempts', "$Attempts")
$Arguments += @('--build', $Build)
if ($Copy) { $Arguments += @('--copy', ([IO.Path]::GetFullPath($Copy))) }
elseif ($Build -ne 'j746') { throw 'Rep+ 开发入口需要 -Copy 隔离副本；玩家请双击 Start Recorder.cmd。' }
if ($InitSaveFrom) { $Arguments += @('--init-save-from', ([IO.Path]::GetFullPath($InitSaveFrom))) }
if ($AutoSeconds -gt 0) { $Arguments += @('--auto-seconds', "$AutoSeconds") }
if ($NoDll) { $Arguments += @('--no-dll') }
$Arguments += @('--obs', $Obs)   # 总是显式传（-Obs full 才能选回完整模式）
if ($Affinity -ne 'auto') { $Arguments += @('--affinity', $Affinity) }
if ($AllowConsole) { $Arguments += @('--allow-console') }
& python @Arguments
exit $LASTEXITCODE
