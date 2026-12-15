package com.skeleton.home

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

internal class CoffeeStore(context: Context) {
    private val preferences = context.applicationContext.getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE)

    fun load(): CoffeeLibrary = decode(preferences.getString(KEY_LIBRARY, null)).normalized()

    fun save(library: CoffeeLibrary): CoffeeLibrary {
        val safe = library.normalized()
        preferences.edit().putString(KEY_LIBRARY, encode(safe)).apply()
        return safe
    }

    fun upsert(bean: CoffeeBean): CoffeeLibrary {
        val current = load()
        return save(current.copy(beans = listOf(bean) + current.beans.filterNot { it.id == bean.id }))
    }

    fun upsert(recipe: CoffeeRecipe): CoffeeLibrary {
        val current = load()
        return save(current.copy(recipes = listOf(recipe) + current.recipes.filterNot { it.id == recipe.id }))
    }

    fun deleteBean(id: String): CoffeeLibrary {
        val current = load()
        return save(current.copy(
            beans = current.beans.filterNot { it.id == id },
            recipes = current.recipes.map { if (it.beanId == id) it.copy(beanId = null) else it },
        ))
    }

    fun deleteRecipe(id: String): CoffeeLibrary = save(load().let { it.copy(recipes = it.recipes.filterNot { recipe -> recipe.id == id }) })

    companion object {
        private const val PREFERENCES = "coffee_library_v1"
        private const val KEY_LIBRARY = "library_json"

        internal fun encode(library: CoffeeLibrary): String = JSONObject().apply {
            put("version", 1)
            put("beans", JSONArray().apply { library.beans.forEach { bean -> put(JSONObject().apply {
                put("id", bean.id); put("name", bean.name); put("roaster", bean.roaster); put("origin", bean.origin)
                put("roast", bean.roast); put("process", bean.process); put("tasting_notes", bean.tastingNotes); put("created_at", bean.createdAtEpochMs)
            }) } })
            put("recipes", JSONArray().apply { library.recipes.forEach { recipe -> put(JSONObject().apply {
                put("id", recipe.id); put("name", recipe.name); put("method", recipe.method); put("coffee_g", recipe.coffeeGrams)
                put("water_g", recipe.waterGrams); put("temperature_c", recipe.waterTemperatureC); put("grind", recipe.grind)
                recipe.beanId?.let { put("bean_id", it) }; put("steps", JSONArray(recipe.steps)); put("notes", recipe.notes); put("created_at", recipe.createdAtEpochMs)
            }) } })
        }.toString()

        internal fun decode(raw: String?): CoffeeLibrary {
            if (raw.isNullOrBlank()) return CoffeeLibrary()
            return runCatching {
                val root = JSONObject(raw)
                val beansJson = root.optJSONArray("beans") ?: JSONArray()
                val recipesJson = root.optJSONArray("recipes") ?: JSONArray()
                CoffeeLibrary(
                    beans = (0 until beansJson.length()).mapNotNull { index -> beansJson.optJSONObject(index)?.let { bean ->
                        CoffeeBean(bean.optString("id"), bean.optString("name"), bean.optString("roaster"), bean.optString("origin"),
                            bean.optString("roast", "Середнє"), bean.optString("process"), bean.optString("tasting_notes"), bean.optLong("created_at"))
                    } },
                    recipes = (0 until recipesJson.length()).mapNotNull { index -> recipesJson.optJSONObject(index)?.let { recipe ->
                        val stepsJson = recipe.optJSONArray("steps") ?: JSONArray()
                        CoffeeRecipe(recipe.optString("id"), recipe.optString("name"), recipe.optString("method"), recipe.optDouble("coffee_g"),
                            recipe.optDouble("water_g"), recipe.optInt("temperature_c"), recipe.optString("grind"),
                            recipe.optString("bean_id").takeIf(String::isNotBlank), (0 until stepsJson.length()).map { step -> stepsJson.optString(step) },
                            recipe.optString("notes"), recipe.optLong("created_at"))
                    } },
                )
            }.getOrElse { CoffeeLibrary() }
        }
    }
}
