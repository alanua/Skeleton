#import "EXOAppDelegate.h"
#import "EXOPanelViewController.h"

@interface EXOAppDelegate ()
@property (strong, nonatomic) EXOPanelViewController *panelController;
@end

@implementation EXOAppDelegate

- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options {
    (void)application;
    (void)options;
    self.window = [[UIWindow alloc] initWithFrame:[UIScreen mainScreen].bounds];
    self.panelController = [[EXOPanelViewController alloc] init];
    self.window.rootViewController = self.panelController;
    [self.window makeKeyAndVisible];
    return YES;
}

- (void)applicationDidBecomeActive:(UIApplication *)application {
    (void)application;
    [self.panelController applyForegroundPolicy];
}

- (void)applicationWillResignActive:(UIApplication *)application {
    (void)application;
    [self.panelController restoreSystemPolicy];
}

- (void)applicationWillTerminate:(UIApplication *)application {
    (void)application;
    [self.panelController restoreSystemPolicy];
}

@end
