package com.skeleton.home

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.UUID

private val CoffeeBg = Color(0xFF0A0D10)
private val CoffeeCard = Color(0xFF151A1F)
private val CoffeeText = Color(0xFFF5F6F7)
private val CoffeeMuted = Color(0xFF8D969F)
private val CoffeeAccent = Color(0xFFFF6A00)

/** Offline notes only: this screen deliberately has no appliance or Home Edge command. */
@Composable
internal fun CoffeeScreen(onMenu: () -> Unit) {
    val context = LocalContext.current
    val store = remember(context) { CoffeeStore(context) }
    var library by remember { mutableStateOf(store.load()) }
    var section by remember { mutableIntStateOf(0) }
    var beanEditor by remember { mutableStateOf<CoffeeBean?>(null) }
    var recipeEditor by remember { mutableStateOf<CoffeeRecipe?>(null) }

    Column(Modifier.fillMaxSize().background(CoffeeBg)) {
        Row(Modifier.fillMaxWidth().height(64.dp).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Кава", color = CoffeeText, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                Text("Локальна бібліотека · офлайн", color = CoffeeMuted, fontSize = 10.sp)
            }
            IconButton(onClick = onMenu) { Text("⋮", color = CoffeeText, fontSize = 25.sp) }
        }
        TabRow(selectedTabIndex = section, containerColor = CoffeeBg, contentColor = CoffeeAccent) {
            Tab(section == 0, onClick = { section = 0 }, text = { Text("Рецепти (${library.recipes.size})") })
            Tab(section == 1, onClick = { section = 1 }, text = { Text("Зерно (${library.beans.size})") })
        }
        Box(Modifier.weight(1f)) {
            if (section == 0) CoffeeRecipeList(library, onEdit = { recipeEditor = it }, onAdd = {
                recipeEditor = CoffeeRecipe("", "", "V60", 15.0, 250.0, 94, steps = listOf("Змочити фільтр", "Блум 30–45 с", "Вливати воду порціями"))
            }) else CoffeeBeanList(library, onEdit = { beanEditor = it }, onAdd = {
                beanEditor = CoffeeBean("", "")
            })
        }
    }
    beanEditor?.let { bean -> CoffeeBeanDialog(bean, onDismiss = { beanEditor = null }, onSave = {
        val saved = it.copy(id = it.id.ifBlank { UUID.randomUUID().toString() }, createdAtEpochMs = it.createdAtEpochMs.takeIf { time -> time > 0 } ?: System.currentTimeMillis())
        library = store.upsert(saved); beanEditor = null
    }, onDelete = bean.id.takeIf(String::isNotBlank)?.let { id -> { library = store.deleteBean(id); beanEditor = null } }) }
    recipeEditor?.let { recipe -> CoffeeRecipeDialog(recipe, library.beans, onDismiss = { recipeEditor = null }, onSave = {
        val saved = it.copy(id = it.id.ifBlank { UUID.randomUUID().toString() }, createdAtEpochMs = it.createdAtEpochMs.takeIf { time -> time > 0 } ?: System.currentTimeMillis())
        library = store.upsert(saved); recipeEditor = null
    }, onDelete = recipe.id.takeIf(String::isNotBlank)?.let { id -> { library = store.deleteRecipe(id); recipeEditor = null } }) }
}

@Composable private fun CoffeeRecipeList(library: CoffeeLibrary, onEdit: (CoffeeRecipe) -> Unit, onAdd: () -> Unit) {
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { CoffeeAddButton("Додати рецепт", onAdd) }
        if (library.recipes.isEmpty()) item { CoffeeEmpty("Збережіть пропорції та кроки улюбленого способу приготування.") }
        items(library.recipes, key = CoffeeRecipe::id) { recipe ->
            val bean = library.beans.firstOrNull { it.id == recipe.beanId }
            Column(Modifier.fillMaxWidth().background(CoffeeCard, RoundedCornerShape(14.dp)).clickable { onEdit(recipe) }.padding(15.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(recipe.name, Modifier.weight(1f), color = CoffeeText, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                    Text(recipe.ratioLabel(), color = CoffeeAccent, fontWeight = FontWeight.Bold)
                }
                Text(listOf(recipe.method, "${recipe.coffeeGrams.clean()} г → ${recipe.waterGrams.clean()} г", "${recipe.waterTemperatureC} °C").joinToString(" · "), color = CoffeeMuted, fontSize = 11.sp)
                bean?.let { Text("Зерно: ${it.name}", color = CoffeeText, fontSize = 11.sp, modifier = Modifier.padding(top = 5.dp)) }
            }
        }
    }
}

