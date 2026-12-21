// A single bounded CoreBluetooth request. No USB, raw HCI, pairing or GATT server.
// See docs/install.md for the build command and the distinction between a
// successful client callback and evidence from a separate BLE receiver.
#import <Foundation/Foundation.h>
#import <CoreBluetooth/CoreBluetooth.h>
#include <stdio.h>
#include <string.h>

@interface AdvertisingTest : NSObject <CBPeripheralManagerDelegate>
@property BOOL requested;
@property BOOL started;
@property BOOL failed;
@property BOOL stopping;
@end

@implementation AdvertisingTest
- (void)peripheralManagerDidUpdateState:(CBPeripheralManager *)manager {
    printf("Manager state %ld, authorization %ld\n", (long)manager.state,
           (long)CBManager.authorization);
    if (self.stopping || self.failed) return;
    if (manager.state == CBManagerStateUnknown && !self.requested) return;
    if (manager.state != CBManagerStatePoweredOn) {
        self.failed = YES;
        return;
    }
    if (self.requested) return;
    self.requested = YES;
    CBUUID *token = [CBUUID UUIDWithNSUUID:[NSUUID UUID]];
    printf("Ephemeral service %s\n", token.UUIDString.UTF8String);
    [manager startAdvertising:@{ CBAdvertisementDataServiceUUIDsKey: @[token] }];
}

- (void)peripheralManagerDidStartAdvertising:(CBPeripheralManager *)manager
                                       error:(NSError *)error {
    if (self.stopping) return;
    if (error) {
        printf("Start failed in %s with code %ld\n",
               error.domain.UTF8String, (long)error.code);
        self.failed = YES;
        return;
    }
    self.started = YES;
    printf("Start callback succeeded, isAdvertising=%d\n", manager.isAdvertising);
}
@end

static void poll(void) {
    [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.05]];
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc != 2 || strcmp(argv[1], "--advertise")) {
            fprintf(stderr, "Pass --advertise to request a 6-second BLE advertisement.\n");
            return 2;
        }
        setbuf(stdout, NULL);
        AdvertisingTest *test = [AdvertisingTest new];
        CBPeripheralManager *manager = [[CBPeripheralManager alloc]
            initWithDelegate:test queue:nil
            options:@{ CBPeripheralManagerOptionShowPowerAlertKey: @NO }];
        NSTimeInterval deadline = NSProcessInfo.processInfo.systemUptime + 25;
        while (!test.started && !test.failed &&
               NSProcessInfo.processInfo.systemUptime < deadline) poll();
        if (!test.started && !test.failed) puts("Timed out waiting for start");
        if (test.started && !test.failed) {
            deadline = NSProcessInfo.processInfo.systemUptime + 6;
            while (!test.failed && NSProcessInfo.processInfo.systemUptime < deadline) poll();
        }
        BOOL active = test.started && !test.failed && manager.isAdvertising;
        printf("Active at end of interval=%d\n", active);
        test.stopping = YES;
        if (test.requested) {
            [manager stopAdvertising];
            deadline = NSProcessInfo.processInfo.systemUptime + 2;
            do { poll(); } while (manager.isAdvertising &&
                                  NSProcessInfo.processInfo.systemUptime < deadline);
        }
        printf("After cleanup isAdvertising=%d\n", manager.isAdvertising);
        return active && !manager.isAdvertising ? 0 : 1;
    }
}
