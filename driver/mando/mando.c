// Driver propio: mando de Xbox virtual en modo usuario (UMDF 2).
// volante.py escribe el estado (12 bytes, como XINPUT_GAMEPAD) y los juegos lo
// leen por la misma interfaz que usa Windows con un mando de Xbox 360.
#define WIN32_NO_STATUS
#include <windows.h>
#undef WIN32_NO_STATUS
#include <ntstatus.h>
#include <initguid.h>
#include <wdf.h>

DEFINE_GUID(GUID_XUSB, 0xEC87F1E3, 0xC13B, 0x4100, 0xB5, 0xF7, 0x8B, 0x84, 0xD5, 0x42, 0x60, 0xCB);
DEFINE_GUID(GUID_FEED, 0x6D1B6E0F, 0x6C1C, 0x4B5E, 0x9A, 0x57, 0x0C, 0x3F, 0x2A, 0x7B, 0x9E, 0x41);

#define XUSB_GET_INFORMATION  0x80006000
#define XUSB_GET_CAPABILITIES 0x8000E004
#define XUSB_GET_LED          0x8000E008
#define XUSB_GET_STATE        0x8000E00C
#define XUSB_SET_STATE        0x8000A010
#define XUSB_WAIT_GUIDE       0x8000E014
#define XUSB_GET_BATTERY      0x8000E018
#define XUSB_WAIT_INPUT       0x8000E3AC
#define FEED_LOG              0x8000E800   // diagnostico: peticiones recibidas

#define VERSION 0x0103
#define REVISION 0x0458   // propia: asi programa.py distingue este mando de otros

#pragma pack(push, 1)
typedef struct { USHORT buttons; UCHAR lt, rt; SHORT lx, ly, rx, ry; } PAD;
typedef struct { USHORT version; UCHAR count, r0; ULONG r1; USHORT vid, pid; } INFORMATION;
typedef struct { USHORT version; UCHAR type, subtype; PAD pad; ULONG r0; USHORT r1; UCHAR left, right; } CAPABILITIES;
// Version 0x0102, la que piden Windows.Gaming.Input y XInputGetCapabilitiesEx.
typedef struct {
    USHORT version; UCHAR type, subtype; USHORT flags, vid, pid, revision; ULONG id;
    PAD pad; ULONG r0; USHORT r1; UCHAR left, right;
} CAPABILITIES_EX;
typedef struct {
    USHORT version; UCHAR connected, r0, input; ULONG packet; UCHAR r1, size;
    PAD pad; ULONG r2; USHORT r3;
} STATE;
typedef struct { USHORT version; UCHAR led; } LED;
typedef struct { USHORT version; UCHAR type, level; } BATTERY;
typedef struct { ULONG code, in, out, count; } ENTRY;
#pragma pack(pop)
C_ASSERT(sizeof(PAD) == 12);
C_ASSERT(sizeof(INFORMATION) == 12);
C_ASSERT(sizeof(CAPABILITIES) == 24);
C_ASSERT(sizeof(CAPABILITIES_EX) == 36);
C_ASSERT(sizeof(STATE) == 29);

typedef struct {
    WDFQUEUE      inputs, guides;   // esperas de datos nuevos y del boton Guia
    WDFWAITLOCK   lock, showLock;
    BOOLEAN       created, shown;   // la interfaz que ven los juegos; con showLock
    WDFFILEOBJECT feeder;           // quien envia el volante
    PAD           pad;
    ULONG         packet;
    UCHAR         led;
    ENTRY         log[32];
} DEVICE_CONTEXT;
WDF_DECLARE_CONTEXT_TYPE_WITH_NAME(DEVICE_CONTEXT, GetContext)

typedef struct { ULONG seen; } READER;  // ultimo paquete entregado a cada programa
WDF_DECLARE_CONTEXT_TYPE_WITH_NAME(READER, GetReader)

DRIVER_INITIALIZE DriverEntry;
static EVT_WDF_DRIVER_DEVICE_ADD OnDeviceAdd;
static EVT_WDF_IO_QUEUE_IO_DEVICE_CONTROL OnIoctl;
static EVT_WDF_IO_QUEUE_IO_WRITE OnWrite;
static EVT_WDF_FILE_CLEANUP OnCleanup;

NTSTATUS DriverEntry(PDRIVER_OBJECT driver, PUNICODE_STRING path)
{
    WDF_DRIVER_CONFIG config;
    WDF_DRIVER_CONFIG_INIT(&config, OnDeviceAdd);
    return WdfDriverCreate(driver, path, WDF_NO_OBJECT_ATTRIBUTES, &config, WDF_NO_HANDLE);
}

