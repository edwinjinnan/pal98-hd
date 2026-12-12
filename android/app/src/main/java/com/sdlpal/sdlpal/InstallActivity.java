package com.sdlpal.sdlpal;

// 高清重制：首次启动转换（对应 iOS 的 PALInstaller.inc）。
// 资源包 <资源根>/hd2d_pack/（tools/build_release.py 生成，manifest.json 带文件清单），就地转换：
//   map/**/x_y.avif → 同目录 x_y.jpg（系统解码，JPEG q85）
//   **/frames.mp4   → 同目录 0000.jpg …（MediaMetadataRetriever 逐段取帧；少了用最后一帧补齐）
//   其余（WebP 精灵 / 法线、界面、字形……）原样，引擎直接读
// 完成写 hd2d_pack/.installed（内容 = manifest 版本号）。中断后重进只补缺的（每个输出先写 .tmp 再改名）。

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.media.MediaMetadataRetriever;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.ProgressBar;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

public class InstallActivity extends Activity {
    private static final String TAG = "pal98hd-install";

    private ProgressBar bar;
    private TextView label;
    private final Handler ui = new Handler(Looper.getMainLooper());

    static String readText(File f) {
        try (FileInputStream in = new FileInputStream(f)) {
            byte[] b = new byte[(int) f.length()];
            int off = 0, n;
            while (off < b.length && (n = in.read(b, off, b.length - off)) > 0) off += n;
            return new String(b, 0, off, StandardCharsets.UTF_8);
        } catch (Exception e) {
            return null;
        }
    }

    static JSONObject manifest(String root) {
        String t = readText(new File(root, "hd2d_pack/manifest.json"));
        try {
            return t == null ? null : new JSONObject(t);
        } catch (Exception e) {
            return null;
        }
    }

    static boolean needsInstall(String root) {
        JSONObject m = manifest(root);
        if (m == null) return false;               // 没有资源包：照原版画面跑
        return !m.optString("version").equals(readText(new File(root, "hd2d_pack/.installed")));
    }

