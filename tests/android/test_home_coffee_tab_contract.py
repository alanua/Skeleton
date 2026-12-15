from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "android/home/app/src/main/java/com/skeleton/home"


def read(name: str) -> str:
    return (SOURCE / name).read_text(encoding="utf-8")


def test_coffee_is_appended_without_reindexing_existing_navigation() -> None:
    main = read("MainActivity.kt")
    assert 'NavDef("Головна","home"),NavDef("Відео","movie-open"),NavDef("Пристрої","devices"),NavDef("СК","monitor-dashboard"),NavDef("Кава","coffee")' in main
    assert 'NavDef("Головна","home"),NavDef("Відео","movie-open"),NavDef("Сканувати","scanner"),NavDef("Кава","coffee")' in main
    assert "val coffeeTab=if(p.hasSk)4 else 3" in main
    assert "CoffeeScreen { menu=true }" in main


def test_coffee_library_is_bounded_local_and_has_no_control_transport() -> None:
    models = read("CoffeeModels.kt")
    store = read("CoffeeStore.kt")
    screen = read("CoffeeScreen.kt")
    assert "MAX_COFFEE_BEANS = 100" in models
    assert "MAX_COFFEE_RECIPES = 100" in models
    assert "MAX_COFFEE_STEPS = 20" in models
    assert 'getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE)' in store
    assert 'private const val PREFERENCES = "coffee_library_v1"' in store
    assert "URL(" not in store + screen
    assert "HomeApi" not in store + screen
    assert "api.post" not in store + screen
    assert "не запускає кавоварку та не керує нагрівом" in screen


def test_coffee_supports_recipe_and_bean_crud_and_safe_relationship_cleanup() -> None:
    store = read("CoffeeStore.kt")
    screen = read("CoffeeScreen.kt")
    for operation in ["upsert(bean: CoffeeBean)", "upsert(recipe: CoffeeRecipe)", "deleteBean", "deleteRecipe"]:
        assert operation in store
    assert "if (it.beanId == id) it.copy(beanId = null)" in store
    assert "CoffeeBeanDialog" in screen
    assert "CoffeeRecipeDialog" in screen
    assert "ratioLabel()" in screen