@Composable private fun CoffeeBeanList(library: CoffeeLibrary, onEdit: (CoffeeBean) -> Unit, onAdd: () -> Unit) {
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { CoffeeAddButton("Додати зерно", onAdd) }
        if (library.beans.isEmpty()) item { CoffeeEmpty("Додайте зерно, обсмажувальника, походження та смакові ноти.") }
        items(library.beans, key = CoffeeBean::id) { bean ->
            Column(Modifier.fillMaxWidth().background(CoffeeCard, RoundedCornerShape(14.dp)).clickable { onEdit(bean) }.padding(15.dp)) {
                Text(bean.name, color = CoffeeText, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                Text(listOf(bean.roaster, bean.origin, bean.roast).filter(String::isNotBlank).joinToString(" · "), color = CoffeeMuted, fontSize = 11.sp)
                if (bean.tastingNotes.isNotBlank()) Text(bean.tastingNotes, color = CoffeeText, fontSize = 11.sp, modifier = Modifier.padding(top = 5.dp))
            }
        }
    }
}

@Composable private fun CoffeeAddButton(label: String, onClick: () -> Unit) = Button(onClick, Modifier.fillMaxWidth(), colors = ButtonDefaults.buttonColors(containerColor = CoffeeAccent)) { Text(label, color = Color.White, fontWeight = FontWeight.Bold) }
@Composable private fun CoffeeEmpty(text: String) = Text(text, color = CoffeeMuted, fontSize = 12.sp, lineHeight = 18.sp, modifier = Modifier.fillMaxWidth().background(CoffeeCard, RoundedCornerShape(14.dp)).padding(18.dp))

@Composable private fun CoffeeBeanDialog(bean: CoffeeBean, onDismiss: () -> Unit, onSave: (CoffeeBean) -> Unit, onDelete: (() -> Unit)?) {
    var name by remember(bean) { mutableStateOf(bean.name) }; var roaster by remember(bean) { mutableStateOf(bean.roaster) }
    var origin by remember(bean) { mutableStateOf(bean.origin) }; var roast by remember(bean) { mutableStateOf(bean.roast) }
    var process by remember(bean) { mutableStateOf(bean.process) }; var notes by remember(bean) { mutableStateOf(bean.tastingNotes) }
    CoffeeEditDialog(if (bean.id.isBlank()) "Нове зерно" else "Редагувати зерно", onDismiss, { name.isNotBlank() }, {
        onSave(bean.copy(name = name, roaster = roaster, origin = origin, roast = roast, process = process, tastingNotes = notes))
    }, onDelete) {
        CoffeeField(name, { name = it }, "Назва *"); CoffeeField(roaster, { roaster = it }, "Обсмажувальник")
        CoffeeField(origin, { origin = it }, "Походження"); CoffeeField(roast, { roast = it }, "Обсмаження")
        CoffeeField(process, { process = it }, "Обробка"); CoffeeField(notes, { notes = it }, "Смакові ноти")
    }
}

