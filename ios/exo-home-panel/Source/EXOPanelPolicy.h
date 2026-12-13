#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>

NS_ASSUME_NONNULL_BEGIN

@interface EXOPanelPolicy : NSObject
@property (nonatomic, readonly) CGFloat preferredBrightness;
@property (nonatomic, readonly) BOOL keepsDisplayAwake;
@property (nonatomic, readonly, getter=isLocallyBlanked) BOOL locallyBlanked;

- (instancetype)initWithScreen:(UIScreen *)screen application:(UIApplication *)application;
- (NSDictionary *)applyAction:(NSString *)action parameters:(NSDictionary *)parameters;
- (NSDictionary *)stateSnapshot;
- (void)applyForegroundPolicy;
- (void)restoreSystemPolicy;
@end

NS_ASSUME_NONNULL_END
