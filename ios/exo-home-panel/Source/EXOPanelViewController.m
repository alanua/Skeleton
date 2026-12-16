#import "EXOPanelViewController.h"
#import "EXOPanelPolicy.h"
#import <WebKit/WebKit.h>
#import <Security/Security.h>

static NSString *const EXOMessageHandler = @"exoPanel";

@interface EXOPanelViewController () <WKScriptMessageHandler, WKNavigationDelegate>
@property (strong, nonatomic) WKWebView *webView;
@property (strong, nonatomic) UIView *blankingView;
@property (strong, nonatomic) EXOPanelPolicy *policy;
@property (copy, nonatomic) NSString *sessionToken;
@end

@implementation EXOPanelViewController

- (void)viewDidLoad {
    [super viewDidLoad];
    self.view.backgroundColor = [UIColor blackColor];
    self.sessionToken = [self newSessionToken];
    self.policy = [[EXOPanelPolicy alloc] initWithScreen:[UIScreen mainScreen]
                                             application:[UIApplication sharedApplication]];

    WKWebViewConfiguration *configuration = [[WKWebViewConfiguration alloc] init];
    configuration.websiteDataStore = [WKWebsiteDataStore nonPersistentDataStore];
    [configuration.userContentController addScriptMessageHandler:self name:EXOMessageHandler];
    NSString *bootstrap = [NSString stringWithFormat:
        @"window.__EXO_NATIVE__={version:1,token:'%@'};", self.sessionToken];
    WKUserScript *script = [[WKUserScript alloc] initWithSource:bootstrap
                                                 injectionTime:WKUserScriptInjectionTimeAtDocumentStart
                                              forMainFrameOnly:YES];
    [configuration.userContentController addUserScript:script];

    self.webView = [[WKWebView alloc] initWithFrame:self.view.bounds configuration:configuration];
    self.webView.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    self.webView.navigationDelegate = self;
    [self.view addSubview:self.webView];

    self.blankingView = [[UIView alloc] initWithFrame:self.view.bounds];
    self.blankingView.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    self.blankingView.backgroundColor = [UIColor blackColor];
    self.blankingView.hidden = YES;
    [self.view addSubview:self.blankingView];
    [self loadLocalPanel];
}

- (void)dealloc {
    [self.webView.configuration.userContentController removeScriptMessageHandlerForName:EXOMessageHandler];
    [self.policy restoreSystemPolicy];
}

- (NSString *)newSessionToken {
    uint8_t bytes[24];
    if (SecRandomCopyBytes(kSecRandomDefault, sizeof(bytes), bytes) != errSecSuccess) {
        return [[NSUUID UUID] UUIDString];
    }
    NSMutableString *token = [NSMutableString stringWithCapacity:sizeof(bytes) * 2];
    for (NSUInteger index = 0; index < sizeof(bytes); index++) {
        [token appendFormat:@"%02x", bytes[index]];
    }
    return token;
}

- (void)loadLocalPanel {
    NSURL *url = [[NSBundle mainBundle] URLForResource:@"index" withExtension:@"html" subdirectory:@"Panel"];
    if (url) {
        [self.webView loadFileURL:url allowingReadAccessToURL:[url URLByDeletingLastPathComponent]];
    } else {
        [self.webView loadHTMLString:@"<html><body style='background:#111;color:#eee'>Local panel unavailable</body></html>"
                            baseURL:nil];
    }
}

- (void)userContentController:(WKUserContentController *)controller didReceiveScriptMessage:(WKScriptMessage *)message {
    (void)controller;
    if (![message.name isEqualToString:EXOMessageHandler] || ![message.body isKindOfClass:[NSDictionary class]]) {
        return;
    }
    NSDictionary *request = (NSDictionary *)message.body;
    NSNumber *version = [request[@"version"] isKindOfClass:[NSNumber class]] ? request[@"version"] : nil;
    NSString *token = [request[@"token"] isKindOfClass:[NSString class]] ? request[@"token"] : @"";
    NSString *action = [request[@"action"] isKindOfClass:[NSString class]] ? request[@"action"] : @"";
    NSString *requestID = [request[@"request_id"] isKindOfClass:[NSString class]] ? request[@"request_id"] : @"";
    NSDictionary *parameters = [request[@"parameters"] isKindOfClass:[NSDictionary class]] ? request[@"parameters"] : @{};
    NSDictionary *result;
    if ([version integerValue] != 1 || ![token isEqualToString:self.sessionToken] || requestID.length < 1 || requestID.length > 64 || action.length > 32) {
        result = @{ @"ok": @NO, @"error": @"unauthorized_or_invalid_envelope" };
    } else {
        result = [self.policy applyAction:action parameters:parameters];
        if ([action isEqualToString:@"reload_assets"] && [result[@"ok"] boolValue]) {
            [self loadLocalPanel];
        }
    }
    self.blankingView.hidden = !self.policy.isLocallyBlanked;
    [self reportResult:result requestID:requestID];
}

- (void)reportResult:(NSDictionary *)result requestID:(NSString *)requestID {
    NSDictionary *payload = @{ @"request_id": requestID ?: @"", @"result": result ?: @{} };
    NSData *data = [NSJSONSerialization dataWithJSONObject:payload options:0 error:nil];
    NSString *json = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
    NSString *javascript = [NSString stringWithFormat:
        @"window.dispatchEvent(new CustomEvent('exo-native-state',{detail:%@}));", json];
    [self.webView evaluateJavaScript:javascript completionHandler:nil];
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)navigationAction decisionHandler:(void (^)(WKNavigationActionPolicy))decisionHandler {
    (void)webView;
    NSURL *url = navigationAction.request.URL;
    BOOL allowed = url.isFileURL || [url.scheme isEqualToString:@"about"];
    decisionHandler(allowed ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
}

- (void)applyForegroundPolicy {
    [self.policy applyForegroundPolicy];
}

- (void)restoreSystemPolicy {
    [self.policy restoreSystemPolicy];
}

@end
