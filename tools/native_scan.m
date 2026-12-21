// A single 12 s CoreBluetooth scan. Keep only callback counts and timestamps.
// No connection requests, service discovery, Classic inquiry or raw USB access.
#import <Foundation/Foundation.h>
#import <CoreBluetooth/CoreBluetooth.h>

@interface ScanObserver : NSObject <CBCentralManagerDelegate>
@property BOOL available;
@property BOOL failed;
@property BOOL collecting;
@property NSUInteger count;
@property double first;
@property double last;
@end

@implementation ScanObserver
- (void)centralManagerDidUpdateState:(CBCentralManager *)manager {
    printf("State %ld authorization %ld\n", (long)manager.state, (long)CBManager.authorization);
    if (manager.state == CBManagerStatePoweredOn) self.available = YES;
    else if (self.available || manager.state != CBManagerStateUnknown) self.failed = YES;
}

- (void)centralManager:(CBCentralManager *)manager didDiscoverPeripheral:(CBPeripheral *)peripheral
     advertisementData:(NSDictionary<NSString *,id> *)data RSSI:(NSNumber *)rssi {
    (void)manager; (void)peripheral; (void)data; (void)rssi;
    if (!self.collecting) return;
    self.last = NSDate.date.timeIntervalSince1970;
    if (!self.count++) self.first = self.last;
}
@end

static void poll(void) {
    [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.05]];
}

int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc != 2 || strcmp(argv[1], "--scan")) {
            fprintf(stderr, "Usage: %s --scan\n", argv[0]);
            return 2;
        }
        setbuf(stdout, NULL);
        ScanObserver *observer = [ScanObserver new];
        CBCentralManager *manager = [[CBCentralManager alloc]
            initWithDelegate:observer queue:nil
            options:@{CBCentralManagerOptionShowPowerAlertKey: @NO}];
        double deadline = NSProcessInfo.processInfo.systemUptime + 20;
        while (!observer.available && !observer.failed &&
               NSProcessInfo.processInfo.systemUptime < deadline) poll();
        if (!observer.available || observer.failed) return 3;
        printf("Scan begin %.3f\n", NSDate.date.timeIntervalSince1970);
        observer.collecting = YES;
        [manager scanForPeripheralsWithServices:nil
                                       options:@{CBCentralManagerScanOptionAllowDuplicatesKey: @YES}];
        deadline = NSProcessInfo.processInfo.systemUptime + 12;
        while (!observer.failed && NSProcessInfo.processInfo.systemUptime < deadline) poll();
        observer.collecting = NO;
        [manager stopScan];
        printf("Scan end %.3f callbacks %lu first %.3f last %.3f\n",
               NSDate.date.timeIntervalSince1970, (unsigned long)observer.count,
               observer.first, observer.last);
        return observer.failed ? 4 : observer.count ? 0 : 5;
    }
}