@Composable private fun CoffeeRecipeDialog(recipe: CoffeeRecipe, beans: List<CoffeeBean>, onDismiss: () -> Unit, onSave: (CoffeeRecipe) -> Unit, onDelete: (() -> Unit)?) {
    var name by remember(recipe) { mutableStateOf(recipe.name) }; var method by remember(recipe) { mutableStateOf(recipe.method) }
    var coffee by remember(recipe) { mutableStateOf(recipe.coffeeGrams.clean()) }; var water by remember(recipe) { mutableStateOf(recipe.waterGrams.clean()) }
    var temperature by remember(recipe) { mutableStateOf(recipe.waterTemperatureC.toString()) }; var grind by remember(recipe) { mutableStateOf(recipe.grind) }
    var beanId by remember(recipe) { mutableStateOf(recipe.beanId) }; var steps by remember(recipe) { mutableStateOf(recipe.steps.joinToString("\n")) }; var notes by remember(recipe) { mutableStateOf(recipe.notes) }
    CoffeeEditDialog(if (recipe.id.isBlank()) "Новий рецепт" else "Редагувати рецепт", onDismiss,
        { name.isNotBlank() && method.isNotBlank() && coffee.toDoubleOrNull()?.let { it > 0 } == true && water.toDoubleOrNull()?.let { it > 0 } == true }, {
            onSave(recipe.copy(name = name, method = method, coffeeGrams = coffee.toDouble(), waterGrams = water.toDouble(), waterTemperatureC = temperature.toIntOrNull() ?: 0,
                grind = grind, beanId = beanId, steps = steps.lines(), notes = notes))
        }, onDelete) {
        CoffeeField(name, { name = it }, "Назва *"); CoffeeField(method, { method = it }, "Метод *")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { Box(Modifier.weight(1f)) { CoffeeField(coffee, { coffee = it }, "Кава, г *") }; Box(Modifier.weight(1f)) { CoffeeField(water, { water = it }, "Вода, г *") } }
        CoffeeField(temperature, { temperature = it }, "Температура, °C"); CoffeeField(grind, { grind = it }, "Помел")
        if (beans.isNotEmpty()) {
            Text("Зерно", color = CoffeeMuted, fontSize = 11.sp)
            Row(Modifier.fillMaxWidth().padding(bottom = 6.dp), horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                FilterChip(beanId == null, { beanId = null }, { Text("Не вибрано") })
                beans.take(2).forEach { bean -> FilterChip(beanId == bean.id, { beanId = bean.id }, { Text(bean.name, maxLines = 1) }) }
            }
        }
        CoffeeField(steps, { steps = it }, "Кроки, один на рядок", minLines = 3); CoffeeField(notes, { notes = it }, "Нотатки")
        Text("Рецепт є довідкою. Застосунок не запускає кавоварку та не керує нагрівом.", color = CoffeeMuted, fontSize = 10.sp, lineHeight = 14.sp)
    }
}

@Composable private fun CoffeeEditDialog(title: String, onDismiss: () -> Unit, canSave: () -> Boolean, onSave: () -> Unit, onDelete: (() -> Unit)?, fields: @Composable ColumnScope.() -> Unit) {
    AlertDialog(onDismissRequest = onDismiss, containerColor = CoffeeCard, title = { Text(title, color = CoffeeText) }, text = {
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(7.dp), content = fields)
    }, confirmButton = { Button(onClick = onSave, enabled = canSave(), colors = ButtonDefaults.buttonColors(containerColor = CoffeeAccent)) { Text("Зберегти") } }, dismissButton = {
        Row { onDelete?.let { TextButton(onClick = it) { Text("Видалити", color = Color(0xFFFF7777)) } }; TextButton(onClick = onDismiss) { Text("Скасувати", color = CoffeeMuted) } }
    })
}

@Composable private fun CoffeeField(value: String, onChange: (String) -> Unit, label: String, minLines: Int = 1) = OutlinedTextField(value, onChange, Modifier.fillMaxWidth(), label = { Text(label) }, minLines = minLines, maxLines = if (minLines > 1) 5 else 1, colors = OutlinedTextFieldDefaults.colors(focusedTextColor = CoffeeText, unfocusedTextColor = CoffeeText, focusedBorderColor = CoffeeAccent, unfocusedBorderColor = CoffeeMuted, focusedLabelColor = CoffeeAccent, unfocusedLabelColor = CoffeeMuted))
private fun Double.clean(): String = if (this % 1.0 == 0.0) toInt().toString() else toString()
