package com.skeleton.home

import org.junit.Assert.assertEquals
import org.junit.Test

class CoffeeStoreTest {
    @Test fun jsonRoundTripPreservesLocalLibrary() {
        val source = CoffeeLibrary(
            beans = listOf(CoffeeBean("b1", "Kenya", "Local", "Nyeri", "Світле", "Washed", "berry", 42)),
            recipes = listOf(CoffeeRecipe("r1", "Morning", "V60", 15.0, 250.0, 94, "medium", "b1", listOf("Bloom", "Pour"), "note", 43)),
        )
        assertEquals(source, CoffeeStore.decode(CoffeeStore.encode(source)))
    }

    @Test fun corruptJsonFailsClosedToEmptyLibrary() {
        assertEquals(CoffeeLibrary(), CoffeeStore.decode("not-json"))
    }
}
