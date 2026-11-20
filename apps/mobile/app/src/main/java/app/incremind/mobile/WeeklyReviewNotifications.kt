package app.incremind.mobile

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build

internal const val WEEKLY_REVIEW_ACTION = "app.incremind.mobile.OPEN_WEEKLY_REVIEW"
internal const val WEEKLY_REVIEW_DEVICE = "weekly-review-device"
internal const val WEEKLY_REVIEW_USER = "weekly-review-user"
internal const val WEEKLY_REVIEW_PROJECT = "weekly-review-project"

internal object WeeklyReviewNotifications {
    private const val CHANNEL = "weekly-review"

    fun report(context: Context, device: Device, project: String, notice: WeeklyReviewNotice, beforeNotify: () -> Unit) {
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        if (!manager.areNotificationsEnabled()) return
        manager.createNotificationChannel(NotificationChannel(CHANNEL, "每周回顾", NotificationManager.IMPORTANCE_DEFAULT))
        if (manager.getNotificationChannel(CHANNEL)?.importance == NotificationManager.IMPORTANCE_NONE) return
        val intent = Intent(context, MainActivity::class.java).setAction(WEEKLY_REVIEW_ACTION)
            .setData(Uri.Builder().scheme("incremind").authority("weekly").appendPath(device.user).appendPath(device.id).build())
            .putExtra(WEEKLY_REVIEW_DEVICE, device.id).putExtra(WEEKLY_REVIEW_USER, device.user)
            .putExtra(WEEKLY_REVIEW_PROJECT, project)
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        val open = PendingIntent.getActivity(context, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val notification = Notification.Builder(context, CHANNEL).setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle("每周回顾").setContentText(notice.body).setContentIntent(open)
            .setVisibility(Notification.VISIBILITY_PRIVATE).setOnlyAlertOnce(true).setAutoCancel(true).build()
        // 先持久记录周标识，保证进程在通知期间终止后也不会重复发送。
        beforeNotify()
        try { manager.notify(device.id, 2, notification) }
        catch (_: SecurityException) { /* 系统可能在检查与显示之间撤回通知权限。 */ }
    }
}
