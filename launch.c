#include <windows.h>
#include <wchar.h>
int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR c, int d) {
    static wchar_t dir[32768], exe[32768], cmd[65536];
    GetModuleFileNameW(NULL, dir, 32768);
    *wcsrchr(dir, L'\\') = 0;
    swprintf(exe, 32768, L"%ls\\runtime\\pythonw.exe", dir);
    swprintf(cmd, 65536, L"\"%ls\" -I \"%ls\\app\\boot.py\"", exe, dir);
    STARTUPINFOW si = { sizeof si };
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(exe, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL, L"Распакуй весь архив целиком и запусти Verity.exe из этой папки.", L"Verity", MB_ICONERROR);
        return 1;
    }
    return 0;
}
