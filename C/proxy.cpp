#include <windows.h>

int WINAPI WinMain(HINSTANCE, HINSTANCE, LPSTR, int)
{
    wchar_t modulePath[MAX_PATH];
    GetModuleFileNameW(nullptr, modulePath, MAX_PATH);

    wchar_t* lastSlash = modulePath;
    for (wchar_t* p = modulePath; *p; ++p) {
        if (*p == L'\\' || *p == L'/') {
            lastSlash = p;
        }
    }
    
    *lastSlash = L'\0'; 

    wchar_t* rawCmd = GetCommandLineW();
    bool inQuotes = false;
    while (*rawCmd) {
        if (*rawCmd == L'"') {
            inQuotes = !inQuotes;
        } else if (!inQuotes && *rawCmd == L' ') {
            break;
        }
        rawCmd++;
    }
    while (*rawCmd == L' ') rawCmd++; 

    wchar_t* finalCmd = (wchar_t*)HeapAlloc(GetProcessHeap(), 0, 32768 * sizeof(wchar_t));
    
    wchar_t* dest = finalCmd;
    
    const wchar_t* p1 = L"pyw \"";
    while (*p1) *dest++ = *p1++;
    
    wchar_t* p2 = modulePath;
    while (*p2) *dest++ = *p2++;
    
    const wchar_t* p3 = L"\\launcher.py\" ";
    while (*p3) *dest++ = *p3++;
    
    while (*rawCmd) *dest++ = *rawCmd++;
    
    *dest = L'\0';

    STARTUPINFOW si = { sizeof(si) };
    PROCESS_INFORMATION pi = {};

    if (CreateProcessW(
        nullptr,
        finalCmd,
        nullptr,
        nullptr,
        FALSE,
        CREATE_NO_WINDOW,
        nullptr,
        modulePath,
        &si,
        &pi
    ))
    {
        CloseHandle(pi.hProcess);
        CloseHandle(pi.hThread);
    }

    HeapFree(GetProcessHeap(), 0, finalCmd);
    return 0;
}

//build
// msys2 ucrt64
// windres icons.rc -O coff -o icons.res
// g++ proxy.cpp icons.res -o "Prototype.exe" -mwindows -static -lkernel32