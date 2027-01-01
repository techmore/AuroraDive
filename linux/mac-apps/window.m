typedef struct { double x,y,w,h; } Rect;
@interface NSObject
+ (id)alloc;
@end
@interface NSString:NSObject
+ (id)stringWithUTF8String:(const char*)s;
@end
@interface NSApplication:NSObject
+ (id)sharedApplication;
- (void)run;
@end
@interface NSWindow:NSObject
- (id)initWithContentRect:(Rect)rect styleMask:(unsigned long)mask backing:(unsigned long)back defer:(_Bool)d;
- (void)setTitle:(NSString*)title;
- (void)makeKeyAndOrderFront:(id)sender;
- (void)center;
- (id)contentView;
@end
@interface NSView:NSObject
- (void)addSubview:(NSView*)view;
@end
@interface NSButton:NSView
- (id)initWithFrame:(Rect)frame;
- (void)setTitle:(NSString*)title;
- (void)setTarget:(id)t;
- (void)setAction:(SEL)s;
@end
static NSWindow *targetWindow;
@interface ClickHandler:NSObject
- (void)clicked:(id)sender;
@end
@implementation ClickHandler
- (void)clicked:(id)sender {
 [targetWindow setTitle:[NSString stringWithUTF8String:"AppKit click received"]];
}
@end
int main(void) {
 NSApplication *app = [NSApplication sharedApplication];
 NSWindow *win = [[NSWindow alloc] initWithContentRect:(Rect){40,40,480,220} styleMask:15 backing:2 defer:0];
 [win setTitle:[NSString stringWithUTF8String:"Aurora AppKit test"]];
 [win center];
 targetWindow=win;
 NSButton *b=[[NSButton alloc] initWithFrame:(Rect){110,60,260,100}];
 [b setTitle:[NSString stringWithUTF8String:"Test input"]];
 [b setTarget:[ClickHandler alloc]];
 [b setAction:@selector(clicked:)];
 [[win contentView] addSubview:b];
 [win makeKeyAndOrderFront:0];
 [app run];
 return 0;
}
