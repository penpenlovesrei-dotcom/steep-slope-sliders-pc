// Steep Slope Sliders PC: the installer's window. It asks for the image of the player's disc and for a folder, then runs
// install.py (with the Python provided) and shows what it says. Nothing here knows the game.
#ifndef UNICODE
#define UNICODE
#endif
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <commctrl.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <string>
#include <thread>

namespace {

enum { kImage = 101, kPickImage, kFolder, kPickFolder, kInstall, kOpen, kBar, kStatus, kText, kImageLabel, kFolderLabel };
enum { kLine = WM_APP + 1, kEnded };
HWND g_window;
HFONT g_font, g_title;
HANDLE g_job;                       // the work under way: ending it ends the compiler too
HANDLE g_process;
bool g_working, g_done;
bool g_replacing;                   // the game's files are being put in place: not to be interrupted
std::wstring g_error, g_here;
std::wstring g_out;                 // where install.py says the game goes
int g_dpi = 96;

int px(int n) { return MulDiv(n, g_dpi, 96); }
HWND item(int id) { return GetDlgItem(g_window, id); }

std::wstring text_of(int id) {
    std::wstring s((size_t)GetWindowTextLengthW(item(id)) + 1, 0);
    s.resize((size_t)GetWindowTextW(item(id), s.data(), (int)s.size()));
    while (!s.empty() && (s.back() == L' ' || s.back() == L'"')) s.pop_back();
    while (!s.empty() && (s.front() == L' ' || s.front() == L'"')) s.erase(0, 1);
    return s;
}

void status(const std::wstring& s) { SetWindowTextW(item(kStatus), s.c_str()); }

void refresh() {
    for (int id : {kImage, kPickImage, kFolder, kPickFolder}) EnableWindow(item(id), !g_working);
    EnableWindow(item(kInstall), !g_working && (g_done || (!text_of(kImage).empty() && !text_of(kFolder).empty())));
    SetWindowTextW(item(kInstall), g_done ? L"Play" : g_working ? L"Installing\u2026" : L"Install");
    ShowWindow(item(kOpen), g_done ? SW_SHOW : SW_HIDE);
}

std::wstring pick(bool folder) {
    std::wstring out;
    IFileOpenDialog* d = nullptr;
    if (FAILED(CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_ALL, IID_PPV_ARGS(&d)))) return out;
    if (folder) {
        DWORD o = 0;
        d->GetOptions(&o);
        d->SetOptions(o | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM);
        d->SetTitle(L"Folder to install the game in");
    } else {
        const COMDLG_FILTERSPEC kinds[] = {{L"Disc images", L"*.cue;*.mds;*.ccd;*.zip;*.iso;*.bin;*.mdf;*.img"}, {L"All files", L"*.*"}};
        d->SetFileTypes(2, kinds);
        d->SetTitle(L"Image of your Steep Slope Sliders disc");
    }
    if (SUCCEEDED(d->Show(g_window))) {
        IShellItem* i = nullptr;
        if (SUCCEEDED(d->GetResult(&i))) {
            PWSTR p = nullptr;
            if (SUCCEEDED(i->GetDisplayName(SIGDN_FILESYSPATH, &p))) { out = p; CoTaskMemFree(p); }
            i->Release();
        }
    }
    d->Release();
    return out;
}

std::wstring from_utf8(const std::string& s) {
    std::wstring w((size_t)MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), nullptr, 0), 0);
    MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), w.data(), (int)w.size());
    return w;
}

// An argument as the C runtime reads it back: a folder may end with a backslash
std::wstring quoted(std::wstring s) {
    while (s.size() > 3 && s.back() == L'\\') s.pop_back();
    if (!s.empty() && s.back() == L'\\') s += L'\\';
    return L"\"" + s + L"\"";
}