static NTSTATUS OnDeviceAdd(WDFDRIVER driver, PWDFDEVICE_INIT init)
{
    WDF_OBJECT_ATTRIBUTES attributes;
    WDF_FILEOBJECT_CONFIG file;
    WDF_IO_QUEUE_CONFIG queue;
    WDFDEVICE device;
    DEVICE_CONTEXT* ctx;
    NTSTATUS status;
    UNREFERENCED_PARAMETER(driver);

    WDF_FILEOBJECT_CONFIG_INIT(&file, WDF_NO_EVENT_CALLBACK, WDF_NO_EVENT_CALLBACK, OnCleanup);
    WDF_OBJECT_ATTRIBUTES_INIT_CONTEXT_TYPE(&attributes, READER);
    WdfDeviceInitSetFileObjectConfig(init, &file, &attributes);
    WDF_OBJECT_ATTRIBUTES_INIT_CONTEXT_TYPE(&attributes, DEVICE_CONTEXT);
    status = WdfDeviceCreate(&init, &attributes, &device);
    if (!NT_SUCCESS(status)) return status;
    ctx = GetContext(device);
    ctx->packet = 1;

    WDF_OBJECT_ATTRIBUTES_INIT(&attributes);
    attributes.ParentObject = device;
    status = WdfWaitLockCreate(&attributes, &ctx->lock);
    if (!NT_SUCCESS(status)) return status;
    status = WdfWaitLockCreate(&attributes, &ctx->showLock);
    if (!NT_SUCCESS(status)) return status;

    WDF_IO_QUEUE_CONFIG_INIT(&queue, WdfIoQueueDispatchManual);
    status = WdfIoQueueCreate(device, &queue, WDF_NO_OBJECT_ATTRIBUTES, &ctx->inputs);
    if (!NT_SUCCESS(status)) return status;
    status = WdfIoQueueCreate(device, &queue, WDF_NO_OBJECT_ATTRIBUTES, &ctx->guides);
    if (!NT_SUCCESS(status)) return status;

    WDF_IO_QUEUE_CONFIG_INIT_DEFAULT_QUEUE(&queue, WdfIoQueueDispatchParallel);
    queue.EvtIoDeviceControl = OnIoctl;
    queue.EvtIoWrite = OnWrite;
    status = WdfIoQueueCreate(device, &queue, WDF_NO_OBJECT_ATTRIBUTES, WDF_NO_HANDLE);
    if (!NT_SUCCESS(status)) return status;

    return WdfDeviceCreateDeviceInterface(device, &GUID_FEED, NULL);
}

// El mando solo existe para los juegos mientras el programa esta conectado. Asi se
// puede quitar aunque Steam lo tenga abierto, cosa que impide desactivar el dispositivo.
static NTSTATUS Show(WDFDEVICE device)
{
    DEVICE_CONTEXT* ctx = GetContext(device);
    NTSTATUS status = STATUS_SUCCESS;
    BOOLEAN show;
    WdfWaitLockAcquire(ctx->showLock, NULL);
    WdfWaitLockAcquire(ctx->lock, NULL);
    show = ctx->feeder != NULL;
    WdfWaitLockRelease(ctx->lock);
    if (show && !ctx->created) {
        status = WdfDeviceCreateDeviceInterface(device, &GUID_XUSB, NULL);
        ctx->created = NT_SUCCESS(status);
    }
    if (ctx->created && show != ctx->shown) {
        WdfDeviceSetDeviceInterfaceState(device, &GUID_XUSB, NULL, show);
        ctx->shown = show;
    }
    WdfWaitLockRelease(ctx->showLock);
    return status;
}

static NTSTATUS Reply(WDFREQUEST request, const void* data, size_t size)
{
    void* out;
    NTSTATUS status = WdfRequestRetrieveOutputBuffer(request, size, &out, NULL);
    if (!NT_SUCCESS(status)) return status;
    memcpy(out, data, size);
    WdfRequestSetInformation(request, size);
    return STATUS_SUCCESS;
}

static STATE Snapshot(const DEVICE_CONTEXT* ctx)
{
    STATE s = { VERSION, 1 };
    s.packet = ctx->packet;
    s.size = 20;
    s.pad = ctx->pad;
    return s;
}

static NTSTATUS Deliver(DEVICE_CONTEXT* ctx, WDFREQUEST wait)
{
    STATE s = Snapshot(ctx);
    GetReader(WdfRequestGetFileObject(wait))->seen = ctx->packet;
    return Reply(wait, &s, sizeof(s));
}

// Con el cerrojo cogido.
static void Publish(DEVICE_CONTEXT* ctx, const PAD* pad)
{
    WDFREQUEST wait;
    if (!memcmp(&ctx->pad, pad, sizeof(PAD))) return;
    ctx->pad = *pad;
    ctx->packet++;
    while (NT_SUCCESS(WdfIoQueueRetrieveNextRequest(ctx->inputs, &wait)))
        WdfRequestComplete(wait, Deliver(ctx, wait));
}

static VOID OnWrite(WDFQUEUE queue, WDFREQUEST request, size_t length)
{
    DEVICE_CONTEXT* ctx = GetContext(WdfIoQueueGetDevice(queue));
    PAD* pad = NULL;
    BOOLEAN first;
    NTSTATUS status = length == sizeof(PAD)
        ? WdfRequestRetrieveInputBuffer(request, sizeof(PAD), (void**)&pad, NULL) : STATUS_INVALID_PARAMETER;
    if (NT_SUCCESS(status)) {
        WdfWaitLockAcquire(ctx->lock, NULL);
        first = ctx->feeder == NULL;
        ctx->feeder = WdfRequestGetFileObject(request);
        Publish(ctx, pad);
        WdfWaitLockRelease(ctx->lock);
        if (first) status = Show(WdfIoQueueGetDevice(queue));
        WdfRequestSetInformation(request, sizeof(PAD));
    }
    WdfRequestComplete(request, status);
}

