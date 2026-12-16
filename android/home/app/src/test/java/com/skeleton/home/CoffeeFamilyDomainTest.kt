package com.skeleton.home

import com.skeleton.home.CoffeeFamilyDomain as D
import org.junit.Assert.*
import org.junit.Test

class CoffeeFamilyDomainTest {
    private fun setup(): D.State {
        var s = D.setMachine(D.State(), "machine", "v1")
        s = D.addProduct(s, D.Product("bean", "Unlisted beans",
            intensity = D.Intensity(8, 10, D.Evidence.PACKAGE, "front label")))
        s = D.addPack(s, D.Pack("pack-1", "bean"))
        s = D.addPack(s, D.Pack("pack-2", "bean"))
        return D.transition(s, s.revision, "machine", null, "pack-1", 10, D.Association.EXACT)
    }
    private fun cup(id: String, person: String, recipe: String, rating: Int? = 4,
                    pack: String? = "pack-1", association: D.Association = D.Association.EXACT,
                    origin: D.Origin = D.Origin.MANUAL_REPORTED, drink: String = "espresso",
                    confirmed: Boolean = true, at: Long = 11) =
        D.Observation(id, person, "machine", "v1", drink, recipe, at, origin, association,
            pack, rating, confirmed)
    @Test fun sharedPackRestoresSeparateConfirmedRecipesAfterRepurchase() {
        var s = setup()
        s = D.setIntent(s, D.ProfileDrink("a", "espresso"), D.Intent(strength = "mild"))
        s = D.setIntent(s, D.ProfileDrink("b", "espresso"), D.Intent(strength = "strong"))
        s = D.record(s, cup("1", "a", "recipe-a", 5))
        s = D.record(s, cup("2", "b", "recipe-b", 2))
        val prior = s
        s = D.transition(s, s.revision, "machine", "pack-1", "pack-2", 12, D.Association.EXACT)
        assertEquals("pack-2", s.machines.getValue("machine").activePack)
        assertEquals(D.PackStatus.FINISHED, s.packs.getValue("pack-1").status)
        assertEquals(prior.history, s.history)
        assertEquals(prior.intents, s.intents)
        assertEquals(listOf("recipe-a"), D.confirmed(s,"a","espresso","machine","bean").map { it.recipeVersion })
        assertEquals(listOf("recipe-b"), D.confirmed(s,"b","espresso","machine","bean").map { it.recipeVersion })
        assertTrue(D.confirmed(D.setMachine(s,"machine","v2"),"a","espresso","machine","bean").isEmpty())
    }
    @Test fun packageIntensityDoesNotInventRoastAndGtinIsChecked() {
        val p = setup().products.getValue("bean")
        assertNull(p.roast)
        assertEquals(10, p.intensity!!.maximum)
        assertEquals(D.Evidence.PACKAGE, p.intensity.evidence)
        assertTrue(D.validGtin("4006381333931"))
        assertFalse(D.validGtin("4006381333930"))
        assertThrows(IllegalArgumentException::class.java) { D.Product("other","New",gtin="4006381333930") }
    }
    @Test fun staleSwitchDuplicatePackAndReopenAreRejected() {
        val s = setup()
        assertThrows(IllegalArgumentException::class.java) { D.addPack(s,D.Pack("pack-1","bean")) }
        assertThrows(IllegalArgumentException::class.java) { D.transition(s,s.revision-1,"machine","pack-1","pack-2",12) }
        val finished = D.transition(s,s.revision,"machine","pack-1",null,12)
        assertThrows(IllegalArgumentException::class.java) { D.transition(finished,finished.revision,"machine",null,"pack-1",13) }
        assertEquals("pack-1",s.machines.getValue("machine").activePack)
    }
    @Test fun refillKeepsPackAndMixedCannotMasqueradeAsExact() {
        val s = setup()
        var mixed = D.refill(s,s.revision,"machine","pack-1",D.Association.MIXED)
        assertEquals(s.packs,mixed.packs)
        assertThrows(IllegalArgumentException::class.java) { D.record(mixed,cup("1","a","r")) }
        mixed = D.record(mixed,cup("1","a","r",association=D.Association.MIXED))
        assertTrue(D.confirmed(mixed,"a","espresso","machine","bean").isEmpty())
        assertTrue(D.favorites(mixed,"a",D.Dimension.PRODUCT).isEmpty())
        assertEquals(1,D.favorites(mixed,"a",D.Dimension.DRINK).single().samples)
    }
    @Test fun unratedSimulationAndUnconfirmedAreDistinct() {
        var s = D.record(setup(),cup("1","a","r-low",1))
        s = D.record(s,cup("2","a","r-unrated",null,confirmed=false))
        s = D.record(s,cup("3","a","r-sim",5,origin=D.Origin.SIMULATED,confirmed=false))
        val score = D.favorites(s,"a",D.Dimension.PRODUCT).single()
        assertEquals(1.0,score.mean,0.0)
        assertTrue(score.insufficientEvidence)
        assertEquals(listOf("r-low"),D.confirmed(s,"a","espresso","machine","bean").map { it.recipeVersion })
        assertTrue(D.favorites(s,"b",D.Dimension.PRODUCT).isEmpty())
    }
    @Test fun duplicateObservationAndBadRatingDoNotChangeHistory() {
        val one = cup("1","a","r")
        val s = D.record(setup(),one)
        assertThrows(IllegalArgumentException::class.java) { D.record(s,one) }
        assertThrows(IllegalArgumentException::class.java) { D.record(s,cup("2","a","r",6)) }
        assertEquals(listOf(one),s.history)
    }
    @Test fun favoritesGroupAcrossRepeatPacksAndShowDeterministicTies() {
        var s = D.record(setup(),cup("1","a","r",5))
        s = D.transition(s,s.revision,"machine","pack-1","pack-2",12,D.Association.EXACT)
        s = D.record(s,cup("2","a","r",3,pack="pack-2",at=13))
        s = D.record(s,cup("3","a","z",4,pack="pack-2",at=13,drink="latte"))
        val product = D.favorites(s,"a",D.Dimension.PRODUCT).single()
        assertEquals(3,product.samples)
        assertFalse(product.insufficientEvidence)
        val ranked = D.favorites(s,"a",D.Dimension.PRODUCT_DRINK)
        assertEquals(listOf("espresso","latte"),ranked.map { it.key.drink })
        assertTrue(ranked.all { it.tied })
        assertEquals(ranked,D.favorites(s.copy(history=s.history.reversed()),"a",D.Dimension.PRODUCT_DRINK))
    }

    @Test fun bestDrinkCanDifferFromBestBeanAndDrinkPair() {
        var s = D.record(setup(), cup("1","a","r",5))
        s = D.addProduct(s,D.Product("new","Other beans"))
        s = D.addPack(s,D.Pack("pack-3","new"))
        s = D.transition(s,s.revision,"machine","pack-1","pack-3",12,D.Association.EXACT)
        s = D.record(s,cup("2","a","r2",1,pack="pack-3",at=13))
        s = D.record(s,cup("3","a","r3",4,pack="pack-3",drink="latte",at=14))
        assertEquals("latte",D.favorites(s,"a",D.Dimension.DRINK).first().key.drink)
        assertEquals(D.Key("bean","espresso"),D.favorites(s,"a",D.Dimension.PRODUCT_DRINK).first().key)
    }
}