    // 转换好的美术包目录；没装好返回空串（引擎就不开高清层）
    static String installedArt(String root) {
        File pack = new File(root, "hd2d_pack");
        return new File(pack, ".installed").exists() ? pack.getPath() : "";
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        FrameLayout layout = new FrameLayout(this);
        layout.setBackgroundColor(Color.BLACK);
        ImageView bg = new ImageView(this);
        bg.setImageResource(R.drawable.install_bg);
        bg.setScaleType(ImageView.ScaleType.CENTER_CROP);
        layout.addView(bg, new FrameLayout.LayoutParams(-1, -1));
        bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        bar.setMax(1000);
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM);
        lp.setMargins(160, 0, 160, 90);
        layout.addView(bar, lp);
        label = new TextView(this);
        label.setTextColor(Color.WHITE);
        label.setShadowLayer(6, 0, 0, Color.BLACK);
        label.setTextSize(16);
        label.setText("首次启动，正在准备高清美术…");
        FrameLayout.LayoutParams lp2 = new FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        lp2.setMargins(0, 0, 0, 130);
        layout.addView(label, lp2);
        setContentView(layout);
        WindowInsetsController c = getWindow().getInsetsController();
        if (c != null) {
            c.hide(WindowInsets.Type.systemBars());
            c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        }
        final String root = MainActivity.resourceRoot(this);
        new Thread(() -> install(root), "pal98hd-install").start();
    }

    private void install(String root) {
        long t0 = System.currentTimeMillis();
        final File pack = new File(root, "hd2d_pack");
        final JSONObject man = manifest(root);
        final AtomicInteger failed = new AtomicInteger();
        try {
            final JSONArray images = man.getJSONArray("images"), videos = man.getJSONArray("video_files");
            final JSONObject counts = man.getJSONObject("videos");
            long total = images.length();
            for (int i = 0; i < videos.length(); i++)
                total += counts.getInt(new File(videos.getString(i)).getParent());
            final long all = total;
            final AtomicLong done = new AtomicLong();
            final AtomicLong lastReport = new AtomicLong();
            final Runnable tick = () -> {
                long d = done.incrementAndGet(), now = System.currentTimeMillis();
                long prev = lastReport.get();
                if (now - prev > 100 && lastReport.compareAndSet(prev, now)) {
                    final int p = (int) (d * 1000 / all);
                    ui.post(() -> {
                        bar.setProgress(p);
                        label.setText(String.format(Locale.ROOT, "首次启动，正在准备高清美术… %d%%", p / 10));
                    });
                }
            };
            int cpus = Math.max(2, Runtime.getRuntime().availableProcessors());
            ExecutorService pool = Executors.newFixedThreadPool(cpus);
            // 过场视频：每段一个任务（同时最多 2 段在解）
            ExecutorService vpool = Executors.newFixedThreadPool(2);
            for (int i = 0; i < videos.length(); i++) {
                final String v = videos.getString(i);
                final String seg = new File(v).getParent();
                final int expect = counts.getInt(seg);
                vpool.execute(() -> {
                    File dir = new File(pack, seg);
                    if (new File(dir, String.format(Locale.ROOT, "%04d.jpg", expect - 1)).exists()) {
                        for (int k = 0; k < expect; k++) tick.run();
                    } else if (convertVideo(new File(pack, v), dir, expect, tick) != expect) {
                        failed.incrementAndGet();
                    }
                });
            }
            for (int i = 0; i < images.length(); i++) {
                final String r = images.getString(i);
                pool.execute(() -> {
                    File src = new File(pack, r);
                    String n = src.getName();
                    File dst = new File(src.getParentFile(), n.substring(0, n.lastIndexOf('.')) + ".jpg");
                    if (!dst.exists() && !convertImage(src, dst)) failed.incrementAndGet();
                    tick.run();
                });
            }
            pool.shutdown();
            vpool.shutdown();
            pool.awaitTermination(1, TimeUnit.DAYS);
            vpool.awaitTermination(1, TimeUnit.DAYS);
        } catch (Exception e) {
            Log.e(TAG, "install", e);
            failed.incrementAndGet();
        }
        Log.w(TAG, "install done in " + (System.currentTimeMillis() - t0) + " ms, failed " + failed.get());
        if (failed.get() == 0) {
            try (FileOutputStream out = new FileOutputStream(new File(pack, ".installed"))) {
                out.write(man.optString("version").getBytes(StandardCharsets.UTF_8));
            } catch (Exception e) {
                Log.e(TAG, "write .installed", e);
            }
        }
        ui.post(() -> {
            if (failed.get() != 0) {
                label.setText(failed.get() + " 个文件没转成功，先用原版画面进游戏");
            }
            MainActivity.restoreAppPaths(this);
            Intent intent = new Intent(this, PalActivity.class);
            intent.setFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP);
            startActivity(intent);
            finish();
        });
    }

    private static boolean writeJPEG(Bitmap b, File dst) {
        File tmp = new File(dst.getPath() + ".tmp");
        try (FileOutputStream out = new FileOutputStream(tmp)) {
            if (!b.compress(Bitmap.CompressFormat.JPEG, 85, out)) return false;
        } catch (Exception e) {
            Log.w(TAG, "write " + tmp + ": " + e);
            return false;
        }
        return tmp.renameTo(dst);
    }

    private static boolean convertImage(File src, File dst) {
        Bitmap b = BitmapFactory.decodeFile(src.getPath());
        if (b == null) {
            Log.w(TAG, "decode failed: " + src);
            return false;
        }
        boolean ok = writeJPEG(b, dst);
        b.recycle();
        return ok;
    }

    private static int convertVideo(File src, File dir, int expect, Runnable tick) {
        MediaMetadataRetriever mr = new MediaMetadataRetriever();
        Bitmap last = null;
        int n = 0;
        try {
            mr.setDataSource(src.getPath());
            String fc = mr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_FRAME_COUNT);
            int have = fc == null ? expect : Math.min(expect, Integer.parseInt(fc));
            final int BATCH = 16;
            while (n < have) {
                int cnt = Math.min(BATCH, have - n);
                List<Bitmap> frames = mr.getFramesAtIndex(n, cnt);
                if (frames == null || frames.isEmpty()) break;
                for (Bitmap f : frames) {
                    File dst = new File(dir, String.format(Locale.ROOT, "%04d.jpg", n));
                    if (!dst.exists() && !writeJPEG(f, dst)) {
                        Log.w(TAG, "write failed: " + dst);
                        mr.release();
                        return -1;
                    }
                    if (last != null) last.recycle();
                    last = f;
                    n++;
                    tick.run();
                }
            }
        } catch (Exception e) {
            Log.w(TAG, "video " + src + ": " + e);
        }
        while (last != null && n < expect) {      // 解出来的帧少了：用最后一帧补齐，保证帧号和原版对上
            writeJPEG(last, new File(dir, String.format(Locale.ROOT, "%04d.jpg", n)));
            n++;
            tick.run();
        }
        try {
            mr.release();
        } catch (Exception ignored) {
        }
        return n;
    }

    @Override
    public void onBackPressed() {
        moveTaskToBack(true);
    }
}
