// 仙剑奇侠传 98 柔情版 · 高清重制 — 鸿蒙主页面。
//
// 和 iOS / 安卓一样：App 与资源包分开分发。没装好资源时先出「导入资源包 / 首次转换」界面
// （Q 版全家福底图 + 金色进度条 + 轮换小字），转换完再放出 SDL 的 XComponent——XComponent 的
// surface 一建好，SDL 就在自己的线程里跑引擎的 main()。
//   - 选文件：系统文件选择器选「仙剑98高清资源包.pal98pak」，直接按 fd 读（不复制 1.9G）。
//   - 测试：用 hdc 把 .pal98pak 推进 files/（hdc file send -b <包名> x.pal98pak data/storage/el2/base/files/），
//     下次启动自动导入，导完删掉。
//   - 转换可中断续做（libpalinstall.so）；PC（2in1）进游戏前把窗口最大化。
import { common } from '@kit.AbilityKit';
import { picker, fileIo as fs } from '@kit.CoreFileKit';
import { window } from '@kit.ArkUI';
import { deviceInfo } from '@kit.BasicServicesKit';
import { hilog } from '@kit.PerformanceAnalysisKit';
import pal from 'libpalinstall.so';

const DOMAIN = 0x0098;
const TAG = 'pal98-ui';

const TIPS: string[] = [
  '李大娘：菜都上桌了，还磨蹭什么！',
  '拜月教主被罚端菜，已经端到第 %d 盘……',
  '酒剑仙：再来一口，就一口……',
  '毒娘子正在用银针试汤，大家都很紧张',
  '灵儿正在给每个人盛汤',
  '月如和逍遥又在抢同一片肉',
  '阿奴的串串烤好啦！',
  '石长老扇炭火扇得满脸是灰',
  '彩依的小蝴蝶飞到了锅边',
  '林天南难得笑了一次，快记下来',
  '金蟾鬼母切菜切得飞快，案板都在冒烟',
  '盖罗娇给大家倒茶，笑得有点勉强',
  '刘晋元举杯：「今日不醉不归！」',
  '唐钰悄悄给彩依夹了一块豆腐',
  '李大娘：逍遥，不许光吃肉！',
  '酒剑仙的葫芦又见底了',
  '拜月教主的围裙是粉色的，没人敢笑',
  '灵儿说锅里的汤要多煮一会儿',
  '月如抢到了最后一片牛肉',
  '阿奴悄悄往锅里加了一把苗疆辣椒',
  '石长老：这火候，老夫当年……',
  '彩依说今晚的月亮特别圆',
  '林天南给月如夹菜，月如愣住了',
  '逍遥：大娘，再来三碗饭！',
  '毒娘子：放心，这锅真的没毒',
  '盖罗娇偷偷尝了一口，眼睛亮了',
  '酒剑仙开始教大家醉仙望月步',
  '拜月教主：下一桌的菜马上就来……',
  '灵儿给每个人都准备了一份甜点',
  '刘晋元在给大家念新写的诗',
  '唐钰算了算，这顿饭吃掉了三两银子',
  '金蟾鬼母：葱花要不要？',
  '阿奴和月如在比谁吃得辣',
  '李大娘端来了刚出锅的包子',
  '月如：逍遥哥哥，你的筷子伸太长了！',
  '石长老的扇子扇灭了隔壁的灯笼',
  '林天南：吃完再练剑',
  '彩依的蝴蝶停在了酒剑仙的鼻尖上',
  '拜月教主收碗时打碎了一个盘子',
  '灵儿：大家慢慢吃，锅里还有很多'
];

type Phase = 'check' | 'import' | 'install' | 'error' | 'game';

@Entry
@Component
struct Index {
  @State phase: Phase = 'check';
  @State fraction: number = 0;
  @State label: string = '';
  @State tip: string = '';
  @State message: string = '';
  private filesDir: string = '';
  private timer: number = -1;
  private tipTimer: number = -1;
  private order: number[] = [];
  private tipIndex: number = 0;

