package com.popka.display;

import android.app.Activity;
import android.media.MediaFormat;
import android.os.Bundle;
import android.util.Log;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Button;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;

/** Local-only deterministic AVC probe using the adapted PopkaDisplay decoder. */
public final class LocalProbeActivity extends Activity implements SurfaceHolder.Callback {
    private SurfaceView surface;
    private TextView status;
    private VideoDecoder decoder;
    private TestPlayer player;
    private boolean ready;
    private boolean foreground;
    private int generation;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        status = new TextView(this);
        status.setText("Popka AVC local test: 1280 x 800, 30 fps, 90 frames");
        root.addView(status);
        Button run = new Button(this);
        run.setText("Run local decoder test");
        run.setOnClickListener(v -> startProbe());
        root.addView(run);
        surface = new SurfaceView(this);
        root.addView(surface, new LinearLayout.LayoutParams(-1, 0, 1));
        surface.getHolder().addCallback(this);
        setContentView(root);
    }

    @Override protected void onResume() { super.onResume(); foreground = true; }
    @Override protected void onPause() { foreground = false; stopProbe(); super.onPause(); }
    @Override public void surfaceCreated(SurfaceHolder holder) { ready = true; }
    @Override public void surfaceChanged(SurfaceHolder holder,int format,int width,int height) { }
    @Override public void surfaceDestroyed(SurfaceHolder holder) { ready = false; stopProbe(); }

    private void stopProbe() {
        generation++;
        if (player != null) { player.finish(); player = null; }
        if (decoder != null) { decoder.release(); decoder = null; }
    }

    private void startProbe() {
        stopProbe();
        if (!foreground || !ready || !surface.getHolder().getSurface().isValid()) {
            status.setText("Surface unavailable");
            return;
        }
        final int run = generation;
        try {
            File sample = new File(getCacheDir(), "synthetic-avc.h264");
            try (InputStream in = getAssets().open("sample.h264");
                 FileOutputStream out = new FileOutputStream(sample)) {
                byte[] buf = new byte[16384];
                for (int n; (n = in.read(buf)) != -1;) out.write(buf, 0, n);
            }
            status.setText("Running 90-frame local AVC test. See PopkaDisplay log.");
            VideoDecoder.Listener listener = new VideoDecoder.Listener() {
                int decoded, rendered;
                @Override public void decoded(long p,long t) { decoded++; }
                @Override public void rendered(long p,long t) {
                    int count = ++rendered; int d = decoded;
                    if (count == 1 || count % 15 == 0) runOnUiThread(() -> {
                        if (run == generation) status.setText("AVC decoded="+d+" rendered callbacks="+count+" / 90");
                    });
                }
                @Override public void error() {
                    runOnUiThread(() -> { if (run == generation) status.setText("Decoder error; inspect logs"); });
                }
                @Override public long releaseAt(long pts) { return 0; }
            };
            decoder = new VideoDecoder(surface.getHolder().getSurface(),1280,800,30,0,
                    VideoDecoder.Release.NOW,listener,MediaFormat.MIMETYPE_VIDEO_AVC);
            player = new TestPlayer(sample,30,decoder,true);
            player.start();
        } catch (Exception e) {
            Log.e(VideoDecoder.TAG,"LOCAL AVC probe failed",e);
            status.setText("Decoder initialization failed");
            stopProbe();
        }
    }
}
