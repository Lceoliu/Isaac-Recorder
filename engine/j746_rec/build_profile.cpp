// build_profile.cpp —— 构建 profile 表（见 build_profile.hpp 文件头）。
// J746 = Repentance v1.7.8a.J746 离线 GOG x86（isaac-ng_repentance.exe）；值与 phase17 之前写死在 rr_mt.cpp / rr_turbo.cpp 的相同。
// J460 = Repentance+ v1.9.7.17.J460 Steam x86（isaac-ng.exe，buildid 22878971）；全部为静态证据（docs/REPPLUS_PORT.md §1），
//        未在运行的 J460 上验证。phase17 脚本 verify_profile.py 用同一批字节检查串核对磁盘上的两个 EXE。
#include "build_profile.hpp"

#include <cstdio>
#include <cstdlib>
#include <cstring>

namespace rr_profile {
namespace {

// ------------------------------------------------------------------------------------------------ J746
constexpr Sig kJ746Mt[] = {
    {0x2BA260, "89 0D @7CA070"},  // GlobalMT_Seed：mov [state[0]], ecx
    {0x2BA2A0, "A1 @79EE34"},     // GlobalMT_Next：mov eax, [cursor]
};
constexpr Sig kJ746Console[] = {
    {0x258AB0, "53 8B DC 83 EC 08 83 E4 F8 83 C4 04 55 8B 6B 04"},  // Console::SubmitInput 栈对齐帧
    {0x258AEE, "8B F1 8B 56 30 8D 7E 1C"},                          // mov esi,ecx; mov edx,[esi+30]; lea edi,[esi+1C]
    {0x258BB5, "E8 ~25E160"},                                       // call 命令执行函数
};
constexpr Sig kJ746Pause[] = {
    {0x2C5950, "83 B9 60 BB 01 00 00 75 5F"},  // Game::IsPaused：cmp dword [ecx+0x1BB60],0; jne
};
constexpr Sig kJ746Turbo[] = {
    {0x5523B0, "55 8B EC 83 EC 08"},  // glfwGetTime 序言（J746 自己的）
    {0x499880, "55 8B EC 83 E4 F8"},  // Manager::Update 序言
};
constexpr Sig kJ746Mouse[] = {
    {0x4014C6, "A1 @7A15D8"},          // Lua Input.GetMousePosition：mov eax, [主窗口]
    {0x4014F4, "F2 0F 10 48 48"},      // movsd xmm1, [eax+0x48]（virtualCursorPosX）
    {0x499D6E, "A1 @7A15D8"},          // Manager::Update 末尾的光标闲置计数
    {0x499DD1, "C7 87 78 A9 1E 00"},   // mov dword [edi+0x1EA978], imm32
};

// ------------------------------------------------------------------------------------------------ J460
constexpr Sig kJ460Mt[] = {
    {0x2EEF20, "89 0D @87AC70 B8 01 00 00 00"},  // GlobalMT_Seed（FUN_006eef20）：mov [state[0]], ecx; mov eax, 1
    {0x2EEF55, "A3 @834F04 C3"},                 // GlobalMT_Seed 末尾：mov [cursor], eax; ret
    {0x2EEF8A, "80 3D @87AC68 00"},              // GlobalMT_Next（FUN_006eef60）：调试标志置位时改用 CRT rand
    {0x2EEFAA, "A1 @834F04 3D 70 02 00 00"},     // GlobalMT_Next：mov eax,[cursor]; cmp eax,0x270
};
constexpr Sig kJ460Console[] = {
    {0x286B70, "53 8B DC 83 EC 08 83 E4 F8 83 C4 04 55 8B 6B 04"},  // Console::SubmitInput（FUN_00686b70）栈对齐帧
    {0x286BAE, "8B F9 89 7D CC 83 7F 30 10 8D 77 1C"},              // mov edi,ecx; ...; cmp [edi+30],10; lea esi,[edi+1C]
    {0x286CFC, "E8 ~28CDC0"},                                       // call 命令执行函数（FUN_0068cdc0，引用 giveitem/goto）
    {0x286D80, "C2 04 00"},                                         // ret 4
};
constexpr Sig kJ460Pause[] = {
    {0x2FD350, "8B D1 56 8B 35 @87169C 83 BA 78 8D 06 00 00"},  // Game::IsPaused（REPENTOGON 特征码唯一命中）
};
constexpr Sig kJ460Turbo[] = {
    {0x6266A0, "55 8B EC 83 EC 08 83 3D @873680 00 75 16"},          // glfwGetTime：cmp dword [_glfw.initialized],0
    {0x6266C9, "FF 15 @718238 8B 4D F8 2B 0D @874BA8"},              // call [QueryPerformanceCounter]; sub ecx,[offset]
    {0x6266E6, "8B 15 @874BB4 8B 0D @874BB0"},                       // frequency（u64）
    {0x554CD0, "55 8B EC 83 E4 F0 81 EC 78 04 00 00 A1 @7F93B4 33 C4"},  // Manager::Update(char)
    {0x554CEC, "8B 3D @87169C"},                                     // mov edi, [Manager 单例]
    {0x554CF6, "8B 8F BC AB 04 00"},                                 // mov ecx, [edi+0x4ABBC]（迭代计数）
    {0x5AB6F0, "6A 01 E8 ~554CD0"},                                  // 外层循环：push 1; call Manager::Update
};
constexpr Sig kJ460Gate[] = {
    {0x6363DA, "A3 @80F93C"},     // libepoxy resolver 写回 glDrawElements 槽
    {0x63601A, "A3 @811778"},     // libepoxy resolver 写回 glDrawArrays 槽
    {0x67FB73, "FF 15 @718188"},  // GLFW swapBuffers：call [GDI32!SwapBuffers]
};
constexpr Sig kJ460Online[] = {
    {0x559984, "80 BB 74 B2 04 00 00"},                 // FUN_00959720：cmp byte [Manager+0x4B274],0（在线局才在开局 reseed）
    {0x2FD362, "8B 8E D8 B3 04 00 8B 86 DC B3 04 00"},  // Game::IsPaused：Manager+0x4B3D8/+0x4B3DC（netplay vector）
    {0x4EB988, "C6 86 74 B2 04 00 01"},                 // 在线大厅开局（FUN_008eb750）：Manager+0x4B274 = 1
    {0x558B75, "C6 86 74 B2 04 00 00"},                 // Manager::StartNewGame：Manager+0x4B274 = 0
};
constexpr Sig kJ460Seeds[] = {
    {0x5EB88B, "89 4E 04"},  // Seeds::set_start_seed：mov [esi+4], ecx（_gameStartSeed 在 +4）
};
// phase19（J460，GLFW 3.4）鼠标：Lua GetMousePosition（FUN_0086fe50）与 Manager 光标闲置计数都经 _glfw.platform.getCursorPos
// 函数指针 [0x8736A0] 读操作系统光标（cursorMode != DISABLED 时）；按键在 window+0x74 char[8]（IsMouseBtnPressed FUN_0086fdb0）；
// 闲置计数（J460_MainLoopUpdate 末尾）：Manager+0x4B3BC/+0x4B3C0 上次位置（float），+0x4B3C4 = 300 / 递减
constexpr Sig kJ460Mouse[] = {
    {0x46FE5A, "8B 35 @87999C"},                   // GetMousePosition：mov esi, [主窗口]
    {0x46FEA5, "81 7E 70 03 40 03 00"},            // cmp [esi+0x70], GLFW_CURSOR_DISABLED
    {0x46FED7, "FF 15 @8736A0"},                   // call [_glfw.platform.getCursorPos]
    {0x46FE05, "8A 44 37 74"},                     // IsMouseBtnPressed：mov al, [edi+esi+0x74]
    {0x555566, "C7 87 C4 B3 04 00 2C 01 00 00"},   // 闲置计数 = 300
    {0x555570, "F3 0F 11 8F BC B3 04 00"},         // movss [edi+0x4B3BC], xmm1（上次光标 x）
};
// phase19 A1：Manager::StartNewGame（FUN_00958aa0，stdcall，ret 0x68；参数 +0 角色、+4 难度、+8 起 Seeds 按值）
constexpr Sig kJ460Start[] = {
    {0x558AA0, "55 8B EC 6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 60"},
    {0x558AD6, "8B 35 @87169C 89 86 34 B1 04 00"},  // mov esi,[Manager]; mov [esi+0x4B134], eax（角色）
    {0x558AEB, "8D 45 10 50"},                       // lea eax,[ebp+0x10]; push eax（Seeds 参数）
    {0x558B05, "8D 8E 3C B1 04 00"},                 // lea ecx,[esi+0x4B13C]（Manager 待开局 Seeds）
    {0x558BBA, "C2 68 00"},                          // ret 0x68
    {0x5EB880, "55 8B EC 53 56 8B F1 8B 4D 08 57 89 4E 04"},  // Seeds::set_start_seed(thiscall, seed)
};
// phase19 A2：ISteamUserStats013 经 SteamInternal_ContextInit(&ctx 0x7F93C8)；解锁函数 FUN_00929790 = SetAchievement(+0x18) + StoreStats(+0x24)
constexpr Sig kJ460SteamStats[] = {
    {0x5297BD, "68 @77AF2C"},                 // push "unlock steam achievement '%s'"
    {0x5297D5, "68 @7F93C8 FF 15 @718A1C"},   // push ctx; call [SteamInternal_ContextInit]
    {0x5297EB, "FF 50 18"},                   // call [vtbl+0x18]（SetAchievement）
    {0x529800, "FF 50 24"},                   // call [vtbl+0x24]（StoreStats）
    {0x01E443, "68 @71BB88"},                 // ctx 初始化：push "STEAMUSERSTATS_INTERFACE_VERSION013"
};

// phase20：调试控制台状态机（phase20-repplus-console/NOTES.md 静态一节）。控制台对象 = Game+0x68D78（Game 单例 0x871678）；
// Console::Update（FUN_0068bba0）每次迭代调用一次：偶数迭代经 Game_Update 开头、奇数迭代经 0x2FD3F0（插值更新）开头，返回
// 非 0（控制台没关）时两者都整次跳过；状态 4（正在关）里 +4 计数到 14（DAT_00baa848 = 14.0f）时置 0。
constexpr Sig kJ460ConsoleCtl[] = {
    {0x2FD3F8, "8B 35 @871678 57 89 75 FC 8D 8E 78 8D 06 00 E8 ~28BBA0"},  // 奇数迭代：lea ecx,[Game+0x68D78]; call Console::Update
    {0x2FADEE, "8D 8F 78 8D 06 00 89 45 E0 89 45 E8 E8 ~28BBA0"},          // Game_Update 开头同一调用
    {0x28B46A, "83 3E 00 0F 85 ?? ?? ?? ?? 83 7E 50 00 C7 06 01 00 00 00 C7 46 04 00 00 00 00"},  // 打开：状态 = 1，+4 = 0
    {0x28B4A2, "89 46 08 A1 @87169C C7 46 0C 00 00 00 00 C6 80 C7 AB 04 00 00"},  // +8 = 标志，+0xC = 0，Manager+0x4ABC7 = 0
    {0x286950, "55 8B EC 81 EC 14 01 00 00 A1 @7F93B4 33 C5"},                     // 关闭函数 FUN_00686950 序言
    // 状态 > 1 时：状态 = 4，+4 = 0，Manager+0x4ABC7 = 1
    {0x286965, "8B F1 57 83 3E 01 0F 86 ?? ?? ?? ?? 8B 0D @87169C C7 06 04 00 00 00 C7 46 04 00 00 00 00 C6 81 C7 AB 04 00 01"},
    {0x286ACF, "C3"},                                                              // 关闭函数 ret（无栈参数）
    {0x28BB7F, "8B CE E8 ~286950"},                                                // ProcessInput 里 Esc：mov ecx,esi; call 关闭
    {0x28BCD9, "66 0F 6E 46 04 0F 5B C0 F3 0F 5E 05 @7AA848"},                     // 状态 4：+4 / DAT_00baa848
    {0x28BCFE, "C7 06 00 00 00 00"},                                               // 动画走完：状态 = 0
    {0x7AA848, "00 00 60 41"},                                                     // DAT_00baa848 = 14.0f
};

#define FEAT(on, note, arr) Feature{on, note, arr, sizeof(arr) / sizeof(arr[0])}
#define FEAT0(on, note) Feature{on, note, nullptr, 0}

const Profile kJ746 = {
    "j746",
    "Repentance v1.7.8a.J746 offline GOG x86 (isaac-ng_repentance.exe)",
    0x624393F6u,
    8540160u,
    FEAT(true, "MT_PROBE: GlobalMT_Seed/Next, 2 imm checks", kJ746Mt),
    {0x2BA260, 0x2BA2A0, 0x7CA070, 0x79EE34},
    FEAT(true, "phase10: Console::SubmitInput 0x258AB0, exec 0x25E160", kJ746Console),
    {0x258AB0, 0x1C},
    FEAT(true, "phase12: Game::IsPaused 0x2C5950", kJ746Pause),
    0x2C5950,
    FEAT(true, "port-20260930: glfwGetTime 0x5523B0, Manager::Update 0x499880 (cdecl)", kJ746Turbo),
    {0x5523B0, 0x499880, UpdateAbi::kCdeclVoid, 0x7C767B, 1, TimerKind::kSecondsPerTickDouble, 0x7C8370, 0x7C8378, 0x7C8380,
     0x7C8398, 0, 0x7C768C, 0x4A29C},
    FEAT0(true, "port-20260930 map-render-slots: DrawElements 0x79C6D4, DrawArrays 0x79B45C, SwapBuffers IAT 0x5E1014"),
    {0x79C6D4, 0x79B45C, 0x55BE50, 0x55BA90, 0x5E1014},
    FEAT(true, "phase8-mouse: GLFW virtualCursorPos +0x48/+0x50, buttons +0x5C", kJ746Mouse),
    {0x7A15D8, 0x48, 0x50, 0x5C, 0x218, 0x7C768C, 0x1EA970, 0x1EA974, 0x1EA978, 0},
    FEAT0(false, "J746 is the offline GOG Repentance build: no online multiplayer; online state not probed (-1)"),
    {0, 0, 0, 0},
    FEAT0(true, "REPENTOGON Seeds.zhl: +0 bool _isCustomRun, +4 _gameStartSeed (runtime-gated)"),
    {0, 4},
    FEAT0(false, "J746: not needed (offline GOG build, no Steam achievements); harness keeps the menu-run path"),
    {0, 0, 0, 0},
    FEAT0(false, "J746: offline GOG build links Galaxy, not Steam"),
    {0, 0},
    FEAT0(false, "J746: console/menu pauses already replay exact with the menu-pause injection (phase5/phase10); not needed"),
    {0, 0, 0, 0, 0, 0},
};

const Profile kJ460 = {
    "j460",
    "Repentance+ v1.9.7.17.J460 Steam x86 (isaac-ng.exe, buildid 22878971) -- STATIC ONLY, not verified live",
    0x69E6E3A7u,
    0x0092C000u,
    FEAT(true, "static: Seed 0x2EEF20 (2 callers + lazy init), Next 0x2EEF60, state 0x87AC70, cursor 0x834F04", kJ460Mt),
    {0x2EEF20, 0x2EEF60, 0x87AC70, 0x834F04},
    FEAT(true, "static: Console::SubmitInput 0x286B70 (sole non-recursive caller of exec 0x28CDC0 besides Lua 0x470020)",
         kJ460Console),
    {0x286B70, 0x1C},
    FEAT(true, "static: Game::IsPaused 0x2FD350 (REPENTOGON signature, unique)", kJ460Pause),
    0x2FD350,
    FEAT(true, "static: glfwGetTime 0x6266A0 (GLFW 3.4, QPC/frequency), Manager::Update 0x554CD0 stdcall(char)", kJ460Turbo),
    {0x6266A0, 0x554CD0, UpdateAbi::kStdcallChar, 0x873680, 4, TimerKind::kQpcFrequencyU64, 0, 0, 0x874BA8, 0, 0x874BB0,
     0x87169C, 0x4ABBC},
    FEAT(true, "static (same method reproduces J746 slots): DrawElements 0x80F93C, DrawArrays 0x811778, SwapBuffers IAT 0x718188",
         kJ460Gate),
    {0x80F93C, 0x811778, 0x6363C0, 0x636000, 0x718188},
    FEAT(true, "phase19: GLFW 3.4 platform getCursorPos pointer 0x8736A0 replaced, buttons window+0x74, Manager idle "
               "+0x4B3BC/+0x4B3C0/+0x4B3C4; LIVE 11-17: synthetic 46-move stream replayed exact, replayed ms == injected (buttons untested)",
         kJ460Mouse),
    {0x87999C, 0, 0, 0x74, 0, 0x87169C, 0x4B3BC, 0x4B3C0, 0x4B3C4, 0x8736A0},
    FEAT(true, "static: Manager+0x4B274 online-game flag (set by online lobby start 0x4EB750, cleared by StartNewGame), "
               "Manager+0x4B3D8 netplay vector (NetFix profile)", kJ460Online),
    {0x87169C, 0x4B274, 0x4B3D8, 0x4B3DC},
    FEAT(true, "static: Seeds::set_start_seed writes +4; REPENTOGON Seeds.zhl +0 _isCustomRun (runtime-gated)", kJ460Seeds),
    {0, 4},
    FEAT(true, "phase19 static: Manager::StartNewGame 0x558AA0 stdcall ret 0x68, Seeds by value at +8; set_start_seed 0x5EB880 "
               "(RR_MT_START_SEED turns menu-started natural runs into custom-seed runs)", kJ460Start),
    {0x558AA0, 0x68, 8, 0x5EB880},
    FEAT(true, "phase19 static: ISteamUserStats013 via SteamInternal_ContextInit IAT 0x718A1C, ctx 0x7F93C8 "
               "(RR_MT_NOSTEAMSTATS=1 returns a proxy whose write methods are no-ops)", kJ460SteamStats),
    {0x718A1C, 0x7F93C8},
    FEAT(true, "phase20 static: console object Game+0x68D78 (Game 0x871678), close FUN_00686950, Console::Update closes after "
               "14 iterations (DAT_00baa848); RR_MT_CONSOLECTL=1 lets the replay open/close it at the recorded iteration",
         kJ460ConsoleCtl),
    {0x871678, 0x68D78, 0x286950, 0x87169C, 0x4ABC7, 14},
};

const Profile* const kProfiles[] = {&kJ746, &kJ460};

int hexNibble(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

}  // namespace

const Profile* select(std::uint32_t ts, std::uint32_t size) {
  for (const Profile* p : kProfiles)
    if (p->pe_timestamp == ts && p->size_of_image == size) return p;
  return nullptr;
}

std::size_t count() { return sizeof(kProfiles) / sizeof(kProfiles[0]); }
const Profile* at(std::size_t i) { return i < count() ? kProfiles[i] : nullptr; }

bool checkSig(const std::uint8_t* base, const Sig& sig, char* why, std::size_t whyLen) {
  const std::uint8_t* p = base + sig.rva;
  const char* s = sig.pattern;
  std::size_t off = 0;
  while (*s) {
    while (*s == ' ') ++s;
    if (!*s) break;
    const char* tok = s;
    while (*s && *s != ' ') ++s;
    const std::size_t len = static_cast<std::size_t>(s - tok);
    if (len == 2 && tok[0] == '?' && tok[1] == '?') {
      ++off;
      continue;
    }
    if (tok[0] == '@' || tok[0] == '~') {
      const std::uint32_t rva = static_cast<std::uint32_t>(std::strtoul(tok + 1, nullptr, 16));
      std::uint32_t got = 0;
      std::memcpy(&got, p + off, 4);
      std::uint32_t want;
      if (tok[0] == '@') {
        want = static_cast<std::uint32_t>(reinterpret_cast<std::uintptr_t>(base) + rva);
      } else {
        const std::uint32_t next = sig.rva + static_cast<std::uint32_t>(off) + 4;
        want = rva - next;
      }
      if (got != want) {
        std::snprintf(why, whyLen, "sig 0x%X+%u: %c%06X got 0x%08X want 0x%08X", sig.rva, static_cast<unsigned>(off), tok[0],
                      rva, got, want);
        return false;
      }
      off += 4;
      continue;
    }
    if (len != 2 || hexNibble(tok[0]) < 0 || hexNibble(tok[1]) < 0) {
      std::snprintf(why, whyLen, "sig 0x%X: bad token", sig.rva);
      return false;
    }
    const int b = hexNibble(tok[0]) * 16 + hexNibble(tok[1]);
    if (p[off] != b) {
      std::snprintf(why, whyLen, "sig 0x%X+%u: got %02X want %02X", sig.rva, static_cast<unsigned>(off), p[off], b);
      return false;
    }
    ++off;
  }
  return true;
}

bool checkSigsOnly(const std::uint8_t* base, const Feature& f, char* why, std::size_t whyLen) {
  if (!f.nsigs) {
    std::snprintf(why, whyLen, "no byte checks in profile");
    return false;
  }
  for (std::size_t i = 0; i < f.nsigs; ++i)
    if (!checkSig(base, f.sigs[i], why, whyLen)) return false;
  return true;
}

bool checkFeature(const std::uint8_t* base, const Feature& f, char* why, std::size_t whyLen) {
  if (!f.enabled) {
    std::snprintf(why, whyLen, "disabled in profile: %s", f.note);
    return false;
  }
  for (std::size_t i = 0; i < f.nsigs; ++i)
    if (!checkSig(base, f.sigs[i], why, whyLen)) return false;
  return true;
}

}  // namespace rr_profile
