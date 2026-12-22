// Optional launcher for a self-contained Windows install. All paths are
// resolved relative to this executable, including paths containing spaces.
#ifndef UNICODE
#define UNICODE
#endif
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <string>

int WINAPI wWinMain(HINSTANCE,HINSTANCE,LPWSTR args,int) {
    wchar_t file[32768];
    const DWORD n=GetModuleFileNameW(nullptr,file,32768);
    if(!n || n>=32768) return 1;
    std::wstring root(file,n);
    root.resize(root.find_last_of(L'\\'));
    std::wstring python=root+L"\\runtime\\python.exe";
    int count=0;
    LPWSTR* argv=CommandLineToArgvW(GetCommandLineW(),&count);
    const wchar_t* script=L"viewer.py";
    if(argv && count>1) {
        if(!wcscmp(argv[1],L"--showcase")) script=L"companion_showcase.py";
        if(!wcscmp(argv[1],L"--check")) script=L"check_release.py";
        if(!wcscmp(argv[1],L"--diagnose")) script=L"check_gpu.py";
    }
    LocalFree(argv);
    std::wstring command=L"\""+python+L"\" -E -s -B -X utf8 \""+root+L"\\opengl\\"+script+L"\" "+args;
    SetEnvironmentVariableW(L"PYTHONPATH",nullptr);
    SetEnvironmentVariableW(L"PYTHONHOME",nullptr);
    SetEnvironmentVariableW(L"PYTHONUTF8",L"1");
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE",L"1");
    SetEnvironmentVariableW(L"OPENBLAS_NUM_THREADS",L"2");
    SetEnvironmentVariableW(L"QT_QPA_PLATFORM",L"windows");
    SetEnvironmentVariableW(L"QT_OPENGL",L"desktop");
    STARTUPINFOW startup{};
    startup.cb=sizeof(startup);
    PROCESS_INFORMATION process{};
    if(!CreateProcessW(python.c_str(),command.data(),nullptr,nullptr,FALSE,CREATE_NO_WINDOW,
                       nullptr,root.c_str(),&startup,&process)){
        MessageBoxW(nullptr,L"Missing or inaccessible runtime\\python.exe. Keep the whole app folder together.",
                    L"Quill",MB_ICONERROR);
        return 1;
    }
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess,INFINITE);
    DWORD code=1;
    GetExitCodeProcess(process.hProcess,&code);
    CloseHandle(process.hProcess);
    return static_cast<int>(code);
}
