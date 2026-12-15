package com.skeleton.home

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class CoffeeAdaptationEngineTest {
    private val base = CoffeeAdaptationRecipe(15.0, 250.0, 94, 0)

    @Test fun balancedBrewDoesNotChangeRecipe() {
        val result = CoffeeAdaptationEngine.adapt(base, CoffeeBrewFeedback.BALANCED)
        assertEquals(base, result.recipe)
        assertEquals(CoffeeAdaptationField.NONE, result.changedField)
        assertFalse(result.changed)
    }

    @Test fun extractionFeedbackMovesOnlyGrindOneStep() {
        val sour = CoffeeAdaptationEngine.adapt(base, CoffeeBrewFeedback.SOUR)
        val bitter = CoffeeAdaptationEngine.adapt(base, CoffeeBrewFeedback.BITTER)
        assertEquals(base.copy(grindStep = -1), sour.recipe)
        assertEquals(base.copy(grindStep = 1), bitter.recipe)
        assertEquals(CoffeeAdaptationField.GRIND_STEP, sour.changedField)
        assertEquals(CoffeeAdaptationField.GRIND_STEP, bitter.changedField)
    }

    @Test fun strengthFeedbackMovesOnlyCoffeeDose() {
        val weak = CoffeeAdaptationEngine.adapt(base, CoffeeBrewFeedback.WEAK)
        val strong = CoffeeAdaptationEngine.adapt(base, CoffeeBrewFeedback.STRONG)
        assertEquals(15.5, weak.recipe.coffeeGrams, 0.0)
        assertEquals(14.5, strong.recipe.coffeeGrams, 0.0)
        assertEquals(250.0, weak.recipe.waterGrams, 0.0)
        assertEquals(CoffeeAdaptationField.COFFEE_GRAMS, strong.changedField)
    }

    @Test fun servingTemperatureFeedbackMovesOnlyTemperature() {
        assertEquals(95, CoffeeAdaptationEngine.adapt(base, CoffeeBrewFeedback.TOO_COLD).recipe.waterTemperatureC)
        assertEquals(93, CoffeeAdaptationEngine.adapt(base, CoffeeBrewFeedback.TOO_HOT).recipe.waterTemperatureC)
    }

    @Test fun limitsClampAndDoNotClaimAChangeAtLimit() {
        val limit = CoffeeAdaptationRecipe(250.0, 9_000.0, 100, -20)
        val result = CoffeeAdaptationEngine.adapt(limit, CoffeeBrewFeedback.SOUR)
        assertEquals(CoffeeAdaptationRecipe(250.0, 5_000.0, 100, -20), result.recipe)
        assertFalse(result.changed)
        assertTrue(result.reason.endsWith(":at_limit"))
    }

    @Test fun invalidFloatingPointInputFailsClosed() {
        assertThrows(IllegalArgumentException::class.java) {
            CoffeeAdaptationEngine.adapt(base.copy(coffeeGrams = Double.NaN), CoffeeBrewFeedback.WEAK)
        }
        assertThrows(IllegalArgumentException::class.java) {
            CoffeeAdaptationEngine.adapt(base.copy(waterGrams = Double.POSITIVE_INFINITY), CoffeeBrewFeedback.WEAK)
        }
    }

    @Test fun equalInputAlwaysProducesEqualOutput() {
        val first = CoffeeAdaptationEngine.adapt(base, CoffeeBrewFeedback.BITTER)
        val second = CoffeeAdaptationEngine.adapt(base, CoffeeBrewFeedback.BITTER)
        assertEquals(first, second)
    }
}
