#import "EXOPanelPolicy.h"
#import <math.h>

static const CGFloat EXOMinimumVisibleBrightness = 0.02;

@interface EXOPanelPolicy ()
@property (nonatomic) CGFloat preferredBrightness;
@property (nonatomic) BOOL keepsDisplayAwake;
@property (nonatomic, getter=isLocallyBlanked) BOOL locallyBlanked;
@property (nonatomic) CGFloat originalBrightness;
@property (nonatomic) BOOL originalIdleTimerDisabled;
@property (nonatomic) BOOL hasSavedSystemPolicy;
@property (nonatomic, weak) UIScreen *screen;
@property (nonatomic, weak) UIApplication *application;
@end

@implementation EXOPanelPolicy

- (instancetype)initWithScreen:(UIScreen *)screen application:(UIApplication *)application {
    self = [super init];
    if (self) {
        _screen = screen;
        _application = application;
        _preferredBrightness = 0.65;
        _keepsDisplayAwake = YES;
    }
    return self;
}

- (NSDictionary *)applyAction:(NSString *)action parameters:(NSDictionary *)parameters {
    if ([action isEqualToString:@"set_brightness"]) {
        id rawValue = parameters[@"value"];
        if (![rawValue isKindOfClass:[NSNumber class]]) {
            return @{ @"ok": @NO, @"error": @"invalid_parameters" };
        }
        CGFloat value = [rawValue doubleValue];
        if (!isfinite(value) || value < EXOMinimumVisibleBrightness || value > 1.0) {
            return @{ @"ok": @NO, @"error": @"brightness_out_of_range" };
        }
        self.preferredBrightness = value;
        self.locallyBlanked = NO;
        [self applyForegroundPolicy];
    } else if ([action isEqualToString:@"set_awake"]) {
        id rawValue = parameters[@"value"];
        if (![rawValue isKindOfClass:[NSNumber class]]) {
            return @{ @"ok": @NO, @"error": @"invalid_parameters" };
        }
        self.keepsDisplayAwake = [rawValue boolValue];
        [self applyForegroundPolicy];
    } else if ([action isEqualToString:@"display_off"]) {
        self.locallyBlanked = YES;
        self.screen.brightness = EXOMinimumVisibleBrightness;
    } else if ([action isEqualToString:@"display_on"]) {
        self.locallyBlanked = NO;
        [self applyForegroundPolicy];
    } else if (![action isEqualToString:@"read_state"] && ![action isEqualToString:@"reload_assets"]) {
        return @{ @"ok": @NO, @"error": @"unsupported_action" };
    }
    return @{ @"ok": @YES, @"state": [self stateSnapshot] };
}

- (NSDictionary *)stateSnapshot {
    return @{
        @"schema": @"exo.panel.state.v1",
        @"brightness": @(self.preferredBrightness),
        @"keeps_display_awake": @(self.keepsDisplayAwake),
        @"locally_blanked": @(self.isLocallyBlanked),
        @"physical_display_power": @"unknown",
        @"foreground_only": @YES
    };
}

- (void)applyForegroundPolicy {
    if (!self.hasSavedSystemPolicy) {
        self.originalBrightness = self.screen.brightness;
        self.originalIdleTimerDisabled = self.application.idleTimerDisabled;
        self.hasSavedSystemPolicy = YES;
    }
    self.application.idleTimerDisabled = self.keepsDisplayAwake;
    self.screen.brightness = self.isLocallyBlanked ? EXOMinimumVisibleBrightness : self.preferredBrightness;
}

- (void)restoreSystemPolicy {
    if (!self.hasSavedSystemPolicy) {
        return;
    }
    self.screen.brightness = self.originalBrightness;
    self.application.idleTimerDisabled = self.originalIdleTimerDisabled;
    self.hasSavedSystemPolicy = NO;
}

@end
