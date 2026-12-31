// Servicio propio: lee el Thrustmaster con la API de volantes de Windows y manda su estado a volante.py.
// Tiene que ser un servicio porque a un programa normal Windows solo le da datos si su ventana esta delante.
// Mensaje UDP a 127.0.0.1:8460: "VPC1", conectado u8, giro, acelerador, freno, embrague u16, botones u32.
#include <winsock2.h>
#include <windows.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Foundation.Collections.h>
#include <winrt/Windows.Gaming.Input.h>
#include <string.h>
using namespace winrt::Windows::Gaming::Input;

#pragma pack(push, 1)
struct Message { char magic[4]; UINT8 connected; UINT16 wheel, gas, brake, clutch; UINT32 buttons; };
#pragma pack(pop)

static wchar_t NAME[] = L"VolantePCLector";
static HANDLE stopEvent;
static SERVICE_STATUS_HANDLE statusHandle;

static UINT16 Scale(double v, double lo) {
    double t = (v - lo) / (1 - lo);
    return (UINT16)((t > 0 ? t < 1 ? t : 1 : 0) * 65535 + 0.5);
}

static RacingWheel FindWheel() {
    for (auto const& w : RacingWheel::RacingWheels()) {
        auto raw = RawGameController::FromGameController(w);
        if (raw && raw.HardwareVendorId() == 0x044F) return w;
    }
    return nullptr;
}

static void Loop() {
    winrt::init_apartment();
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa)) return;
    SOCKET s = socket(AF_INET, SOCK_DGRAM, 0);
    sockaddr_in to = {};
    to.sin_family = AF_INET; to.sin_port = htons(8460); to.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    RawGameController::RawGameControllers();  // arranca la deteccion
    RacingWheel wheel{ nullptr };
    Message last = {};
    ULONGLONG sent = 0, looked = 0;
    while (WaitForSingleObject(stopEvent, 4) == WAIT_TIMEOUT) {
        ULONGLONG now = GetTickCount64();
        Message m = { { 'V', 'P', 'C', '1' } };
        try {
            if (now - looked > 1000) { wheel = FindWheel(); looked = now; }
            if (wheel) {
                auto r = wheel.GetCurrentReading();
                m.connected = 1;
                m.wheel = Scale(r.Wheel, -1); m.gas = Scale(r.Throttle, 0);
                m.brake = Scale(r.Brake, 0); m.clutch = Scale(r.Clutch, 0);
                m.buttons = (UINT32)r.Buttons;
            }
        } catch (winrt::hresult_error const&) { wheel = nullptr; m.connected = 0; }
        if (memcmp(&m, &last, sizeof m) || now - sent > 400) {
            sendto(s, (const char*)&m, sizeof m, 0, (sockaddr*)&to, sizeof to);
            last = m; sent = now;
        }
    }
    closesocket(s);
    WSACleanup();
}

static void Status(DWORD state) {
    SERVICE_STATUS st = { SERVICE_WIN32_OWN_PROCESS, state, state == SERVICE_RUNNING ? (DWORD)SERVICE_ACCEPT_STOP : 0 };
    SetServiceStatus(statusHandle, &st);
}

static void WINAPI Control(DWORD code) {
    if (code == SERVICE_CONTROL_STOP) { Status(SERVICE_STOP_PENDING); SetEvent(stopEvent); }
}

static void WINAPI ServiceMain(DWORD, LPWSTR*) {
    statusHandle = RegisterServiceCtrlHandlerW(NAME, Control);
    Status(SERVICE_RUNNING);
    Loop();
    Status(SERVICE_STOPPED);
}

int wmain(int argc, wchar_t**) {
    stopEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    if (argc > 1) { Loop(); return 0; }  // cualquier argumento: en consola, para pruebas
    SERVICE_TABLE_ENTRYW table[] = { { NAME, ServiceMain }, { nullptr, nullptr } };
    return StartServiceCtrlDispatcherW(table) ? 0 : (int)GetLastError();
}
