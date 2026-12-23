// rr_mt.dll —— 整局录制会话用的最小 DLL（Repentance v1.7.8a.J746 离线 GOG x86；DESIGN_BRIEF §7 E1/E2/E7）。
// phase17（Repentance+ 移植，静态阶段）：所有构建相关的地址/偏移/字节检查移到 build_profile.cpp 的 profile 表
// （J746、J460），按 PE 时间戳 + SizeOfImage 选中；下文提到的 RVA 是 J746 的值，J460 的对应值见 build_profile.cpp 与
// docs/REPPLUS_PORT.md。未知构建：不装任何钩子（连存档重定向也不装）、控制块报 IdentityFailed，rr_launch 结束挂起的进程。
// J460 的条目只有静态证据，没有在运行的 J460 上验证过；鼠标还原在 J460 上关闭（GLFW 3.4 结构不同）。
// 新增（只在 profile 有 online 条目时生效，J746 没有）：在线局检测；在线局里 RRMT_Seed / RRMT_SetCustomRun /
// RRMT_ForcePause / RRMT_SetMouse 一律拒绝（不改游戏状态），导出 RRMT_Build() 给 mod 判断构建与在线状态。
// 来源：experiments/run-recorder/mt-probe/src/rr_mt.cpp（MT_PROBE.md 里 E 组用的"最小版"），去掉了探针的
// rr_mt2/rr_mt3 内容（OpenAL 钩子、MT 取数 trace）。只做两件事：
//   1. 挂 userenv!GetUserProfileDirectoryA，把游戏的"用户目录"改成环境变量 RR_MT_PROFILE 指定的目录
//      （存档落到 <RR_MT_PROFILE>\Documents\My Games\Binding of Isaac Repentance (Galaxy)\）。
//   2. 导出 Lua C 函数（mod 用 package.loadlib 取得）：
//        RRMT_Seed(seed)  -> 调用引擎自己的 GlobalMT_Seed（RVA 0x2BA260，seed 在 ECX），返回 (cursor, hash)
//        RRMT_State()     -> 只读：返回 (cursor, FNV-1a32(624 个状态字 + cursor))，不推进 MT
//        RRMT_Info()      -> (mt_ready 0/1, profile 调用次数, reseed 次数, PE 时间戳, SizeOfImage)
//      MT 身份门没通过时 RRMT_Seed/RRMT_State 不返回任何值（Lua 侧得到 nil），mod 记 mt.available=false。
//   4.（phase8-mouse）环境变量 RR_MT_AFFINITY=<掩码> 时启动即把进程限制到这些 CPU（回放的确定性，见 initThread）。
//   3.（phase8-mouse，只给回放用）环境变量 RR_MT_MOUSE=1 时导出 RRMT_SetMouse/RRMT_GetMouse：直接写 GLFW 的虚拟光标位置与
//      鼠标按键（引擎的鼠标只来自这里），并子类化窗口过程丢掉真实鼠标消息。录制会话不设这个变量，行为不变。见文件后部。
//   5.（phase10-mods-console，只在录制会话 --allow-console 时）环境变量 RR_MT_CONSOLE=1 时挂引擎的"控制台提交输入"函数
//      Console::SubmitInput（RVA 0x258AB0，thiscall + 1 个哑栈参数，ret 4；玩家在调试控制台敲回车时调用，内部把输入行
//      推进历史并调用命令执行函数 RVA 0x25E160；Lua 的 Isaac.ExecuteCommand 走 RVA 0x4015C0 直接调 0x25E160，不经过这里），
//      把输入行（this+0x1C 的 std::string）排队，mod 用 RRMT_ConsoleTake() 取走写成 ev cmd（src = console）。身份门 +
//      3 处代码签名不符时只记日志、不装（不影响其它功能）。
//   7.（phase12-human4，只给回放用）环境变量 RR_MT_FORCEPAUSE=1 时挂 Game::IsPaused（RVA 0x2C5950），导出 RRMT_ForcePause(on)：
//      打开期间 IsPaused 一律返回 true。录制里开局时控制台还开着（续局由控制台 rewind 触发等）→ 开局两次 reseed 之间引擎那一轮
//      实体预更新里 Entity::IsFrame（RVA 0x27BFC0，暂停时恒 false）全是 false；回放局由菜单开出、不暂停，跟班的 IsFrame 分支
//      会多取随机数（phase12-human4-replays/NOTES.md）。mod 只在录制"开局时暂停"的回放局、从早期 reseed 到 POST_GAME_STARTED
//      打开它。身份门（J746）+ 函数头 10 字节签名不符时只记日志、不装。录制会话不设，进程里没有这个钩子。
//   6.（phase12-human4，只给诊断用）环境变量 RR_MT_TRACE=1 且 MT 身份门通过时挂 GlobalMT_Next（RVA 0x2BA2A0），记录每次取数的
//      调用者 RVA（返回地址 - 模块基址；移植自 mt-probe/src/rr_mt3.cpp）。主线程（第一次调用 RRMT_Trace 的线程；之前的取数都算
//      主线程）的取数进缓冲区（65536 条，满了只计数），别的线程只计数并记最后一个调用者。mod 用 RRMT_Trace() 取走。
//      录制/回放默认不设，进程里没有这个钩子。
// 默认没有 turbo / 虚拟时钟 / 跳渲染 / GPU gate / 文件重试 / OpenAL 等任何其他钩子。
// 唯一例外（phase4-turbo，只给回放验证用）：环境变量 RR_MT_TURBO=1 时另外安装 rr_turbo.cpp 的虚拟时钟
// （glfwGetTime + Manager::Update 两个钩子），RR_MT_TURBO_GPU_GATE=1 时再加 GPU 提交门控；录制会话不设这两个变量，
// 进程里没有这些钩子。RR_MT_TURBO=1 但不是 J746 或安装失败 → 控制块 status=HookFailed（启动器结束进程），不会悄悄按原速跑。
//
// 与探针版的唯一行为差异（E7）：探针版身份门不过就不装存档重定向、挂起启动器随即结束进程；这里存档重定向
// 与 EXE 版本无关，总是安装（控制块 status=Active，启动器照常恢复主线程），身份门只决定 MT 导出是否可用，
// 这样 EXE 不是 J746 时游戏照常运行、录制照常进行，只是没有 MT reseed。
// 测试开关：环境变量 RR_MT_TEST_IDENTITY_FAIL=1 时假装身份门不通过（只用于验证 E7 的降级路径）。
//
// 挂起式启动（rr_launch.exe --launch）要求：DLL 建与 isaac_turbo 相同布局的命名控制块 "IsaacTurbo.<pid>"，
// 只填 magic/version/pid/status/status_text/hooks_mask/log_path；启动器等 status 离开 loading 才恢复主线程，
// 所以存档路径钩子在游戏第一次查询用户目录之前就绪。
// 身份门：PE TimeDateStamp 0x624393F6、SizeOfImage 8540160（J746），并核对 0x2BA260 处
// `mov [MT_STATE], ecx` 的立即数等于 base+0x7CA070、0x2BA2A0 处 `mov eax, [CURSOR]` 等于 base+0x79EE34。
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <string>

#include "MinHook.h"
#include "build_profile.hpp"
#include "rr_turbo.hpp"
#include "turbo_shared.hpp"

