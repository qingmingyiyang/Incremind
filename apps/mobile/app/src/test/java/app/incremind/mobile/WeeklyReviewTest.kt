package app.incremind.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test
import java.time.Duration
import java.time.Instant
import java.time.ZoneId

class WeeklyReviewTest {
    private val shanghai = ZoneId.of("Asia/Shanghai")
    private val counts = WeeklyReviewCounts(3, 1, 2)

    @Test
    fun opensAtSundayEighteenAndClosesAtMonday() {
        assertNull(weeklyReview(Instant.parse("2026-11-21T12:00:00Z"), shanghai, null, counts))
        assertNull(weeklyReview(Instant.parse("2026-11-22T09:59:59Z"), shanghai, null, counts))
        assertNotNull(weeklyReview(Instant.parse("2026-11-22T10:00:00Z"), shanghai, null, counts))
        assertNotNull(weeklyReview(Instant.parse("2026-11-22T15:59:59Z"), shanghai, null, counts))
        assertNull(weeklyReview(Instant.parse("2026-11-22T16:00:00Z"), shanghai, null, counts))
    }

    @Test
    fun notifiesAtMostOnceInTheSameLocalWeek() {
        val first = weeklyReview(Instant.parse("2026-11-22T10:00:00Z"), shanghai, null, counts)!!
        assertEquals("2026-11-16", first.week)
        assertNull(weeklyReview(Instant.parse("2026-11-22T12:00:00Z"), shanghai, first.week, counts))
        assertNotNull(weeklyReview(Instant.parse("2026-11-29T10:00:00Z"), shanghai, first.week, counts))
    }

    @Test
    fun zeroCountsDoNotNotify() {
        assertNull(weeklyReview(Instant.parse("2026-11-22T10:00:00Z"), shanghai, null, WeeklyReviewCounts(0, 0, 0)))
    }

    @Test
    fun textIncludesOnlyTheNonzeroGroups() {
        val now = Instant.parse("2026-11-22T10:00:00Z")
        assertEquals("待确认 3 · 需更新 1 · 冲突 2", weeklyReview(now, shanghai, null, counts)!!.body)
        assertEquals("需更新 1", weeklyReview(now, shanghai, null, WeeklyReviewCounts(0, 1, 0))!!.body)
        assertEquals("冲突 2", weeklyReview(now, shanghai, null, WeeklyReviewCounts(0, 0, 2))!!.body)
    }

    @Test
    fun theSameInstantUsesTheSelectedTimezone() {
        val now = Instant.parse("2026-11-22T10:30:00Z")
        assertNotNull(weeklyReview(now, shanghai, null, counts))
        assertNull(weeklyReview(now, ZoneId.of("UTC"), null, counts))
        assertNull(weeklyReview(now, ZoneId.of("America/New_York"), null, counts))
        assertNull(weeklyReview(now, ZoneId.of("Pacific/Kiritimati"), null, counts))
    }

    @Test
    fun weekIdentityFollowsMondayAcrossTheYearBoundary() {
        val first = weeklyReview(Instant.parse("2027-01-03T10:00:00Z"), shanghai, null, counts)!!
        assertEquals("2026-12-28", first.week)
        assertNull(weeklyReview(Instant.parse("2027-01-03T14:00:00Z"), shanghai, first.week, counts))
        val next = weeklyReview(Instant.parse("2027-01-10T10:00:00Z"), shanghai, first.week, counts)!!
        assertEquals("2027-01-04", next.week)
    }

    @Test
    fun largeCountsKeepTheirValuesWithoutOverflow() {
        val notice = weeklyReview(Instant.parse("2026-11-22T10:00:00Z"), shanghai, null,
            WeeklyReviewCounts(Long.MAX_VALUE, 1, 0))!!
        assertEquals("待确认 ${Long.MAX_VALUE} · 需更新 1", notice.body)
    }

    @Test
    fun rejectsNegativeCounts() {
        assertThrows(IllegalArgumentException::class.java) { WeeklyReviewCounts(-1, 0, 0) }
        assertThrows(IllegalArgumentException::class.java) { WeeklyReviewCounts(0, -1, 0) }
        assertThrows(IllegalArgumentException::class.java) { WeeklyReviewCounts(0, 0, -1) }
    }

    @Test
    fun schedulesTheLocalEveningAndCanStartInsideTheWindow() {
        assertEquals(Duration.ofHours(1), weeklyReviewDelay(Instant.parse("2026-11-18T09:00:00Z"), shanghai))
        assertEquals(Duration.ofHours(22), weeklyReviewDelay(Instant.parse("2026-11-18T12:00:00Z"), shanghai))
        assertEquals(Duration.ZERO, weeklyReviewDelay(Instant.parse("2026-11-22T12:00:00Z"), shanghai))
    }

    @Test
    fun localEveningSchedulingFollowsDaylightSavingTime() {
        assertEquals(Duration.ofHours(23), weeklyReviewDelay(
            Instant.parse("2027-03-13T23:00:00Z"), ZoneId.of("America/New_York")))
    }

    @Test
    fun opensTheMostPendingProjectBeforeOtherGroups() {
        assertEquals("beta", weeklyReviewProject("beta", listOf("alpha", "gamma")))
    }

    @Test
    fun projectsWithUpdatesOrConflictsUseAStableOrder() {
        assertEquals("alpha", weeklyReviewProject(null, listOf("gamma", "alpha", "beta", "alpha")))
        assertEquals("inbox", weeklyReviewProject(null, emptyList()))
    }
}