  aboutToAppear(): void {
    const ctx = getContext(this) as common.UIAbilityContext;
    // The application files dir (/data/storage/el2/base/files), the one SDL hands the engine;
    // a UIAbility context's own filesDir is the module one (haps/entry/files).
    this.filesDir = ctx.getApplicationContext().filesDir;
    this.setupWindow(ctx, false);
    const st = pal.status(this.filesDir);
    hilog.info(DOMAIN, TAG, 'status installed=%{public}s version=%{public}s pending=%{public}s',
      String(st.installed), st.version, st.pending);
    if (st.installed && st.pending === '') {
      this.enterGame();
    } else if (st.pending !== '') {
      this.startInstall(() => pal.installPath(st.pending, this.filesDir));
    } else {
      this.showImport('需要导入资源包才能开始游戏');
    }
  }

  aboutToDisappear(): void {
    this.stopTimers();
  }

  private setupWindow(ctx: common.UIAbilityContext, game: boolean): void {
    window.getLastWindow(ctx).then((w: window.Window) => {
      w.setWindowKeepScreenOn(true);
      if (deviceInfo.deviceType === '2in1') {
        if (game) {
          w.maximize().catch(() => {});
        }
      } else {
        w.setWindowLayoutFullScreen(true);
        w.setWindowSystemBarEnable([]);
      }
    }).catch(() => {});
  }

  private showImport(msg: string): void {
    this.stopTimers();
    this.message = msg;
    this.phase = 'import';
  }

  private pickPack(): void {
    const ctx = getContext(this) as common.UIAbilityContext;
    const opts = new picker.DocumentSelectOptions();
    opts.maxSelectNumber = 1;
    opts.fileSuffixFilters = ['仙剑98资源包(.pal98pak)|.pal98pak'];
    const viewPicker = new picker.DocumentViewPicker(ctx);
    viewPicker.select(opts).then((uris: string[]) => {
      if (uris.length === 0) {
        return;
      }
      let file: fs.File | undefined = undefined;
      try {
        file = fs.openSync(uris[0], fs.OpenMode.READ_ONLY);
        const fd = file.fd;
        this.startInstall(() => pal.installFd(fd, this.filesDir));
      } catch (e) {
        hilog.error(DOMAIN, TAG, 'open pack failed: %{public}s', JSON.stringify(e));
        this.showImport('打不开这个文件，请重新选择「仙剑98高清资源包.pal98pak」');
      } finally {
        if (file !== undefined) {
          fs.closeSync(file);
        }
      }
    }).catch((e: Error) => {
      hilog.error(DOMAIN, TAG, 'picker failed: %{public}s', e.message);
    });
  }

  private startInstall(start: () => boolean): void {
    this.phase = 'install';
    this.fraction = 0;
    this.label = '正在读取资源包…';
    this.message = '';
    this.shuffleTips();
    if (!start()) {
      this.showImport('资源包导入没有开始，请重新选择');
      return;
    }
    this.timer = setInterval(() => this.poll(), 200);
    this.tipTimer = setInterval(() => this.nextTip(), 4000);
  }

  private poll(): void {
    const p = pal.progress();
    if (p.total > 0) {
      this.fraction = Math.min(1, p.done / p.total);
      this.label = `首次启动 · 正在展开仙剑画卷　${Math.floor(this.fraction * 100)}%`;
    }
    if (!p.finished) {
      return;
    }
    this.stopTimers();
    if (p.failed === 0) {
      this.fraction = 1;
      this.enterGame();
    } else {
      this.message = p.message !== '' ? p.message : `${p.failed} 个文件没转成功`;
      this.phase = pal.status(this.filesDir).installed ? 'game' : 'error';
      if (this.phase === 'game') {
        this.enterGame();
      }
    }
  }

  private shuffleTips(): void {
    this.order = TIPS.map((_: string, i: number) => i);
    for (let i = this.order.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      const t = this.order[i];
      this.order[i] = this.order[j];
      this.order[j] = t;
    }
    this.tipIndex = 0;
    this.nextTip();
  }

