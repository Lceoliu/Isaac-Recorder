// Offline Isaac recorder companion. Only the paired DLL and supported retail game images are accepted.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wincrypt.h>
#include <filesystem>
#include <cstdio>
#include "recorder_digest.h"

#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>

#include "turbo_shared.hpp"

namespace {

std::wstring absolutePath(const wchar_t* input) {
  wchar_t buffer[32768]{};
  const auto length = GetFullPathNameW(input, 32768, buffer, nullptr);
  if (length == 0 || length >= 32768) return {};
  return std::wstring(buffer, length);
}

// 返回 0 = 成功；否则为退出码（与旧行为一致）。
int injectInto(HANDLE process, DWORD pid, const std::wstring& dllPath, DWORD* moduleOut) {
  BOOL wow64 = FALSE;
  if (IsWow64Process(process, &wow64) && !wow64) {
    std::wcerr << L"FAIL target_not_32bit\n";
    return 11;
  }
  const auto bytes = (dllPath.size() + 1) * sizeof(wchar_t);
  const auto remotePath = VirtualAllocEx(process, nullptr, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
  if (!remotePath) {
    std::wcerr << L"FAIL virtual_alloc error=" << GetLastError() << L"\n";
    return 6;
  }
  SIZE_T written = 0;
  if (!WriteProcessMemory(process, remotePath, dllPath.c_str(), bytes, &written) || written != bytes) {
    std::wcerr << L"FAIL write_process_memory error=" << GetLastError() << L"\n";
    VirtualFreeEx(process, remotePath, 0, MEM_RELEASE);
    return 7;
  }
  const auto kernel = GetModuleHandleW(L"kernel32.dll");
  const auto loadLibrary = kernel ? GetProcAddress(kernel, "LoadLibraryW") : nullptr;
  if (!loadLibrary) {
    std::wcerr << L"FAIL loadlibrary_address\n";
    VirtualFreeEx(process, remotePath, 0, MEM_RELEASE);
    return 8;
  }
  const auto thread = CreateRemoteThread(process, nullptr, 0,
                                         reinterpret_cast<LPTHREAD_START_ROUTINE>(loadLibrary), remotePath,
                                         0, nullptr);
  if (!thread) {
    std::wcerr << L"FAIL create_remote_thread error=" << GetLastError() << L"\n";
    VirtualFreeEx(process, remotePath, 0, MEM_RELEASE);
    return 9;
  }
  const auto wait = WaitForSingleObject(thread, 15000);
  DWORD module = 0;
  const auto gotExit = GetExitCodeThread(thread, &module);
  CloseHandle(thread);
  VirtualFreeEx(process, remotePath, 0, MEM_RELEASE);
  if (wait != WAIT_OBJECT_0 || !gotExit || module == 0) {
    std::wcerr << L"FAIL remote_load wait=" << wait << L" module=0x" << std::hex << module << L" error="
               << std::dec << GetLastError() << L" pid=" << pid << L"\n";
    return 10;
  }
  if (moduleOut) *moduleOut = module;
  return 0;
}

// 等控制块状态离开 loading（DLL 的初始化线程跑完身份门与 Hook 安装）。返回最终状态；超时返回 0xFFFFFFFF。
std::uint32_t waitControlBlock(DWORD pid, DWORD timeoutMs) {
  char name[64];
  isaac_turbo::formatMappingName(name, sizeof(name), pid);
  const auto deadline = GetTickCount64() + timeoutMs;
  std::uint32_t status = 0xFFFFFFFFu;
  while (GetTickCount64() < deadline) {
    const HANDLE mapping = OpenFileMappingA(FILE_MAP_READ, FALSE, name);
    if (mapping) {
      const auto* view = static_cast<const isaac_turbo::ControlBlock*>(
          MapViewOfFile(mapping, FILE_MAP_READ, 0, 0, isaac_turbo::kControlBlockBytes));
      if (view) {
        if (view->magic == isaac_turbo::kMagic && view->status != isaac_turbo::kStatusLoading) status = view->status;
        UnmapViewOfFile(view);
      }
      CloseHandle(mapping);
      if (status != 0xFFFFFFFFu) return status;
    }
    Sleep(20);
  }
  return status;
}

std::wstring quoteArg(const std::wstring& arg) {
  if (arg.empty()) return L"\"\"";
  if (arg.find_first_of(L" \t\"") == std::wstring::npos) return arg;
  std::wstring out = L"\"";
  for (wchar_t c : arg) {
    if (c == L'"') out += L"\\\"";
    else out += c;
  }
  out += L"\"";
  return out;
}

int launchSuspended(int argc, wchar_t** argv) {
  // argv: --launch <dll> <exe> [args...]
  if (argc < 4) {
    std::wcerr << L"Use Start Recorder.cmd\n";
    return 2;
  }
  const auto dllPath = absolutePath(argv[2]);
  if (dllPath.empty() || GetFileAttributesW(dllPath.c_str()) == INVALID_FILE_ATTRIBUTES) {
    std::wcerr << L"FAIL dll_not_found path=\"" << dllPath << L"\"\n";
    return 4;
  }
  const auto exePath = absolutePath(argv[3]);
  if (exePath.empty() || GetFileAttributesW(exePath.c_str()) == INVALID_FILE_ATTRIBUTES) {
    std::wcerr << L"FAIL exe_not_found path=\"" << exePath << L"\"\n";
    return 13;
  }
  std::wstring commandLine = quoteArg(exePath);
  for (int i = 4; i < argc; ++i) {
    commandLine += L" ";
    commandLine += quoteArg(argv[i]);
  }
  const auto slash = exePath.find_last_of(L"\\/");
  const std::wstring workDir = slash == std::wstring::npos ? L"." : exePath.substr(0, slash);
  STARTUPINFOW si{};
  si.cb = sizeof(si);
  // rr_launch: window left visible (no STARTF_USESHOWWINDOW/SW_HIDE), same as the no-DLL phase-1 launches.
  PROCESS_INFORMATION pi{};
  std::wstring mutableCommandLine = commandLine;
  if (!CreateProcessW(exePath.c_str(), &mutableCommandLine[0], nullptr, nullptr, FALSE, CREATE_SUSPENDED, nullptr,
                      workDir.c_str(), &si, &pi)) {
    std::wcerr << L"FAIL create_process error=" << GetLastError() << L"\n";
    return 14;
  }
  DWORD module = 0;
  const int rc = injectInto(pi.hProcess, pi.dwProcessId, dllPath, &module);
  if (rc != 0) {
    // 注入失败就不要留下一个挂起的僵尸进程。
    TerminateProcess(pi.hProcess, 0xDEAD);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return rc;
  }
  const std::uint32_t status = waitControlBlock(pi.dwProcessId, 20000);
  // Isolation must be active before allowing any game startup filesystem access.
  if (status != isaac_turbo::kStatusActive) {
    TerminateProcess(pi.hProcess, 0xDEAD);
    WaitForSingleObject(pi.hProcess, 5000);
    std::wcerr << L"FAIL launch_not_resumed pid=" << pi.dwProcessId << L" status=" << status << L" terminated=1\n";
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 12;
  }
  const DWORD resumed = ResumeThread(pi.hThread);
  std::wcout << L"PASS launched pid=" << pi.dwProcessId << L" module=0x" << std::hex << module << std::dec
             << L" status=" << status << L" resumed=" << resumed << L" dll=\"" << dllPath << L"\"\n";
  CloseHandle(pi.hThread);
  CloseHandle(pi.hProcess);
  // 0 = 钩子已激活；12 = 进程在跑但钩子未激活（身份门/安装失败/超时），由调用方决定去留。
  return status == isaac_turbo::kStatusActive ? 0 : 12;
}

}  // namespace


static std::string fileDigest(const std::filesystem::path& path) {
  FILE* f = _wfopen(path.c_str(), L"rb");
  if (!f) return {};
  HCRYPTPROV ctx{}; HCRYPTHASH hash{};
  bool ok = CryptAcquireContextW(&ctx, nullptr, nullptr, PROV_RSA_AES, CRYPT_VERIFYCONTEXT)
         && CryptCreateHash(ctx, CALG_SHA_256, 0, 0, &hash);
  BYTE buf[65536], result[32]; DWORD n=32;
  while (ok) {
    auto len = fread(buf, 1, sizeof(buf), f);
    if (!len) { ok = !ferror(f); break; }
    ok = CryptHashData(hash, buf, DWORD(len), 0);
  }
  ok = ok && CryptGetHashParam(hash, HP_HASHVAL, result, &n, 0) && n == sizeof(result);
  fclose(f);
  if (hash) CryptDestroyHash(hash);
  if (ctx) CryptReleaseContext(ctx, 0);
  std::string hex;
  if (ok) for (BYTE b : result) { hex += "0123456789abcdef"[b >> 4]; hex += "0123456789abcdef"[b & 15]; }
  return hex;
}

int wmain(int argc, wchar_t** argv) {
  namespace fs = std::filesystem;
  if (argc != 5 || wcscmp(argv[1], L"--launch") || wcscmp(argv[4], L"--luadebug")) return 2;
  wchar_t self[32768]{};
  if (!GetModuleFileNameW(nullptr, self, 32768)) return 2;
  const auto rec = fs::path(self).parent_path();
  const fs::path dll = rec / L"rr_mt.dll", game = rec.parent_path() / L"game";
  const auto exe = fs::path(absolutePath(argv[3])).lexically_normal();
  if (fs::path(absolutePath(argv[2])).lexically_normal() != dll || exe.parent_path() != game
      || (exe.filename() != L"isaac-ng.exe" && exe.filename() != L"isaac-ng_repentance.exe")) return 2;
  const auto sha = fileDigest(exe);
  if (fileDigest(dll) != RECORDER_DLL_SHA256 ||
      (sha != "617646e6c5783a14701f61f56fecde17143b574611aae14492670ab521b8ceed" &&
       sha != "3bdfc8bae0dc7e334b76009d0ad45dfbb16ee5f00c06ffbc3a0094e34d44616b" &&
       sha != "c8337b957b7805aee1eac0c49cc7a8ea7ba2e195c7f84a0ab41051406df9426a")) {
    std::wcerr << L"Unsupported Isaac executable or mismatched recorder companion.\n"; return 4;
  }
  return launchSuspended(argc, argv);
}
