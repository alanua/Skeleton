package com.skeleton.home

import java.util.Locale

internal const val MAX_COFFEE_BEANS = 100
internal const val MAX_COFFEE_RECIPES = 100
internal const val MAX_COFFEE_STEPS = 20

internal data class CoffeeBean(
    val id: String,
    val name: String,
    val roaster: String = "",
    val origin: String = "",
    val roast: String = "Середнє",
    val process: String = "",
    val tastingNotes: String = "",
    val createdAtEpochMs: Long = 0L,
)

internal data class CoffeeRecipe(
    val id: String,
    val name: String,
    val method: String,
    val coffeeGrams: Double,
    val waterGrams: Double,
    val waterTemperatureC: Int,
    val grind: String = "",
    val beanId: String? = null,
    val steps: List<String> = emptyList(),
    val notes: String = "",
    val createdAtEpochMs: Long = 0L,
) {
    val ratio: Double get() = if (coffeeGrams > 0.0) waterGrams / coffeeGrams else 0.0
    fun ratioLabel(): String = if (ratio > 0.0) "1:${String.format(Locale.US, "%.1f", ratio)}" else "—"
}

internal data class CoffeeLibrary(
    val beans: List<CoffeeBean> = emptyList(),
    val recipes: List<CoffeeRecipe> = emptyList(),
)

internal fun CoffeeBean.normalized(): CoffeeBean = copy(
    id = id.trim().take(80),
    name = name.trim().take(80),
    roaster = roaster.trim().take(80),
    origin = origin.trim().take(120),
    roast = roast.trim().take(40).ifBlank { "Середнє" },
    process = process.trim().take(80),
    tastingNotes = tastingNotes.trim().take(300),
)

internal fun CoffeeRecipe.normalized(): CoffeeRecipe = copy(
    id = id.trim().take(80),
    name = name.trim().take(80),
    method = method.trim().take(60),
    coffeeGrams = coffeeGrams.coerceIn(0.1, 250.0),
    waterGrams = waterGrams.coerceIn(1.0, 5_000.0),
    waterTemperatureC = waterTemperatureC.coerceIn(0, 100),
    grind = grind.trim().take(80),
    beanId = beanId?.trim()?.take(80)?.takeIf(String::isNotBlank),
    steps = steps.map(String::trim).filter(String::isNotBlank).take(MAX_COFFEE_STEPS).map { it.take(300) },
    notes = notes.trim().take(500),
)

internal fun CoffeeLibrary.normalized(): CoffeeLibrary {
    val safeBeans = beans.map(CoffeeBean::normalized).filter { it.id.isNotBlank() && it.name.isNotBlank() }
        .distinctBy(CoffeeBean::id).take(MAX_COFFEE_BEANS)
    val beanIds = safeBeans.map(CoffeeBean::id).toSet()
    val safeRecipes = recipes.map(CoffeeRecipe::normalized).filter { it.id.isNotBlank() && it.name.isNotBlank() && it.method.isNotBlank() }
        .distinctBy(CoffeeRecipe::id).take(MAX_COFFEE_RECIPES).map { recipe ->
            if (recipe.beanId == null || recipe.beanId in beanIds) recipe else recipe.copy(beanId = null)
        }
    return CoffeeLibrary(safeBeans, safeRecipes)
}
