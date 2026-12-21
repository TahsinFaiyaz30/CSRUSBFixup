// No controller access. Exercise the installed instruction sequences on a fake vtable.
#include <IOKit/usb/IOUSBLib.h>
#include <cassert>
#include <cstdio>
#include <string>
#include "PatchSites.hpp"
using namespace csrusb;
using U = IOUSBDeviceInterface942;
static_assert(offsetof(U, USBDeviceOpenSeize)==0xe8 && offsetof(U, GetDeviceVendor)==0x68 &&
              offsetof(U, GetDeviceProduct)==0x70 && offsetof(U, GetDeviceReleaseNumber)==0x78 &&
              offsetof(U, USBDeviceSuspend)==0x100 && offsetof(U, CreateInterfaceIterator)==0xe0,"USB ABI");
struct Device {
    uint32_t open, pad[4];
    uint16_t vendor, product, mode, spare[3];
    U **usb;
    void *interfaces[2];
};
static_assert(offsetof(Device,usb)==32 && offsetof(Device,vendor)==20,"device ABI");
extern "C" uint32_t openStart(Device *);
extern "C" uint32_t testConfigure(Device *);
static U table, *api=&table;
static std::string sequence;
static unsigned vid=0xa12, pid=1, rev=0x8891;
static char fail;
static IOReturn step(void *self,char c) {
    assert(self==&api);
    sequence+=c;
    return c==fail ? kIOReturnNotResponding : kIOReturnSuccess;
}
extern "C" int testWait(unsigned us) {
    assert(us==200000);
    sequence+='W';
    return -1; // interrupted delay must still resume
}
static void trial(char failure, const char *expected, uint32_t status) {
    fail=failure;
    sequence.clear();
    Device d={};
    d.usb=&api;
    uint32_t result=openStart(&d);
    assert(d.open==(failure!='O'));
    if (!result) result=testConfigure(&d);
    assert(result==status && sequence==expected);
}
int main() {
    const auto *p=reinterpret_cast<const uint8_t *>(openStart);
    int32_t disp;
    memcpy(&disp,kEditUsbOpen+0x65-7,4);
    assert(0xcf8bd+0x69+disp==0x7e5986 && p[0x64]==0xe8);
    assert(!memcmp(p,kCtxUsbOpen,7));
    assert(!memcmp(p+7,kEditUsbOpen,0x65-7));
    assert(!memcmp(p+0x69,kEditUsbOpen+0x69-7,0x79-0x69));
    assert(!memcmp(p+0x23b,kCtxUsbStart+17,21));
    assert(!memcmp(p+0x250,kEditUsbStart,sizeof kEditUsbStart));
    table.USBDeviceOpenSeize=[](void *p){return step(p,'O');};
    table.GetDeviceVendor=[](void *p,UInt16 *v){*v=vid;return step(p,'V');};
    table.GetDeviceProduct=[](void *p,UInt16 *v){*v=pid;return step(p,'P');};
    table.GetDeviceReleaseNumber=[](void *p,UInt16 *v){*v=rev;return step(p,'B');};
    table.USBDeviceSuspend=[](void *p,Boolean s){return step(p,s?'S':'R');};
    table.CreateInterfaceIterator=[](void *p,IOUSBFindInterfaceRequest *r,io_iterator_t *i){
        assert(!*i && r->bInterfaceClass==0xffff && r->bInterfaceSubClass==1 &&
               r->bInterfaceProtocol==1 && r->bAlternateSetting==0xffff);
        return step(p,'I');
    };
    trial(0,"OVPBSWRI",256);
    for (const char *s:{"O","OV","OVP","OVPB","OVPBS","OVPBSWR","OVPBSWRI"}) {
        char c=s[strlen(s)-1];
        trial(c,s,c=='P'||c=='V'?kIOReturnError:kIOReturnNotResponding);
    }
    rev=0x8890; trial(0,"OVPBI",256);
    rev=0x8891; pid=2; trial(0,"OVPI",256);
    vid=0x5ac;
    for (pid=0;pid<=65535;pid++)
        trial(0,"OVPI",pid==0x8290||pid==0x8291||pid==0x8294||pid==0x8296?0x302:256);
    puts("PASS USB startup bytes, ABI, failure propagation, device selection, all Apple products");
}
