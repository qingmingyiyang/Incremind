package app.incremind.mobile

import java.time.DayOfWeek
import java.time.Duration
import java.time.Instant
import java.time.LocalTime
import java.time.ZoneId

internal data class WeeklyReviewCounts(val pending: Long, val needsUpdate: Long, val conflicts: Long) {
    init {
        require(pending >= 0 && needsUpdate >= 0 && conflicts >= 0) { "weekly_review_counts_must_be_nonnegative" }
    }
}

internal data class WeeklyReviewNotice(val week: String, val body: String)

internal fun weeklyReviewWeek(now: Instant, zone: ZoneId): String? {
    val local = now.atZone(zone)
    if (local.dayOfWeek != DayOfWeek.SUNDAY || local.toLocalTime() < LocalTime.of(18, 0)) return null
    return local.toLocalDate().minusDays(6).toString()
}

internal fun weeklyReview(now: Instant, zone: ZoneId, lastWeek: String?, counts: WeeklyReviewCounts): WeeklyReviewNotice? {
    val week = weeklyReviewWeek(now, zone) ?: return null
    if (week == lastWeek) return null
    val body = listOf("待确认" to counts.pending, "需更新" to counts.needsUpdate, "冲突" to counts.conflicts)
        .filter { it.second > 0 }.joinToString(" · ") { "${it.first} ${it.second}" }
    return body.takeIf { it.isNotEmpty() }?.let { WeeklyReviewNotice(week, it) }
}

internal fun weeklyReviewDelay(now: Instant, zone: ZoneId): Duration {
    if (weeklyReviewWeek(now, zone) != null) return Duration.ZERO
    val local = now.atZone(zone)
    val evening = local.toLocalDate().atTime(18, 0).atZone(zone)
    val next = if (evening.isAfter(local)) evening else evening.plusDays(1)
    return Duration.between(now, next.toInstant())
}

internal fun weeklyReviewProject(mostPending: String?, otherProjects: List<String>): String =
    mostPending ?: otherProjects.minOrNull() ?: "inbox"