void work(HANDLE from, HANDLE process) {
    std::string line;
    char block[4096];
    for (DWORD n; ReadFile(from, block, sizeof block, &n, nullptr) && n;)
        for (DWORD i = 0; i < n; ++i) {
            if (block[i] == '\n') { PostMessageW(g_window, kLine, 0, (LPARAM) new std::wstring(from_utf8(line))); line.clear(); }
            else if (block[i] != '\r') line += block[i];
        }
    WaitForSingleObject(process, INFINITE);
    DWORD code = 1;
    GetExitCodeProcess(process, &code);
    CloseHandle(from);
    PostMessageW(g_window, kEnded, code, 0);
}

// The path from the window's folder, as install.py is started from another
std::wstring whole(const std::wstring& s) {
    wchar_t path[4096];
    const DWORD n = GetFullPathNameW(s.c_str(), 4096, path, nullptr);
    return n && n < 4096 ? path : s;
}

std::wstring script() {
    return quoted(g_here + L"\\files\\python\\python.exe") + L" -I -B " + quoted(g_here + L"\\files\\install.py");
}

// Closed midway: end the work, then remove what it was making, without waiting for it
void stop() {
    TerminateJobObject(g_job, 1);
    WaitForSingleObject(g_process, 5000);
    std::wstring command = script() + L" --clean --out " + quoted(g_out);
    STARTUPINFOW s{};
    s.cb = sizeof s;
    PROCESS_INFORMATION p{};
    if (!CreateProcessW(nullptr, command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, nullptr, &s, &p)) return;
    CloseHandle(p.hThread), CloseHandle(p.hProcess);
}

void install() {
    g_error.clear();
    g_replacing = false;
    for (int id : {kImage, kFolder}) SetWindowTextW(item(id), whole(text_of(id)).c_str());
    g_out = text_of(kFolder);
    const std::wstring files = g_here + L"\\files";
    std::wstring command = script() + L" --image " + quoted(text_of(kImage)) + L" --out " + quoted(g_out);
    SECURITY_ATTRIBUTES inherit{sizeof inherit, nullptr, TRUE};
    HANDLE from, to;
    if (!CreatePipe(&from, &to, &inherit, 0)) return;
    SetHandleInformation(from, HANDLE_FLAG_INHERIT, 0);
    HANDLE nothing = CreateFileW(L"NUL", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, &inherit, OPEN_EXISTING, 0, nullptr);
    STARTUPINFOW s{};
    s.cb = sizeof s, s.dwFlags = STARTF_USESTDHANDLES, s.hStdInput = nothing, s.hStdOutput = to, s.hStdError = nothing;
    PROCESS_INFORMATION p{};
    const BOOL ok = CreateProcessW(nullptr, command.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW | CREATE_SUSPENDED, nullptr, files.c_str(), &s, &p);
    CloseHandle(to), CloseHandle(nothing);
    if (!ok) {
        CloseHandle(from);
        MessageBoxW(g_window, L"The \"files\" folder is missing next to this program: extract the whole archive before running it.", L"Steep Slope Sliders", MB_ICONERROR);
        return;
    }
    g_job = CreateJobObjectW(nullptr, nullptr);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limit{};
    limit.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    SetInformationJobObject(g_job, JobObjectExtendedLimitInformation, &limit, sizeof limit);
    AssignProcessToJobObject(g_job, p.hProcess);
    ResumeThread(p.hThread);
    CloseHandle(p.hThread);
    g_process = p.hProcess;
    g_working = true;
    status(L"Starting\u2026");
    refresh();
    std::thread(work, from, p.hProcess).detach();
}

void said(const std::wstring& line) {
    if (line.rfind(L"@E ", 0) == 0) g_error = line.substr(3);
    else if (line == L"@C") g_replacing = true;
    else if (line.rfind(L"@O ", 0) == 0) SetWindowTextW(item(kFolder), (g_out = line.substr(3)).c_str());
    else if (line.rfind(L"@P ", 0) == 0) {
        const size_t space = line.find(L' ', 3);
        SendMessageW(item(kBar), PBM_SETPOS, (WPARAM)(_wtof(line.c_str() + 3) * 1000), 0);
        if (space != std::wstring::npos) status(line.substr(space + 1));
    }
}

