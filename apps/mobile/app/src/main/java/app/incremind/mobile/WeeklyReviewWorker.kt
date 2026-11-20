package app.incremind.mobile

import android.content.Context
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import org.json.JSONException
import java.io.IOException
import java.security.cert.CertificateExpiredException
import java.time.Instant
import java.time.ZoneId
import java.util.concurrent.TimeUnit

internal fun scheduleWeeklyReview(context: Context) {
    val review = PeriodicWorkRequestBuilder<WeeklyReviewWorker>(1, TimeUnit.DAYS)
        .setInitialDelay(weeklyReviewDelay(Instant.now(), ZoneId.systemDefault()))
        .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build()
    WorkManager.getInstance(context).enqueueUniquePeriodicWork("weekly-review", ExistingPeriodicWorkPolicy.KEEP, review)
}

class WeeklyReviewWorker(context: Context, params: WorkerParameters) : Worker(context, params) {
    override fun doWork(): Result {
        val week = weeklyReviewWeek(Instant.now(), ZoneId.systemDefault()) ?: return Result.success()
        val enrollment = Enrollment(applicationContext)
        val device = enrollment.current() ?: return Result.success()
        val preferences = applicationContext.getSharedPreferences("weekly-review", Context.MODE_PRIVATE)
        val owner = "${device.user}/${device.id}"
        if (preferences.getString(owner, null) == week) return Result.success()
        return try {
            val summary = send(mobileOrigin, "/api/v2/weekly/summary", device, "application/json", write = null)
            val overall = summary.getJSONObject("overall_counts")
            val counts = WeeklyReviewCounts(overall.getLong("pending"), overall.getLong("needs_update"), overall.getLong("conflicts"))
            val mostPending = if (summary.isNull("most_pending_project_id")) null else projectId(summary.getString("most_pending_project_id"))
            require(counts.pending == 0L || mostPending != null) { "weekly_review_missing_pending_project" }
            val groups = summary.getJSONObject("groups")
            val otherProjects = listOf("needs_update", "conflicts").flatMap { group ->
                val rows = groups.getJSONArray(group)
                (0 until rows.length()).map { projectId(rows.getJSONObject(it).getString("project_id")) }
            }
            val project = weeklyReviewProject(mostPending, otherProjects)
            synchronized(notificationLock) {
                val current = enrollment.current()
                if (current?.id != device.id || current.user != device.user) return Result.success()
                val notice = weeklyReview(Instant.now(), ZoneId.systemDefault(), preferences.getString(owner, null), counts)
                    ?: return Result.success()
                WeeklyReviewNotifications.report(applicationContext, current, project, notice) {
                    check(preferences.edit().putString(owner, notice.week).commit()) { "weekly_review_checkpoint_failed" }
                }
            }
            Result.success()
        } catch (_: CertificateExpiredException) {
            Result.failure()
        } catch (failure: ServerFailure) {
            if (failure.status in 500..599 || failure.status == 429) Result.retry() else Result.failure()
        } catch (_: IOException) {
            Result.retry()
        } catch (_: JSONException) {
            Result.failure()
        } catch (_: IllegalArgumentException) {
            Result.failure()
        }
    }

    private fun projectId(value: String): String {
        require(opaqueId.matches(value)) { "weekly_review_invalid_project" }
        return value
    }

    companion object {
        private val notificationLock = Any()
    }
}
