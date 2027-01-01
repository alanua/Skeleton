package com.skeleton.home

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class HomeGamesModeTest {
    @Test
    fun gamesMapsToGamesBackendMode() {
        assertEquals("games", homeBackendMode("games"))
    }

    @Test
    fun explicitVideoStillMapsToVideo() {
        assertEquals("video", homeBackendMode("mpv"))
        assertEquals("youtube", homeBackendMode("kiosk"))
        assertEquals("tv", homeBackendMode("tv"))
    }

    @Test
    fun unknownModesAreNeutral() {
        assertNull(homeBackendMode(""))
        assertNull(homeBackendMode("unknown"))
        assertNull(homeBackendMode("something-else"))
    }

    @Test
    fun gamesPanelIsNotVideoPanel() {
        assertEquals(3, homeRemotePanel("games"))
        assertEquals(1, homeRemotePanel("mpv"))
        assertEquals(-1, homeRemotePanel("unknown"))
        assertEquals(-1, homeRemotePanel(""))
    }
}
