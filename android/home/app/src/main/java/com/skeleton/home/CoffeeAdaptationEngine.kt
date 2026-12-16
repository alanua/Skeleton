package com.skeleton.home

/** A deliberately small vocabulary for a human's assessment of one brew. */
internal enum class CoffeeBrewFeedback {
    BALANCED,
    SOUR,
    BITTER,
    WEAK,
    STRONG,
    TOO_COLD,
    TOO_HOT,
}

/**
 * Numeric, device-independent recipe controls used by the adaptation engine.
 * [grindStep] is an ordinal setting: a larger number is coarser.
 */
internal data class CoffeeAdaptationRecipe(
    val coffeeGrams: Double,
    val waterGrams: Double,
    val waterTemperatureC: Int,
    val grindStep: Int,
)

internal enum class CoffeeAdaptationField {
    NONE,
    COFFEE_GRAMS,
    WATER_TEMPERATURE_C,
    GRIND_STEP,
}

internal data class CoffeeAdaptationResult(
    val recipe: CoffeeAdaptationRecipe,
    val changedField: CoffeeAdaptationField,
    val reason: String,
) {
    val changed: Boolean get() = changedField != CoffeeAdaptationField.NONE
}

/**
 * Pure, deterministic v1 dial-in policy.
 *
 * Exactly one variable is changed for a non-balanced observation. This makes
 * the next tasting useful evidence instead of mixing several hypotheses.
 */
internal object CoffeeAdaptationEngine {
    const val MIN_COFFEE_GRAMS = 0.1
    const val MAX_COFFEE_GRAMS = 250.0
    const val MIN_WATER_GRAMS = 1.0
    const val MAX_WATER_GRAMS = 5_000.0
    const val MIN_TEMPERATURE_C = 0
    const val MAX_TEMPERATURE_C = 100
    const val MIN_GRIND_STEP = -20
    const val MAX_GRIND_STEP = 20

    private const val COFFEE_DELTA_GRAMS = 0.5
    private const val TEMPERATURE_DELTA_C = 1
    private const val GRIND_DELTA = 1

    fun adapt(
        recipe: CoffeeAdaptationRecipe,
        feedback: CoffeeBrewFeedback,
    ): CoffeeAdaptationResult {
        require(recipe.coffeeGrams.isFinite()) { "coffeeGrams must be finite" }
        require(recipe.waterGrams.isFinite()) { "waterGrams must be finite" }

        val baseline = recipe.copy(
            coffeeGrams = recipe.coffeeGrams.coerceIn(MIN_COFFEE_GRAMS, MAX_COFFEE_GRAMS),
            waterGrams = recipe.waterGrams.coerceIn(MIN_WATER_GRAMS, MAX_WATER_GRAMS),
            waterTemperatureC = recipe.waterTemperatureC.coerceIn(MIN_TEMPERATURE_C, MAX_TEMPERATURE_C),
            grindStep = recipe.grindStep.coerceIn(MIN_GRIND_STEP, MAX_GRIND_STEP),
        )

        return when (feedback) {
            CoffeeBrewFeedback.BALANCED -> unchanged(baseline, "balanced")
            CoffeeBrewFeedback.SOUR -> changed(
                baseline,
                baseline.copy(grindStep = (baseline.grindStep - GRIND_DELTA).coerceAtLeast(MIN_GRIND_STEP)),
                CoffeeAdaptationField.GRIND_STEP,
                "sour:finer",
            )
            CoffeeBrewFeedback.BITTER -> changed(
                baseline,
                baseline.copy(grindStep = (baseline.grindStep + GRIND_DELTA).coerceAtMost(MAX_GRIND_STEP)),
                CoffeeAdaptationField.GRIND_STEP,
                "bitter:coarser",
            )
            CoffeeBrewFeedback.WEAK -> changed(
                baseline,
                baseline.copy(coffeeGrams = (baseline.coffeeGrams + COFFEE_DELTA_GRAMS).coerceAtMost(MAX_COFFEE_GRAMS)),
                CoffeeAdaptationField.COFFEE_GRAMS,
                "weak:more_coffee",
            )
            CoffeeBrewFeedback.STRONG -> changed(
                baseline,
                baseline.copy(coffeeGrams = (baseline.coffeeGrams - COFFEE_DELTA_GRAMS).coerceAtLeast(MIN_COFFEE_GRAMS)),
                CoffeeAdaptationField.COFFEE_GRAMS,
                "strong:less_coffee",
            )
            CoffeeBrewFeedback.TOO_COLD -> changed(
                baseline,
                baseline.copy(waterTemperatureC = (baseline.waterTemperatureC + TEMPERATURE_DELTA_C).coerceAtMost(MAX_TEMPERATURE_C)),
                CoffeeAdaptationField.WATER_TEMPERATURE_C,
                "too_cold:hotter",
            )
            CoffeeBrewFeedback.TOO_HOT -> changed(
                baseline,
                baseline.copy(waterTemperatureC = (baseline.waterTemperatureC - TEMPERATURE_DELTA_C).coerceAtLeast(MIN_TEMPERATURE_C)),
                CoffeeAdaptationField.WATER_TEMPERATURE_C,
                "too_hot:cooler",
            )
        }
    }

    private fun unchanged(recipe: CoffeeAdaptationRecipe, reason: String) =
        CoffeeAdaptationResult(recipe, CoffeeAdaptationField.NONE, reason)

    private fun changed(
        before: CoffeeAdaptationRecipe,
        after: CoffeeAdaptationRecipe,
        field: CoffeeAdaptationField,
        reason: String,
    ) = if (before == after) unchanged(after, "$reason:at_limit")
    else CoffeeAdaptationResult(after, field, reason)
}
