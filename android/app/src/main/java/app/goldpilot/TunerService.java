package app.goldpilot;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

public class TunerService extends Service {
    static boolean running = false;
    private PowerManager.WakeLock lock;

    @Override
    public void onCreate() {
        super.onCreate();
        Notification.Builder note;
        if (Build.VERSION.SDK_INT >= 26) {
            getSystemService(NotificationManager.class).createNotificationChannel(
                    new NotificationChannel("tuner", "Tuner", NotificationManager.IMPORTANCE_LOW));
            note = new Notification.Builder(this, "tuner");
        } else note = new Notification.Builder(this);
        startForeground(1, note.setContentTitle("GoldPilot tuner is on")
                .setSmallIcon(android.R.drawable.ic_popup_sync).build());
        lock = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "goldpilot:tuner");
        lock.acquire();
        if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
        Python.getInstance().getModule("app_main").callAttr("start");
    }

    @Override
    public void onDestroy() {
        Python.getInstance().getModule("app_main").callAttr("stop");
        lock.release();
        running = false;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
