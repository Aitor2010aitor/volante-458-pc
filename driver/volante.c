// Driver propio: volante HID virtual en modo usuario (UMDF 2, bajo mshidumdf.sys).
// volante.py escribe el informe 2 (salida) y el driver lo publica como informe 1 (entrada).
#define WIN32_NO_STATUS
#include <windows.h>
#undef WIN32_NO_STATUS
#include <ntstatus.h>
#include <wdf.h>
#include <hidport.h>

#define REPORT_IN  1
#define REPORT_OUT 2

#pragma pack(push, 1)
typedef struct {
    UCHAR  id;
    USHORT steer;    // 0..65535, centro 32768
    USHORT gas;      // 0..65535
    USHORT brake;    // 0..65535
    UCHAR  hat;      // 0..7, 8 = suelta
    USHORT buttons;  // 16 botones
} WHEEL_REPORT;
#pragma pack(pop)

typedef struct {
    WDFQUEUE     pending;   // lecturas en espera de datos nuevos
    WDFWAITLOCK  lock;
    WHEEL_REPORT state;
    BOOLEAN      fresh;     // hay un estado que nadie ha leido todavia
} DEVICE_CONTEXT;
WDF_DECLARE_CONTEXT_TYPE_WITH_NAME(DEVICE_CONTEXT, GetContext)

static const UCHAR ReportDescriptor[] = {
    0x05, 0x01, 0x09, 0x04, 0xA1, 0x01,              // Generic Desktop, Joystick, Application
    0x85, REPORT_IN,
    0x15, 0x00, 0x27, 0xFF, 0xFF, 0x00, 0x00,        //   0..65535
    0x75, 0x10, 0x95, 0x03,
    0x09, 0x30, 0x09, 0x31, 0x09, 0x32, 0x81, 0x02,  //   X giro, Y acelerador, Z freno
    0x09, 0x39, 0x25, 0x07, 0x35, 0x00, 0x46, 0x3B, 0x01, 0x65, 0x14,
    0x75, 0x04, 0x95, 0x01, 0x81, 0x42,              //   cruceta con posicion nula
    0x65, 0x00, 0x45, 0x00, 0x75, 0x04, 0x81, 0x03,  //   relleno
    0x05, 0x09, 0x19, 0x01, 0x29, 0x10, 0x25, 0x01,
    0x75, 0x01, 0x95, 0x10, 0x81, 0x02,              //   16 botones
    0x06, 0x00, 0xFF, 0x09, 0x01, 0x85, REPORT_OUT,
    0x26, 0xFF, 0x00, 0x75, 0x08, 0x95, sizeof(WHEEL_REPORT) - 1,
    0x91, 0x02,                                      //   datos que llegan de volante.py
    0xC0
};

static const HID_DESCRIPTOR HidDescriptor = {
    0x09, 0x21, 0x0100, 0x00, 0x01, { { 0x22, sizeof(ReportDescriptor) } }
};

DRIVER_INITIALIZE DriverEntry;
static EVT_WDF_DRIVER_DEVICE_ADD OnDeviceAdd;
static EVT_WDF_IO_QUEUE_IO_DEVICE_CONTROL OnIoctl;

NTSTATUS DriverEntry(PDRIVER_OBJECT driver, PUNICODE_STRING path)
{
    WDF_DRIVER_CONFIG config;
    WDF_DRIVER_CONFIG_INIT(&config, OnDeviceAdd);
    return WdfDriverCreate(driver, path, WDF_NO_OBJECT_ATTRIBUTES, &config, WDF_NO_HANDLE);
}

static NTSTATUS OnDeviceAdd(WDFDRIVER driver, PWDFDEVICE_INIT init)
{
    WDF_OBJECT_ATTRIBUTES attributes;
    WDF_IO_QUEUE_CONFIG queue;
    WDFDEVICE device;
    DEVICE_CONTEXT* ctx;
    NTSTATUS status;
    UNREFERENCED_PARAMETER(driver);

    WdfFdoInitSetFilter(init);
    WDF_OBJECT_ATTRIBUTES_INIT_CONTEXT_TYPE(&attributes, DEVICE_CONTEXT);
    status = WdfDeviceCreate(&init, &attributes, &device);
    if (!NT_SUCCESS(status)) return status;

    ctx = GetContext(device);
    ctx->state.id = REPORT_IN;
    ctx->state.steer = 32768;
    ctx->state.hat = 8;
    ctx->fresh = TRUE;

    WDF_OBJECT_ATTRIBUTES_INIT(&attributes);
    attributes.ParentObject = device;
    status = WdfWaitLockCreate(&attributes, &ctx->lock);
    if (!NT_SUCCESS(status)) return status;

    WDF_IO_QUEUE_CONFIG_INIT(&queue, WdfIoQueueDispatchManual);
    status = WdfIoQueueCreate(device, &queue, WDF_NO_OBJECT_ATTRIBUTES, &ctx->pending);
    if (!NT_SUCCESS(status)) return status;

    WDF_IO_QUEUE_CONFIG_INIT_DEFAULT_QUEUE(&queue, WdfIoQueueDispatchParallel);
    queue.EvtIoDeviceControl = OnIoctl;
    return WdfIoQueueCreate(device, &queue, WDF_NO_OBJECT_ATTRIBUTES, WDF_NO_HANDLE);
}