void ended(DWORD code) {
    CloseHandle(g_job), CloseHandle(g_process);
    g_job = g_process = nullptr, g_working = false, g_done = code == 0;
    if (!g_done) {
        SendMessageW(item(kBar), PBM_SETPOS, 0, 0);
        if (g_error.empty()) g_error = L"the installation stopped without saying why: see installation.log in the chosen folder.";
        g_error[0] = (wchar_t)towupper(g_error[0]);
        status(L"The installation did not complete.");
        MessageBoxW(g_window, g_error.c_str(), L"Steep Slope Sliders", MB_ICONWARNING);
    }
    refresh();
}

HWND add(const wchar_t* kind, const wchar_t* text, DWORD style, int id, int x, int y, int w, int h, HFONT font = nullptr) {
    HWND c = CreateWindowExW(!wcscmp(kind, L"EDIT") ? WS_EX_CLIENTEDGE : 0, kind, text, WS_CHILD | WS_VISIBLE | style, px(x), px(y), px(w), px(h), g_window, (HMENU)(INT_PTR)id, nullptr, nullptr);
    SendMessageW(c, WM_SETFONT, (WPARAM)(font ? font : g_font), TRUE);
    return c;
}

void build() {
    add(L"STATIC", L"Steep Slope Sliders", 0, 0, 24, 18, 500, 34, g_title);
    add(L"STATIC", L"The game is built on your PC from your own disc. Choose its image: US, European or Japanese version, as .cue, .mds, .ccd, .iso or .zip. It is only read, never modified.",
        0, kText, 24, 58, 572, 40);
    add(L"STATIC", L"&Disc image (you can also drop it here)", 0, kImageLabel, 24, 112, 440, 18);
    add(L"EDIT", L"", WS_TABSTOP | ES_AUTOHSCROLL, kImage, 24, 132, 468, 26);
    add(L"BUTTON", L"Browse\u2026", WS_TABSTOP, kPickImage, 500, 131, 96, 28);
    add(L"STATIC", L"&Game folder (1 GB of free space)", 0, kFolderLabel, 24, 172, 440, 18);
    PWSTR local = nullptr;
    std::wstring folder;
    if (SUCCEEDED(SHGetKnownFolderPath(FOLDERID_LocalAppData, 0, nullptr, &local))) folder = std::wstring(local) + L"\\Programs\\Steep Slope Sliders";
    CoTaskMemFree(local);
    add(L"EDIT", folder.c_str(), WS_TABSTOP | ES_AUTOHSCROLL, kFolder, 24, 192, 468, 26);
    add(L"BUTTON", L"Browse\u2026", WS_TABSTOP, kPickFolder, 500, 191, 96, 28);
    add(PROGRESS_CLASSW, L"", 0, kBar, 24, 240, 572, 18);
    SendMessageW(item(kBar), PBM_SETRANGE32, 0, 1000);
    add(L"STATIC", L"The installation takes a few minutes, depending on the PC.", SS_ENDELLIPSIS, kStatus, 24, 266, 572, 20);
    add(L"BUTTON", L"Open the folder", WS_TABSTOP, kOpen, 24, 300, 150, 32);
    add(L"BUTTON", L"Install", WS_TABSTOP | BS_DEFPUSHBUTTON, kInstall, 416, 300, 180, 32);
    refresh();
}

bool open(const std::wstring& what) {
    return (INT_PTR)ShellExecuteW(g_window, nullptr, what.c_str(), nullptr, g_out.c_str(), SW_SHOWNORMAL) > 32;
}

