package com.skeleton.home

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CoffeeModelsTest {
    @Test fun ratioIsCalculatedFromMass() {
        val recipe = CoffeeRecipe("v60", "V60", "V60", 15.0, 250.0, 94)
        assertEquals(16.666, recipe.ratio, 0.001)
        assertEquals("1:16.7", recipe.ratioLabel())
    }

    @Test fun normalizationBoundsUserInputAndDropsDanglingBeanReferences() {
        val library = CoffeeLibrary(
            beans = listOf(CoffeeBean("bean", "  Ethiopia  ")),
            recipes = listOf(CoffeeRecipe("recipe", "  Daily  ", " V60 ", 0.0, 9_000.0, 140, beanId = "missing", steps = List(30) { " step $it ")),
        ).normalized()
        assertEquals("Ethiopia", library.beans.single().name)
        assertEquals(0.1, library.recipes.single().coffeeGrams, 0.0)
        assertEquals(5_000.0, library.recipes.single().waterGrams, 0.0)
        assertEquals(100, library.recipes.single().waterTemperatureC)
        assertEquals(MAX_COFFEE_STEPS, library.recipes.single().steps.size)
        assertNull(library.recipes.single().beanId)
    }
}
