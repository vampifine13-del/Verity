#include <windows.h>
#include <wchar.h>
int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR c, int d) {
    static wchar_t dir[32768], exe[32768], cmd[65536];
    GetModuleFileNameW(NULL, dir, 32768);
    *wcsrchr(dir, L'\\') = 0;
    swprintf(exe, 32768, L"%ls\\runtime\\pythonw.exe", dir);
    swprintf(cmd, 65536, L"\"%ls\" -I \"%ls\\app\\boot.py\"", exe, dir);
    static wchar_t path[65536], old[32768], v[32768];
    GetEnvironmentVariableW(L"PATH", old, 32768);
    swprintf(path, 65536, L"%ls\\runtime;%ls\\runtime\\Library\\bin;%ls", dir, dir, old);
    SetEnvironmentVariableW(L"PATH", path);
    swprintf(v, 32768, L"%ls\\runtime\\Library\\lib\\tcl8.6", dir);
    SetEnvironmentVariableW(L"TCL_LIBRARY", v);
    swprintf(v, 32768, L"%ls\\runtime\\Library\\lib\\tk8.6", dir);
    SetEnvironmentVariableW(L"TK_LIBRARY", v);
    STARTUPINFOW si = { sizeof si };
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(exe, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL, L"Распакуй весь архив целиком и запусти Verity.exe из этой папки.", L"Verity", MB_ICONERROR);
        return 1;
    }
    return 0;
}
