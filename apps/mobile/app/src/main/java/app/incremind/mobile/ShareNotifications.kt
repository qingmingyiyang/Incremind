package app.incremind.mobile

import android.Manifest
import android.app.Activity
import android.app.Application
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import java.util.concurrent.atomic.AtomicInteger

internal const val SHARE_HISTORY_ACTION = "app.incremind.mobile.SHOW_SHARE_HISTORY"

class IncremindApplication : Application(), Application.ActivityLifecycleCallbacks {
    private val visibleActivities = AtomicInteger()
    internal val inForeground get() = visibleActivities.get() > 0

    override fun onCreate() {
        super.onCreate()
        registerActivityLifecycleCallbacks(this)
    }

    override fun onActivityStarted(activity: Activity) { visibleActivities.incrementAndGet() }
    override fun onActivityStopped(activity: Activity) { visibleActivities.decrementAndGet() }
    override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) = Unit
    override fun onActivityResumed(activity: Activity) = Unit
    override fun onActivityPaused(activity: Activity) = Unit
    override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) = Unit
    override fun onActivityDestroyed(activity: Activity) = Unit
}

internal fun shareStateLabel(state: String) = when (state) {
    "unassigned" -> "待确认账号"
    "pending" -> "待上传 · 联网后继续"
    "received" -> "原件已保存"
    "authorization" -> "设备授权已失效"
    "check" -> "分享待核对"
    "connection" -> "连接未通过验证"
    else -> "分享被拒绝"
}

internal object ShareNotifications {
    private const val CHANNEL = "share-results"
    private val reportable = setOf("authorization", "check", "connection", "rejected")

    fun report(context: Context, id: String, state: String) {
        if (state !in reportable || (context.applicationContext as IncremindApplication).inForeground) return
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        if (!manager.areNotificationsEnabled()) return
        val channel = NotificationChannel(CHANNEL, "分享记录", NotificationManager.IMPORTANCE_DEFAULT)
        manager.createNotificationChannel(channel)
        val intent = Intent(context, MainActivity::class.java).setAction(SHARE_HISTORY_ACTION)
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        val open = PendingIntent.getActivity(context, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val notification = Notification.Builder(context, CHANNEL).setSmallIcon(android.R.drawable.stat_sys_warning)
            .setContentTitle(shareStateLabel(state)).setContentText("打开分享记录").setContentIntent(open)
            .setVisibility(Notification.VISIBILITY_PRIVATE).setAutoCancel(true).build()
        try { manager.notify(id, 1, notification) }
        catch (_: SecurityException) { /* 系统可能在状态更新与通知显示之间撤回权限。 */ }
    }
}