// Si se cierra el programa, se suelta todo (el coche no se queda acelerando) y el mando desaparece.
static VOID OnCleanup(WDFFILEOBJECT file)
{
    static const PAD neutral = { 0 };
    DEVICE_CONTEXT* ctx = GetContext(WdfFileObjectGetDevice(file));
    WDFREQUEST wait;
    BOOLEAN last;
    WdfWaitLockAcquire(ctx->lock, NULL);
    last = ctx->feeder == file;
    if (last) {
        ctx->feeder = NULL;
        Publish(ctx, &neutral);
        while (NT_SUCCESS(WdfIoQueueRetrieveNextRequest(ctx->inputs, &wait)))
            WdfRequestComplete(wait, STATUS_DEVICE_NOT_CONNECTED);
        while (NT_SUCCESS(WdfIoQueueRetrieveNextRequest(ctx->guides, &wait)))
            WdfRequestComplete(wait, STATUS_DEVICE_NOT_CONNECTED);
    }
    WdfWaitLockRelease(ctx->lock);
    if (last) Show(WdfFileObjectGetDevice(file));
}

static void Note(DEVICE_CONTEXT* ctx, ULONG code, size_t in, size_t out)
{
    for (int i = 0; i < ARRAYSIZE(ctx->log); i++) {
        ENTRY* e = &ctx->log[i];
        if (e->count && (e->code != code || e->in != in || e->out != out)) continue;
        e->code = code; e->in = (ULONG)in; e->out = (ULONG)out; e->count++;
        return;
    }
}

static VOID OnIoctl(WDFQUEUE queue, WDFREQUEST request, size_t outLen, size_t inLen, ULONG code)
{
    static const INFORMATION info = { VERSION, 1, 0, 0, 0x045E, 0x028E };
    static const CAPABILITIES caps = { VERSION, 1, 1, { 0xF3FF, 255, 255, -64, -64, -64, -64 }, 0, 0, 255, 255 };
    static const CAPABILITIES_EX capsEx = { 0x0102, 1, 1, 0, 0x045E, 0x028E, REVISION, 0,
        { 0xF3FF, 255, 255, -64, -64, -64, -64 }, 0, 0, 255, 255 };
    static const BATTERY battery = { VERSION, 1, 3 };  // con cable, lleno
    DEVICE_CONTEXT* ctx = GetContext(WdfIoQueueGetDevice(queue));
    NTSTATUS status;
    STATE state;
    LED led = { VERSION, 0 };
    UCHAR* in;

    WdfWaitLockAcquire(ctx->lock, NULL);
    if (code != FEED_LOG) Note(ctx, code, inLen, outLen);
    if (!ctx->feeder && code != FEED_LOG) {  // un juego que aun no ha soltado el mando retirado
        WdfWaitLockRelease(ctx->lock);
        WdfRequestComplete(request, STATUS_DEVICE_NOT_CONNECTED);
        return;
    }
    switch (code) {
    case XUSB_GET_INFORMATION:  status = Reply(request, &info, sizeof(info)); break;
    case XUSB_GET_CAPABILITIES: 
        status = outLen >= sizeof(capsEx) ? Reply(request, &capsEx, sizeof(capsEx)) : Reply(request, &caps, sizeof(caps));
        break;
    case XUSB_GET_BATTERY:      status = Reply(request, &battery, sizeof(battery)); break;
    case FEED_LOG:              status = Reply(request, ctx->log, sizeof(ctx->log)); break;
    case XUSB_GET_LED:
        led.led = ctx->led;
        status = Reply(request, &led, sizeof(led));
        break;
    case XUSB_GET_STATE:
        state = Snapshot(ctx);
        status = Reply(request, &state, sizeof(state));
        break;
    case XUSB_SET_STATE:  // indice, luz, vibracion izquierda y derecha, que cambia
        status = WdfRequestRetrieveInputBuffer(request, 5, (void**)&in, NULL);
        if (NT_SUCCESS(status) && (in[4] & 1)) ctx->led = in[1];
        break;
    case XUSB_WAIT_INPUT:  // si hubo cambios desde la ultima entrega, se contesta ya
        if (GetReader(WdfRequestGetFileObject(request))->seen != ctx->packet) {
            status = Deliver(ctx, request);
            break;
        }
        // fallthrough
    case XUSB_WAIT_GUIDE:
        status = WdfRequestForwardToIoQueue(request, code == XUSB_WAIT_INPUT ? ctx->inputs : ctx->guides);
        if (NT_SUCCESS(status)) {
            WdfWaitLockRelease(ctx->lock);
            return;
        }
        break;
    default: status = STATUS_INVALID_DEVICE_REQUEST;
    }
    WdfWaitLockRelease(ctx->lock);
    WdfRequestComplete(request, status);
}
