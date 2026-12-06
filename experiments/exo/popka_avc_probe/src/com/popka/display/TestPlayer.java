package com.popka.display;

import android.os.Process;
import android.util.Log;

import java.io.File;
import java.io.DataInputStream;
import java.io.FileInputStream;
import java.io.IOException;
import java.util.ArrayList;

/**
 * Проверка без Mac: поток HEVC (Annex B, venc_probe out=… или ffmpeg) из файла — в декодер ровным темпом, один раз.
 * Так виден путь кадра на самом экране планшета: `tools/tablet play файл [fps] [now|pts]`.
 */
final class TestPlayer extends Thread {
    private final File file;
    private final double fps;
    private final VideoDecoder decoder;
    private final boolean avc;
    private volatile boolean stop;

    TestPlayer(File file, double fps, VideoDecoder decoder, boolean avc) {
        super("test-player");
        this.file = file; this.fps = fps; this.decoder = decoder; this.avc = avc;
    }

    void finish() { stop = true; interrupt(); }

    @Override public void run() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_DISPLAY);
        try {
            long size = file.length();
            if (size <= 0 || size > 64L * 1024 * 1024) throw new IOException("Expected a local sample of at most 64 MiB");
            byte[] d = new byte[(int) size];
            try (DataInputStream in = new DataInputStream(new FileInputStream(file))) { in.readFully(d); }
            ArrayList<int[]> aus = split(d, avc);
            if (avc) {
                if (aus.isEmpty()) throw new IOException("No AVC pictures in local sample");
                for (int[] au : aus) {
                    if (au[1] > (4 << 20)) throw new IOException("AVC access unit exceeds 4 MiB");
                }
                Log.i(VideoDecoder.TAG, "LOCAL AVC accessUnits=" + aus.size());
            }
            Log.i(VideoDecoder.TAG, "проверка: " + file.getName() + " — " + aus.size() + " кадров, " + fps + " к/с");
            long period = (long) (1e9 / fps), t0 = System.nanoTime() + 100_000_000L;
            for (int i = 0; i < aus.size() && !stop; i++) {
                long w = t0 + i * period - System.nanoTime();
                if (w > 0) Thread.sleep(w / 1_000_000, (int) (w % 1_000_000));
                int[] au = aus.get(i);
                byte[] copy = new byte[au[1]];
                System.arraycopy(d, au[0], copy, 0, au[1]);
                decoder.submit(copy, au[1], i * period / 1000, i == 0);
            }
            if (avc && !stop) decoder.endLocalAvc(aus.size() * period / 1000);
            Log.i(VideoDecoder.TAG, "проверка: файл кончился");
        } catch (InterruptedException ignored) {
        } catch (Exception e) {
            Log.w(VideoDecoder.TAG, "проверка: " + e);
        }
    }

    /** Annex B → кадры: новый — с VPS/SPS/PPS/AUD/SEI или со среза first_slice_segment_in_pic_flag, если срез уже был. */
    static ArrayList<int[]> split(byte[] d, boolean avc) {
        ArrayList<Integer> starts = new ArrayList<>();
        for (int i = 0; i + 3 < d.length; i++)
            if (d[i] == 0 && d[i + 1] == 0 && (d[i + 2] == 1 || (d[i + 2] == 0 && d[i + 3] == 1))) {
                starts.add(i);
                i += d[i + 2] == 1 ? 2 : 3;
            }
        ArrayList<int[]> aus = new ArrayList<>();
        int auStart = -1; boolean hasVcl = false;
        for (int i = 0; i < starts.size(); i++) {
            int s = starts.get(i);
            int h = s + (d[s + 2] == 1 ? 3 : 4);
            int end = i + 1 < starts.size() ? starts.get(i + 1) : d.length;
            if (h + (avc ? 1 : 2) >= end) continue;
            int type = avc ? d[h] & 0x1f : (d[h] >> 1) & 0x3f;
            boolean vcl = avc ? type == 1 || type == 5 : type < 32;
            boolean begins = avc
                    ? (type >= 6 && type <= 9) || (vcl && (d[h + 1] & 0x80) != 0)
                    : (type >= 32 && type <= 35) || type == 39 || (vcl && (d[h + 2] & 0x80) != 0);
            if (begins && hasVcl) { aus.add(new int[]{auStart, s - auStart}); auStart = s; hasVcl = false; }
            if (auStart < 0) auStart = s;
            if (vcl) hasVcl = true;
        }
        if (auStart >= 0 && hasVcl) aus.add(new int[]{auStart, d.length - auStart});
        return aus;
    }
}