  private nextTip(): void {
    if (this.order.length === 0) {
      return;
    }
    let s = TIPS[this.order[this.tipIndex % this.order.length]];
    this.tipIndex++;
    if (s.indexOf('%d') >= 0) {
      s = s.replace('%d', String(Math.floor(this.fraction * 300) + 1));
    }
    this.tip = s;
  }

  private stopTimers(): void {
    if (this.timer >= 0) {
      clearInterval(this.timer);
      this.timer = -1;
    }
    if (this.tipTimer >= 0) {
      clearInterval(this.tipTimer);
      this.tipTimer = -1;
    }
  }

  private enterGame(): void {
    this.stopTimers();
    this.setupWindow(getContext(this) as common.UIAbilityContext, true);
    this.phase = 'game';
  }

  @Builder
  GoldButton(text: string, action: () => void) {
    Button(text)
      .fontSize(22)
      .fontColor('#2B1A0A')
      .fontWeight(FontWeight.Bold)
      .backgroundColor('#E8C36A')
      .borderRadius(24)
      .padding({ left: 36, right: 36, top: 10, bottom: 10 })
      .shadow({ radius: 16, color: '#80FFD580' })
      .onClick(action)
  }

  build() {
    Stack() {
      if (this.phase === 'game') {
        XComponent({ id: 'SDL_XComponent', type: XComponentType.SURFACE, libraryname: 'SDL3' })
          .id('SDL_XComponent')
          .width('100%')
          .height('100%')
          .focusable(true)
          .defaultFocus(true)
      } else {
        Image($r('app.media.install_bg'))
          .width('100%')
          .height('100%')
          .objectFit(ImageFit.Cover)
        Column()
          .width('100%')
          .height('100%')
          .linearGradient({ angle: 180, colors: [['#00000000', 0.45], ['#CC000000', 1.0]] })
        Column({ space: 14 }) {
          Blank()
          if (this.phase === 'install') {
            Text(this.label)
              .fontSize(20)
              .fontColor('#F5E6C0')
              .fontWeight(FontWeight.Medium)
            Stack({ alignContent: Alignment.Start }) {
              Row()
                .width('100%')
                .height(10)
                .borderRadius(5)
                .backgroundColor('#55FFFFFF')
              Row()
                .width(`${Math.max(2, this.fraction * 100)}%`)
                .height(10)
                .borderRadius(5)
                .linearGradient({ angle: 90, colors: [['#B8862F', 0], ['#F6D77E', 1]] })
                .shadow({ radius: 10, color: '#B0FFD27A' })
                .animation({ duration: 200 })
            }
            .width('62%')
            Text(this.tip)
              .fontSize(15)
              .fontColor('#D8CBB0')
          } else if (this.phase === 'import' || this.phase === 'error') {
            Text(this.message)
              .fontSize(20)
              .fontColor('#F5E6C0')
            if (this.phase === 'error') {
              Row({ space: 20 }) {
                this.GoldButton('重试', () => {
                  const st = pal.status(this.filesDir);
                  if (st.pending !== '') {
                    this.startInstall(() => pal.installPath(st.pending, this.filesDir));
                  } else {
                    this.showImport('重新选择资源包，已转好的部分会接着用');
                  }
                })
                this.GoldButton('先玩原版画面', () => this.enterGame())
              }
            } else {
              this.GoldButton('选择资源包', () => this.pickPack())
            }
            Text('选择「仙剑98高清资源包.pal98pak」（约 1.9G），第一次进游戏前会转换几分钟，转好之后就不用再等')
              .fontSize(14)
              .fontColor('#C8BBA0')
              .textAlign(TextAlign.Center)
              .padding({ left: 40, right: 40 })
          }
        }
        .width('100%')
        .height('100%')
        .padding({ bottom: 36 })
      }
    }
    .width('100%')
    .height('100%')
    .backgroundColor(Color.Black)
  }
}
