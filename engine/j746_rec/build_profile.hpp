// build_profile.hpp —— rr_mt.dll 依赖的全部"构建相关"地址、偏移与字节检查，按游戏构建分成一张表（phase17-repplus-static）。
//
// 选择规则（身份门）：PE TimeDateStamp + SizeOfImage 精确相等才选中某个 profile；之后每个功能再各自核对自己的字节检查，
// 不通过只关这个功能（与原来 J746 的行为相同）。两个都不相等 = 未知构建：DLL 不装任何钩子、记日志、控制块报
// kStatusIdentityFailed（rr_launch.exe 因此结束这个挂起的进程，游戏不会在没有存档重定向的情况下运行）。
//
// 字节检查串语法（checkSig）：空格分隔的记号
//   "8B"        一个字节
//   "??"        通配一个字节
//   "@87AC70"   imm32 == 模块基址 + RVA 0x87AC70（4 字节；ASLR 重定位后也成立）
//   "~28CDC0"   rel32：本 4 字节之后的地址 + rel32 == 模块基址 + RVA 0x28CDC0（E8/E9 的目标）
//
// J746 的值与检查与 phase17 之前 rr_mt.cpp / rr_turbo.cpp 里写死的常量逐项相同（行为不变）。
// J460 的值全部来自静态分析（docs/REPPLUS_PORT.md 第 1 节的表与证据）；没有在运行的 J460 上验证过。
// 找不到或结构不同的功能：enabled = false，reason 写明原因，DLL 不装它（绝不猜地址）。
#pragma once

#include <cstddef>
#include <cstdint>

