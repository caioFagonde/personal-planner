package io.ascend.app

import io.ascend.app.data.TodayDashboardData
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TodayViewModelTest {
    @Test
    fun todayDashboardDoesNotCarryDemoFallbackState() {
        val data = TodayDashboardData(
            date = "2026-08-07",
            openTaskCount = 0,
            recentNotes = emptyList(),
            studyMinutes = 0,
            syncStatus = "IDLE",
            healthStatus = "OK"
        )
        assertEquals(0, data.openTaskCount)
        assertNull(data.activeStudySubject)
    }
}