LRESULT CALLBACK on_message(HWND w, UINT m, WPARAM a, LPARAM b) {
    switch (m) {
    case WM_CREATE: g_window = w; build(); DragAcceptFiles(w, TRUE); return 0;
    case WM_CTLCOLORSTATIC: SetBkMode((HDC)a, TRANSPARENT); return (LRESULT)GetSysColorBrush(COLOR_WINDOW);
    case WM_DROPFILES: {
        wchar_t path[1024];
        if (!g_working && DragQueryFileW((HDROP)a, 0, path, 1024)) { g_done = false; SetWindowTextW(item(kImage), path); }
        DragFinish((HDROP)a);
        return 0;
    }
    case WM_COMMAND:
        if (HIWORD(a) == EN_CHANGE) { if (!g_working && item(kInstall)) { g_done = false; refresh(); } return 0; }
        switch (LOWORD(a)) {
        case kPickImage: if (std::wstring p = pick(false); !p.empty()) SetWindowTextW(item(kImage), p.c_str()); break;
        case kPickFolder: if (std::wstring p = pick(true); !p.empty()) SetWindowTextW(item(kFolder), p.c_str()); break;
        case kOpen: open(g_out); break;
        case kInstall: case IDOK:
            if (g_working || !IsWindowEnabled(item(kInstall))) break;
            if (g_done) { if (open(g_out + L"\\SteepSlopeSliders.exe")) DestroyWindow(w); }
            else install();
            break;
        }
        return 0;
    case kLine: said(*(std::wstring*)b); delete (std::wstring*)b; return 0;
    case kEnded: ended((DWORD)a); return 0;
    case WM_CLOSE:
        if (g_working && g_replacing) return 0;
        if (g_working && MessageBoxW(w, L"Stop the installation?", L"Steep Slope Sliders", MB_YESNO | MB_ICONQUESTION) != IDYES) return 0;
        if (g_working && g_replacing) return 0; // the last moment: it ends by itself, and may have come while the question was shown
        if (g_working) stop();
        DestroyWindow(w);
        return 0;
    case WM_DESTROY: PostQuitMessage(0); return 0;
    }
    return DefWindowProcW(w, m, a, b);
}

}  // namespace

// installer.exe [IMAGE [FOLDER [--start]]]: what the window's fields hold at first; --start begins at once
int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR, int show) {
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    wchar_t path[1024];
    GetModuleFileNameW(nullptr, path, 1024);
    g_here = path;
    g_here.erase(g_here.find_last_of(L'\\'));
    INITCOMMONCONTROLSEX controls{sizeof controls, ICC_PROGRESS_CLASS | ICC_STANDARD_CLASSES};
    InitCommonControlsEx(&controls);
    g_dpi = (int)GetDpiForSystem();
    auto font = [](int points, int weight) { return CreateFontW(-MulDiv(points, g_dpi, 72), 0, 0, 0, weight, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI"); };
    g_font = font(9, FW_NORMAL), g_title = font(17, FW_SEMIBOLD);
    WNDCLASSW c{};
    c.lpfnWndProc = on_message, c.hInstance = instance, c.lpszClassName = L"SssInstaller", c.hbrBackground = GetSysColorBrush(COLOR_WINDOW);
    c.hCursor = LoadCursorW(nullptr, IDC_ARROW), c.hIcon = LoadIconW(nullptr, IDI_APPLICATION);
    RegisterClassW(&c);
    const DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
    RECT r{0, 0, px(620), px(352)};
    AdjustWindowRectExForDpi(&r, style, FALSE, 0, (UINT)g_dpi);
    HWND w = CreateWindowExW(0, c.lpszClassName, L"Steep Slope Sliders \u2013 setup", style, CW_USEDEFAULT, CW_USEDEFAULT, r.right - r.left, r.bottom - r.top, nullptr, nullptr, instance, nullptr);
    int n = 0;
    LPWSTR* arguments = CommandLineToArgvW(GetCommandLineW(), &n);
    if (n > 1) SetWindowTextW(item(kImage), arguments[1]);
    if (n > 2) SetWindowTextW(item(kFolder), arguments[2]);
    ShowWindow(w, show);
    if (n > 3 && !wcscmp(arguments[3], L"--start")) PostMessageW(w, WM_COMMAND, kInstall, 0);
    MSG m;
    while (GetMessageW(&m, nullptr, 0, 0) > 0)
        if (!IsDialogMessageW(w, &m)) TranslateMessage(&m), DispatchMessageW(&m);
    return 0;
}