namespace rr_profile {

struct Sig {
  std::uint32_t rva;
  const char* pattern;
};

struct Feature {
  bool enabled;
  const char* note;  // enabled：证据摘要；disabled：为什么没有
  const Sig* sigs;
  std::size_t nsigs;
};

enum class UpdateAbi : std::uint8_t {
  kCdeclVoid,     // J746 Manager::Update：void __cdecl()
  kStdcallChar,   // J460 Manager::Update：void __stdcall(char)，ret 4（外层循环传 1，开局路径传 0）
};

enum class TimerKind : std::uint8_t {
  kSecondsPerTickDouble,  // J746 GLFW：byte 初始化标志；QPC 或计时函数；(ticks - offset) * secondsPerTick(double)
  kQpcFrequencyU64,       // J460 GLFW 3.4：dword 初始化标志；只用 QPC；(QPC - offset) / frequency(u64)
};

struct MtAddrs {
  std::uint32_t seed;    // GlobalMT_Seed：seed 在 ECX（fastcall/寄存器约定），无返回值
  std::uint32_t next;    // GlobalMT_Next：uint32 __cdecl()
  std::uint32_t state;   // uint32[624]
  std::uint32_t cursor;  // uint32
};

struct ConsoleAddrs {
  std::uint32_t submit;     // Console::SubmitInput：thiscall + 1 个哑栈参数，ret 4
  std::uint32_t input_off;  // 控制台对象里输入行 MSVC std::string 的偏移（size +0x10，capacity +0x14）
};

struct TurboAddrs {
  std::uint32_t clock;   // glfwGetTime（无参数，double 经 XMM0 返回）
  std::uint32_t update;  // Manager::Update
  UpdateAbi update_abi;
  std::uint32_t glfw_init;       // _glfw.initialized
  std::uint8_t glfw_init_bytes;  // 1 = byte，4 = dword
  TimerKind timer;
  std::uint32_t timer_qpc_flag;  // kSecondsPerTickDouble：1 = 用 QPC
  std::uint32_t timer_spt;       // kSecondsPerTickDouble：double 每 tick 秒数
  std::uint32_t timer_offset;    // 两种都有：uint64 起点
  std::uint32_t timer_fn;        // kSecondsPerTickDouble：非 QPC 时的计时函数指针
  std::uint32_t timer_freq;      // kQpcFrequencyU64：uint64 频率
  std::uint32_t manager_ptr;     // Manager 单例指针（全局）
  std::uint32_t manager_counter; // Manager 迭代计数（每次 Manager::Update +1）
};

struct GateAddrs {
  std::uint32_t slot_elements;      // libepoxy glDrawElements 分发槽
  std::uint32_t slot_arrays;        // libepoxy glDrawArrays 分发槽
  std::uint32_t resolver_elements;  // 未解析时槽里的 resolver
  std::uint32_t resolver_arrays;
  std::uint32_t swap_iat;           // EXE 导入表里 GDI32!SwapBuffers 的槽
};

struct MouseAddrs {
  std::uint32_t glfw_window_ptr;  // 主窗口 _GLFWwindow* 全局
  std::uint32_t cursor_x, cursor_y, buttons, hwnd;  // 窗口结构内偏移（hwnd = 0：按进程枚举 GLFW 窗口）
  std::uint32_t manager_ptr;
  std::uint32_t mgr_last_x, mgr_last_y, mgr_idle;  // Manager 内偏移
  // phase19（J460，GLFW 3.4）：_glfw.platform.getCursorPos 函数指针全局的 RVA（void __cdecl(win*, double*, double*)）；
  // 非 0 时光标经替换这个指针还原（cursor_x/cursor_y 不用），0 = J746 直接写 virtualCursorPos
  std::uint32_t cursor_fn;
};

// phase19 A1：Manager::StartNewGame（菜单/新局入口）的参数布局，用于"直接开出 seed 局"（RR_MT_START_SEED）
struct StartAddrs {
  std::uint32_t start_new_game;  // void __stdcall(int player, int difficulty, Seeds seeds（按值）, ...)，ret args_bytes
  std::uint32_t args_bytes;      // 栈参数总字节数（ret N）
  std::uint32_t seeds_arg_off;   // Seeds 在参数块里的偏移（+0 bool _isCustomRun，+4 _gameStartSeed）
  std::uint32_t set_start_seed;  // Seeds::set_start_seed：void __thiscall(Seeds*, uint32)，ret 4（重算派生的 RNG 字段）
};

// phase19 A2：ISteamUserStats（STEAMUSERSTATS_INTERFACE_VERSION013）的取得方式：EXE 每次调用
// steam_api!SteamInternal_ContextInit(&上下文) 取接口指针（*返回值 = ISteamUserStats*）
struct SteamStatsAddrs {
  std::uint32_t ctx_init_iat;   // EXE 导入表里 SteamInternal_ContextInit 的槽
  std::uint32_t userstats_ctx;  // ISteamUserStats 的上下文结构（push imm32 的那个地址）
};

// phase20（J460）：调试控制台的状态机（回放时由 mod 在录制的同一次迭代打开/关闭真实控制台，见 rr_mt.cpp consoleCtl）。
// 控制台对象嵌在 Game 里（Game+console_off）：+0 int 状态（0 关、1 刚打开、2 开着、3 ?、4 正在关）、+4 int 动画计数、
// +8 int、+0xC int；打开（Console::ProcessInput 里按反引号）：状态 = 1、+4 = 0、+8 = 历史末条标志、+0xC = 0、
// Manager+mgr_text_flag = 0；关闭函数 close_fn（thiscall，ecx = 控制台，无栈参数）：状态 > 1 时置 4、+4 = 0、Manager 标志 = 1。
// Console::Update（每次迭代一次：偶数迭代经 Game_Update、奇数迭代经 0x2FD3F0）在状态 4 里第 close_iters 次后置 0。
struct ConsoleCtlAddrs {
  std::uint32_t game_ptr;       // Game 单例指针（全局）
  std::uint32_t console_off;    // 控制台对象在 Game 里的偏移
  std::uint32_t close_fn;       // 关闭函数（Esc / 空行回车走的那个）
  std::uint32_t manager_ptr;    // Manager 单例指针（全局）
  std::uint32_t mgr_text_flag;  // Manager 内 byte：打开时写 0、关闭时写 1
  std::uint32_t close_iters;    // 关闭动画的迭代数（DAT_00baa848 = 14.0f）
};

struct OnlineAddrs {
  std::uint32_t manager_ptr;
  std::uint32_t online_flag;    // Manager 内 byte：当前/待开的局是在线局
  std::uint32_t netplay_begin;  // Manager 内 std::vector<NetPlayer*> 的 begin/end
  std::uint32_t netplay_end;
};

struct SeedsLayout {
  std::uint32_t custom_off;  // bool _isCustomRun
  std::uint32_t start_off;   // uint32 _gameStartSeed
};

struct Profile {
  const char* id;
  const char* description;
  std::uint32_t pe_timestamp;
  std::uint32_t size_of_image;
  Feature mt;
  MtAddrs mt_addrs;
  Feature console;
  ConsoleAddrs console_addrs;
  Feature force_pause;
  std::uint32_t is_paused;  // Game::IsPaused：bool __thiscall()
  Feature turbo;
  TurboAddrs turbo_addrs;
  Feature gate;
  GateAddrs gate_addrs;
  Feature mouse;
  MouseAddrs mouse_addrs;
  Feature online;
  OnlineAddrs online_addrs;
  Feature seeds;
  SeedsLayout seeds_layout;
  Feature seeded_start;      // phase19 A1
  StartAddrs start_addrs;
  Feature steam_stats;       // phase19 A2
  SteamStatsAddrs steam_stats_addrs;
  Feature console_ctl;       // phase20：控制台状态读取（录制）与打开/关闭（回放）
  ConsoleCtlAddrs console_ctl_addrs;
};

// 已知构建表（J746、J460）；select 返回 nullptr = 未知构建
const Profile* select(std::uint32_t pe_timestamp, std::uint32_t size_of_image);
std::size_t count();
const Profile* at(std::size_t i);

// 核对一个字节检查串；失败时 why 写第一个不符的位置
bool checkSig(const std::uint8_t* base, const Sig& sig, char* why, std::size_t whyLen);
// 核对一个功能的全部字节检查（功能 disabled 时返回 false，why = note）
bool checkFeature(const std::uint8_t* base, const Feature& f, char* why, std::size_t whyLen);
// 只核对字节检查（不看 enabled）：给"profile 默认关、环境变量显式打开做实机测试"的功能用（phase19 J460 鼠标）
bool checkSigsOnly(const std::uint8_t* base, const Feature& f, char* why, std::size_t whyLen);

}  // namespace rr_profile