static NTSTATUS Reply(WDFREQUEST request, const void* data, size_t size)
{
    WDFMEMORY memory;
    size_t room;
    NTSTATUS status = WdfRequestRetrieveOutputMemory(request, &memory);
    if (!NT_SUCCESS(status)) return status;
    WdfMemoryGetBuffer(memory, &room);
    if (room < size) return STATUS_INVALID_BUFFER_SIZE;
    status = WdfMemoryCopyFromBuffer(memory, 0, (void*)data, size);
    if (NT_SUCCESS(status)) WdfRequestSetInformation(request, size);
    return status;
}

static NTSTATUS ReplyString(WDFREQUEST request)
{
    ULONG* input;
    const WCHAR* text;
    NTSTATUS status = WdfRequestRetrieveInputBuffer(request, sizeof(ULONG), (void**)&input, NULL);
    if (!NT_SUCCESS(status)) return status;
    switch (*input & 0xFFFF) {
    case HID_STRING_ID_IMANUFACTURER: text = L"Volante PC"; break;
    case HID_STRING_ID_IPRODUCT:      text = L"Volante PC (virtual)"; break;
    case HID_STRING_ID_ISERIALNUMBER: text = L"0001"; break;
    default: return STATUS_INVALID_PARAMETER;
    }
    return Reply(request, text, (wcslen(text) + 1) * sizeof(WCHAR));
}

// En UMDF el informe llega en el bufer de entrada y su id como longitud del de salida.
static NTSTATUS AcceptReport(DEVICE_CONTEXT* ctx, WDFREQUEST request)
{
    WHEEL_REPORT* in;
    WHEEL_REPORT next;
    WDFREQUEST read;
    size_t size;
    NTSTATUS status = WdfRequestRetrieveInputBuffer(request, sizeof(WHEEL_REPORT), (void**)&in, &size);
    if (!NT_SUCCESS(status)) return status;
    if (in->id != REPORT_OUT) return STATUS_INVALID_PARAMETER;

    WdfWaitLockAcquire(ctx->lock, NULL);
    next = *in;
    next.id = REPORT_IN;
    next.hat = next.hat > 7 ? 8 : next.hat;
    ctx->state = next;
    ctx->fresh = TRUE;
    while (NT_SUCCESS(WdfIoQueueRetrieveNextRequest(ctx->pending, &read))) {
        WdfRequestComplete(read, Reply(read, &next, sizeof(next)));
        ctx->fresh = FALSE;
    }
    WdfWaitLockRelease(ctx->lock);
    WdfRequestSetInformation(request, sizeof(WHEEL_REPORT));
    return STATUS_SUCCESS;
}

static VOID OnIoctl(WDFQUEUE queue, WDFREQUEST request, size_t outLen, size_t inLen, ULONG code)
{
    DEVICE_CONTEXT* ctx = GetContext(WdfIoQueueGetDevice(queue));
    HID_DEVICE_ATTRIBUTES id = { sizeof(id), 0x1209, 0x0001, 0x0100 };  // pid.codes, PID de pruebas
    NTSTATUS status;
    UNREFERENCED_PARAMETER(outLen);
    UNREFERENCED_PARAMETER(inLen);

    switch (code) {
    case IOCTL_HID_GET_DEVICE_DESCRIPTOR:
        status = Reply(request, &HidDescriptor, sizeof(HidDescriptor)); break;
    case IOCTL_HID_GET_REPORT_DESCRIPTOR:
        status = Reply(request, ReportDescriptor, sizeof(ReportDescriptor)); break;
    case IOCTL_HID_GET_DEVICE_ATTRIBUTES:
        status = Reply(request, &id, sizeof(id)); break;
    case IOCTL_HID_GET_STRING:
        status = ReplyString(request); break;
    case IOCTL_HID_WRITE_REPORT:
    case IOCTL_UMDF_HID_SET_OUTPUT_REPORT:
        status = AcceptReport(ctx, request); break;
    case IOCTL_UMDF_HID_GET_INPUT_REPORT:
        WdfWaitLockAcquire(ctx->lock, NULL);
        status = Reply(request, &ctx->state, sizeof(ctx->state));
        WdfWaitLockRelease(ctx->lock);
        break;
    case IOCTL_HID_READ_REPORT:
        WdfWaitLockAcquire(ctx->lock, NULL);
        if (ctx->fresh) {
            status = Reply(request, &ctx->state, sizeof(ctx->state));
            ctx->fresh = FALSE;
        } else {
            status = WdfRequestForwardToIoQueue(request, ctx->pending);
            if (NT_SUCCESS(status)) {
                WdfWaitLockRelease(ctx->lock);
                return;
            }
        }
        WdfWaitLockRelease(ctx->lock);
        break;
    default:
        status = STATUS_NOT_IMPLEMENTED;
    }
    WdfRequestComplete(request, status);
}