namespace {

using namespace isaac_turbo;

// phase17：J746 的 GlobalMT_Seed 0x2BA260 / GlobalMT_Next 0x2BA2A0 / 状态 0x7CA070 / cursor 0x79EE34 等都在 profile 里
const rr_profile::Profile* gProf = nullptr;  // 身份门选中的构建；nullptr = 未知构建（什么都不装）
std::uint32_t gRvaSeed = 0, gRvaNext = 0, gRvaState = 0, gRvaCursor = 0;
constexpr std::uint32_t kHookProfile = 1u << 12;  // 与 turbo 的 kHookWorkerProfile 同位
constexpr std::uint32_t kMtReady = 1u << 30;      // hooks_mask 里借一位表示 MT 导出可用

ControlBlock* gBlock = nullptr;
HANDLE gMapping = nullptr;
std::uint8_t* gBase = nullptr;
volatile LONG gMtReady = 0;
bool gJ514Checkpoint = false;
bool gJ514Replay = false;
int gJ514Restores = 0;
std::uint32_t gTimeStamp = 0;
std::uint32_t gImageSize = 0;
char gProfile[MAX_PATH] = {};
volatile LONG gProfileCalls = 0;
volatile LONG gSeedCalls = 0;
FILE* gLog = nullptr;

using GetProfileFn = BOOL(WINAPI*)(HANDLE, LPSTR, LPDWORD);
GetProfileFn gOrigGetProfile = nullptr;

void logf(const char* fmt, ...) {
  if (!gLog) return;
  SYSTEMTIME st;
  GetLocalTime(&st);
  std::fprintf(gLog, "%02u:%02u:%02u.%03u ", st.wHour, st.wMinute, st.wSecond, st.wMilliseconds);
  va_list ap;
  va_start(ap, fmt);
  std::vfprintf(gLog, fmt, ap);
  va_end(ap);
  std::fputc('\n', gLog);
  std::fflush(gLog);
}

void setStatus(std::uint32_t status, const char* text) {
  logf("status=%u %s", status, text);
  if (!gBlock) return;
  std::snprintf(gBlock->status_text, sizeof(gBlock->status_text), "%s", text);
  MemoryBarrier();
  gBlock->status = status;
}

BOOL WINAPI hookGetProfile(HANDLE, LPSTR buffer, LPDWORD size) {
  const LONG k = InterlockedIncrement(&gProfileCalls);
  const DWORD needed = static_cast<DWORD>(std::strlen(gProfile) + 1);
  if (!size) { SetLastError(ERROR_INVALID_PARAMETER); return FALSE; }
  if (!buffer || *size < needed) {
    *size = needed;
    SetLastError(ERROR_INSUFFICIENT_BUFFER);
    return FALSE;
  }
  std::memcpy(buffer, gProfile, needed);
  *size = needed;
  if (k <= 8) logf("GetUserProfileDirectoryA -> %s (call %ld)", gProfile, k);
  return TRUE;
}

std::uint32_t mtHash(std::uint32_t* cursorOut) {
  const auto* st = reinterpret_cast<const std::uint32_t*>(gBase + gRvaState);
  const std::uint32_t cursor = *reinterpret_cast<const std::uint32_t*>(gBase + gRvaCursor);
  std::uint32_t h = 2166136261u;
  auto mix = [&h](std::uint32_t w) {
    for (int i = 0; i < 4; ++i) { h ^= (w >> (8 * i)) & 0xFF; h *= 16777619u; }
  };
  for (int i = 0; i < 624; ++i) mix(st[i]);
  mix(cursor);
  if (cursorOut) *cursorOut = cursor;
  return h;
}

struct LuaApi {
  long long(__cdecl* checkinteger)(void*, int) = nullptr;
  void(__cdecl* pushinteger)(void*, long long) = nullptr;
  double(__cdecl* checknumber)(void*, int) = nullptr;
  void(__cdecl* pushnumber)(void*, double) = nullptr;
  const char*(__cdecl* checklstring)(void*, int, std::size_t*) = nullptr;
  const char*(__cdecl* pushlstring)(void*, const char*, std::size_t) = nullptr;
  bool ok = false;
};
LuaApi gLua;

bool loadLua() {
  if (gLua.ok) return true;
  HMODULE api = GetModuleHandleA("Lua5.3.3r.dll");
  if (!api) return false;
  gLua.checkinteger = reinterpret_cast<long long(__cdecl*)(void*, int)>(GetProcAddress(api, "luaL_checkinteger"));
  gLua.pushinteger = reinterpret_cast<void(__cdecl*)(void*, long long)>(GetProcAddress(api, "lua_pushinteger"));
  gLua.checknumber = reinterpret_cast<double(__cdecl*)(void*, int)>(GetProcAddress(api, "luaL_checknumber"));
  gLua.pushnumber = reinterpret_cast<void(__cdecl*)(void*, double)>(GetProcAddress(api, "lua_pushnumber"));
  gLua.checklstring = reinterpret_cast<const char*(__cdecl*)(void*, int, std::size_t*)>(GetProcAddress(api, "luaL_checklstring"));
  gLua.pushlstring = reinterpret_cast<const char*(__cdecl*)(void*, const char*, std::size_t)>(GetProcAddress(api, "lua_pushlstring"));
  gLua.ok = gLua.checkinteger && gLua.pushinteger && gLua.checknumber && gLua.pushnumber && gLua.checklstring && gLua.pushlstring;
  return gLua.ok;
}

bool openControlBlock(DWORD pid) {
  char name[64];
  formatMappingName(name, sizeof(name), pid);
  gMapping = CreateFileMappingA(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, kControlBlockBytes, name);
  if (!gMapping) return false;
  gBlock = static_cast<ControlBlock*>(MapViewOfFile(gMapping, FILE_MAP_ALL_ACCESS, 0, 0, kControlBlockBytes));
  if (!gBlock) return false;
  std::memset(gBlock, 0, kControlBlockBytes);
  gBlock->version = kLayoutVersion;
  gBlock->pid = pid;
  gBlock->status = kStatusLoading;
  MemoryBarrier();
  gBlock->magic = kMagic;
  return true;
}

// 读 PE 头并按 PE 时间戳 + SizeOfImage 选构建 profile（phase17）。返回 nullptr = 未知构建。
const rr_profile::Profile* selectProfile() {
  gBase = reinterpret_cast<std::uint8_t*>(GetModuleHandleA(nullptr));
  const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(gBase);
  const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS32*>(gBase + dos->e_lfanew);
  gTimeStamp = nt->FileHeader.TimeDateStamp;
  gImageSize = nt->OptionalHeader.SizeOfImage;
  return rr_profile::select(gTimeStamp, gImageSize);
}

// 每个功能的 profile 状态写进日志（启用/关闭 + 字节检查结果 + 原因）
void logProfile(const rr_profile::Profile* p) {
  struct F { const char* name; const rr_profile::Feature* f; } fs[] = {
      {"mt", &p->mt}, {"console", &p->console}, {"force_pause", &p->force_pause}, {"turbo", &p->turbo}, {"gate", &p->gate},
      {"mouse", &p->mouse}, {"online", &p->online}, {"seeds", &p->seeds}, {"seeded_start", &p->seeded_start},
      {"steam_stats", &p->steam_stats}, {"console_ctl", &p->console_ctl}};
  logf("profile: build=%s (%s) ts=0x%08X size=%u base=%p", p->id, p->description, gTimeStamp, gImageSize, gBase);
  for (const F& x : fs) {
    char why[200] = {};
    const bool ok = rr_profile::checkFeature(gBase, *x.f, why, sizeof(why));
    logf("profile:   %-12s %s sigs=%u %s", x.name, x.f->enabled ? (ok ? "enabled+checked" : "enabled+SIG-FAIL") : "DISABLED",
         static_cast<unsigned>(x.f->nsigs), ok ? x.f->note : why);
  }
}

// 返回 true = 已知构建且 MT 的字节检查（J746：0x2BA260 `mov [state], ecx` 与 0x2BA2A0 `mov eax, [cursor]` 的立即数）通过
// （MT 导出可用）。不改任何状态位。
bool checkMtIdentity(char* why, std::size_t whyLen) {
  char forced[8] = {};
  if (GetEnvironmentVariableA("RR_MT_TEST_IDENTITY_FAIL", forced, sizeof(forced)) && forced[0] == '1') {
    std::snprintf(why, whyLen, "identity forced to fail (RR_MT_TEST_IDENTITY_FAIL=1)");
    return false;
  }
  if (!gProf) {
    std::snprintf(why, whyLen, "identity ts=0x%08X size=%u (no build profile)", gTimeStamp, gImageSize);
    return false;
  }
  char swhy[160] = {};
  const bool ok = rr_profile::checkFeature(gBase, gProf->mt, swhy, sizeof(swhy));
  logf("identity: build=%s base=%p MT seed=%X next=%X state=%X cursor=%X check=%s", gProf->id, gBase, gProf->mt_addrs.seed,
       gProf->mt_addrs.next, gProf->mt_addrs.state, gProf->mt_addrs.cursor, ok ? "ok" : swhy);
  if (!ok) {
    std::snprintf(why, whyLen, "identity MT prologue mismatch (%s)", swhy);
    return false;
  }
  gRvaSeed = gProf->mt_addrs.seed;
  gRvaNext = gProf->mt_addrs.next;
  gRvaState = gProf->mt_addrs.state;
  gRvaCursor = gProf->mt_addrs.cursor;
  return true;
}

// ---- phase17：在线局检测（profile 有 online 条目时；J746 没有 -> -1 = 不检测）
// 返回 -1 = 不检测/不可用，0 = 不在线，1 = 在线（Manager 的在线局标志置位，或 netplay vector 非空）
volatile LONG gOnlineChecked = 0;  // 0 = 未核对，1 = 可用，-1 = 不可用
volatile LONG gOnlineSeen = 0;     // 进程内见过在线状态的次数（诊断）
std::uint32_t gFeatureMask = 0;    // RRMT_Build 的功能位：装任何钩子之前核对一次（钩子会改写被检查的函数头字节）

// 在装任何钩子之前调用一次：缓存每个功能的字节检查结果与在线探测是否可用
void cacheFeatureChecks() {
  const rr_profile::Feature* fs[] = {&gProf->mt, &gProf->console, &gProf->force_pause, &gProf->turbo, &gProf->gate,
                                     &gProf->mouse, &gProf->online, &gProf->seeds, &gProf->seeded_start, &gProf->steam_stats,
                                     &gProf->console_ctl};
  for (int i = 0; i < 11; ++i) {
    char why[160];
    if (rr_profile::checkFeature(gBase, *fs[i], why, sizeof(why))) gFeatureMask |= 1u << i;
  }
  char why[160] = {};
  const bool ok = rr_profile::checkFeature(gBase, gProf->online, why, sizeof(why));
  InterlockedExchange(&gOnlineChecked, ok ? 1 : -1);
  logf("online probe: %s (%s); feature mask 0x%X", ok ? "available" : "OFF", ok ? gProf->online.note : why, gFeatureMask);
}

int onlineState() {
  if (!gProf || !gBase || gOnlineChecked <= 0) return -1;
  const auto& o = gProf->online_addrs;
  const std::uint8_t* mgr = *reinterpret_cast<const std::uint8_t* const*>(gBase + o.manager_ptr);
  if (!mgr) return 0;
  const bool flag = mgr[o.online_flag] != 0;
  const auto b = *reinterpret_cast<const std::uint32_t*>(mgr + o.netplay_begin);
  const auto e = *reinterpret_cast<const std::uint32_t*>(mgr + o.netplay_end);
  const bool on = flag || b != e;
  if (on && InterlockedIncrement(&gOnlineSeen) <= 3) logf("online probe: ONLINE (flag=%d netplay=%u)", flag ? 1 : 0, (e - b) / 4);
  return on ? 1 : 0;
}

void openLog(DWORD pid) {
  char dir[MAX_PATH] = {};
  const DWORD n = GetEnvironmentVariableA("RR_MT_LOG_DIR", dir, MAX_PATH);
  if (!n || n >= MAX_PATH - 40) return;
  CreateDirectoryA(dir, nullptr);
  char path[MAX_PATH];
  std::snprintf(path, sizeof(path), "%s\\rr_mt.%lu.log", dir, static_cast<unsigned long>(pid));
  gLog = std::fopen(path, "a");
  if (gBlock) std::snprintf(gBlock->log_path, sizeof(gBlock->log_path), "%s", path);
}

// ---- phase10-mods-console：控制台命令（RR_MT_CONSOLE=1 才安装）
// 静态分析（experiments/run-recorder/phase10-mods-console/NOTES.md §2）：控制台对象的输入行是 this+0x1C 的 MSVC std::string
// （SSO 缓冲/指针在 +0x1C，长度 +0x2C，容量 +0x30）。Console::SubmitInput（RVA 0x258AB0）在输入非空白时把它推进历史、清空
// 输入行并以 thiscall 调命令执行函数（RVA 0x25E160，调用点 RVA 0x258BB5）。两个调用点（RVA 0x25CFF8、0x25D280）都先
// push ecx 作哑参数，函数以 ret 4 返回，所以钩子按 __fastcall(this, edx, int) 声明（被调方清 4 字节，与 ret 4 一致）。
// phase17：J746 Console::SubmitInput 0x258AB0、命令执行 0x25E160、输入行 +0x1C 在 profile 里
std::uint32_t gConsoleInput = 0x1C;
using ConsoleSubmitFn = void(__fastcall*)(void*, void*, int);
ConsoleSubmitFn gOrigConsoleSubmit = nullptr;
CRITICAL_SECTION gConsoleLock;
std::deque<std::string> gConsoleQueue;
volatile LONG gConsoleOn = 0;
volatile LONG gConsoleSubmits = 0;
volatile LONG gConsoleDropped = 0;

std::string consoleReadInput(const std::uint8_t* self) {
  const std::uint8_t* s = self + gConsoleInput;
  const std::uint32_t size = *reinterpret_cast<const std::uint32_t*>(s + 0x10);
  const std::uint32_t cap = *reinterpret_cast<const std::uint32_t*>(s + 0x14);
  const char* data = cap > 15 ? *reinterpret_cast<const char* const*>(s) : reinterpret_cast<const char*>(s);
  if (!data || size > 4096) return std::string();
  return std::string(data, size);
}

void __fastcall hookConsoleSubmit(void* self, void* edx, int arg) {
  std::string line;
  bool blank = true;
  if (self) line = consoleReadInput(static_cast<const std::uint8_t*>(self));
  for (char c : line) if (c != ' ') { blank = false; break; }
  if (!blank) {
    const LONG k = InterlockedIncrement(&gConsoleSubmits);
    EnterCriticalSection(&gConsoleLock);
    if (gConsoleQueue.size() < 256) gConsoleQueue.push_back(line);
    else InterlockedIncrement(&gConsoleDropped);
    LeaveCriticalSection(&gConsoleLock);
    logf("console: submit #%ld \"%s\"", k, line.c_str());
  }
  gOrigConsoleSubmit(self, edx, arg);
}

bool consoleInstall(char* why, std::size_t whyLen) {
  if (!gProf) {
    std::snprintf(why, whyLen, "EXE is not a known build");
    return false;
  }
  // 函数头（栈对齐帧）、读输入行的指令、调用命令执行函数的 call（J746：0x258AB0 / 0x258AEE / 0x258BB5；J460 见 profile）
  char swhy[160] = {};
  if (!rr_profile::checkFeature(gBase, gProf->console, swhy, sizeof(swhy))) {
    std::snprintf(why, whyLen, "console code signature mismatch (%s)", swhy);
    return false;
  }
  gConsoleInput = gProf->console_addrs.input_off;
  InitializeCriticalSection(&gConsoleLock);
  void* target = gBase + gProf->console_addrs.submit;
  MH_STATUS st = MH_CreateHook(target, reinterpret_cast<void*>(&hookConsoleSubmit), reinterpret_cast<void**>(&gOrigConsoleSubmit));
  if (st != MH_OK) { std::snprintf(why, whyLen, "MH_CreateHook %d", static_cast<int>(st)); return false; }
  st = MH_EnableHook(target);
  if (st != MH_OK) { std::snprintf(why, whyLen, "MH_EnableHook %d", static_cast<int>(st)); return false; }
  InterlockedExchange(&gConsoleOn, 1);
  std::snprintf(why, whyLen, "Console::SubmitInput RVA 0x%X (build %s)", gProf->console_addrs.submit, gProf->id);
  return true;
}

// ---- phase20（J460）：调试控制台状态机的读取与控制（profile 有 console_ctl 条目且字节检查通过时；J746 没有）。
// 原因（phase20-repplus-console/NOTES.md）：J460 主循环每次迭代都调一次 Console::Update（偶数迭代在 Game_Update 开头，奇数迭代
// 在 0x2FD3F0 开头），控制台没关时两者都整次跳过（奇数迭代 = 玩家 60 Hz 子步）。控制台在 Console::ProcessInput（每次迭代）里
// 打开/关闭，关闭后再过 14 次迭代状态才回 0，所以"解除暂停后第一次迭代是不是逻辑更新"由打开/关闭发生在哪次迭代决定。
// 回放用菜单暂停 + Python 发 Esc 复现不了这个（菜单只在偶数迭代的 Game_Update 里关）。这里不挂任何钩子：
//   读（录制与回放都可用）：Game+0x68D78 的 状态、+4 计数；
//   开/关（只有 RR_MT_CONSOLECTL=1，回放进程）：mod 在 MC_POST_RENDER（两次迭代之间）调用，于是下一次迭代与录制里"在
//   ProcessInput 里按键"的那次迭代做同样的事：开 = 写与 ProcessInput 打开分支相同的字段；关 = 调游戏自己的关闭函数。
volatile LONG gConCtlChecked = 0;  // 1 = 字节检查通过（读可用），-1 = 不可用
volatile LONG gConCtlArmed = 0;    // 1 = RR_MT_CONSOLECTL=1（开/关可用）
volatile LONG gConCtlOpens = 0, gConCtlCloses = 0, gConCtlRefused = 0;

std::uint8_t* conCtlConsole() {
  if (gConCtlChecked != 1) return nullptr;
  std::uint8_t* game = *reinterpret_cast<std::uint8_t* const*>(gBase + gProf->console_ctl_addrs.game_ptr);
  return game ? game + gProf->console_ctl_addrs.console_off : nullptr;
}

bool conCtlCheck(char* why, std::size_t whyLen) {
  if (!gProf) { std::snprintf(why, whyLen, "EXE is not a known build"); return false; }
  char swhy[160] = {};
  const bool ok = rr_profile::checkFeature(gBase, gProf->console_ctl, swhy, sizeof(swhy));
  InterlockedExchange(&gConCtlChecked, ok ? 1 : -1);
  if (!ok) { std::snprintf(why, whyLen, "%s", swhy); return false; }
  std::snprintf(why, whyLen, "console Game+0x%X, close 0x%X, close_iters %u", gProf->console_ctl_addrs.console_off,
                gProf->console_ctl_addrs.close_fn, gProf->console_ctl_addrs.close_iters);
  return true;
}

// op 1 = 打开（只在状态 0 时）；op 2 = 关闭（只在状态 > 1 时，与关闭函数自己的条件相同）。返回 true = 做了
bool conCtlDo(int op, std::int32_t* before, std::int32_t* after) {
  std::uint8_t* c = conCtlConsole();
  if (!c || !gConCtlArmed || onlineState() == 1) { InterlockedIncrement(&gConCtlRefused); return false; }
  auto* st = reinterpret_cast<std::int32_t*>(c);
  *before = st[0];
  bool done = false;
  if (op == 1 && st[0] == 0) {
    // 与 Console::ProcessInput 打开分支（0x28B477–0x28B4B1）相同：状态 1、计数 0、+8 = 历史队列非空且末条 +0x10 == 0、+0xC 0、
    // Manager 文本输入标志 0。（第一次打开时装 GLFW 字符回调那一步不做：回放不打字）
    st[0] = 1;
    st[1] = 0;
    std::int32_t flag = 0;
    const auto* u = reinterpret_cast<const std::uint32_t*>(c);
    if (u[0x14]) {  // +0x50：deque 元素数
      const std::uint8_t* const* map = *reinterpret_cast<const std::uint8_t* const* const*>(c + 0x44);
      const std::uint32_t idx = (u[0x12] - 1u) & u[0x13];  // (+0x48 - 1) & +0x4C
      if (map && map[idx] && *reinterpret_cast<const std::int32_t*>(map[idx] + 0x10) == 0) flag = 1;
    }
    st[2] = flag;
    st[3] = 0;
    std::uint8_t* mgr = *reinterpret_cast<std::uint8_t* const*>(gBase + gProf->console_ctl_addrs.manager_ptr);
    if (mgr) mgr[gProf->console_ctl_addrs.mgr_text_flag] = 0;
    InterlockedIncrement(&gConCtlOpens);
    done = true;
  } else if (op == 2 && st[0] > 1) {
    reinterpret_cast<void(__fastcall*)(void*, void*)>(gBase + gProf->console_ctl_addrs.close_fn)(c, nullptr);
    InterlockedIncrement(&gConCtlCloses);
    done = true;
  }
  if (!done) InterlockedIncrement(&gConCtlRefused);
  *after = st[0];
  return done;
}

// ---- phase12-human4：开局窗口强制暂停（RR_MT_FORCEPAUSE=1 才安装；见文件头第 7 项）
using IsPausedFn = bool(__fastcall*)(void*, void*);
IsPausedFn gOrigIsPaused = nullptr;
volatile LONG gForcePause = 0;
volatile LONG gForcePauseHits = 0;

bool __fastcall hookIsPaused(void* self, void* edx) {
  if (gForcePause && onlineState() != 1) {
    InterlockedIncrement(&gForcePauseHits);
    return true;
  }
  return gOrigIsPaused(self, edx);
}

bool forcePauseInstall(char* why, std::size_t whyLen) {
  if (!gProf) {
    std::snprintf(why, whyLen, "EXE is not a known build");
    return false;
  }
  // J746：cmp dword ptr [ecx+0x1BB60], 0 ; jne +0x5F（0x2C5950）；J460 见 profile
  char swhy[160] = {};
  if (!rr_profile::checkFeature(gBase, gProf->force_pause, swhy, sizeof(swhy))) {
    std::snprintf(why, whyLen, "Game::IsPaused code signature mismatch (%s)", swhy);
    return false;
  }
  void* target = gBase + gProf->is_paused;
  MH_STATUS st = MH_CreateHook(target, reinterpret_cast<void*>(&hookIsPaused), reinterpret_cast<void**>(&gOrigIsPaused));
  if (st != MH_OK) { std::snprintf(why, whyLen, "MH_CreateHook %d", static_cast<int>(st)); return false; }
  st = MH_EnableHook(target);
  if (st != MH_OK) { std::snprintf(why, whyLen, "MH_EnableHook %d", static_cast<int>(st)); return false; }
  std::snprintf(why, whyLen, "Game::IsPaused RVA 0x%X (build %s)", gProf->is_paused, gProf->id);
  return true;
}

// ---- phase19 A1：直接开出 seed 局（RR_MT_START_SEED=<非 0 的 uint32>，只有 profile 有 seeded_start 条目时：J460）
// 静态分析（phase19-repplus-fixes/NOTES.md §A1）：菜单"新游戏"经 Manager::StartNewGame（stdcall，参数 +0 角色、+4 难度、+8 起
// Seeds 按值）把 Seeds 拷进 Manager+0x4B13C（待开局），下一次 Manager::Update 用它开局；Seeds+0（_isCustomRun）= 1 的局在
// 开局时被引擎设为 "PersistentGameData ReadOnly"（不解锁），之后控制台 `restart`（FUN_00958cb0 / Seeds::Restart FUN_009eb950）
// 在 custom 局里沿用同一个种子。钩子：传进来的 Seeds 不是 custom 时，用引擎自己的 Seeds::set_start_seed 设成环境变量里的种子
// （重算派生的 RNG 字段）并置 custom = 1，于是菜单开出的第一局就是 seed 局，harness 的 `restart <角色>` 预备局也是。
// 已经是 custom 的（玩家在菜单里输了种子）不动。没有设环境变量时钩子不装。
struct SngArgs { std::uint8_t b[0x68]; };
using SngFn = void(__stdcall*)(SngArgs);
SngFn gOrigSng = nullptr;
std::uint32_t gArmSeed = 0;
volatile LONG gSngCalls = 0, gSngConverted = 0;

void __stdcall hookStartNewGame(SngArgs a) {
  const LONG k = InterlockedIncrement(&gSngCalls);
  std::uint8_t* seeds = a.b + gProf->start_addrs.seeds_arg_off;
  const std::uint8_t custom = seeds[0];
  const std::uint32_t start = *reinterpret_cast<std::uint32_t*>(seeds + 4);
  const int player = *reinterpret_cast<int*>(a.b);
  if (gArmSeed && custom == 0 && onlineState() != 1) {
    reinterpret_cast<void(__fastcall*)(void*, void*, std::uint32_t)>(gBase + gProf->start_addrs.set_start_seed)(seeds, nullptr,
                                                                                                             gArmSeed);
    seeds[0] = 1;
    const LONG c = InterlockedIncrement(&gSngConverted);
    logf("seeded_start: StartNewGame #%ld player=%d natural seed %u -> custom seed %u (converted #%ld)", k, player, start,
         *reinterpret_cast<std::uint32_t*>(seeds + 4), c);
  } else {
    logf("seeded_start: StartNewGame #%ld player=%d custom=%u seed=%u (unchanged)", k, player, custom, start);
  }
  gOrigSng(a);
}

bool seededStartInstall(char* why, std::size_t whyLen) {
  char v[32] = {};
  if (!GetEnvironmentVariableA("RR_MT_START_SEED", v, sizeof(v))) { std::snprintf(why, whyLen, "RR_MT_START_SEED not set"); return false; }
  gArmSeed = static_cast<std::uint32_t>(std::strtoul(v, nullptr, 0));
  if (!gArmSeed) { std::snprintf(why, whyLen, "RR_MT_START_SEED=%s is 0/invalid", v); return false; }
  char swhy[160] = {};
  if (!gProf || !rr_profile::checkFeature(gBase, gProf->seeded_start, swhy, sizeof(swhy))) {
    std::snprintf(why, whyLen, "%s", gProf ? swhy : "EXE is not a known build");
    return false;
  }
  if (gProf->start_addrs.args_bytes != sizeof(SngArgs)) { std::snprintf(why, whyLen, "args_bytes mismatch"); return false; }
  void* target = gBase + gProf->start_addrs.start_new_game;
  MH_STATUS st = MH_CreateHook(target, reinterpret_cast<void*>(&hookStartNewGame), reinterpret_cast<void**>(&gOrigSng));
  if (st != MH_OK) { std::snprintf(why, whyLen, "MH_CreateHook %d", static_cast<int>(st)); return false; }
  st = MH_EnableHook(target);
  if (st != MH_OK) { std::snprintf(why, whyLen, "MH_EnableHook %d", static_cast<int>(st)); return false; }
  std::snprintf(why, whyLen, "Manager::StartNewGame RVA 0x%X; natural starts become custom seed %u", gProf->start_addrs.start_new_game,
                gArmSeed);
  return true;
}

// ---- phase19 A2：Steam 统计/成就写入变成空操作（RR_MT_NOSTEAMSTATS=1，profile 有 steam_stats 条目时：J460）
// EXE 对 ISteamUserStats 的每一次使用都是 `push <上下文>; call [SteamInternal_ContextInit]; mov ecx,[eax]; mov eax,[ecx];
// call [eax+偏移]`（41 处，见 NOTES §A2 列表）。替换 EXE 导入表里 SteamInternal_ContextInit 的槽：上下文是 ISteamUserStats 的
// 那个时，返回一个代理对象（指向它的指针放在 gProxyCell）：读方法经 thunk 原样转发给真实接口（ecx 换成真实 this），写方法
// （SetStat×2、UpdateAvgRateStat、SetAchievement、ClearAchievement、StoreStats、IndicateAchievementProgress、ResetAllStats、
// UploadLeaderboardScore、AttachLeaderboardUGC）是本 DLL 的空函数：返回"成功"，计数并记日志。其它上下文原样返回。
// vtable 顺序 = Steamworks SDK 1.61+ ISteamUserStats013（无 RequestCurrentStats；MSVC 把重载的 GetStat/SetStat 倒序排），
// 与 EXE 里的用法核对过：FUN_00929790 用 +0x18/+0x24，FUN_00a61ba0 用 +0x04/+0x0C/+0x24/+0x30/+0xAC。
constexpr int kStatsSlots = 44;  // 0x00..0xAC
using CtxInitFn = void*(__cdecl*)(void*);
CtxInitFn gOrigCtxInit = nullptr;
void* volatile gRealStats = nullptr;
struct StatsProxy { void** vtbl; };
void* gProxyVtbl[kStatsSlots];
StatsProxy gProxyObj = {gProxyVtbl};
void* gProxyCell = &gProxyObj;
volatile LONG gStatsOn = 0, gStatsCtxCalls = 0, gStatsSuppressed = 0;
volatile LONG gStatsSlotCount[kStatsSlots];
char gStatsLast[96] = {};

const char* statsSlotName(int i) {
  switch (i) {
    case 0x08 / 4: return "SetStat(float)";
    case 0x0C / 4: return "SetStat(int32)";
    case 0x10 / 4: return "UpdateAvgRateStat";
    case 0x18 / 4: return "SetAchievement";
    case 0x1C / 4: return "ClearAchievement";
    case 0x24 / 4: return "StoreStats";
    case 0x30 / 4: return "IndicateAchievementProgress";
    case 0x50 / 4: return "ResetAllStats";
    case 0x78 / 4: return "UploadLeaderboardScore";
    case 0x7C / 4: return "AttachLeaderboardUGC";
    default: return "?";
  }
}

void statsSuppressed(int slot, const char* name) {
  const LONG t = InterlockedIncrement(&gStatsSuppressed);
  const LONG k = InterlockedIncrement(&gStatsSlotCount[slot]);
  if (name) std::snprintf(gStatsLast, sizeof(gStatsLast), "%s(%s)", statsSlotName(slot), name);
  else std::snprintf(gStatsLast, sizeof(gStatsLast), "%s", statsSlotName(slot));
  if (k <= 20 || (k % 1000) == 0) logf("steamstats: SUPPRESSED %s (slot #%ld, total %ld)", gStatsLast, k, t);
}

bool __fastcall stSetStatF(void*, void*, const char* n, float) { statsSuppressed(0x08 / 4, n); return true; }
bool __fastcall stSetStatI(void*, void*, const char* n, std::int32_t) { statsSuppressed(0x0C / 4, n); return true; }
bool __fastcall stUpdateAvg(void*, void*, const char* n, float, double) { statsSuppressed(0x10 / 4, n); return true; }
bool __fastcall stSetAch(void*, void*, const char* n) { statsSuppressed(0x18 / 4, n); return true; }
bool __fastcall stClearAch(void*, void*, const char* n) { statsSuppressed(0x1C / 4, n); return true; }
bool __fastcall stStore(void*, void*) { statsSuppressed(0x24 / 4, nullptr); return true; }
bool __fastcall stIndicate(void*, void*, const char* n, std::uint32_t, std::uint32_t) { statsSuppressed(0x30 / 4, n); return true; }
bool __fastcall stReset(void*, void*, std::int32_t) { statsSuppressed(0x50 / 4, nullptr); return true; }
std::uint64_t __fastcall stUpload(void*, void*, std::uint64_t, std::int32_t, std::int32_t, const std::int32_t*, std::int32_t) {
  statsSuppressed(0x78 / 4, nullptr);
  return 0;  // k_uAPICallInvalid
}
std::uint64_t __fastcall stAttach(void*, void*, std::uint64_t, std::uint64_t) { statsSuppressed(0x7C / 4, nullptr); return 0; }

void* __cdecl hookCtxInit(void* ctx) {
  void* r = gOrigCtxInit(ctx);
  if (ctx != gBase + gProf->steam_stats_addrs.userstats_ctx || !r) return r;
  void* real = *static_cast<void**>(r);
  if (!real) return r;  // Steam 没初始化：照原样（游戏自己判空）
  if (real != gRealStats) {
    gRealStats = real;
    logf("steamstats: ISteamUserStats %p (vtbl %p) proxied", real, *static_cast<void**>(real));
  }
  InterlockedIncrement(&gStatsCtxCalls);
  return &gProxyCell;
}

bool steamStatsInstall(char* why, std::size_t whyLen) {
  char swhy[160] = {};
  if (!gProf || !rr_profile::checkFeature(gBase, gProf->steam_stats, swhy, sizeof(swhy))) {
    std::snprintf(why, whyLen, "%s", gProf ? swhy : "EXE is not a known build");
    return false;
  }
  HMODULE sa = GetModuleHandleA("steam_api.dll");
  void* exported = sa ? reinterpret_cast<void*>(GetProcAddress(sa, "SteamInternal_ContextInit")) : nullptr;
  auto* slot = reinterpret_cast<CtxInitFn*>(gBase + gProf->steam_stats_addrs.ctx_init_iat);
  if (!exported || reinterpret_cast<void*>(*slot) != exported) {
    std::snprintf(why, whyLen, "IAT slot 0x%X = %p is not steam_api!SteamInternal_ContextInit (%p)", gProf->steam_stats_addrs.ctx_init_iat,
                  reinterpret_cast<void*>(*slot), exported);
    return false;
  }
  // 转发 thunk：mov ecx,[gRealStats]; mov eax,[ecx]; jmp [eax+i*4]
  auto* code = static_cast<std::uint8_t*>(VirtualAlloc(nullptr, 4096, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
  if (!code) { std::snprintf(why, whyLen, "VirtualAlloc"); return false; }
  for (int i = 0; i < kStatsSlots; ++i) {
    std::uint8_t* t = code + i * 16;
    const auto cell = static_cast<std::uint32_t>(reinterpret_cast<std::uintptr_t>(&gRealStats));
    t[0] = 0x8B; t[1] = 0x0D; std::memcpy(t + 2, &cell, 4);
    t[6] = 0x8B; t[7] = 0x01;
    t[8] = 0xFF; t[9] = 0xA0;
    const std::uint32_t disp = static_cast<std::uint32_t>(i * 4);
    std::memcpy(t + 10, &disp, 4);
    t[14] = 0xCC; t[15] = 0xCC;
    gProxyVtbl[i] = t;
  }
  DWORD oldp = 0;
  VirtualProtect(code, 4096, PAGE_EXECUTE_READ, &oldp);
  FlushInstructionCache(GetCurrentProcess(), code, 4096);
  gProxyVtbl[0x08 / 4] = reinterpret_cast<void*>(&stSetStatF);
  gProxyVtbl[0x0C / 4] = reinterpret_cast<void*>(&stSetStatI);
  gProxyVtbl[0x10 / 4] = reinterpret_cast<void*>(&stUpdateAvg);
  gProxyVtbl[0x18 / 4] = reinterpret_cast<void*>(&stSetAch);
  gProxyVtbl[0x1C / 4] = reinterpret_cast<void*>(&stClearAch);
  gProxyVtbl[0x24 / 4] = reinterpret_cast<void*>(&stStore);
  gProxyVtbl[0x30 / 4] = reinterpret_cast<void*>(&stIndicate);
  gProxyVtbl[0x50 / 4] = reinterpret_cast<void*>(&stReset);
  gProxyVtbl[0x78 / 4] = reinterpret_cast<void*>(&stUpload);
  gProxyVtbl[0x7C / 4] = reinterpret_cast<void*>(&stAttach);
  if (!VirtualProtect(slot, sizeof(*slot), PAGE_READWRITE, &oldp)) {
    std::snprintf(why, whyLen, "IAT protect %lu", GetLastError());
    return false;
  }
  gOrigCtxInit = *slot;
  *slot = &hookCtxInit;
  DWORD ignored = 0;
  VirtualProtect(slot, sizeof(*slot), oldp, &ignored);
  InterlockedExchange(&gStatsOn, 1);
  std::snprintf(why, whyLen, "SteamInternal_ContextInit IAT 0x%X re-pointed; ISteamUserStats ctx 0x%X -> proxy (10 write methods no-op)",
                gProf->steam_stats_addrs.ctx_init_iat, gProf->steam_stats_addrs.userstats_ctx);
  return true;
}

// ---- phase12-human4：GlobalMT_Next 调用者 trace（诊断，RR_MT_TRACE=1 才安装）
constexpr int kTraceCap = 1 << 16;
std::uint32_t gTrace[kTraceCap];
std::uint32_t gTrace1[kTraceCap];   // 再上一层调用者（启发式扫栈；0 = 没找到）
std::uintptr_t gTextLo = 0, gTextHi = 0;
volatile LONG gTraceN = 0, gTraceLost = 0, gTraceOther = 0, gTraceOtherLast = 0, gTraceTotal = 0;
volatile DWORD gTraceTid = 0;
using MtNextFn = std::uint32_t(__cdecl*)();
MtNextFn gOrigMtNext = nullptr;

// v 像不像返回地址：落在代码段里，且前面紧挨着一条 call（E8 rel32 / FF 15 [imm32] / FF D0..D7 / FF 50..57 disp8 / FF 90..97 disp32）
bool looksLikeReturn(std::uintptr_t v) {
  if (v < gTextLo + 8 || v >= gTextHi) return false;
  const auto* p = reinterpret_cast<const std::uint8_t*>(v);
  if (p[-5] == 0xE8) return true;
  if (p[-6] == 0xFF && (p[-5] == 0x15 || (p[-5] >= 0x90 && p[-5] <= 0x97))) return true;
  if (p[-2] == 0xFF && p[-1] >= 0xD0 && p[-1] <= 0xD7) return true;
  if (p[-3] == 0xFF && p[-2] >= 0x50 && p[-2] <= 0x57) return true;
  return false;
}

__attribute__((noinline)) std::uint32_t __cdecl hookMtNext() {
  const auto ret = reinterpret_cast<std::uintptr_t>(__builtin_return_address(0));
  const auto rva = static_cast<std::uint32_t>(ret - reinterpret_cast<std::uintptr_t>(gBase));
  std::uint32_t rva1 = 0;
  {
    // 帧指针：[fp] = 旧 ebp，[fp+4] = ret0，[fp+8..] = 调用者的栈
    const auto* fp = static_cast<const std::uintptr_t*>(__builtin_frame_address(0));
    for (int i = 2; i < 34 && gTextHi; ++i) {
      const std::uintptr_t v = fp[i];
      if (looksLikeReturn(v)) { rva1 = static_cast<std::uint32_t>(v - reinterpret_cast<std::uintptr_t>(gBase)); break; }
    }
  }
  InterlockedIncrement(&gTraceTotal);
  if (gTraceTid && GetCurrentThreadId() != gTraceTid) {
    InterlockedIncrement(&gTraceOther);
    InterlockedExchange(&gTraceOtherLast, static_cast<LONG>(rva));
  } else {
    const LONG k = InterlockedIncrement(&gTraceN) - 1;
    if (k < kTraceCap) { gTrace[k] = rva; gTrace1[k] = rva1; } else InterlockedIncrement(&gTraceLost);
  }
  return gOrigMtNext();
}

bool traceInstall(char* why, std::size_t whyLen) {
  {
    const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(gBase);
    const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS32*>(gBase + dos->e_lfanew);
    gTextLo = reinterpret_cast<std::uintptr_t>(gBase) + nt->OptionalHeader.BaseOfCode;
    gTextHi = gTextLo + nt->OptionalHeader.SizeOfCode;
  }
  MH_STATUS st = MH_CreateHook(gBase + gRvaNext, reinterpret_cast<void*>(&hookMtNext), reinterpret_cast<void**>(&gOrigMtNext));
  if (st != MH_OK) { std::snprintf(why, whyLen, "MH_CreateHook %d", static_cast<int>(st)); return false; }
  st = MH_EnableHook(gBase + gRvaNext);
  if (st != MH_OK) { std::snprintf(why, whyLen, "MH_EnableHook %d", static_cast<int>(st)); return false; }
  std::snprintf(why, whyLen, "GlobalMT_Next RVA 0x%X", gRvaNext);
  return true;
}

DWORD WINAPI initThread(LPVOID) {
  const DWORD pid = GetCurrentProcessId();
  const bool shm = openControlBlock(pid);
  openLog(pid);
  char exe[MAX_PATH] = {};
  GetModuleFileNameA(nullptr, exe, sizeof(exe));
  logf("rr_mt (j746_rec) attach pid=%lu exe=%s shm=%d", static_cast<unsigned long>(pid), exe, shm ? 1 : 0);
  if (!shm) return 0;
  // phase17：身份门 = 构建 profile（PE 时间戳 + SizeOfImage）。未知构建：不装任何钩子（存档重定向也不装），报 IdentityFailed，
  // rr_launch.exe 因此结束挂起的进程（游戏不会在未隔离的情况下运行）。
  gProf = selectProfile();
  // J514: use only the existing Windows profile redirection; never access J460 game addresses.
  const bool passive = gTimeStamp == 1795651007u && gImageSize == 9781248u;
  if (!gProf && !passive) {
    char t[128];
    std::snprintf(t, sizeof(t), "INERT: unknown build ts=0x%08X size=%u; no hooks installed", gTimeStamp, gImageSize);
    logf("profile: none of %u known builds matches; %s", static_cast<unsigned>(rr_profile::count()), t);
    for (std::size_t i = 0; i < rr_profile::count(); ++i)
      logf("profile:   known %s ts=0x%08X size=%u", rr_profile::at(i)->id, rr_profile::at(i)->pe_timestamp,
           rr_profile::at(i)->size_of_image);
    setStatus(kStatusIdentityFailed, t);
    return 0;
  }
  if (!passive) { logProfile(gProf); cacheFeatureChecks(); }
  char why[160] = {};
  const bool mtOk = !passive && checkMtIdentity(why, sizeof(why));
  if (!mtOk) logf("MT exports disabled: %s", why);
  const DWORD n = GetEnvironmentVariableA("RR_MT_PROFILE", gProfile, MAX_PATH);
  if (!n || n >= MAX_PATH || GetFileAttributesA(gProfile) == INVALID_FILE_ATTRIBUTES) {
    setStatus(kStatusHookFailed, "ERROR:RR_MT_PROFILE missing or not a directory");
    return 0;
  }
  // phase8-mouse：RR_MT_AFFINITY=<掩码>（十进制或 0x 十六进制）时把整个进程限制在这些 CPU 上。注入器挂起启动、等控制块
  // Active 才恢复主线程，所以游戏自己的线程都在设置之后创建。实测（FINDINGS.md §H4）多核并行时引擎的 1000.x 环境特效偶发
  // 不确定（线程竞争），限制到 1 个核后同条件 16 次回放 0 次；回放默认用，录制会话不设。
  {
    char aff[32] = {};
    if (GetEnvironmentVariableA("RR_MT_AFFINITY", aff, sizeof(aff))) {
      const unsigned long long m = std::strtoull(aff, nullptr, 0);
      if (m) {
        const BOOL ok = SetProcessAffinityMask(GetCurrentProcess(), static_cast<DWORD_PTR>(m));
        DWORD_PTR pm = 0, sm = 0;
        GetProcessAffinityMask(GetCurrentProcess(), &pm, &sm);
        logf("affinity: RR_MT_AFFINITY=%s -> SetProcessAffinityMask %s (process mask now 0x%lX, system 0x%lX)", aff,
             ok ? "ok" : "FAILED", static_cast<unsigned long>(pm), static_cast<unsigned long>(sm));
      }
    }
  }
  MH_STATUS st = MH_Initialize();
  if (st != MH_OK) { setStatus(kStatusHookFailed, "ERROR:MH_Initialize"); return 0; }
  HMODULE userenv = LoadLibraryA("userenv.dll");
  void* target = userenv ? reinterpret_cast<void*>(GetProcAddress(userenv, "GetUserProfileDirectoryA")) : nullptr;
  if (!target) { setStatus(kStatusHookFailed, "ERROR:GetUserProfileDirectoryA not found"); return 0; }
  st = MH_CreateHook(target, reinterpret_cast<void*>(&hookGetProfile), reinterpret_cast<void**>(&gOrigGetProfile));
  if (st != MH_OK) { setStatus(kStatusHookFailed, "ERROR:profile hook create"); return 0; }
  st = MH_EnableHook(target);
  if (st != MH_OK) { setStatus(kStatusHookFailed, "ERROR:profile hook enable"); return 0; }
  if (passive) {
    // Fixed retail J514 process-wide MT stream. Its cursor is NOT adjacent
    // to its 624 words (unlike an item pool's ordinary MTRNG object).
    // No executable bytes are changed and no engine function is called.
    gRvaState = 0x8A0D20;
    gRvaCursor = 0x85D454;
    char mode[8]{};
    gJ514Replay = GetEnvironmentVariableA("IRR_J514_RESTORE", mode, sizeof(mode)) == 1 && mode[0] == '1';
    gJ514Checkpoint = true;
    gBlock->hooks_mask = kHookProfile;
    setStatus(kStatusActive, "OK J514 isolated profile; MT checkpoint observation");
    return 0;
  }
  std::uint32_t mask = kHookProfile;
  // phase4-turbo：可选加速（默认关）
  // phase6-watch：RR_MT_WATCH=1（观战速率旋钮）/ RR_MT_CAPTURE=1（实录导出）同样需要虚拟时钟钩子，也走 turbo 安装
  auto envOn = [](const char* k) { char v[8] = {}; return GetEnvironmentVariableA(k, v, sizeof(v)) && v[0] == '1'; };
  rr_turbo::Options topt;
  topt.watch = envOn("RR_MT_WATCH");
  topt.capture = envOn("RR_MT_CAPTURE");
  const bool turbo = envOn("RR_MT_TURBO") || topt.watch || topt.capture;
  bool gate = false;
  if (turbo) {
    if (!gProf->turbo.enabled) {
      setStatus(kStatusHookFailed, "ERROR:RR_MT_TURBO=1 but the build profile has no turbo entry");
      return 0;
    }
    gate = envOn("RR_MT_TURBO_GPU_GATE");
    topt.gpuGate = gate;
    char twhy[128] = {};
    if (!rr_turbo::install(gBase, gProf, gBlock, topt, &logf, twhy, sizeof(twhy))) {
      setStatus(kStatusHookFailed, twhy);
      return 0;
    }
    mask |= gBlock->hooks_mask;
  }
  // phase10：控制台命令钩子（录制会话 --allow-console 才设 RR_MT_CONSOLE=1）；装不上只记日志
  bool consoleOn = false;
  if (envOn("RR_MT_CONSOLE")) {
    char cwhy[128] = {};
    consoleOn = consoleInstall(cwhy, sizeof(cwhy));
    logf("console: %s (%s)", consoleOn ? "hook installed" : "OFF", cwhy);
  }
  // phase12：回放开局窗口强制暂停（RR_MT_FORCEPAUSE=1 才装；装不上只记日志，Lua 侧 RRMT_ForcePause 不返回值）
  bool fpOn = false;
  if (envOn("RR_MT_FORCEPAUSE")) {
    char fwhy[128] = {};
    fpOn = forcePauseInstall(fwhy, sizeof(fwhy));
    logf("forcepause: %s (%s)", fpOn ? "hook installed" : "OFF", fwhy);
  }
  // phase19 A1：RR_MT_START_SEED=<seed> 时菜单开出的自然局改成 custom seed 局（装不上只记日志）
  bool sngOn = false;
  {
    char v[4] = {};
    if (GetEnvironmentVariableA("RR_MT_START_SEED", v, sizeof(v))) {
      char swhy[200] = {};
      sngOn = seededStartInstall(swhy, sizeof(swhy));
      logf("seeded_start: %s (%s)", sngOn ? "hook installed" : "OFF", swhy);
    }
  }
  // phase19 A2：RR_MT_NOSTEAMSTATS=1 时 Steam 统计/成就写入变成空操作（装不上只记日志；Lua RRMT_SteamStats 报告 installed=0）
  bool statsOn = false;
  if (envOn("RR_MT_NOSTEAMSTATS")) {
    char swhy[220] = {};
    statsOn = steamStatsInstall(swhy, sizeof(swhy));
    logf("steamstats: %s (%s)", statsOn ? "hook installed" : "OFF", swhy);
  }
  // phase20（J460）：控制台状态读取（profile 有条目就可用，不挂钩子）；RR_MT_CONSOLECTL=1（回放进程）时允许开/关
  bool conCtlOn = false;
  if (gProf->console_ctl.enabled) {
    char cwhy[200] = {};
    const bool ok = conCtlCheck(cwhy, sizeof(cwhy));
    conCtlOn = ok && envOn("RR_MT_CONSOLECTL");
    if (conCtlOn) InterlockedExchange(&gConCtlArmed, 1);
    logf("consolectl: read %s, control %s (%s)", ok ? "available" : "OFF", conCtlOn ? "ARMED" : "off", cwhy);
  }
  // phase12：MT 取数 trace（诊断；RR_MT_TRACE=1 且身份门通过才装；装不上只记日志）
  bool traceOn = false;
  if (mtOk && envOn("RR_MT_TRACE")) {
    char twhy2[128] = {};
    traceOn = traceInstall(twhy2, sizeof(twhy2));
    logf("trace: %s (%s)", traceOn ? "hook installed" : "OFF", twhy2);
  }
  if (mtOk) {
    std::uint32_t cursor = 0;
    const std::uint32_t h = mtHash(&cursor);
    logf("profile=%s; MT at load: cursor=%u hash=0x%08X", gProfile, cursor, h);
    InterlockedExchange(&gMtReady, 1);
    mask |= kMtReady;
  } else {
    logf("profile=%s; MT not available", gProfile);
  }
  gBlock->hooks_mask = mask;
  char text[128];
  std::snprintf(text, sizeof(text), "OK j746_rec profile-redirect; MT exports %s%s%s%s%s%s%s%s%s%s; build=%s",
                mtOk ? "ready" : "OFF (identity)",
                turbo ? (gate ? "; TURBO virtual-clock + GPU gate" : "; TURBO virtual-clock") : "",
                topt.watch ? "; WATCH" : "", topt.capture ? "; CAPTURE" : "", consoleOn ? "; CONSOLE" : "",
                traceOn ? "; TRACE" : "", fpOn ? "; FORCEPAUSE" : "", sngOn ? "; SEEDSTART" : "", statsOn ? "; NOSTEAMSTATS" : "",
                conCtlOn ? "; CONSOLECTL" : "", gProf->id);
  setStatus(kStatusActive, text);
  return 0;
}

}  // namespace

// Lua: prev, hits = RRMT_ForcePause(on)   （phase12 回放；on = 1 打开 / 0 关闭；hits = 打开期间被强制返回 true 的次数累计；
// 没装钩子时不返回值）
extern "C" __declspec(dllexport) int RRMT_ForcePause(void* L) {
  if (!loadLua() || !gOrigIsPaused) return 0;
  const auto on = gLua.checkinteger(L, 1);
  if (on && onlineState() == 1) {
    logf("RRMT_ForcePause(1) refused: online session");
    return 0;
  }
  const LONG prev = InterlockedExchange(&gForcePause, on ? 1 : 0);
  logf("RRMT_ForcePause(%d) prev=%ld hits=%ld", on ? 1 : 0, prev, gForcePauseHits);
  gLua.pushinteger(L, prev);
  gLua.pushinteger(L, gForcePauseHits);
  return 2;
}

// phase20（J460）：Lua: state, count, done, before, armed, opens, closes, refused = RRMT_ConsoleCtl(op)
//   op 0 = 只读；1 = 打开（状态 0 时）；2 = 关闭（状态 > 1 时，调游戏自己的关闭函数）。state/count = 调用之后控制台的状态与
//   动画计数（Game+0x68D78 +0/+4）；done = 1 做了开/关；before = 调用之前的状态；armed = RR_MT_CONSOLECTL=1。
//   profile 没有 console_ctl 条目（J746）或字节检查没过、或还没有 Game 对象时不返回值。开/关只在 armed 且不在线时生效。
extern "C" __declspec(dllexport) int RRMT_ConsoleCtl(void* L) {
  if (!loadLua()) return 0;
  std::uint8_t* c = conCtlConsole();
  if (!c) return 0;
  const auto op = static_cast<int>(gLua.checkinteger(L, 1));
  std::int32_t before = *reinterpret_cast<std::int32_t*>(c), after = before;
  bool done = false;
  if (op == 1 || op == 2) {
    done = conCtlDo(op, &before, &after);
    logf("RRMT_ConsoleCtl(%d) %s state %d -> %d (opens=%ld closes=%ld refused=%ld)", op, done ? "done" : "REFUSED", before, after,
         gConCtlOpens, gConCtlCloses, gConCtlRefused);
  }
  gLua.pushinteger(L, *reinterpret_cast<std::int32_t*>(c));
  gLua.pushinteger(L, *reinterpret_cast<std::int32_t*>(c + 4));
  gLua.pushinteger(L, done ? 1 : 0);
  gLua.pushinteger(L, before);
  gLua.pushinteger(L, gConCtlArmed);
  gLua.pushinteger(L, gConCtlOpens);
  gLua.pushinteger(L, gConCtlCloses);
  gLua.pushinteger(L, gConCtlRefused);
  return 8;
}

// Lua: s, other, other_last_rva, lost, total = RRMT_Trace()   （phase12 诊断；没装 trace 钩子时不返回值）
// s = 上一次调用以来主线程每次取数的调用者 RVA（十六进制，空格分隔；"ret0<ret1" = 再上一层调用者，启发式扫栈得到）；
// 第一次调用把调用线程定为主线程
extern "C" __declspec(dllexport) int RRMT_Trace(void* L) {
  if (!loadLua() || !gOrigMtNext) return 0;
  if (!gTraceTid) gTraceTid = GetCurrentThreadId();
  const LONG n = InterlockedExchange(&gTraceN, 0);
  static char buf[kTraceCap * 18 + 16];
  int p = 0;
  for (LONG i = 0; i < n && i < kTraceCap; ++i) {
    if (gTrace1[i]) p += std::snprintf(buf + p, sizeof(buf) - p, "%s%x<%x", i ? " " : "", gTrace[i], gTrace1[i]);
    else p += std::snprintf(buf + p, sizeof(buf) - p, "%s%x", i ? " " : "", gTrace[i]);
  }
  buf[p] = 0;
  gLua.pushlstring(L, buf, static_cast<std::size_t>(p));
  gLua.pushinteger(L, gTraceOther);
  gLua.pushinteger(L, gTraceOtherLast);
  gLua.pushinteger(L, InterlockedExchange(&gTraceLost, 0));
  gLua.pushinteger(L, gTraceTotal);
  return 5;
}

// Lua: cursor, hash = RRMT_Seed(seed)        （身份门没过：不返回值）
extern "C" __declspec(dllexport) int RRMT_Seed(void* L) {
  if (!loadLua() || !gMtReady) return 0;
  const auto seed = static_cast<std::uint32_t>(gLua.checkinteger(L, 1));
  // phase17：在线局里绝不改全局 MT（对端靠同一个 MT 状态锁步；改了会造成 desync）
  if (onlineState() == 1) {
    logf("RRMT_Seed(%u) refused: online session", seed);
    return 0;
  }
  reinterpret_cast<void(__fastcall*)(std::uint32_t)>(gBase + gRvaSeed)(seed);
  const LONG k = InterlockedIncrement(&gSeedCalls);
  std::uint32_t cursor = 0;
  const std::uint32_t h = mtHash(&cursor);
  logf("RRMT_Seed(%u) #%ld -> cursor=%u hash=0x%08X", seed, k, cursor, h);
  gLua.pushinteger(L, cursor);
  gLua.pushinteger(L, h);
  return 2;
}

// 稳定读：把 624 个状态字 + cursor 拷两份，两份相同才算数（最多 8 次）。MT_PROBE §5.3 与第三阶段 eB3L 见过
// "单帧 MT 哈希读数异常"（cursor 相同、hash 不同、下一帧恢复、游戏状态无差异），怀疑读的同时有别的线程短暂改写；
// 两份不同时把不同的字（前 8 个）记进 DLL 日志，供诊断。返回读的次数（1 = 第一次就稳定）。
volatile LONG gUnstableReads = 0;
std::uint32_t gSnapA[625];
std::uint32_t gSnapB[625];

int stableSnapshot(std::uint32_t* out) {
  const auto* st = reinterpret_cast<const volatile std::uint32_t*>(gBase + gRvaState);
  const auto* cur = reinterpret_cast<const volatile std::uint32_t*>(gBase + gRvaCursor);
  std::uint32_t* a = gSnapA;
  std::uint32_t* b = gSnapB;
  for (int i = 0; i < 624; ++i) a[i] = st[i];
  a[624] = *cur;
  int reads = 1;
  for (; reads < 8; ++reads) {
    for (int i = 0; i < 624; ++i) b[i] = st[i];
    b[624] = *cur;
    if (std::memcmp(a, b, sizeof(gSnapA)) == 0) break;
    const LONG k = InterlockedIncrement(&gUnstableReads);
    if (k <= 50) {
      char buf[512];
      int n = std::snprintf(buf, sizeof(buf), "unstable MT read #%ld (attempt %d, thread %lu): ", k, reads,
                            static_cast<unsigned long>(GetCurrentThreadId()));
      int shown = 0;
      for (int i = 0; i < 625 && shown < 8 && n < static_cast<int>(sizeof(buf)) - 40; ++i) {
        if (a[i] != b[i]) {
          n += std::snprintf(buf + n, sizeof(buf) - n, "[%d] %08X->%08X ", i, a[i], b[i]);
          ++shown;
        }
      }
      logf("%s", buf);
    }
    std::uint32_t* t = a;
    a = b;
    b = t;
  }
  std::memcpy(out, a, sizeof(gSnapA));
  return reads;
}

std::uint32_t hashWords(const std::uint32_t* w) {
  std::uint32_t h = 2166136261u;
  for (int k = 0; k < 625; ++k)
    for (int i = 0; i < 4; ++i) { h ^= (w[k] >> (8 * i)) & 0xFF; h *= 16777619u; }
  return h;
}

// Lua: cursor, hash, reads = RRMT_State()   （只读，不推进 MT；hash 与 mtHash 相同口径；身份门没过：不返回值）

// These two fixed-format operations cannot choose an address or launch/attach
// to a process. Only the matched J514 companion can use them. Reading is passive.
extern "C" __declspec(dllexport) int RRMT_J514Checkpoint(void* L) {
  if (!gJ514Checkpoint || !loadLua()) return 0;
  std::uint32_t state[625];
  if (stableSnapshot(state) >= 8 || state[624] > 624) return 0;
  char hex[5000];
  for (int i=0; i<625; ++i) for (int j=0; j<8; ++j)
    hex[i*8+j]="0123456789abcdef"[(state[i] >> (28-4*j)) & 15];
  gLua.pushlstring(L, hex, sizeof(hex));
  return 1;
}
extern "C" __declspec(dllexport) int RRMT_J514RestoreCheckpoint(void* L) {
  if (!gJ514Checkpoint || !gJ514Replay || gJ514Restores >= 2 || !loadLua()) return 0;
  size_t n=0;
  const char* hex=gLua.checklstring(L,1,&n);
  if (!hex || n!=5000) return 0;
  std::uint32_t state[625]{}, any=0;
  for (int i=0;i<625;++i) {
    for (int j=0;j<8;++j) {
      char c=hex[i*8+j];
      unsigned digit;
      if (c>='0' && c<='9') digit=c-'0';
      else if (c>='a' && c<='f') digit=c-'a'+10;
      else return 0;
      state[i]=state[i]*16u+digit;
    }
    if (i<624) any|=state[i];
  }
  if (!any || state[624]>624) return 0;
  std::memcpy(gBase+gRvaState,state,624*sizeof(state[0]));
  std::memcpy(gBase+gRvaCursor,&state[624],sizeof(state[0]));
  ++gJ514Restores;
  // Read back from the engine, not the argument.
  return RRMT_J514Checkpoint(L);
}
extern "C" __declspec(dllexport) int RRMT_State(void* L) {
  if (!loadLua() || (!gMtReady && !gJ514Checkpoint)) return 0;
  static std::uint32_t words[625];
  const int reads = stableSnapshot(words);
  gLua.pushinteger(L, words[624]);
  gLua.pushinteger(L, hashWords(words));
  gLua.pushinteger(L, reads);
  return 3;
}

// ---- phase11-human3：自定义种子局标记。`seed` 命令开出的局 Seeds::_isCustomRun = 1（自然局为 0）；引擎在这种局里不刷
// 捐款机（6.8）等，回放自然局的录制时从商店起分歧。Lua 没有能清掉它的方法（ClearStartSeed 只把种子清 0），所以这里直接写：
// Seeds 布局（REPENTOGON libzhl Seeds.zhl；AB+ Seeds::IsCustomRun 同为 `return *(bool*)this`）：+0 bool _isCustomRun，
// +4 uint32 _gameStartSeed。Seeds* 从 Lua 的 Seeds 用户数据里取（LuaBridge 式块：[vtable][Seeds*] 或 [Seeds*]），
// 身份门：候选指针所指内存可读、+4 处等于 Lua 传入的 GetStartSeed()、+0 处是 0/1，才写。
// Lua: ok, old, how = RRMT_SetCustomRun(seeds_userdata, start_seed, value)   （ok = 1 写了；0 = 没通过门，how 说明）
namespace {
bool readable(const void* p, std::size_t n) {
  MEMORY_BASIC_INFORMATION mbi;
  if (!p || VirtualQuery(p, &mbi, sizeof(mbi)) != sizeof(mbi)) return false;
  if (mbi.State != MEM_COMMIT || (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) return false;
  const DWORD rw = PAGE_READWRITE | PAGE_EXECUTE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_WRITECOPY;
  if (!(mbi.Protect & rw)) return false;
  const auto end = reinterpret_cast<std::uintptr_t>(mbi.BaseAddress) + mbi.RegionSize;
  return reinterpret_cast<std::uintptr_t>(p) + n <= end;
}
}  // namespace

extern "C" __declspec(dllexport) int RRMT_SetCustomRun(void* L) {
  if (!loadLua()) return 0;
  static void*(__cdecl* touserdata)(void*, int) = nullptr;
  if (!touserdata) {
    HMODULE api = GetModuleHandleA("Lua5.3.3r.dll");
    if (api) touserdata = reinterpret_cast<void*(__cdecl*)(void*, int)>(GetProcAddress(api, "lua_touserdata"));
  }
  auto fail = [&](const char* how) {
    logf("RRMT_SetCustomRun: %s", how);
    gLua.pushinteger(L, 0);
    gLua.pushinteger(L, -1);
    gLua.pushlstring(L, how, std::strlen(how));
    return 3;
  };
  if (!touserdata) return fail("no lua_touserdata");
  // Only the isolated J514 replay can restore a recorded natural start, once
  // between its two checkpoints. Never touch progress or the recording process.
  static bool restoredNatural = false;
  const bool natural = gJ514Checkpoint && gJ514Replay && gJ514Restores == 1 && !restoredNatural;
  if (!natural && (!gProf || !gProf->seeds.enabled)) return fail("no Seeds layout in build profile");
  if (onlineState() == 1) return fail("refused: online session");
  const auto layout = natural ? rr_profile::SeedsLayout{0, 4} : gProf->seeds_layout;
  const auto offCustom = layout.custom_off, offStart = layout.start_off;
  const auto seed = static_cast<std::uint32_t>(gLua.checkinteger(L, 2));
  const auto value = static_cast<std::uint8_t>(gLua.checkinteger(L, 3) != 0 ? 1 : 0);
  if (natural && (!seed || value)) return fail("not a natural start");
  auto* ud = static_cast<std::uint8_t*>(touserdata(L, 1));
  if (!ud || !readable(ud, 8)) return fail("userdata not readable");
  for (int off = 0; off <= 4; off += 4) {
    auto* p = *reinterpret_cast<std::uint8_t**>(ud + off);
    if (!readable(p, 8)) continue;
    const std::uint32_t s = *reinterpret_cast<std::uint32_t*>(p + offStart);
    const std::uint8_t old = p[offCustom];
    if (s != seed || old > 1 || (natural && old != 1)) continue;
    p[offCustom] = value;
    if (natural) restoredNatural = true;
    logf("RRMT_SetCustomRun: Seeds*=%p (userdata+%d) start_seed=%u custom %u -> %u", static_cast<void*>(p), off, s, old, value);
    gLua.pushinteger(L, 1);
    gLua.pushinteger(L, old);
    char how[32];
    std::snprintf(how, sizeof(how), "userdata+%d", off);
    gLua.pushlstring(L, how, std::strlen(how));
    return 3;
  }
  return fail("identity gate failed (start seed not found at Seeds+4)");
}

// Lua: n = RRMT_UnstableReads()   （进程启动以来两份拷贝不一致的次数）
extern "C" __declspec(dllexport) int RRMT_UnstableReads(void* L) {
  if (!loadLua()) return 0;
  gLua.pushinteger(L, gUnstableReads);
  return 1;
}

// Lua: ready, profile_calls, seed_calls, pe_timestamp, size_of_image = RRMT_Info()
extern "C" __declspec(dllexport) int RRMT_Info(void* L) {
  if (!loadLua()) return 0;
  gLua.pushinteger(L, gMtReady ? 1 : 0);
  gLua.pushinteger(L, gProfileCalls);
  gLua.pushinteger(L, gSeedCalls);
  gLua.pushinteger(L, gTimeStamp);
  gLua.pushinteger(L, gImageSize);
  return 5;
}

// phase17：Lua: build_id, online, features = RRMT_Build()
//   build_id = "j746" / "j460" / "unknown"；online = -1（不检测）/ 0 / 1（在线局）；
//   features = 位掩码：1 MT、2 控制台、4 强制暂停、8 turbo、16 GPU 门控、32 鼠标、64 在线检测、128 Seeds、256 seed 局直接开局、
//              512 Steam 统计代理（profile 启用且字节检查通过；是否真的装上看 RRMT_SteamStats）、1024 控制台状态（phase20）
extern "C" __declspec(dllexport) int RRMT_Build(void* L) {
  if (!loadLua()) return 0;
  const char* id = gProf ? gProf->id : "unknown";
  gLua.pushlstring(L, id, std::strlen(id));
  gLua.pushinteger(L, onlineState());
  gLua.pushinteger(L, static_cast<long long>(gFeatureMask));
  return 3;
}

// phase19：Lua: installed, ctx_calls, suppressed, last, per_slot, start_seed_armed, start_calls, start_converted = RRMT_SteamStats()
//   installed = RR_MT_NOSTEAMSTATS 代理是否装上；ctx_calls = 游戏取 ISteamUserStats 的次数；suppressed = 被吞掉的写调用总数；
//   last = 最近一次被吞掉的调用（"SetAchievement(名字)"）；per_slot = "槽名=次数 ..."；后三个是 A1 的 RR_MT_START_SEED 统计
extern "C" __declspec(dllexport) int RRMT_SteamStats(void* L) {
  if (!loadLua()) return 0;
  gLua.pushinteger(L, gStatsOn);
  gLua.pushinteger(L, gStatsCtxCalls);
  gLua.pushinteger(L, gStatsSuppressed);
  gLua.pushlstring(L, gStatsLast, std::strlen(gStatsLast));
  char buf[512];
  int p = 0;
  buf[0] = 0;
  for (int i = 0; i < kStatsSlots && p < 480; ++i)
    if (gStatsSlotCount[i]) p += std::snprintf(buf + p, sizeof(buf) - p, "%s%s=%ld", p ? " " : "", statsSlotName(i), gStatsSlotCount[i]);
  gLua.pushlstring(L, buf, static_cast<std::size_t>(p));
  gLua.pushinteger(L, gOrigSng ? static_cast<long long>(gArmSeed) : 0);
  gLua.pushinteger(L, gSngCalls);
  gLua.pushinteger(L, gSngConverted);
  return 8;
}

// phase19：Lua: ok, result, suppressed_before, suppressed_after, via_proxy = RRMT_SteamStatsProbe()
// 实机自检，即使代理没装上也不可能解锁任何东西：走游戏自己的路径（EXE 导入表槽 -> ContextInit(&上下文) -> vtbl+0x18）调
// SetAchievement("RR_PROBE_NOT_AN_ACHIEVEMENT")——Steam 里不存在的成就名，真实接口只会返回 false。代理装上时被吞掉（计数 +1）。
// Steam 没初始化（接口指针为空）时 ok = 0。
extern "C" __declspec(dllexport) int RRMT_SteamStatsProbe(void* L) {
  if (!loadLua() || !gProf || !gProf->steam_stats.enabled) return 0;
  auto fn = *reinterpret_cast<CtxInitFn*>(gBase + gProf->steam_stats_addrs.ctx_init_iat);
  void* r = fn(gBase + gProf->steam_stats_addrs.userstats_ctx);
  void* iface = r ? *static_cast<void**>(r) : nullptr;
  if (!iface) {
    gLua.pushinteger(L, 0);
    return 1;
  }
  const LONG before = gStatsSuppressed;
  using SetAchFn = bool(__fastcall*)(void*, void*, const char*);
  const bool res = reinterpret_cast<SetAchFn>((*static_cast<void***>(iface))[0x18 / 4])(iface, nullptr, "RR_PROBE_NOT_AN_ACHIEVEMENT");
  const LONG after = gStatsSuppressed;
  logf("steamstats: probe SetAchievement(RR_PROBE_NOT_AN_ACHIEVEMENT) -> %d, suppressed %ld -> %ld, via proxy %d", res ? 1 : 0, before,
       after, iface == &gProxyObj ? 1 : 0);
  gLua.pushinteger(L, 1);
  gLua.pushinteger(L, res ? 1 : 0);
  gLua.pushinteger(L, before);
  gLua.pushinteger(L, after);
  gLua.pushinteger(L, iface == &gProxyObj ? 1 : 0);
  return 5;
}

// ---- phase8-mouse：回放时把录制的鼠标还原给引擎（只有环境变量 RR_MT_MOUSE=1 且 J746 身份门通过才可用）
// 静态分析（experiments/run-recorder/phase8-mouse/FINDINGS.md §H1c）：J746 不用 GetCursorPos 取光标位置（两处 GetCursorPos
// 只在显示/隐藏光标的辅助函数里），位置只来自窗口消息 WM_MOUSEMOVE → 静态链接的 GLFW 把它写进主窗口结构的
// virtualCursorPosX/Y（double，+0x48/+0x50；全局指针 [base+0x7A15D8]）。读它的只有 3 处：Lua Input.GetMousePosition
// （RVA 0x4014C0）、Manager::Update 末尾的"光标闲置计数"（RVA 0x499D6E：本次位置与上次 float 不同 → Manager+0x1EA978 = 300，
// 否则 -1；>0 时 Manager::Render 画游戏内光标）、菜单的鼠标点击处理（RVA 0x583E83）。按键在 +0x5C 起的 char[8]。
// 回放进程窗口不在前台、也没人动鼠标，所以这里直接写这几个字段（不经过消息），并在第一次调用时子类化窗口过程，丢掉
// 真实的鼠标消息（WM_MOUSEMOVE/按键/滚轮/WM_MOUSELEAVE），免得有人把鼠标划过回放窗口改变结果。
// phase17：J746 的值（主窗口指针 0x7A15D8、virtualCursorPos +0x48/+0x50、按键 +0x5C、HWND +0x218、Manager 0x7C768C、
// 上次光标位置 +0x1EA970/+0x1EA974（float）、光标闲置倒计时 +0x1EA978）在 profile 里；J460 的 profile 关闭鼠标（GLFW 3.4）
rr_profile::MouseAddrs gM{};

volatile LONG gMouseReady = 0;   // 0 = 未检查，1 = 可用，-1 = 不可用
WNDPROC gMouseOrigProc = nullptr;
HWND gMouseHwnd = nullptr;
volatile LONG gMouseDropped = 0;
volatile LONG gMouseSets = 0;

bool mouseCheck() {
  if (gMouseReady) return gMouseReady > 0;
  char v[8] = {};
  bool ok = GetEnvironmentVariableA("RR_MT_MOUSE", v, sizeof(v)) && v[0] == '1';
  const char* why = ok ? "" : "RR_MT_MOUSE!=1";
  if (ok && !gProf) { ok = false; why = "EXE is not a known build"; }
  static char swhy[200];
  if (ok) {
    // J746：0x4014C6 / 0x499D6E `mov eax, [主窗口]`、0x4014F4 `movsd xmm1, [eax+0x48]`、0x499DD1 `mov dword [edi+0x1EA978], imm32`
    // phase19：profile 默认关的鼠标（J460）可用 RR_MT_MOUSE_EXPERIMENTAL=1 打开做实机测试（字节检查照样要过）
    char ex[8] = {};
    const bool experimental = !gProf->mouse.enabled && GetEnvironmentVariableA("RR_MT_MOUSE_EXPERIMENTAL", ex, sizeof(ex)) && ex[0] == '1';
    const bool sigs = experimental ? rr_profile::checkSigsOnly(gBase, gProf->mouse, swhy, sizeof(swhy))
                                   : rr_profile::checkFeature(gBase, gProf->mouse, swhy, sizeof(swhy));
    if (!sigs) {
      ok = false;
      why = (gProf->mouse.enabled || experimental) ? "mouse code signature mismatch" : swhy;
    } else {
      gM = gProf->mouse_addrs;
      if (experimental) why = "EXPERIMENTAL (RR_MT_MOUSE_EXPERIMENTAL=1; profile default is off)";
    }
  }
  logf("mouse: %s %s", ok ? "ready" : "OFF", why);
  InterlockedExchange(&gMouseReady, ok ? 1 : -1);
  return ok;
}

std::uint8_t* glfwWindow() { return *reinterpret_cast<std::uint8_t**>(gBase + gM.glfw_window_ptr); }
std::uint8_t* manager() { return *reinterpret_cast<std::uint8_t**>(gBase + gM.manager_ptr); }

LRESULT CALLBACK mouseWndProc(HWND h, UINT m, WPARAM w, LPARAM l) {
  if ((m >= WM_MOUSEFIRST && m <= WM_MOUSELAST) || m == WM_MOUSELEAVE) {
    const LONG k = InterlockedIncrement(&gMouseDropped);
    if (k <= 3 || (k % 1000) == 0) logf("mouse: dropped real mouse message 0x%04X (#%ld)", m, k);
    return 0;
  }
  return CallWindowProcW(gMouseOrigProc, h, m, w, l);
}

// phase19：hwnd 偏移为 0（J460 GLFW 3.4，没定位窗口结构里的 HWND）时按进程枚举 GLFW 顶层窗口
BOOL CALLBACK mouseFindWindow(HWND h, LPARAM out) {
  DWORD pid = 0;
  GetWindowThreadProcessId(h, &pid);
  char cls[32] = {};
  GetClassNameA(h, cls, sizeof(cls));
  if (pid == GetCurrentProcessId() && std::strncmp(cls, "GLFW", 4) == 0) {
    *reinterpret_cast<HWND*>(out) = h;
    return FALSE;
  }
  return TRUE;
}

void mouseSubclass(std::uint8_t* win) {
  if (gMouseHwnd) return;
  HWND hw = nullptr;
  if (gM.hwnd) hw = *reinterpret_cast<HWND*>(win + gM.hwnd);
  else EnumWindows(&mouseFindWindow, reinterpret_cast<LPARAM>(&hw));
  if (!hw || !IsWindow(hw)) return;
  gMouseHwnd = hw;
  gMouseOrigProc = reinterpret_cast<WNDPROC>(SetWindowLongW(hw, GWL_WNDPROC, reinterpret_cast<LONG>(&mouseWndProc)));
  logf("mouse: window %p subclassed (orig wndproc %p); real mouse messages are dropped from now on",
       reinterpret_cast<void*>(hw), reinterpret_cast<void*>(gMouseOrigProc));
}

// phase19（J460，GLFW 3.4）：引擎（Lua GetMousePosition、Manager 光标闲置计数、菜单）经 _glfw.platform.getCursorPos 函数指针读
// 操作系统光标。第一次 RRMT_SetMouse 时把这个指针换成 mouseGetCursorPos：之后一律返回回放设置的位置（不再读操作系统光标）。
using GetCursorFn = void(__cdecl*)(void*, double*, double*);
GetCursorFn gOrigGetCursor = nullptr;
double gMouseX = 0.0, gMouseY = 0.0;
volatile LONG gMouseCursorReads = 0;

void __cdecl mouseGetCursorPos(void*, double* x, double* y) {
  InterlockedIncrement(&gMouseCursorReads);
  if (x) *x = gMouseX;
  if (y) *y = gMouseY;
}

bool mouseInstallCursorFn() {
  if (gOrigGetCursor || !gM.cursor_fn) return gOrigGetCursor != nullptr;
  auto* slot = reinterpret_cast<GetCursorFn*>(gBase + gM.cursor_fn);
  if (!*slot) return false;  // GLFW 还没初始化平台层
  DWORD oldp = 0;
  if (!VirtualProtect(slot, sizeof(*slot), PAGE_READWRITE, &oldp)) return false;
  gOrigGetCursor = *slot;
  *slot = &mouseGetCursorPos;
  DWORD ignored = 0;
  VirtualProtect(slot, sizeof(*slot), oldp, &ignored);
  logf("mouse: _glfw.platform.getCursorPos [RVA 0x%X] %p -> override; OS cursor no longer read", gM.cursor_fn,
       reinterpret_cast<void*>(gOrigGetCursor));
  return true;
}

// Retail J514 polls the client cursor even for keyboard runs. Supply only
// this isolated replay window's game thread with recorded client coordinates.
// Never reposition the Windows pointer or synthesize clicks.
static BOOL(WINAPI* realCursor)(LPPOINT) = nullptr;
static DWORD replayThread = 0;
static BOOL WINAPI replayCursor(LPPOINT point) {
  if (GetCurrentThreadId() != replayThread) return realCursor(point);
  *point = {static_cast<LONG>(gMouseX), static_cast<LONG>(gMouseY)};
  return ClientToScreen(gMouseHwnd, point);
}

// Lua: ok = RRMT_SetMouse(x, y, buttons, mode)
//   x, y    = 录制 ms 流的"屏幕坐标"（= Input.GetMousePosition(false) = GLFW virtualCursorPos），写进 +0x48/+0x50（double）
//   buttons = 左 1 右 2 中 4（GLFW mouseButtons[0..2] = 1/0）
//   mode    = 0：只改光标（下一次 Manager::Update 看到位置变了，光标闲置计数照常重置为 300，与真人移动鼠标相同）
//             1：同时把 Manager 的"上次光标位置"改成同一值（这次改动不重置闲置计数）
//             2：同 1，并把闲置计数清 0（光标隐藏）——回放开局设初始位置用
// 不可用（RR_MT_MOUSE!=1、身份门不过、窗口还没建）时不返回值。
extern "C" __declspec(dllexport) int RRMT_SetMouse(void* L) {
  if (gJ514Replay && gJ514Restores == 2 && loadLua()) {
    const auto x = gLua.checknumber(L, 1), y = gLua.checknumber(L, 2);
    if (!(x >= -32768 && x <= 32767 && y >= -32768 && y <= 32767) || gLua.checkinteger(L, 3)) return 0;
    gMouseX = x;
    gMouseY = y;
    if (!replayThread) {
      EnumWindows(&mouseFindWindow, reinterpret_cast<LPARAM>(&gMouseHwnd));
      if (!gMouseHwnd || GetWindowThreadProcessId(gMouseHwnd, nullptr) != GetCurrentThreadId()) return 0;
      if (MH_CreateHookApi(L"user32", "GetCursorPos", reinterpret_cast<void*>(&replayCursor),
                           reinterpret_cast<void**>(&realCursor)) != MH_OK) return 0;
      if (MH_EnableHook(reinterpret_cast<void*>(&GetCursorPos)) != MH_OK) return 0;
      replayThread = GetCurrentThreadId();
    }
    gLua.pushinteger(L, 1);
    return 1;
  }
  if (!loadLua() || !mouseCheck()) return 0;
  std::uint8_t* win = glfwWindow();
  if (!win) return 0;
  const double x = gLua.checknumber(L, 1);
  const double y = gLua.checknumber(L, 2);
  const auto buttons = static_cast<std::uint32_t>(gLua.checkinteger(L, 3));
  const int mode = static_cast<int>(gLua.checkinteger(L, 4));
  if (onlineState() == 1) return 0;
  mouseSubclass(win);
  if (gM.cursor_fn) {
    gMouseX = x;
    gMouseY = y;
    if (!mouseInstallCursorFn()) return 0;
  } else {
    *reinterpret_cast<double*>(win + gM.cursor_x) = x;
    *reinterpret_cast<double*>(win + gM.cursor_y) = y;
  }
  for (int b = 0; b < 3; ++b) {
    auto* s = reinterpret_cast<char*>(win + gM.buttons + b);
    const char want = (buttons >> b) & 1;
    if (want == 0 || *s != 3) *s = want;  // 3 = GLFW 的 sticky 按下（已按下时保持）
  }
  if (mode >= 1) {
    std::uint8_t* mgr = manager();
    if (mgr) {
      *reinterpret_cast<float*>(mgr + gM.mgr_last_x) = static_cast<float>(x);
      *reinterpret_cast<float*>(mgr + gM.mgr_last_y) = static_cast<float>(y);
      if (mode == 2) *reinterpret_cast<std::int32_t*>(mgr + gM.mgr_idle) = 0;
    }
  }
  const LONG k = InterlockedIncrement(&gMouseSets);
  if (k <= 3) logf("mouse: set #%ld x=%.2f y=%.2f buttons=%u mode=%d", k, x, y, buttons, mode);
  gLua.pushinteger(L, 1);
  return 1;
}

// Lua: x, y, buttons, idle, last_x, last_y, dropped, sets = RRMT_GetMouse()   （诊断/单元测试；不可用时不返回值）
extern "C" __declspec(dllexport) int RRMT_GetMouse(void* L) {
  if (gJ514Replay && gJ514Restores == 2 && loadLua()) {
    gLua.pushnumber(L, gMouseX);
    gLua.pushnumber(L, gMouseY);
    return 2;
  }
  if (!loadLua() || !mouseCheck()) return 0;
  std::uint8_t* win = glfwWindow();
  if (!win) return 0;
  if (gM.cursor_fn) {
    double x = gMouseX, y = gMouseY;
    if (!gOrigGetCursor) {  // 还没接管：读操作系统光标（与引擎相同的函数）
      auto fn = *reinterpret_cast<GetCursorFn*>(gBase + gM.cursor_fn);
      if (fn) fn(win, &x, &y);
    }
    gLua.pushnumber(L, x);
    gLua.pushnumber(L, y);
  } else {
    gLua.pushnumber(L, *reinterpret_cast<double*>(win + gM.cursor_x));
    gLua.pushnumber(L, *reinterpret_cast<double*>(win + gM.cursor_y));
  }
  std::uint32_t b = 0;
  for (int i = 0; i < 3; ++i) b |= (win[gM.buttons + i] ? 1u : 0u) << i;
  gLua.pushinteger(L, b);
  std::uint8_t* mgr = manager();
  gLua.pushinteger(L, mgr ? *reinterpret_cast<std::int32_t*>(mgr + gM.mgr_idle) : -999);
  gLua.pushnumber(L, mgr ? *reinterpret_cast<float*>(mgr + gM.mgr_last_x) : 0.0);
  gLua.pushnumber(L, mgr ? *reinterpret_cast<float*>(mgr + gM.mgr_last_y) : 0.0);
  gLua.pushinteger(L, gMouseDropped);
  gLua.pushinteger(L, gMouseSets);
  return 8;
}

// ---- phase10：控制台命令
// Lua: line, k, pending = RRMT_ConsoleTake()   取走最早一条玩家在控制台提交的输入行（k = 第几条，pending = 取走后还剩几条）；
// 没有排队的（或钩子没装）不返回值
extern "C" __declspec(dllexport) int RRMT_ConsoleTake(void* L) {
  if (!loadLua() || !gConsoleOn) return 0;
  EnterCriticalSection(&gConsoleLock);
  if (gConsoleQueue.empty()) { LeaveCriticalSection(&gConsoleLock); return 0; }
  const std::string line = gConsoleQueue.front();
  gConsoleQueue.pop_front();
  const long long left = static_cast<long long>(gConsoleQueue.size());
  LeaveCriticalSection(&gConsoleLock);
  gLua.pushlstring(L, line.data(), line.size());
  gLua.pushinteger(L, gConsoleSubmits - left);
  gLua.pushinteger(L, left);
  return 3;
}

// Lua: on, submits, dropped = RRMT_ConsoleInfo()
extern "C" __declspec(dllexport) int RRMT_ConsoleInfo(void* L) {
  if (!loadLua()) return 0;
  gLua.pushinteger(L, gConsoleOn ? 1 : 0);
  gLua.pushinteger(L, gConsoleSubmits);
  gLua.pushinteger(L, gConsoleDropped);
  return 3;
}

// ---- phase8-mouse 诊断：主线程浮点环境。Lua: mxcsr, x87cw = RRMT_Fpu(set_mxcsr, set_x87cw)（参数 -1 = 不改）
// 只给实验用（假设检验"录制进程的 MXCSR / x87 控制字与回放进程不同"），录制/回放流程不调用。
extern "C" __declspec(dllexport) int RRMT_Fpu(void* L) {
  if (!loadLua()) return 0;
  const long long setMx = gLua.checkinteger(L, 1);
  const long long setCw = gLua.checkinteger(L, 2);
  unsigned int mx = 0;
  unsigned short cw = 0;
  __asm__ __volatile__("stmxcsr %0" : "=m"(mx));
  __asm__ __volatile__("fnstcw %0" : "=m"(cw));
  if (setMx >= 0) {
    unsigned int v = static_cast<unsigned int>(setMx);
    __asm__ __volatile__("ldmxcsr %0" : : "m"(v));
  }
  if (setCw >= 0) {
    unsigned short v = static_cast<unsigned short>(setCw);
    __asm__ __volatile__("fldcw %0" : : "m"(v));
  }
  logf("fpu: mxcsr=0x%08X x87cw=0x%04X set_mxcsr=%lld set_cw=%lld", mx, cw, setMx, setCw);
  gLua.pushinteger(L, mx);
  gLua.pushinteger(L, cw);
  return 2;
}

// ---- phase6-watch：观战 / 实录导出（没装 watch/capture 钩子时 RRW_Info 第一个返回值为 0，其余函数无副作用）
// Lua: RRW_Set(rate, present_min_ms)   rate 1 = 原速，0 = 挂起（整次跳过 Manager::Update），<0 = 不限速
extern "C" __declspec(dllexport) int RRW_Set(void* L) {
  if (!loadLua()) return 0;
  rr_turbo::watchSet(gLua.checknumber(L, 1), gLua.checknumber(L, 2));
  return 0;
}

// Lua: available, skipped_this, iterations, skipped, presents, presents_skipped, wall_ms, rate, cap_frames, cap_dups,
//      cap_w, cap_h, cap_active, draw_this = RRW_Info()
extern "C" __declspec(dllexport) int RRW_Info(void* L) {
  if (!loadLua()) return 0;
  const rr_turbo::WatchInfo w = rr_turbo::watchInfo();
  gLua.pushinteger(L, w.available);
  gLua.pushinteger(L, w.skippedThis);
  gLua.pushinteger(L, static_cast<long long>(w.iterations));
  gLua.pushinteger(L, static_cast<long long>(w.skipped));
  gLua.pushinteger(L, static_cast<long long>(w.presents));
  gLua.pushinteger(L, static_cast<long long>(w.presentsSkipped));
  gLua.pushnumber(L, w.wallMs);
  gLua.pushnumber(L, w.rate);
  gLua.pushinteger(L, static_cast<long long>(w.capFrames));
  gLua.pushinteger(L, static_cast<long long>(w.capDups));
  gLua.pushinteger(L, w.capWidth);
  gLua.pushinteger(L, w.capHeight);
  gLua.pushinteger(L, w.capActive);
  gLua.pushinteger(L, w.drawThis);
  return 14;
}

// Lua: RRW_Mark(n)   每个 MC_POST_UPDATE（n = 本局刚完成的逻辑帧号）；导出模式下写出第 n-1 帧
extern "C" __declspec(dllexport) int RRW_Mark(void* L) {
  if (!loadLua()) return 0;
  rr_turbo::watchMark(gLua.checkinteger(L, 1));
  return 0;
}

// Lua: RRW_CapFinal(n)   最后一帧（帧上限）的 MC_POST_UPDATE 里调
extern "C" __declspec(dllexport) int RRW_CapFinal(void* L) {
  if (!loadLua()) return 0;
  rr_turbo::captureFinal(gLua.checkinteger(L, 1));
  return 0;
}

// Lua: frames = RRW_CapClose()
extern "C" __declspec(dllexport) int RRW_CapClose(void* L) {
  if (!loadLua()) return 0;
  gLua.pushinteger(L, rr_turbo::captureClose());
  return 1;
}

// Lua: edges = RRW_Keys()   自上次调用以来按下的键（字符串，每字节一个 VK 码）
extern "C" __declspec(dllexport) int RRW_Keys(void* L) {
  if (!loadLua()) return 0;
  const std::string k = rr_turbo::watchKeys();
  gLua.pushlstring(L, k.data(), k.size());
  return 1;
}

// Lua: held = RRW_Held(vk)   0/1
extern "C" __declspec(dllexport) int RRW_Held(void* L) {
  if (!loadLua()) return 0;
  gLua.pushinteger(L, rr_turbo::watchHeld(static_cast<int>(gLua.checkinteger(L, 1))));
  return 1;
}

// Lua: RRW_Shot(path)   下一次 SwapBuffers 前存 BMP（含 Lua GUI）
extern "C" __declspec(dllexport) int RRW_Shot(void* L) {
  if (!loadLua()) return 0;
  rr_turbo::shotNext(gLua.checklstring(L, 1, nullptr));
  return 0;
}

// Lua: RRW_ShotAt(n, path)   第 n 帧最后一次渲染（与导出同口径）存 BMP
extern "C" __declspec(dllexport) int RRW_ShotAt(void* L) {
  if (!loadLua()) return 0;
  rr_turbo::shotAt(gLua.checkinteger(L, 1), gLua.checklstring(L, 2, nullptr));
  return 0;
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID) {
  if (reason == DLL_PROCESS_ATTACH) {
    DisableThreadLibraryCalls(instance);
    HANDLE t = CreateThread(nullptr, 0, &initThread, nullptr, 0, nullptr);
    if (t) CloseHandle(t);
  }
  return TRUE;
}
