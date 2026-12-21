// A single bounded CoreBluetooth request. No USB, raw HCI, pairing or GATT server.
// A zero exit code describes the client request and cleanup only.
// See docs/install.md for the build command and the distinction between a
// successful client callback and evidence from a separate BLE receiver.
#import <Foundation/Foundation.h>
#import <CoreBluetooth/CoreBluetooth.h>
#include <stdio.h>
#include <string.h>

@interface AdvertisingTest : NSObject <CBPeripheralManagerDelegate>
@property (strong) NSUUID *receiverToken;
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
    CBUUID *token = [CBUUID UUIDWithNSUUID:self.receiverToken ?: [NSUUID UUID]];
    printf("Ephemeral service %s\n", token.UUIDString.UTF8String);
    NSMutableDictionary *payload = [@{ CBAdvertisementDataServiceUUIDsKey: @[token] } mutableCopy];
    if (self.receiverToken) {
        NSString *name = [@"CSR" stringByAppendingString:[token.UUIDString substringToIndex:4]];
        printf("Requested local name %s\n", name.UTF8String);
        payload[CBAdvertisementDataLocalNameKey] = name;
    }
    printf("Request epoch %.3f\n", NSDate.date.timeIntervalSince1970);
    [manager startAdvertising:payload];
}

- (void)peripheralManagerDidStartAdvertising:(CBPeripheralManager *)manager
                                       error:(NSError *)error {
    if (self.stopping) return;
    printf("Callback epoch %.3f\n", NSDate.date.timeIntervalSince1970);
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
        NSUUID *receiverToken = nil;
        if (argc == 3 && !strcmp(argv[1], "--receiver-test")) {
            receiverToken = [[NSUUID alloc] initWithUUIDString:[NSString stringWithUTF8String:argv[2]]];
            if (!receiverToken || strcmp(receiverToken.UUIDString.UTF8String, argv[2]) ||
                argv[2][14] != '4' || !strchr("89AB", argv[2][19])) {
                fprintf(stderr, "Use a fresh uppercase v4 service UUID from uuidgen.\n");
                return 2;
            }
        } else if (argc != 2 || strcmp(argv[1], "--advertise")) {
            fprintf(stderr, "Usage: %s --advertise (6 s) or --receiver-test UUID (45 s)\n", argv[0]);
            return 2;
        }
        setbuf(stdout, NULL);
        AdvertisingTest *test = [AdvertisingTest new];
        test.receiverToken = receiverToken;
        CBPeripheralManager *manager = [[CBPeripheralManager alloc]
            initWithDelegate:test queue:nil
            options:@{ CBPeripheralManagerOptionShowPowerAlertKey: @NO }];
        NSTimeInterval deadline = NSProcessInfo.processInfo.systemUptime + 25;
        while (!test.started && !test.failed &&
               NSProcessInfo.processInfo.systemUptime < deadline) poll();
        if (!test.started && !test.failed) puts("Timed out waiting for start");
        if (test.started && !test.failed) {
            deadline = NSProcessInfo.processInfo.systemUptime + (receiverToken ? 45 : 6);
            while (!test.failed && NSProcessInfo.processInfo.systemUptime < deadline) poll();
        }
        BOOL active = test.started && !test.failed && manager.isAdvertising;
        printf("Active at end of interval=%d\n", active);
        test.stopping = YES;
        if (test.requested) {
            printf("Stop epoch %.3f\n", NSDate.date.timeIntervalSince1970);
            [manager stopAdvertising];
            deadline = NSProcessInfo.processInfo.systemUptime + 2;
            do { poll(); } while (manager.isAdvertising &&
                                  NSProcessInfo.processInfo.systemUptime < deadline);
        }
        printf("After cleanup isAdvertising=%d\n", manager.isAdvertising);
        return active && !manager.isAdvertising ? 0 : 1;
    }
}
