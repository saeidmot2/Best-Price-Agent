import urllib.parse
import re
"""تست آفلاین با پاسخ‌های ساختگی: python test_agent.py"""
import json, threading
import unittest
from unittest import mock
from pathlib import Path
from tempfile import TemporaryDirectory
import agent, categories, describe, sources, server, providers

FAKE = {
    "digikala": {"data": {"widgets": [{"data": {"widgets": [{"type": "product", "data": {
        "id": 1, "title_fa": "هدفون انکر مدل Q20i", "url": {"uri": "/product/dkp-1/"},
        "default_variant": {"price": {"selling_price": 30000000, "rrp_price": 35000000}}}}]}}]}},
    "torob": {"results": [
        {"name1": "هدفون انکر Q20i", "price": 2800000, "web_client_absolute_url": "/p/a/", "random_key": "a"},
        {"name1": "کاور هدفون انکر Q20i", "price": 100000, "web_client_absolute_url": "/p/b/"}]},
    "torob_sellers": {"results": [{"price": 2750000, "page_url": "https://example.com/x", "shop_name": "نمونه"}]},
    "basalam": {"products": []},
}


class Test(unittest.TestCase):
    def setUp(self):
        server._SEARCH_CACHE.clear()
        patcher = mock.patch.object(agent, "backend", lambda: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_pipeline(self):
        with mock.patch.object(sources, "get_json", lambda url, params=None, tag="": FAKE[tag]), \
             mock.patch.dict("os.environ", {}, clear=True):
            r = agent.search("هدفون انکر q20i")
        self.assertEqual([o["price"] for o in r["results"]], [2750000, 2800000, 3000000])
        self.assertIn("باسلام", r["errors"])

    def test_one_source_down(self):
        def fake(url, params=None, tag=""):
            if tag == "digikala":
                raise OSError("down")
            return FAKE[tag]
        with mock.patch.object(sources, "get_json", fake), mock.patch.dict("os.environ", {}, clear=True):
            r = agent.search("هدفون انکر q20i")
        self.assertEqual(len(r["results"]), 2)
        self.assertIn("دیجی‌کالا", r["errors"])

    def test_loose_matching(self):
        q = "گوشی موبایل samsung s 24 fe"
        self.assertGreaterEqual(agent.relevance(q, "سامسونگ Galaxy S24 FE ظرفیت 256GB"), 0.55)
        self.assertLess(agent.relevance(q, "گوشی سامسونگ Galaxy S23 FE"), 0.55)
        self.assertLess(agent.relevance(q, "قاب گوشی سامسونگ S24 FE"), 0.55)

    def test_mixed_farsi_english_product_query_variants(self):
        variants = [query for query, _ in agent.search_query_variants("ASM 04 مینی سنگ dca")]
        self.assertIn("ASM 04 مینی سنگ dca", variants)
        self.assertTrue(any("asm04" in query and "dca" in query and "mini angle grinder" in query
                            for query in variants))
        self.assertTrue(any("mini grinder" in query for query in variants))
        self.assertEqual(agent.normalize_product_text("DCA ASM 04 مینی‌سنگ"), "dca asm 04 mini angle grinder")
        self.assertEqual(agent.brand_in_text("ASM 04 مینی سنگ dca"), "دی سی ای")

    def test_explicit_brand_keeps_listings_without_brand_in_title(self):
        rows = [
            sources.offer("نمونه", "مینی سنگ ASM04", 1000, "https://example.com/model-only"),
            sources.offer("نمونه", "مینی سنگ Bosch GWS", 900, "https://example.com/bosch"),
        ]
        with mock.patch.dict(sources.SOURCES, {"نمونه": lambda q: rows}, clear=True):
            result = agent.search("ASM 04 مینی سنگ dca", use_ai=False)
        self.assertIn("https://example.com/model-only", [o["url"] for o in result["results"]])
        self.assertNotIn("https://example.com/bosch", [o["url"] for o in result["results"]])

    def test_search_runs_original_and_normalized_queries(self):
        seen = []
        def fake(url, params=None, tag=""):
            if params and params.get("q"):
                seen.append(params["q"])
            return FAKE[tag]
        with mock.patch.object(sources, "get_json", fake), mock.patch.dict("os.environ", {}, clear=True):
            agent.search("ASM 04 مینی سنگ dca")
        self.assertIn("ASM 04 مینی سنگ dca", seen)
        self.assertTrue(any("asm04 mini angle grinder dca" in query for query in seen))

    def test_query_keeps_model_name(self):
        with mock.patch.object(agent, "setting", lambda n: None):
            self.assertEqual(agent.make_query("هدفون انکر Q20i"), "هدفون انکر Q20i")
            self.assertEqual(agent.make_query("خرید گوشی سامسونگ S24 FE"), "گوشی سامسونگ S24 FE")

    def test_brand_and_image(self):
        self.assertEqual(agent.brand_of("گوشی موبایل Samsung Galaxy S24"), "سامسونگ")
        self.assertEqual(agent.brand_of("کفش ورزشی ملی مدل آرین"), "ملی")
        self.assertIsNone(agent.brand_of("دلستر خانواده"))
        self.assertEqual(sources.image_of({"main": {"url": ["https://a/b.jpg"]}}), "https://a/b.jpg")

    def test_model_extraction_and_summaries(self):
        self.assertEqual(agent.model_of("هدفون انکر مدل Q20i"), "Q20I")
        self.assertEqual(agent.model_of("گوشی موبایل Samsung Galaxy S24 FE"), "S24 FE")
        rows = [
            {"title": "هدفون انکر Q20i", "brand": "انکر", "model": "Q20I", "price": 250,
             "url": "https://example.com/1", "votes": 20, "rating": 4.7},
            {"title": "هدفون انکر Q20i", "brand": "انکر", "model": "Q20I", "price": 230,
             "url": "https://example.com/2", "votes": 10, "rating": 4.5},
            {"title": "هدفون سونی WH1000XM5", "brand": "سونی", "model": "WH1000XM5", "price": 400,
             "url": "https://example.com/3", "votes": 5, "rating": 4.8},
        ]
        models = agent.summarize_models(rows)
        self.assertEqual(models[0]["model"], "Q20I")
        self.assertEqual(models[0]["cheapest_price"], 230)
        self.assertEqual(models[0]["offer_count"], 2)

    def test_model_extraction_preserves_series_and_variant_names(self):
        cases = {
            "گوشی سامسونگ Galaxy S24 Ultra": "S24 ULTRA",
            "گوشی سامسونگ Galaxy S24 FE": "S24 FE",
            "گوشی شیائومی Redmi Note 13 Pro 5G": "REDMI NOTE 13 PRO 5G",
            "گوشی اپل iPhone 15 Pro Max": "IPHONE 15 PRO MAX",
            "هدفون سونی WH-1000XM5": "WH1000XM5",
            "لپ تاپ لنوو ThinkPad T14 Gen 4": "THINKPAD T14",
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(agent.model_of(title), expected)

    def test_summarize_models_can_return_all_models(self):
        rows = [
            {"title": f"گوشی سامسونگ Galaxy S{i}", "brand": "سامسونگ", "price": 1000000+i,
             "url": f"https://example.com/{i}"} for i in range(1, 13)
        ]
        self.assertEqual(len(agent.summarize_models(rows, max_models=None)), 12)

    def test_category_discovery_does_not_limit_models_to_featured_six(self):
        rows = []
        for i in range(1, 13):
            rows.append({"title": f"گوشی سامسونگ Galaxy S{i}", "brand": "سامسونگ",
                         "model": f" S{i}", "price": 1000000+i, "url": f"https://example.com/{i}",
                         "image": None, "votes": 0, "rating": None, "key": None})
        fake = {"results": rows, "links": {}}
        with mock.patch.object(agent, "search", return_value=fake):
            result = agent.discover_category("سامسونگ", "گوشی")
        self.assertEqual(len(result["model_choices"]), 12)


    def test_search_keeps_only_explicit_brand(self):
        rows = [
            sources.offer("نمونه", "گوشی Samsung Galaxy S24", 1000, "https://example.com/samsung"),
            sources.offer("نمونه", "گوشی Xiaomi Redmi Note 13", 800, "https://example.com/xiaomi"),
        ]
        with mock.patch.dict(sources.SOURCES, {"نمونه": lambda q: rows}, clear=True):
            result = agent.search("گوشی سامسونگ", use_ai=False)
        self.assertEqual(result["requested_brand"], "سامسونگ")
        self.assertTrue(all(o["brand"] == "سامسونگ" for o in result["results"]))

    def test_query_with_model_searches_prices_instead_of_category_screen(self):
        for query in ("گوشی سامسونگ a55", "آیفون 13", "کیف لپ تاپ ایسوس", "قاب گوشی سامسونگ", "شارژر آیفون"):
            with self.subTest(query=query), mock.patch.dict(sources.SOURCES, {}, clear=True):
                result = agent.search(query, stage="category", use_ai=False)
            self.assertEqual(result["discovery_type"], "results")

    def test_base_model_search_includes_pro_variants_and_hides_absurd_prices(self):
        def row(title, price, n):
            return sources.offer("نمونه", title, price, f"https://example.com/{n}")
        rows = [row("گوشی آیفون 18", 9000000, 1), row("iPhone 18 256GB", 11000000, 2),
                row("Apple iPhone 18", 12000000, 3), row("گوشی اپل آیفون ۱۸ پرومکس 256", 320000000, 4),
                row("iPhone 18 Pro 256GB", 260000000, 5), row("iPhone18ProMax 512GB", 380000000, 6),
                row("iPhone 17 Pro Max", 200000000, 7)]
        ranked = agent.rank(agent.search_query_variants("iphone 18"), rows)
        clean = {o["url"][-1] for o in ranked if not o["suspicious"]}
        self.assertEqual(clean, {"4", "5", "6"})
        self.assertNotIn("7", {o["url"][-1] for o in ranked})
        exact = agent.rank(agent.search_query_variants("iphone 18 pro max"), rows)
        self.assertEqual({o["url"][-1] for o in exact}, {"4", "6"})

    def test_base_iphone_search_also_asks_stores_for_pro_models(self):
        variants = [q for q, _ in agent.search_query_variants("آیفون 18")]
        self.assertIn("iphone 18 pro max", variants)
        self.assertIn("iphone 18 pro", variants)

    def test_unregistered_phones_are_labelled_only_when_stated(self):
        for text in ("گوشی آیفون 13 بدون رجیستری", "آیفون 14 رجیستر نشده", "S24 کد رجیستری ندارد",
                     "گوشی ریجستر\u200cنشده", "iPhone 15 not registered"):
            self.assertTrue(sources.offer("x", text, 1, "https://e/1")["unregistered"], text)
        for text in ("گوشی آیفون 13", "آیفون 13 رجیستر شده", "S24 با رجیستری", "آیفون رجیستری مسافری"):
            self.assertFalse(sources.offer("x", text, 1, "https://e/1")["unregistered"], text)
        self.assertTrue(sources.offer("x", "آیفون 13", 1, "https://e/2", description="فاقد رجیستری")["unregistered"])

    def test_ai_status_requires_a_real_answer(self):
        for answer, expected in (("OK", True), ("", True), (None, False)):
            with mock.patch.object(agent, "llm", lambda *a, **k: answer):
                self.assertEqual(server.api_call("GET", "/api/ai-status"), ({"connected": expected}, 200))

    def test_phone_code_search_drops_unrelated_goods_entirely(self):
        good = ["گوشی موبایل سامسونگ Galaxy S25 Ultra 256GB", "Samsung Galaxy S25", "S25 FE 256GB",
                "گوشی سامسونگ S25 همراه با شارژر", "Galaxy S25 با قاب و شارژر"]
        bad = ["رژ لب مایع کد S25", "کابل شارژ مدل S25", "آچار بکس S25", "قاب گوشی سامسونگ S25",
               "گلس مناسب برای Galaxy S25", "باتری گوشی سامسونگ S25", "ساعت هوشمند S25", "رنگ مو S25"]
        rows = [sources.offer("x", t, 1000, f"https://e/{i}") for i, t in enumerate(good + bad)]
        for query in ("s25", "S 25", "گوشی سامسونگ s25"):
            titles = {o["title"] for o in agent.rank(agent.search_query_variants(query), rows)}
            self.assertEqual(titles, set(good), query)

    def test_phone_cases_are_not_listed_as_suspicious_phones(self):
        def row(title, price, n):
            return sources.offer("x", title, price, f"https://e/{n}")
        rows = [row("گوشی سامسونگ Galaxy S25 256GB", 90000000, 1), row("Samsung Galaxy S25 Ultra", 120000000, 2),
                row("گارد سامسونگ S25", 300000, 3), row("گارد گوشی Galaxy S25 Ultra", 450000, 4),
                row("Samsung S25 silicone case", 500000, 5), row("سامسونگ S25 نانو شیلد", 600000, 6),
                row("Galaxy S25 طرح اولیه 256GB", 15000000, 7), row("Samsung Galaxy S25 128GB", 9000000, 8)]
        ranked = agent.rank(agent.search_query_variants("s25"), rows)
        self.assertEqual({o["url"][-1] for o in ranked if not o["suspicious"]}, {"1", "2"})
        self.assertEqual({o["url"][-1] for o in ranked if o["suspicious"]}, {"8"})

    def test_accessory_search_is_not_filtered_as_phone(self):
        for query in ("کابل s25", "قاب آیفون 13", "رژ لب s25"):
            self.assertFalse(agent.is_phone_query(query), query)

    def test_results_are_classified_by_goods_type(self):
        for title, expected in (("گوشی موبایل سامسونگ S25", "موبایل"), ("قاب گوشی آیفون 13", "لوازم جانبی موبایل"),
                                ("کیف لپ تاپ ایسوس", "کیف و زیورآلات"), ("دوچرخه کوهستان 26", "دوچرخه و اسکوتر"),
                                ("عروسک خرسی", "اسباب‌بازی و کودک"), ("دریل شارژی بوش", "ابزار شارژی"),
                                ("یخچال فریزر اسنوا", "لوازم خانگی برقی"), ("چیز ناشناخته", "سایر")):
            self.assertEqual(categories.category_of(title), expected, title)

    def test_hand_powered_and_cordless_tools_are_separate_categories(self):
        cases = (
            ("ابزار و تجهیزات دستی", "ابزار و تجهیزات دستی"),
            ("مجموعه آچار و پیچ گوشتی دستی", "ابزار و تجهیزات دستی"),
            ("آچار فرانسه صنعتی", "ابزار و تجهیزات دستی"),
            ("دریل شارژی بوش", "ابزار شارژی"),
            ("پیچ گوشتی شارژی دی سی ای", "ابزار شارژی"),
            ("مینی فرز شارژی", "ابزار شارژی"),
            ("دریل برقی چکشی", "ابزار برقی"),
            ("مینی فرز برقی دی سی ای", "ابزار برقی"),
            ("اره گردبر برقی", "ابزار برقی"),
        )
        for title, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(categories.category_of(title), expected)

        self.assertIn("ابزار و تجهیزات دستی", categories.CATEGORIES)
        self.assertNotIn("ابزار و تجهیزات", categories.CATEGORIES)

    def test_expanded_product_categories_and_subcategories(self):
        cases = (
            ("مادربرد ایسوس B650", "قطعات کامپیوتر"),
            ("فشارسنج دیجیتال امرن", "سلامت و پزشکی"),
            ("ماشین اصلاح صورت فیلیپس", "لوازم شخصی برقی"),
            ("عطر مردانه دیور ساواج", "عطر و ادکلن"),
            ("سشوار و اتو مو", "مراقبت و زیبایی مو"),
            ("کت و شلوار مردانه هاکوپیان", "کت و شلوار"),
            ("شلوار جین مردانه", "شلوار"),
            ("پیراهن مردانه", "پیراهن"),
            ("کیف دوشی زنانه", "کیف زنانه"),
            ("کیف پول مردانه", "کیف مردانه"),
            ("عینک آفتابی", "عینک"),
            ("کمربند مردانه", "اکسسوری مردانه"),
            ("گوشواره زنانه", "اکسسوری زنانه"),
            ("دریل شارژی دی سی ای", "ابزار شارژی"),
            ("مینی فرز برقی دی سی ای", "ابزار برقی"),
        )
        for title, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(categories.category_of(title), expected)


    def test_category_tree_separates_overlapping_domains_and_excludes_estate_transactions(self):
        self.assertIn("مراقبت مو", categories.SHOP_TREE["زیبایی و سلامت"])
        self.assertNotIn("املاک - خرید", categories.CATEGORIES)
        self.assertNotIn("املاک - اجاره", categories.CATEGORIES)
        self.assertEqual(categories.category_of("شامپو ضدریزش مو"), "مراقبت و زیبایی مو")
        self.assertEqual(categories.category_of("کرم ضد آفتاب صورت"), "زیبایی و بهداشت")
        self.assertEqual(categories.category_of("فشارسنج دیجیتال امرن"), "سلامت و پزشکی")
        self.assertEqual(categories.category_of("کت و شلوار مردانه"), "کت و شلوار")
        self.assertEqual(categories.category_of("پیراهن زنانه"), "پیراهن")
        self.assertEqual(categories.category_of("کفش مردانه"), "کفش")
        self.assertEqual(categories.category_of("کمربند مردانه"), "اکسسوری مردانه")
        self.assertEqual(categories.category_of("گوشواره زنانه"), "اکسسوری زنانه")

    def test_real_estate_is_not_a_product_category_and_vehicle_scope_is_unified(self):
        self.assertNotIn("املاک", categories.SHOP_TREE)
        self.assertNotIn("خودرو", categories.SHOP_TREE["خودرو و موتورسیکلت"])
        page = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
        self.assertNotIn("<option>املاک</option>", page)
        for kind in ("product", "vehicle", "real_estate"):
            self.assertIn(f'data-kind="{kind}"', page)
        self.assertIn('<div id="vehicle-options" hidden>', page)
        self.assertNotIn('id="vehicle-part"', page)

    def test_iranian_vehicle_makes_and_models(self):
        cases = (
            ("پژو 206 تیپ 2", ("پژو", "206")),
            ("پژو 207 پانوراما", ("پژو", "207")),
            ("پژو 405 GLX", ("پژو", "405")),
            ("سمند سورن پلاس", ("سمند", "سورن پلاس")),
            ("بنز E200", ("بنز", "E200")),
            ("رنو ساندرو", ("رنو", "ساندرو")),
            ("تویوتا کمری", ("تویوتا", "کمری")),
            ("هیوندای سانتافه", ("هیوندای", "سانتافه")),
            ("بی ام و X5", ("بی ام و", "X5")),
            ("ام وی ام X22", ("ام وی ام", "X22")),
        )
        for title, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(categories.vehicle_details(title), expected)
                self.assertEqual(categories.category_of(title), "خودرو")

    def test_vehicle_parts_are_subcategorized_and_keep_vehicle_reference(self):
        cases = (
            ("لنت ترمز پژو 206", "قطعات ترمز", ("پژو", "206")),
            ("سپر جلو سمند", "قطعات بدنه خودرو", ("سمند", None)),
            ("گیربکس رنو L90", "قطعات موتور و گیربکس", ("رنو", "L90")),
            ("باتری خودرو تویوتا کمری", "قطعات برق و الکترونیک خودرو", ("تویوتا", "کمری")),
            ("لاستیک خودرو پژو 207", "لاستیک و رینگ خودرو", ("پژو", "207")),
            ("فیلتر روغن پژو 405", "لوازم مصرفی خودرو", ("پژو", "405")),
        )
        for title, expected_category, expected_vehicle in cases:
            with self.subTest(title=title):
                self.assertEqual(categories.category_of(title), expected_category)
                self.assertEqual(categories.vehicle_details(title), expected_vehicle)

    def test_real_estate_categories_and_transaction_type(self):
        cases = (
            ("خرید آپارتمان ۸۰ متری تهران", "آپارتمان", ("خرید", "آپارتمان")),
            ("اجاره آپارتمان دو خوابه", "آپارتمان", ("اجاره", "آپارتمان")),
            ("فروش زمین مسکونی", "زمین", ("خرید", "زمین")),
            ("اجاره ویلا استخردار", "ویلا", ("اجاره", "ویلا")),
            ("منزل ویلایی فروشی", "منزل ویلایی", ("خرید", "منزل ویلایی")),
        )
        for title, expected_category, expected_details in cases:
            with self.subTest(title=title):
                self.assertEqual(categories.category_of(title), expected_category)
                self.assertEqual(categories.real_estate_details(title), expected_details)

    def test_real_estate_search_uses_selected_city_and_classified_sources(self):
        with mock.patch.object(sources, "divar", return_value=[
            sources.offer("دیوار", "اجاره آپارتمان دو خوابه مشهد", 15000000, "https://example.com/divar", location="مشهد")
        ]) as divar_search, mock.patch.object(sources, "sheypoor", return_value=[
            sources.offer("شیپور", "اجاره آپارتمان مشهد", 14000000, "https://example.com/sheypoor", location="مشهد")
        ]) as sheypoor_search:
            result = agent.search("", use_ai=False, search_kind="real_estate", city="mashhad",
                                  transaction_type="اجاره", property_type="آپارتمان")
        divar_search.assert_called()
        sheypoor_search.assert_called()
        self.assertEqual(divar_search.call_args.kwargs["city"], "mashhad")
        self.assertEqual(sheypoor_search.call_args.kwargs["city"], "mashhad")
        self.assertEqual(result["search_kind"], "real_estate")
        self.assertTrue(all(x["source"] in ("دیوار", "شیپور") for x in result["results"]))

    def test_real_estate_search_supports_multiple_cities_and_deduplicates(self):
        same_tehran = sources.offer("دیوار", "آپارتمان فروشی", 1000000000,
                                    "https://example.com/shared", location="تهران")
        same_mashhad = sources.offer("دیوار", "آپارتمان فروشی", 1000000000,
                                     "https://example.com/shared", location="مشهد")
        other = sources.offer("شیپور", "آپارتمان فروشی مشهد", 1100000000,
                              "https://example.com/mashhad", location="مشهد")
        with mock.patch.object(sources, "divar",
                               side_effect=lambda q, city=None, category=None: [same_tehran] if city == "tehran" else
                               [same_mashhad] if city == "mashhad" else []) as divar_search:
            with mock.patch.object(sources, "sheypoor",
                                   side_effect=lambda q, city=None, category=None: [other] if city == "mashhad" else []) as sheypoor_search:
                result = agent.search("", use_ai=False, search_kind="real_estate",
                                      cities=["tehran", "mashhad", "tehran", "شهر دستی"])
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual({call.kwargs.get("city") for call in divar_search.call_args_list}, {"tehran", "mashhad", "شهر دستی"})
        self.assertEqual({call.kwargs.get("city") for call in sheypoor_search.call_args_list}, {"tehran", "mashhad", "شهر دستی"})
        self.assertTrue(any("شهر دستی" in call.args[0] for call in divar_search.call_args_list))
        self.assertTrue(any("شهر دستی" in call.args[0] for call in sheypoor_search.call_args_list))

    def test_real_estate_city_filter_uses_structured_city_not_street_or_query_text(self):
        self.assertTrue(agent._city_location_matches("مازندران، بابل، مرکز شهر", "بابل", "babol"))
        self.assertFalse(agent._city_location_matches("مازندران، قائم‌شهر، خیابان بابل", "بابل", "babol"))
        self.assertFalse(agent._city_location_matches("خیابان بابل، قائم‌شهر", "بابل", "babol"))
        self.assertFalse(agent._city_location_matches(None, "بابل", "babol"))
        self.assertTrue(agent._city_location_matches({"city": "بابل", "district": "مرکز"}, "بابل", "babol"))

    def test_real_estate_results_are_filtered_by_structured_city_for_each_source(self):
        babol = sources.offer("شیپور", "آپارتمان خیابان بابل", 1000000000,
                              "https://example.com/babol", location="مازندران، بابل")
        qaem = sources.offer("شیپور", "آپارتمان خیابان بابل قائم‌شهر", 900000000,
                             "https://example.com/qaem", location="مازندران، قائم‌شهر، خیابان بابل")
        with mock.patch.object(sources, "divar", return_value=[]), \
             mock.patch.object(sources, "sheypoor", return_value=[babol, qaem]):
            result = agent.search("", use_ai=False, search_kind="real_estate", cities=["بابل"])
        self.assertEqual([item["url"] for item in result["results"]], ["https://example.com/babol"])

    def test_real_estate_search_without_selected_city_has_no_city_filter(self):
        with mock.patch.object(sources, "divar", return_value=[]) as divar_search:
            with mock.patch.object(sources, "sheypoor", return_value=[]) as sheypoor_search:
                agent.search("", use_ai=False, search_kind="real_estate", cities=[])
        self.assertTrue(divar_search.called)
        self.assertTrue(sheypoor_search.called)
        self.assertTrue(all(call.kwargs.get("city") is None for call in divar_search.call_args_list))
        self.assertTrue(all(call.kwargs.get("city") is None for call in sheypoor_search.call_args_list))

    def test_city_list_parser_deduplicates_and_ignores_invalid_json(self):
        self.assertEqual(server._parse_city_list('["tehran", "mashhad", "tehran", " "]'),
                         ["tehran", "mashhad"])
        self.assertEqual(server._parse_city_list("not-json"), [])
        self.assertEqual(server._parse_city_list('{"city":"tehran"}'), [])

    def test_vehicle_parts_search_checks_torob_and_tags_selected_vehicle(self):
        rows = [sources.offer("ترب", "لنت ترمز جلو پژو 206", 1500000, "https://example.com/part")]
        with mock.patch.object(sources, "torob", return_value=rows) as torob_search, \
             mock.patch.object(sources, "divar", return_value=[]), \
             mock.patch.object(sources, "sheypoor", return_value=[]):
            result = agent.search("", use_ai=False, search_kind="vehicle_parts",
                                  vehicle_part="قطعات ترمز", vehicle_make="پژو", vehicle_model="206")
        torob_search.assert_called()
        self.assertTrue(result["results"])
        self.assertEqual(result["results"][0]["vehicle_make"], "پژو")
        self.assertEqual(result["results"][0]["vehicle_model"], "206")

    def test_vehicle_search_uses_selected_make_and_model(self):
        with mock.patch.object(sources, "divar", return_value=[
            sources.offer("دیوار", "پژو 206 تیپ 2", 500000000, "https://example.com/206")
        ]) as divar_search, mock.patch.object(sources, "sheypoor", return_value=[]):
            result = agent.search("", use_ai=False, search_kind="vehicle",
                                  vehicle_make="پژو", vehicle_model="206")
        self.assertIn("پژو 206", divar_search.call_args.args[0])
        self.assertEqual(result["results"][0]["vehicle_make"], "پژو")
        self.assertEqual(result["results"][0]["vehicle_model"], "206")

    def test_car_tab_keeps_only_whole_cars(self):
        cars = ("پژو 206 تیپ 2 مدل 1398", "پژو206 سفید موتور سالم", "206 تیپ ۵ بدون رنگ", "فروش فوری سمند سورن پلاس",
                "تیبا 2 قیمت مناسب", "پژو 207 دنده‌ای با سانروف")
        for title in cars:
            self.assertTrue(categories.is_car_listing(title, 600_000_000), title)
        others = ("موتور کامل پژو 206", "سپر جلو بنز E200", "لوازم یدکی پراید", "پژو 405 اوراقی", "خریدار پژو 206",
                  "اجاره خودرو سمند با راننده", "ماکت فلزی بنز", "موتورسیکلت هوندا", "گیربکس تویوتا کمری",
                  "پراید 131 موتور کامل", "ماشین لباسشویی بوش")
        for title in others:
            self.assertFalse(categories.is_car_listing(title, 600_000_000), title)
        self.assertFalse(categories.is_car_listing("پژو 206", 3_000_000))

    def test_car_search_matches_make_model_and_free_words(self):
        rows = [sources.offer("شیپور", title, price, "https://example.com/%d" % i) for i, (title, price) in enumerate((
            ("پژو 206 سفید", 700_000_000), ("پژو 207 سفید", 900_000_000), ("پژو 206 مشکی", 650_000_000),
            ("206 تیپ 2 سفید", 600_000_000), ("رینگ پژو 206 سفید", 60_000_000), ("سمند سفید", 500_000_000)))]
        with mock.patch.object(sources, "divar", return_value=[]), \
             mock.patch.object(sources, "sheypoor", return_value=rows) as sheypoor_search, \
             mock.patch.object(sources, "torob") as torob_search:
            result = agent.search("پژو ۲۰۶ سفید", use_ai=False, search_kind="vehicle")
        self.assertEqual([o["title"] for o in result["results"]], ["206 تیپ 2 سفید", "پژو 206 سفید"])
        self.assertEqual(sheypoor_search.call_args.args[0], "پژو 206")
        torob_search.assert_not_called()
        self.assertFalse(any(o["suspicious"] for o in result["results"]))

    def test_classified_search_uses_only_chosen_source(self):
        with mock.patch.object(sources, "divar", return_value=[]) as divar_search, \
             mock.patch.object(sources, "sheypoor", return_value=[]) as sheypoor_search:
            agent.search("", use_ai=False, search_kind="vehicle", include_sheypoor=True)
        divar_search.assert_not_called()
        sheypoor_search.assert_called()

    def test_property_search_filters_type_transaction_and_neighbourhood(self):
        rows = [sources.offer("شیپور", title, price, "https://example.com/%d" % i) for i, (title, price) in enumerate((
            ("آپارتمان 90 متری سعادت‌آباد", 9_000_000_000), ("90 متر دو خواب سعادت آباد", 8_000_000_000),
            ("رهن و اجاره آپارتمان سعادت آباد", 800_000_000), ("مغازه سعادت آباد", 7_000_000_000),
            ("زمین مسکونی سعادت آباد", 6_000_000_000), ("خریدار آپارتمان سعادت آباد", 5_000_000_000),
            ("آپارتمان پونک", 4_000_000_000)))]
        with mock.patch.object(sources, "divar", return_value=[]), \
             mock.patch.object(sources, "sheypoor", return_value=rows):
            result = agent.search("سعادت آباد", use_ai=False, search_kind="real_estate")
        self.assertEqual([o["title"] for o in result["results"]],
                         ["90 متر دو خواب سعادت آباد", "آپارتمان 90 متری سعادت‌آباد"])

    def test_offer_preserves_optional_listing_date_and_location(self):
        item = sources.offer("دیوار", "آپارتمان", 1000000000, "https://example.com/a",
                             posted_at="2026-12-25T10:00:00Z", location="تهران")
        self.assertEqual(item["posted_at"], "2026-12-25T10:00:00Z")
        self.assertEqual(item["location"], "تهران")

    def test_page_offers_the_same_goods_types(self):
        page = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
        line = page.split("const CATEGORY_TREE_UI=", 1)[1].split(";\n", 1)[0]
        expected = {group: {name: words.split("|")[0] for name, words in subs.items()}
                    for group, subs in categories.SHOP_TREE.items()}
        self.assertEqual(json.loads(line), expected)
        for group in categories.SHOP_TREE:
            self.assertIn(f"<option>{group}</option>", page)
        self.assertNotIn('id="categories"', page)  # فهرست تکراری «نوع کالا» حذف شده است

    def test_shop_category_places_titles_in_the_right_group(self):
        cases = (("گوشی موبایل سامسونگ با قاب هدیه", "گوشی موبایل"), ("قاب گوشی آیفون 15", "قاب و کاور"),
                 ("تلویزیون ال جی 55 اینچ", "تلویزیون"), ("مینی فرز شارژی", "ابزار شارژی"),
                 ("روغن موتور بهران", "روغن و مواد مصرفی"), ("روغن زیتون", "خواربار"),
                 ("عینک شنا", "شنا و ورزش آبی"), ("پژو 206 تیپ 2", "خودرو"))
        for title, expected in cases:
            self.assertEqual(categories.shop_category(title)[1], expected, title)
        self.assertEqual(categories.shop_category("ASM04-125 DCA"), (None, None))

    def test_search_scope_filters_expand_relevant_subfilters_and_allow_blank_query(self):
        page = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
        filters_start = page.index('<details class="card" id="filters">')
        scope_start = page.index('<div id="special-search">')
        filters_end = page.index('</details>', filters_start)
        self.assertLess(filters_start, scope_start)
        self.assertLess(scope_start, filters_end)
        for field in ("property-transaction", "property-type", "property-min-area", "property-max-area",
                      "property-min-year", "property-max-year", "vehicle-min-km", "vehicle-max-km",
                      "vehicle-min-year", "vehicle-max-year", "min", "max"):
            self.assertIn(f'id="{field}"', page)
        # قیمت و فروشگاه فقط یک بار تعریف می‌شوند و بین تب‌ها مشترک‌اند
        for gone in ("vehicle-min-price", "vehicle-max-price", "property-min-price", "property-max-price"):
            self.assertNotIn(gone, page)
        self.assertIn("localeCompare(b[0],'fa')", page)
        self.assertNotIn('فهرست شهرهای بزرگ بر پایه داده‌های سرشماری', page)
        self.assertIn("metricValue(o,'area')", page)
        self.assertIn("metricValue(o,'km')", page)

        self.assertIn('id="generic-product-source"', page)
        self.assertIn("'generic-product-filters','source','clean-row'", page)
        self.assertNotIn("فروشگاه‌ها روی نتایج اعمال می‌شوند", page)
        self.assertIn('id="city-search"', page)
        self.assertIn('id="city-options"', page)
        self.assertIn('id="city-manual"', page)
        self.assertIn('cities:JSON.stringify(searchOptions.cities||getSelectedCities())', page)
        self.assertNotIn('id="search-city"', page)
        self.assertIn('id="product-main-category"', page)
        self.assertIn("CATEGORY_TREE_UI", page)
        self.assertNotIn('id="scope-vehicle"', page)
        self.assertNotIn('id="scope-vehicle-parts"', page)
        self.assertIn('id="vehicle-make"', page)
        self.assertIn('id="vehicle-model"', page)
        self.assertNotIn("if(!q && searchKind==='product') return;", page)

    def test_tool_model_with_size_suffix_is_found_by_base_code(self):
        titles = ["مینی فرز دی سی ای مدل ASM04-125", "مینی فرز دی\u200cسی\u200cای ASM04-100",
                  "فرز انگشتی DCA ASM 04-125"]
        rows = [sources.offer("x", t, 3000000, f"https://e/{i}") for i, t in enumerate(titles)]
        for query in ("Asm04", "ASM 04 dca"):
            found = [o["title"] for o in agent.rank(agent.search_query_variants(query), rows)]
            self.assertEqual(sorted(found), sorted(titles), query)

    def test_cheaper_tool_offers_are_not_marked_suspicious(self):
        prices = [15000000, 15500000, 22000000, 23000000, 55000000, 60000000, 65000000]
        rows = [sources.offer("x", "مینی فرز DCA ASM04-125", price, f"https://e/{i}") for i, price in enumerate(prices)]
        ranked = agent.rank(agent.search_query_variants("asm04"), rows)
        self.assertEqual([o["price"] for o in ranked if o["suspicious"]], [])
        rows.append(sources.offer("x", "مینی فرز DCA ASM04-125", 1500000, "https://e/low"))
        ranked = agent.rank(agent.search_query_variants("asm04"), rows)
        self.assertEqual([o["price"] for o in ranked if o["suspicious"]], [1500000])

    def test_repeated_cheaper_offers_are_labelled_for_review_but_kept(self):
        def rows(title, prices):
            return [sources.offer("x", title, p, f"https://e/{i}") for i, p in enumerate(prices)]
        offers = rows("مینی فرز DCA ASM04-125", [15000000, 15500000, 22000000, 23000000, 55000000, 60000000])
        offers.append(sources.offer("x", "مینی فرز DCA ASM04-125 قسطی", 16000000, "https://e/q"))
        offers.append(sources.offer("x", "مینی فرز DCA ASM04-125 دست دوم", 15200000, "https://e/u"))
        ranked = agent.rank(agent.search_query_variants("asm04"), offers)
        self.assertEqual(len(ranked), 8)
        self.assertEqual(sorted(o["price"] for o in ranked if o["needs_review"]), [15000000, 15500000])
        phones = rows("گوشی سامسونگ Galaxy S25", [60000000, 61000000, 90000000, 91000000])
        ranked = agent.rank(agent.search_query_variants("s25"), phones)
        self.assertFalse(any(o.get("needs_review") for o in ranked))

    def test_review_label_is_consistent_for_equal_and_nearby_prices(self):
        prices = [8, 15, 16, 17, 21, 22, 23, 24, 25, 40]
        rows = [sources.offer("x", f"مینی فرز DCA ASM{i:02d}", p * 1000000, f"https://e/{i}")
                for i, p in enumerate(prices)]
        ranked = agent.rank(agent.search_query_variants("asm"), rows)
        labelled = sorted(o["price"] // 1000000 for o in ranked if o["needs_review"])
        self.assertEqual(labelled, [15, 16, 17])

    def test_suspicious_offers_show_the_base_price(self):
        rows = [sources.offer("x", "گوشی سامسونگ Galaxy S25", p, f"https://e/{p}")
                for p in (90000000, 92000000, 94000000, 9000000)]
        ranked = agent.rank(agent.search_query_variants("s25"), rows)
        low = next(o for o in ranked if o["suspicious"])
        self.assertEqual(low["review_base"], 92000000)

    def test_stylus_and_other_phone_parts_are_not_phones(self):
        for title in ("قلم موبایل s23", "قلم لمسی سامسونگ S23 Ultra", "Samsung S23 Ultra S Pen",
                      "نگهدارنده موبایل S23", "دسته گوشی S23"):
            self.assertFalse(agent.is_phone_title(title), title)
        for title in ("گوشی سامسونگ S23 Ultra با قلم", "فروش فوری گوشی S23", "سامسونگ گوشی S23 256GB"):
            self.assertTrue(agent.is_phone_title(title), title)
        self.assertEqual(categories.category_of("قلم موبایل s23"), "لوازم جانبی موبایل")

    def test_vpn_warning_only_when_stores_refuse_the_connection(self):
        def refused(q):
            raise OSError("EOF occurred in violation of protocol")
        for stores, expected in (({"a": refused, "b": refused}, True), ({"a": lambda q: [], "b": lambda q: []}, False),
                                 ({"a": refused, "b": lambda q: [sources.offer("b", "هدفون Q20i", 1000, "https://e/1")]}, False)):
            with mock.patch.dict(sources.SOURCES, stores, clear=True):
                self.assertEqual(agent.search("هدفون Q20i", use_ai=False)["vpn_warning"], expected)

    def test_car_parts_are_not_listed_as_cars(self):
        for title in ("آینه بغل سمند", "کاور صندلی سمند", "چراغ جلو سمند", "دسته راهنما سمند"):
            self.assertEqual(categories.category_of(title), "قطعات و لوازم خودرو", title)
        self.assertEqual(categories.category_of("سمند سورن", 2000000), "قطعات و لوازم خودرو")
        self.assertEqual(categories.category_of("ماکت سمند", 500000), "اسباب‌بازی و کودک")
        for title in ("سمند LX مدل 1399", "فروش فوری سمند سورن"):
            self.assertEqual(categories.category_of(title, 700000000), "خودرو", title)

    def test_ambiguous_brand_names_need_context(self):
        for text in ("میله پرده", "کیف دل آرا", "ساعت دیواری بست فلزی"):
            self.assertIsNone(agent.brand_in_text(text), text)
        for text, brand in (("لپ‌تاپ دل", "دل"), ("تلویزیون سام 55", "سام"), ("برند میله", "میله")):
            self.assertEqual(agent.brand_in_text(text), brand)

    def test_copy_equipment_and_scale_models_are_not_counterfeit(self):
        for title in ("کاغذ کپی A4", "دستگاه کپی Canon", "پرینتر اسکن و کپی HP", "ماکت خودرو 1:1"):
            self.assertIsNone(sources.counterfeit_reason(title), title)
        self.assertIsNotNone(sources.counterfeit_reason("گوشی S26 کپی"))

    def test_similar_rule_keeps_other_colors_and_generic_titles(self):
        flagged = server._normalized_words("کفش ورزشی مردانه مشکی")
        for title in ("کفش ورزشی مردانه سفید", "کفش"):
            self.assertFalse(server._similar_words(server._normalized_words(title), flagged), title)

    def test_provider_key_is_not_reused_for_a_new_address(self):
        with TemporaryDirectory() as temp:
            data = Path(temp) / "providers.enc"
            with mock.patch.object(providers, "DATA", data), mock.patch.object(providers, "KEY", data.with_suffix(".key")):
                saved = providers.save({"name": "a", "base_url": "https://one.example/v1", "model": "m", "api_key": "k"})
                with self.assertRaises(ValueError):
                    providers.save({"id": saved["id"], "name": "a", "base_url": "https://two.example/v1", "model": "m"})

    def test_product_search_uses_name_mode_only(self):
        page = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
        self.assertIn("mode:'name'", page)
        self.assertNotIn('id="mode"', page)
        self.assertNotIn("شرح کالا", page)
        self.assertNotIn("$('mode')", page)

    def test_single_non_brand_word_still_searches_products(self):
        with mock.patch.dict(sources.SOURCES, {}, clear=True):
            result = agent.search("هندزفری", stage="brand", use_ai=False)
        self.assertEqual(result["discovery_type"], "results")

    def test_iranian_television_brands_are_available(self):
        result = agent.search("تلویزیون", stage="category", use_ai=False)
        brands = [item["brand"] for item in result["brand_choices"]]
        for brand in ("ایکس ویژن", "جی پلاس", "شهاب", "سام", "بست", "امرسان"):
            self.assertIn(brand, brands)
            self.assertIn("تلویزیون", agent.BRAND_CATEGORIES[brand])

    def test_iranian_brands_are_recognized_in_titles(self):
        self.assertEqual(agent.brand_of("تلویزیون ایکس ویژن مدل 55XYU745"), "ایکس ویژن")
        self.assertEqual(agent.brand_of("تلویزیون جی پلاس مدل GTV-55"), "جی پلاس")

    def test_multiword_categories_are_discovered(self):
        for query in ("ماشین ظرفشویی", "کفش ورزشی", "ماشین لباسشویی"):
            result = agent.search(query, stage="category", use_ai=False)
            self.assertEqual(result["discovery_type"], "category_brands")

    def test_iranian_shoe_and_leather_brands_are_suggested(self):
        for query, category, expected in (
            ("کفش", "کفش", ("کفش ملی", "شیفر", "پاما", "چرم مشهد", "نوین چرم")),
            ("کفش چرم", "کفش چرم", ("چرم مشهد", "مارال چرم", "درسا", "چرم آرا", "چرم وحید")),
        ):
            result = agent.search(query, stage="category", use_ai=False)
            self.assertEqual(result["discovery_type"], "category_brands")
            self.assertEqual(result["category"], category)
            brands = [item["brand"] for item in result["brand_choices"]]
            for brand in expected:
                self.assertIn(brand, brands)

    def test_iranian_clothing_brands_are_suggested(self):
        result = agent.search("لباس", stage="category", use_ai=False)
        self.assertEqual(result["category"], "پوشاک")
        brands = [item["brand"] for item in result["brand_choices"]]
        for brand in ("هاکوپیان", "بادی اسپینر", "گراد", "سله بن", "سارک", "تولیکا", "آر ان اس"):
            self.assertIn(brand, brands)

    def test_generic_categories_build_brand_lists_from_shared_taxonomy(self):
        for query, category, expected in (
            ("گوشی", "گوشی", ("سامسونگ", "شیائومی", "اپل")),
            ("هدفون", "هدفون", ("سونی", "جی بی ال", "انکر")),
            ("کفش", "کفش", ("نایک", "آدیداس", "پوما")),
            ("ماشین ظرفشویی", "ماشین ظرفشویی", ("بوش", "زیمنس", "بکو")),
            ("کولر", "کولر گازی", ("گری", "اجنرال")),
        ):
            result = agent.search(query, stage="category", use_ai=False)
            self.assertEqual(result["discovery_type"], "category_brands")
            self.assertEqual(result["category"], category)
            brands = [item["brand"] for item in result["brand_choices"]]
            for brand in expected:
                self.assertIn(brand, brands)

    def test_branded_product_search_opens_model_discovery_first(self):
        for query in ("گوشی سامسونگ", "Samsung phone"):
            with self.subTest(query=query), mock.patch.object(
                agent, "discover_category",
                return_value={"query": query, "category": "گوشی", "brand": "سامسونگ",
                              "model_choices": [], "results": [], "links": {}}
            ) as discover:
                result = agent.search(query, stage="category", use_ai=False)
            self.assertEqual(result["discovery_type"], "category")
            self.assertEqual(result["brand"], "سامسونگ")
            discover.assert_called_once_with("سامسونگ", "گوشی", False, False)

    def test_classified_source_options_reach_model_discovery(self):
        with mock.patch.object(
            agent, "discover_category",
            return_value={"query": "گوشی سامسونگ", "category": "گوشی", "brand": "سامسونگ",
                          "model_choices": [], "results": [], "links": {}}
        ) as discover:
            agent.search("گوشی سامسونگ", stage="category", use_ai=False,
                         include_divar=True, include_sheypoor=True)
        discover.assert_called_once_with("سامسونگ", "گوشی", True, True)

    def test_model_discovery_passes_classified_source_options_to_search(self):
        with mock.patch.object(agent, "search", return_value={"results": [], "links": {}}) as search:
            agent.discover_category("سامسونگ", "گوشی", include_divar=True, include_sheypoor=False)
        search.assert_called_once_with("گوشی سامسونگ", mode="name", use_ai=False,
                                       include_divar=True, include_sheypoor=False)

    def test_single_brand_still_opens_brand_categories(self):
        result = agent.search("انکر", stage="category", use_ai=False)
        self.assertEqual(result["discovery_type"], "brand")
        self.assertEqual(result["requested_brand"], "انکر")

    def test_generic_washing_machine_category_suggests_global_and_iranian_brands(self):
        result = agent.search("لباسشویی", stage="category", use_ai=False)
        self.assertEqual(result["discovery_type"], "category_brands")
        self.assertEqual(result["category"], "ماشین لباسشویی")
        brands = [item["brand"] for item in result["brand_choices"]]
        for brand in ("سامسونگ", "ال جی", "بوش", "زیمنس", "بکو", "هایر",
                      "پاکشوما", "اسنوا", "دوو", "جی پلاس", "ایکس ویژن"):
            self.assertIn(brand, brands)

    def test_washing_machine_brand_categories(self):
        for brand in ("سامسونگ", "ال جی", "بوش", "پاکشوما", "اسنوا", "دوو", "زیمنس", "بکو"):
            self.assertIn("ماشین لباسشویی", agent.BRAND_CATEGORIES[brand])

    def test_ai_review_empty_array_rejects_all_results(self):
        rows = [{"title": "ماشین لباسشویی سامسونگ"}, {"title": "قطعه لباسشویی"}]
        with mock.patch.object(agent, "llm", lambda *a: "[]"):
            kept, note = agent.review("ماشین لباسشویی", rows)
        self.assertEqual(kept, [])
        self.assertIn("هیچ‌یک", note)

    def test_ai_review_failure_marks_results_unreviewed(self):
        rows = [{"title": "ماشین لباسشویی سامسونگ"}, {"title": "قطعه لباسشویی"}]
        with mock.patch.object(agent, "llm", lambda *a: "پاسخ نامعتبر"):
            kept, note = agent.review("ماشین لباسشویی", rows)
        self.assertEqual(len(kept), 2)
        self.assertTrue(all(item.get("ai_reviewed") is False for item in kept))
        self.assertIn("تأیید", note)

    def test_generic_television_category_suggests_global_brands(self):
        result = agent.search("تلویزیون", stage="category", use_ai=False)
        self.assertEqual(result["discovery_type"], "category_brands")
        brands = [item["brand"] for item in result["brand_choices"]]
        for brand in ("سامسونگ", "ال جی", "سونی", "تی سی ال", "هایسنس", "شیائومی"):
            self.assertIn(brand, brands)

    def test_brand_discovery_stage(self):
        result = agent.search("انکر", stage="brand")
        self.assertEqual(result["discovery_type"], "brand")
        self.assertEqual(result["requested_brand"], "انکر")
        self.assertIn("پاور بانک", [x["category"] for x in result["brand_categories"]])
        self.assertIn("هندزفری", [x["category"] for x in result["brand_categories"]])

    def test_brand_category_lists_are_comprehensive(self):
        sony = [x["category"] for x in agent.brand_categories("سونی")]
        samsung = [x["category"] for x in agent.brand_categories("سامسونگ")]
        self.assertIn("تلویزیون", sony)
        self.assertIn("کنسول بازی", sony)
        self.assertGreater(len(sony), 4)
        self.assertIn("تلویزیون", samsung)
        self.assertGreater(len(samsung), 4)

    def test_anker_powerbank_model_discovery(self):
        fake_market = {"results": [], "links": {}}
        with mock.patch.object(agent, "search", return_value=fake_market):
            result = agent.discover_category("انکر", "پاور بانک")
        names = [x["model"] for x in result["model_choices"]]
        self.assertIn("A110D", names)
        self.assertIn("Nano Power Bank 10K 30W", names)
        self.assertTrue(any(x["region"] == "جهانی" for x in result["model_choices"]))
        self.assertTrue(any(x["region"] == "ایران" for x in result["model_choices"]))

    def test_explicit_brand_is_reported(self):
        self.assertEqual(agent.brand_in_text("قیمت گوشی سامسونگ"), "سامسونگ")
        self.assertEqual(agent.brand_in_text("هدفون anker"), "انکر")
        self.assertIsNone(agent.brand_in_text("هدفون بلوتوثی"))

    def test_description_mode(self):
        text = "چیزی می خواهم که بتوان تلویزیون را روی آن قرار دهم و ارتفاع آن قابل تنظیم باشد."
        self.assertEqual(describe.guess(text), [("پایه تلویزیون", "قابل تنظیم"), ("میز تلویزیون", "قابل تنظیم")])
        rows = {"results": [
            {"name1": "پایه تلویزیون ایستاده مدل A", "price": 900, "web_client_absolute_url": "/p/1/"},
            {"name1": "پایه تلویزیون قابل تنظیم مدل B", "price": 1500, "web_client_absolute_url": "/p/2/"},
            {"name1": "تلویزیون سامسونگ", "price": 100, "web_client_absolute_url": "/p/3/"}]}
        fake = lambda url, params=None, tag="": rows if tag == "torob" else {}
        with mock.patch.object(sources, "get_json", fake), mock.patch.object(agent, "setting", lambda n: None):
            r = agent.search(text, "desc")
        self.assertEqual([o["price"] for o in r["results"]], [1500, 900])

    def test_pipe_reducer(self):
        for text in ("وسیله ای که لوله 2 اینچ را به 3 اینچ وصل کند", "چیزی که لوله دو اینچ رو به سه اینچ وصل کنه"):
            names = [core for core, _ in describe.guess(text)]
            self.assertEqual(names, ["تبدیل 3 به 2", "بوشن تبدیلی 3 به 2", "تبدیل 90 به 63"])
        self.assertGreaterEqual(agent.relevance("تبدیل 3 به 2", "تبدیل گالوانیزه 3 به 2 اینچ"), 0.55)
        self.assertLess(agent.relevance("تبدیل 3 به 2", "لوله 2 اینچ گالوانیزه"), 0.55)

    def test_ai_review_keeps_unreviewed_candidates_for_replacement(self):
        rows = [{"title": f"کالای {i}", "ai_reviewed": False} for i in range(1, 24)]
        with mock.patch.object(agent, "llm", lambda *a: "[1,3]"):
            kept, note = agent.review("کالا", rows)
        self.assertEqual([x["title"] for x in kept[:2]], ["کالای 1", "کالای 3"])
        self.assertEqual(len(kept), 5)
        self.assertTrue(all(x["ai_reviewed"] for x in kept[:2]))
        self.assertTrue(all(x.get("ai_reviewed") is False for x in kept[2:]))
        self.assertIn("جایگزینی", note)

    def test_ai_review(self):
        rows = [{"title": "پایه تلویزیون"}, {"title": "کنترل تلویزیون"}]
        with mock.patch.object(agent, "llm", lambda *a: "[۱]"):
            kept, _ = agent.review("پایه", [dict(r) for r in rows])
        self.assertEqual([o["title"] for o in kept], ["پایه تلویزیون"])
        with mock.patch.object(agent, "llm", lambda *a: "نمی‌دانم"):
            self.assertEqual(len(agent.review("پایه", rows)[0]), 2)



    @staticmethod
    def _sheypoor_page(*ads):
        items = [{"type": "normal", "id": str(n), "attributes": attrs,
                  "fullAttributes": [{"key": "متراژ", "value": "155"}, {"key": "نوع ملک", "value": "آپارتمان"}]}
                 for n, attrs in enumerate(ads)]
        data = "9:" + json.dumps(items, ensure_ascii=False, separators=(",", ":"))
        half = len(data) // 2  # داده بین دو تکه بریده می‌شود
        return "".join("<script>self.__next_f.push([1,%s])</script>" % json.dumps(part)
                       for part in (data[:half], data[half:]))

    def test_sheypoor_public_search_normalizes_listings(self):
        page = self._sheypoor_page({
            "title": "فروش آپارتمان 155 متر", "url": "https://www.sheypoor.com/v/فروش-1.html",
            "location": "بابل، شهرک بهزاد", "timePassedLabel": "ساعاتی پیش", "telephone": "0910XXX5141",
            "price": [{"amount": "14,500,000,000", "currency": "تومان"}]})
        with mock.patch.object(sources, "_fetch_page", return_value=page) as fetched:
            rows = sources.sheypoor("", city="بابل", category="buy-apartment")
            result = agent.search("", use_ai=False, search_kind="real_estate", cities=["بابل"],
                                  include_sheypoor=True, area="شهرک بهزاد")
        self.assertEqual(fetched.call_args_list[0].args[0],
                         "https://www.sheypoor.com/s/babol/houses-apartments-for-sale")
        self.assertEqual((rows[0]["price"], rows[0]["location"]), (14500000000, "بابل، شهرک بهزاد"))
        self.assertEqual(rows[0]["posted_label"], "ساعاتی پیش")
        self.assertIn("155 متر", rows[0]["description"])
        self.assertNotIn("0910", json.dumps(rows))
        self.assertEqual(len(result["results"]), 1)
        # برنامه شهر فارسی را هم باید به صفحه همان شهر ببرد، نه جستجوی سراسری
        self.assertIn("sheypoor.com/s/babol/houses-apartments-for-sale?", fetched.call_args_list[-1].args[0])

    def test_sheypoor_rial_price_converts_to_toman(self):
        page = self._sheypoor_page({"title": "گوشی", "url": "/v/phone-123.html",
                                    "price": [{"amount": "100,000,000", "currency": "IRR"}]})
        with mock.patch.object(sources, "_fetch_page", return_value=page):
            rows = sources.sheypoor("گوشی سامسونگ")
        self.assertEqual(rows[0]["price"], 10000000)
        self.assertEqual(rows[0]["url"], "https://www.sheypoor.com/v/phone-123.html")

    def test_divar_uses_official_query_and_normalizes_used_post(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return b'{"posts":[{"token":"abc12345","title":"iPhone 13","city":"tehran","price":{"mode":"\xd9\x85\xd9\x82\xd8\xb7\xd9\x88\xd8\xb9","value":"25000000"},"data":{"status":"used","description":"\xda\xa9\xd8\xa7\xd8\xb1\xda\xa9\xd8\xb1\xd8\xaf\xd9\x87"}}]}'
        captured = {}
        def fake_open(request, timeout=0):
            captured["body"] = request.data.decode("utf-8")
            captured["headers"] = request.headers
            return Response()
        with mock.patch.dict("os.environ", {"DIVAR_API_KEY": "test-key", "DIVAR_CITY": "tehran"}), \
             mock.patch.object(sources, "_open", fake_open):
            rows = sources.divar("آیفون 13")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["price"], 25000000)
        self.assertTrue(rows[0]["used"])
        self.assertEqual(rows[0]["url"], "https://divar.ir/v/abc12345")
        self.assertIn("query_text", captured["body"])
        self.assertNotIn("brand_model", captured["body"])

    def test_divar_without_key_reads_the_public_search_page(self):
        card = ('<a href="/v/{t}/{t}"><article class="kt-post-card"><div><h2 class="kt-post-card__title">{title}</h2>'
                '<div class="kt-post-card__description">{a}</div><div class="kt-post-card__description">{b}</div>'
                '<span class="kt-post-card__bottom-description">لحظاتی پیش</span></div>'
                '<img data-src="https://s100.divarcdn.com/{t}.jpg"></article></a>')
        page = (card.format(t="AAA", title="پژو 206", a="۱۲۰,۰۰۰ کیلومتر", b="۷۰۰,۰۰۰,۰۰۰ تومان")
                + card.format(t="BBB", title="آپارتمان ۸۰ متری", a="ودیعه: ۵۰۰,۰۰۰,۰۰۰ تومان", b="اجاره: ۱۰,۰۰۰,۰۰۰ تومان")
                + card.format(t="CCC", title="مبل", a="نو", b="توافقی"))
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = page.encode()
        with mock.patch.dict("os.environ", {}, clear=True), \
             mock.patch.object(sources, "_open", return_value=response) as opened:
            offers = sources.divar("پژو 206", city="tehran", category="car")
        self.assertIn("https://divar.ir/s/tehran/car?q=", opened.call_args.args[0].full_url)
        self.assertEqual([o["price"] for o in offers], [700_000_000, 500_000_000])
        self.assertEqual(offers[0]["url"], "https://divar.ir/v/AAA/AAA")
        self.assertTrue(offers[0]["used"])
        self.assertEqual(offers[0]["location"], "تهران")
        self.assertIn("کیلومتر", offers[0]["description"])

    def test_divar_reads_ads_embedded_as_page_data(self):
        def row(token, title, price):
            data = {"@type": "type.googleapis.com/widgets.PostRowData", "title": title,
                    "action": {"type": "VIEW_POST", "payload": {"token": token}},
                    "image_url": "https://s100.divarcdn.com/a.webp", "middle_description_text": price,
                    "bottom_description_text": "دقایقی پیش", "token": token}
            # مانند صفحه واقعی: نویسه / به صورت \u002F
            return json.dumps({"widget_type": "POST_ROW", "data": data}, ensure_ascii=False,
                              separators=(",", ":")).replace("/", "\\u002F")
        page = "<script>window.__PRELOADED_STATE__ = [%s];</script>" % ",".join([
            row("wawkbgKF", "فروش واحد ۱۱۵ متری", "۱۲,۵۰۰,۰۰۰,۰۰۰ تومان"),
            row("wawkbgKF", "فروش واحد ۱۱۵ متری", "۱۲,۵۰۰,۰۰۰,۰۰۰ تومان"),
            row("wavEo8m7", "آپارتمان ۹۰ متری", "توافقی"),
            '{"token":"wawkbgKF","sort_date":"1798356233047303"}'])
        with mock.patch.dict("os.environ", {"DIVAR_API_KEY": ""}), \
             mock.patch.object(sources, "_fetch_page", return_value=page):
            offers = sources.divar("", city="بابل", category="buy-apartment")
            result = agent.search("", use_ai=False, search_kind="real_estate",
                                  cities=["بابل"], include_divar=True)
        self.assertEqual([o["price"] for o in offers], [12500000000, 0])
        self.assertEqual(offers[0]["url"], "https://divar.ir/v/wawkbgKF")
        self.assertEqual(offers[0]["image"], "https://s100.divarcdn.com/a.webp")
        self.assertEqual(offers[0]["posted_at"], 1798356233)
        self.assertIsNone(offers[1]["posted_at"])
        self.assertIn("فروش واحد ۱۱۵ متری", json.dumps(result, ensure_ascii=False))

    def test_vehicle_search_uses_selected_city(self):
        with mock.patch.object(sources, "divar", return_value=[]) as divar_search:
            agent.search("پژو 206", use_ai=False, search_kind="vehicle", cities=["mashhad"], include_divar=True)
        self.assertEqual(divar_search.call_args.kwargs["city"], "mashhad")

    def test_real_estate_neighborhood_search(self):
        rows = [sources.offer("دیوار", "آپارتمان ۹۰ متری", 1000000000, "https://example.com/1",
                              location="بابل"),
                sources.offer("دیوار", "آپارتمان در شریعتی", 2000000000, "https://example.com/2",
                              location="بابل"),
                sources.offer("شیپور", "آپارتمان فروشی", 900000000, "https://example.com/3", location="بابل")]
        for row in rows:
            row["verified_kind"] = True
        with mock.patch.object(sources, "divar", return_value=rows[:2]) as divar_search, \
             mock.patch.object(sources, "sheypoor", return_value=rows[2:]):
            result = agent.search("", use_ai=False, search_kind="real_estate", cities=["بابل"],
                                  include_divar=True, include_sheypoor=True, area="خیابان شریعتی")
        self.assertIn("شریعتی", divar_search.call_args.args[0])
        self.assertEqual([(o["url"][-1], o["area_match"]) for o in result["results"]], [("2", True), ("1", False)])

    def test_goods_search_uses_selected_cities_for_classifieds(self):
        row = sources.offer("دیوار", "مبل راحتی", 5000000, "https://divar.ir/v/aaaa1111", location="بابل")
        with mock.patch.object(sources, "divar", return_value=[row]) as divar_search, \
             mock.patch.dict(sources.SOURCES, {"دیوار": sources.divar}, clear=True):
            sources.SOURCES["دیوار"] = divar_search
            result = agent.search("مبل", use_ai=False, include_divar=True, cities=["بابل"])
        self.assertEqual(divar_search.call_args_list[0].kwargs, {"city": "بابل", "more": True})
        self.assertEqual(len(result["results"]), 1)

    def test_every_listed_city_has_a_page_slug(self):
        page = (Path(__file__).parent / "index.html").read_text(encoding="utf-8")
        start = page.index("const CITY_OPTIONS=[")
        listed = set(re.findall(r'"([آ-ی\u200c ]+)"', page[start:page.index("const CITY_OPTIONS_UNIQUE", start)]))
        self.assertEqual(listed - set(sources._DIVAR_CITY_NAMES.values()), set())

    def test_wrong_city_page_falls_back_to_national_search(self):
        def page(city):
            return json.dumps({"widget_type": "POST_ROW", "data": {
                "title": "مبل", "action": {"payload": {"token": "abcd", "web_info": {"city_persian": city}}},
                "middle_description_text": "۵,۰۰۰,۰۰۰ تومان"}}, ensure_ascii=False)
        with mock.patch.dict("os.environ", {"DIVAR_API_KEY": ""}), \
             mock.patch.object(sources, "_fetch_page", side_effect=[page("تهران"), page("لار")]) as fetched:
            sources.divar("مبل دلار", city="لار")
        self.assertIn("/s/lar?", fetched.call_args_list[0].args[0])
        self.assertIn("/s/iran?", fetched.call_args_list[1].args[0])
        self.assertIn(urllib.parse.quote_plus("دلار"), fetched.call_args_list[1].args[0])

    def test_city_address_variants_are_tried(self):
        missing = urllib.error.HTTPError("u", 404, "no", None, None)
        with mock.patch.object(sources, "_fetch_page", side_effect=[missing, "page"]) as fetched:
            url, page = sources._fetch_city(lambda s: f"https://divar.ir/s/{s}", "torbat-jam", "دیوار")
        self.assertEqual((url, page), ("https://divar.ir/s/torbatjam", "page"))
        self.assertEqual(sources._city_slugs("qaemshahr", "شیپور")[0], "qaem-shahr")
        self.assertEqual(sources._city_slugs("qaemshahr", "دیوار"), ["qaemshahr"])

    def test_manually_typed_city_name_is_recognised(self):
        for typed in ("قائم شهر", "قائمشهر", "قائم‌شهر"):
            with mock.patch.object(sources, "divar", return_value=[]) as divar_search:
                agent.search("", use_ai=False, search_kind="real_estate", cities=[typed], include_divar=True)
            self.assertEqual(divar_search.call_args.kwargs["city"], "قائم‌شهر")

    def test_goods_city_search_keeps_only_local_sellers(self):
        near = sources.offer("باسلام", "مبل راحتی", 5000000, "https://basalam.com/p/1", location="بابل")
        far = sources.offer("باسلام", "مبل راحتی", 4000000, "https://basalam.com/p/2", location="تهران")
        unknown = sources.offer("باسلام", "مبل راحتی", 3000000, "https://basalam.com/p/3")
        digikala = mock.Mock(return_value=[])
        with mock.patch.dict(sources.SOURCES, {"دیجی‌کالا": digikala, "باسلام": lambda q: [near, far, unknown]},
                             clear=True):
            local = agent.search("مبل", use_ai=False, cities=["بابل"])
            digikala.assert_not_called()
            everywhere = agent.search("مبل", use_ai=False)
        self.assertEqual([o["url"] for o in local["results"]], ["https://basalam.com/p/1"])
        self.assertEqual(len(everywhere["results"]), 3)
        self.assertEqual(sources._seller_city({"owner": {"city": {"title": "بابل"}}}), "بابل")

    def test_torob_city_search_matches_shop_city(self):
        def fake(url, params=None, tag="raw", headers=None):
            if "search" in url:
                return {"results": [{"name1": "مبل راحتی هفت نفره", "price": 9000000, "random_key": "k1",
                                     "web_client_absolute_url": "/p/k1/"}]}
            if params["list_type"] == "products_info":
                return {"results": [
                    {"shop_id": 1, "shop_name": "الف", "shop_name2": "بابل", "price": 9500000,
                     "page_url": "https://api.torob.com/r/1", "name1": "مبل راحتی هفت نفره"},
                    {"shop_id": 2, "shop_name": "ب", "shop_name2": "تهران", "price": 9000000,
                     "page_url": "https://api.torob.com/r/2", "name1": "مبل راحتی"}]}
            return {"results": [{"shop_id": 3, "shop_name": "ج", "shop_name2": "بابل", "price": 9900000,
                                 "name1": "بابل، خیابان مدرس"}]}

        with mock.patch.dict(sources.SOURCES, {"ترب": sources.torob}, clear=True), \
                mock.patch.object(sources, "get_json", side_effect=fake):
            found = agent.search("مبل راحتی", use_ai=False, cities=["بابل"])["results"]
        self.assertEqual(sorted(o["seller"] for o in found), ["الف", "ج"])
        store = next(o for o in found if o["seller"] == "ج")
        self.assertEqual(store["title"], "مبل راحتی هفت نفره")
        self.assertEqual(store["url"], "https://torob.com/p/k1/#shop-3")
        self.assertEqual(store["info"][0]["value"], "بابل، خیابان مدرس")

    def test_slow_source_does_not_hold_the_search(self):
        fast = sources.offer("باسلام", "مبل راحتی", 5000000, "https://basalam.com/p/1")
        release = threading.Event()

        def slow(q):
            release.wait(5)
            return []

        try:
            with mock.patch.dict(sources.SOURCES, {"ترب": slow, "باسلام": lambda q: [fast]}, clear=True), \
                    mock.patch.object(agent, "SEARCH_DEADLINE", 0.3):
                found = agent.search("مبل راحتی", use_ai=False)
        finally:
            release.set()
        self.assertEqual(len(found["results"]), 1)
        self.assertIn("منتظر نماندیم", found["errors"]["ترب"])
        self.assertFalse(found["vpn_warning"])
        self.assertEqual(found["timings"]["ترب"], 0.3)

    def test_server_names_exist_before_serving(self):
        # با اجرای python server.py هر تعریفِ پس از بلوک __main__ دیده نمی‌شود
        source = Path(server.__file__).read_text(encoding="utf-8")
        tail = source[source.index('if __name__ == "__main__"'):]
        self.assertNotIn("def cached_search", tail)
        self.assertNotIn("_SEARCH_CACHE = ", tail)

    def test_repeated_search_is_answered_from_memory(self):
        reply = {"results": [{"url": "x", "title": "مبل", "price": 1}], "errors": {}}
        with mock.patch.object(agent, "search", return_value=reply) as searched:
            first = server.cached_search("مبل", use=1)
            second = server.cached_search("مبل", use=1)
        self.assertEqual(searched.call_count, 1)
        self.assertNotIn("cached", first)
        self.assertTrue(second["cached"])

    def test_divar_detail_reads_ad_page(self):
        def widget(kind, data):
            return json.dumps({"widget_type": kind, "data": data}, ensure_ascii=False, separators=(",", ":"))
        page = ",".join([
            widget("GROUP_INFO_ROW", {"items": [{"title": "متراژ", "value": "۱۹۵"}, {"title": "اتاق", "value": "۲"}]}),
            widget("UNEXPANDABLE_ROW", {"title": "قیمت کل", "value": "۴۰,۰۰۰,۰۰۰,۰۰۰ تومان"}),
            widget("EXPANDABLE_SECTION", {"title": "۲ هفته پیش در بابل", "widget_list": []}),
            widget("DESCRIPTION_ROW", {"text": "انتشار آگهی: ۱۷ آذر ۱۴۰۵"}),
            widget("DESCRIPTION_ROW", {"text": "واحد نورگیر در امیرکبیر"}),
            '"webInfo":{"district_persian":"امیرکبیر"}'])
        sources._DIVAR_DETAILS.clear()
        with mock.patch.object(sources, "_fetch_page", return_value=page) as fetched:
            detail, status = server.api_call("GET", "/api/divar-detail?token=waXUrK9a")
            server.api_call("GET", "/api/divar-detail?token=waXUrK9a")
        self.assertEqual(status, 200)
        fetched.assert_called_once_with("https://divar.ir/v/waXUrK9a")
        self.assertEqual(detail["info"][0], {"title": "متراژ", "value": "۱۹۵"})
        self.assertEqual((detail["district"], detail["posted"]), ("امیرکبیر", "۲ هفته پیش در بابل"))
        self.assertEqual(detail["description"], "واحد نورگیر در امیرکبیر")
        self.assertEqual(server.api_call("GET", "/api/divar-detail?token=../x")[1], 400)

    def test_divar_category_search_adds_price_bands(self):
        def page(prefix, more):
            rows = [json.dumps({"widget_type": "POST_ROW", "data": {
                "title": "آپارتمان", "action": {"payload": {"token": f"{prefix}{i}"}},
                "middle_description_text": f"{i + 1},۰۰۰,۰۰۰,۰۰۰ تومان"}}, ensure_ascii=False) for i in range(8)]
            return ",".join(rows) + more
        pages = [page("first", '"has_next_page":true')] + [page(f"band{n}x", "") for n in range(4)]
        with mock.patch.dict("os.environ", {"DIVAR_API_KEY": ""}), mock.patch("time.sleep"), \
             mock.patch.object(sources, "_fetch_page", side_effect=pages) as fetched:
            offers = sources.divar("", city="بابل", category="buy-apartment")
        self.assertEqual(len(offers), 40)
        self.assertIn("?price=-", fetched.call_args_list[1].args[0])

    def test_divar_city_search_keeps_local_ads(self):
        page = ('<a href="/v/a/AAA"><h2 class="kt-post-card__title">{}</h2>'
                '<div class="kt-post-card__description">۳,۰۰۰,۰۰۰,۰۰۰ تومان</div></a>')
        response = mock.MagicMock()
        for city, title, path in (("بابل", "آپارتمان ۹۰ متری", "/s/babol/buy-apartment"),
                                  ("نوشهر", "آپارتمان ۹۰ متری نوشهر", "/s/iran/buy-apartment?")):
            response.__enter__.return_value.read.return_value = page.format(title).encode()
            with mock.patch.dict("os.environ", {}, clear=True), \
                 mock.patch.object(sources, "_open", return_value=response) as opened, \
                 mock.patch.object(sources, "sheypoor", return_value=[]):
                result = agent.search("", use_ai=False, search_kind="real_estate", cities=[city], include_divar=True)
            self.assertIn("divar.ir" + path, opened.call_args.args[0].full_url)
            self.assertEqual([o["location"] for o in result["results"]], [city])

    def test_divar_property_search_uses_category_page_and_keeps_unpriced_ads(self):
        card = '<a href="/v/a/{t}"><h2 class="kt-post-card__title">{title}</h2>{price}</a>'
        price = '<div class="kt-post-card__description">{} تومان</div>'
        page = (card.format(t="A", title="۸۰متری سند مالکیت توحید۲۵", price="")
                + card.format(t="B", title="تک واحدی نوساز امیرکبیر", price=price.format("۵,۶۰۰,۰۰۰,۰۰۰"))
                + card.format(t="C", title="خریدار آپارتمان", price=""))
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = page.encode()
        with mock.patch.dict("os.environ", {}, clear=True), \
             mock.patch.object(sources, "_open", return_value=response) as opened, \
             mock.patch.object(sources, "sheypoor", return_value=[]):
            result = agent.search("", use_ai=False, search_kind="real_estate", cities=["بابل"], include_divar=True)
        self.assertEqual(opened.call_args.args[0].full_url, "https://divar.ir/s/babol/buy-apartment")
        self.assertEqual([o["price"] for o in result["results"]], [5_600_000_000, 0])

    def test_divar_official_api_gets_category_and_brand_filter(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {"posts": [{"token": "car123", "title": "پژو 206 تیپ 2", "city": "tehran",
                        "price": {"value": "500000000"}}]}, ensure_ascii=False).encode()
        with mock.patch.dict("os.environ", {"DIVAR_API_KEY": "test-key"}, clear=True), \
             mock.patch.object(sources, "_open", return_value=response) as opened, \
             mock.patch.object(sources, "sheypoor", return_value=[]):
            result = agent.search("", use_ai=False, search_kind="vehicle", include_divar=True,
                                  vehicle_make="پژو", vehicle_model="206")
        self.assertEqual(json.loads(opened.call_args.args[0].data),
                         {"category": "light", "query": {"brand_model": ["پژو 206"]}})
        self.assertEqual(len(result["results"]), 1)
        self.assertTrue(result["links"]["دیوار"].startswith("https://divar.ir/s/iran?q="))

    def test_divar_unreadable_page_is_reported(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"<html>blocked</html>"
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch.object(sources, "_open", return_value=response):
            with self.assertRaises(RuntimeError):
                sources.divar("مبل")

    def test_divar_connection_failure_is_shown_above_results(self):
        import urllib.error
        failure = urllib.error.URLError("[SSL: UNEXPECTED_EOF_WHILE_READING]")
        with mock.patch.object(sources, "divar", side_effect=failure), \
             mock.patch.object(sources, "sheypoor", return_value=[]):
            result = agent.search("", use_ai=False, search_kind="vehicle")
        self.assertIn("دیوار وصل نشد", result["notice"])

    def test_cheap_used_or_divar_goods_are_not_suspicious(self):
        rows = [sources.offer("ترب", "مینی فرز دی سی ای ASM04-125", 22_000_000, "https://e/1"),
                sources.offer("ترب", "مینی فرز دی سی ای ASM04-125", 23_000_000, "https://e/2"),
                sources.offer("دیوار", "مینی فرز دی سی ای ASM04-125 کارکرده", 8_000_000, "https://e/3", condition="used")]
        results = agent.rank([("مینی فرز دی سی ای ASM04-125", "")], rows)
        self.assertEqual(len(results), 3)
        self.assertFalse(any(o["suspicious"] for o in results))

    def test_manual_suspicious_report_hides_matching_similar_ads(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(server, "REPORTS_FILE", Path(temp) / "manual_suspicious.json"):
                count = server.save_manual_report({
                    "title": "گوشی سامسونگ Galaxy S26 Ultra ظرفیت 256GB طرح",
                    "url": "https://example.com/fake"
                })
                self.assertEqual(count, 1)
                result = {"results": [
                    {"title": "گوشی سامسونگ Galaxy S26 Ultra ظرفیت 256GB طرح", "url": "https://example.com/fake"},
                    {"title": "Samsung Galaxy S26 Ultra 256GB طرح", "url": "https://example.com/copy"},
                    {"title": "گوشی سامسونگ Galaxy S26 Ultra ظرفیت 512GB", "url": "https://example.com/legit"},
                    {"title": "هدفون انکر Q20i", "url": "https://example.com/headphone"}
                ]}
                filtered = server.filter_manual_suspicious(result)
                self.assertEqual([x["url"] for x in filtered["results"]],
                                 ["https://example.com/legit", "https://example.com/headphone"])
                self.assertEqual(filtered["manual_hidden_count"], 2)


    def test_manual_iphone18_fake_report_hides_spacing_and_language_variants(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(server, "REPORTS_FILE", Path(temp) / "reports.json"):
                server.save_manual_report({
                    "action": "model",
                    "title": "Apple iPhone 18 256GB طرح",
                    "url": "https://example.com/fake"
                })
                result = {"results": [
                    {"title": "Apple iPhone18 256GB", "url": "https://example.com/a"},
                    {"title": "گوشی اپل آیفون ۱۸ ظرفیت ۵۱۲ گیگابایت", "url": "https://example.com/b"},
                    {"title": "iPhone 18", "url": "https://example.com/c"},
                    {"title": "Apple iPhone 18 Pro 256GB", "url": "https://example.com/pro"},
                    {"title": "Samsung Galaxy S25 FE", "url": "https://example.com/samsung"},
                ]}
                filtered = server.filter_manual_suspicious(result)
                self.assertEqual([x["url"] for x in filtered["results"]],
                                 ["https://example.com/pro", "https://example.com/samsung"])
                self.assertEqual(filtered["manual_hidden_count"], 3)



    def test_capacity_tokens_normalize_persian_digits(self):
        self.assertEqual(server._capacity_tokens("آیفون۱۸ ظرفیت ۲۵۶ گیگ"),
                         server._capacity_tokens("Apple iPhone 18 256GB"))

    def test_persian_iphone_alias_attached_to_digits_is_normalized(self):
        self.assertEqual(agent._model_signature(agent.model_of("آیفون۱۸ ظرفیت ۲۵۶ گیگ")),
                         agent._model_signature(agent.model_of("Apple iPhone 18 256GB")))

    def test_manual_similar_fake_report_also_matches_same_model_identity(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(server, "REPORTS_FILE", Path(temp) / "reports.json"):
                server.save_manual_report({
                    "action": "similar",
                    "title": "Apple iPhone 18 256GB",
                    "url": "https://example.com/fake"
                })
                result = {"results": [
                    {"title": "آیفون۱۸ ظرفیت ۲۵۶ گیگ", "url": "https://example.com/other"},
                    {"title": "Apple iPhone 18 Pro", "url": "https://example.com/pro"},
                ]}
                filtered = server.filter_manual_suspicious(result)
                self.assertEqual([x["url"] for x in filtered["results"]],
                                 ["https://example.com/pro"])

    def test_manual_suspicious_report_requires_valid_title_and_url(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(server, "REPORTS_FILE", Path(temp) / "manual_suspicious.json"):
                with self.assertRaises(ValueError):
                    server.save_manual_report({"title": "فیک", "url": "javascript:alert(1)"})

    def test_manual_report_can_hide_exact_ad_without_a_long_title(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(server, "REPORTS_FILE", Path(temp) / "reports.json"):
                server.save_manual_report({"action": "exact", "title": "فیک", "url": "https://example.com/a"})
                result = server.filter_manual_suspicious({"results": [
                    {"title": "عنوان کوتاه", "url": "https://example.com/a"},
                    {"title": "آگهی دیگر", "url": "https://example.com/b"}]})
                self.assertEqual([x["url"] for x in result["results"]], ["https://example.com/b"])

    def test_manual_report_can_hide_seller_across_products(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(server, "REPORTS_FILE", Path(temp) / "reports.json"):
                server.save_manual_report({"action": "seller", "title": "گوشی", "url": "https://example.com/a",
                                           "seller": "فروشگاه مشکوک"})
                result = server.filter_manual_suspicious({"results": [
                    {"title": "گوشی سامسونگ", "url": "https://example.com/a", "seller": "فروشگاه مشکوک"},
                    {"title": "هدفون انکر", "url": "https://example.com/b", "seller": "فروشگاه مشکوک"},
                    {"title": "هدفون انکر", "url": "https://example.com/c", "seller": "فروشگاه سالم"}]})
                self.assertEqual([x["url"] for x in result["results"]], ["https://example.com/c"])

    def test_manual_report_can_hide_similar_product_only_near_same_price(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(server, "REPORTS_FILE", Path(temp) / "reports.json"):
                server.save_manual_report({"action": "similar_price", "title": "Samsung Galaxy S26 Ultra 256GB",
                                           "url": "https://example.com/a", "price": 100000000})
                result = server.filter_manual_suspicious({"results": [
                    {"title": "Samsung Galaxy S26 Ultra 256GB", "url": "https://example.com/a", "price": 100000000},
                    {"title": "Samsung Galaxy S26 Ultra 256GB", "url": "https://example.com/b", "price": 110000000},
                    {"title": "Samsung Galaxy S26 Ultra 256GB", "url": "https://example.com/c", "price": 150000000}]})
                self.assertEqual([x["url"] for x in result["results"]], ["https://example.com/c"])

    def test_manual_report_can_be_disabled_and_restored(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(server, "REPORTS_FILE", Path(temp) / "reports.json"):
                server.save_manual_report({"action": "seller", "title": "گوشی", "url": "https://example.com/a",
                                           "seller": "فروشنده مشکوک"})
                rules = server.list_manual_reports()
                self.assertEqual(len(rules), 1)
                report_id = rules[0]["id"]
                self.assertTrue(rules[0]["active"])
                sample = {"results": [
                    {"title": "گوشی سامسونگ", "url": "https://example.com/a", "seller": "فروشنده مشکوک"},
                    {"title": "هدفون انکر", "url": "https://example.com/b", "seller": "فروشنده مشکوک"}]}
                self.assertEqual(server.filter_manual_suspicious(dict(sample))["results"], [])
                server.set_manual_report_active(report_id, False)
                self.assertEqual(len(server.filter_manual_suspicious(dict(sample))["results"]), 2)
                self.assertFalse(server.list_manual_reports()[0]["active"])
                server.set_manual_report_active(report_id, True)
                self.assertEqual(server.filter_manual_suspicious(dict(sample))["results"], [])
                self.assertTrue(server.list_manual_reports()[0]["active"])

    def test_legacy_manual_reports_are_active_and_receive_stable_ids(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "reports.json"
            path.write_text(json.dumps([{"action": "exact", "title": "فیک",
                                         "url": "https://example.com/a"}]), encoding="utf-8")
            with mock.patch.object(server, "REPORTS_FILE", path):
                first = server.list_manual_reports()[0]
                second = server.list_manual_reports()[0]
                self.assertTrue(first["active"])
                self.assertEqual(first["id"], second["id"])

    def test_seller_report_requires_seller_identity(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(server, "REPORTS_FILE", Path(temp) / "reports.json"):
                with self.assertRaisesRegex(ValueError, "نام فروشنده"):
                    server.save_manual_report({"action": "seller", "title": "آگهی", "url": "https://example.com/a"})

    def test_exact_model_filter_separates_phone_variants(self):
        rows = [
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra ظرفیت 256GB", 90000000, "https://example.com/ultra"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 ظرفیت 256GB", 70000000, "https://example.com/base"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 FE ظرفیت 256GB", 60000000, "https://example.com/fe"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S25 Ultra ظرفیت 256GB", 50000000, "https://example.com/older"),
            sources.offer("نمونه", "گوشی سامسونگ طرح S26 Ultra", 1000000, "https://example.com/replica"),
        ]
        ultra = agent.rank([("گوشی سامسونگ Galaxy S26 Ultra", "")], rows)
        self.assertEqual([item["url"] for item in ultra], ["https://example.com/ultra"])
        base = agent.rank([("گوشی سامسونگ Galaxy S26", "")], rows)
        self.assertEqual({item["url"] for item in base},
                         {"https://example.com/base", "https://example.com/ultra", "https://example.com/fe"})

    def test_model_signature_normalizes_spacing_without_merging_variants(self):
        self.assertEqual(agent._model_signature("S25FE"), "s25fe")
        self.assertEqual(agent._model_signature("S 25 FE"), "s25fe")
        self.assertEqual(agent._model_signature("S25 FE"), "s25fe")
        self.assertEqual(agent._model_signature("S25 Plus"), "s25plus")
        self.assertNotEqual(agent._model_signature("S25 FE"),
                            agent._model_signature("S25 Plus"))
        self.assertEqual(agent._model_signature(agent.model_of("Samsung Galaxy S25+")),
                         "s25plus")

    def test_spacing_variants_are_grouped_as_same_exact_model(self):
        rows = [
            sources.offer("نمونه", "Samsung Galaxy S25FE", 60000000, "https://example.com/a"),
            sources.offer("نمونه", "Samsung Galaxy S 25 FE", 61000000, "https://example.com/b"),
            sources.offer("نمونه", "Samsung Galaxy S25 FE", 62000000, "https://example.com/c"),
            sources.offer("نمونه", "Samsung Galaxy S25 Plus", 70000000, "https://example.com/plus"),
        ]
        ranked = agent.rank([("Samsung Galaxy S25 FE", "")], rows)
        self.assertEqual({item["url"] for item in ranked},
                         {"https://example.com/a", "https://example.com/b", "https://example.com/c"})

    def test_product_name_normalization_is_shared_across_brands_and_categories(self):
        cases = (
            ("Samsung Galaxy S 26", "Samsung S26", "s26"),
            ("شیائومی Redmi Note 13 Pro 5G", "Xiaomi RedmiNote13Pro5G", "redminote13pro5g"),
            ("هدفون Sony WH-1000XM5", "سونی WH 1000 XM5", "wh1000xm5"),
            ("لپ تاپ Lenovo ThinkPad T 14", "لنوو ThinkPad-T14", "thinkpadt14"),
            ("کفش Nike Air Max 90", "نایک ایر مکس ۹۰", "airmax90"),
            ("Bosch WAX 32", "بوش WAX32", "wax32"),
        )
        for first, second, expected in cases:
            with self.subTest(first=first, second=second):
                left = agent.model_of(first)
                right = agent.model_of(second)
                self.assertEqual(agent._model_signature(left), agent._model_signature(right))
                self.assertEqual(agent._model_signature(left), expected)

    def test_series_names_can_identify_parent_brand_without_brand_word(self):
        for title, expected in (
            ("Galaxy S26", "سامسونگ"),
            ("iPhone 15 Pro", "اپل"),
            ("Redmi Note 13", "شیائومی"),
            ("ThinkPad T14", "لنوو"),
            ("PlayStation 5", "سونی"),
            ("Soundcore Q20i", "انکر"),
        ):
            with self.subTest(title=title):
                self.assertEqual(agent.brand_of(title), expected)

    def test_same_model_number_from_different_brands_is_not_merged(self):
        rows = [
            sources.offer("نمونه", "Xiaomi Redmi Note 13 Pro", 50000000, "https://example.com/xiaomi"),
            sources.offer("نمونه", "Samsung Galaxy 13 Pro", 60000000, "https://example.com/samsung"),
        ]
        ranked = agent.rank([("Xiaomi Redmi Note 13 Pro", "")], rows)
        self.assertEqual([item["url"] for item in ranked], ["https://example.com/xiaomi"])

    def test_samsung_s26_name_aliases_resolve_to_one_model(self):
        names = (
            "سامسونگ s 26", "Samsung s26", "S26", "Galaxy s26",
            "گلکسی s26", "گالاکسی s26", "Galaxy s26 سامسونگ",
        )
        models = [agent.model_of(name) for name in names]
        self.assertEqual(models, ["S26"] * len(names))
        self.assertEqual([agent._model_signature(x) for x in models], ["s26"] * len(names))

    def test_samsung_s26_alias_queries_match_same_offers_but_keep_variants_distinct(self):
        rows = [
            sources.offer("نمونه", "Samsung Galaxy S26", 70000000, "https://example.com/base"),
            sources.offer("نمونه", "سامسونگ S 26", 71000000, "https://example.com/base-fa"),
            sources.offer("نمونه", "Galaxy S26 FE", 60000000, "https://example.com/fe"),
            sources.offer("نمونه", "Samsung S26 Ultra", 90000000, "https://example.com/ultra"),
            sources.offer("نمونه", "Samsung S25", 50000000, "https://example.com/older"),
        ]
        for query in ("سامسونگ s 26", "Samsung s26", "S26", "Galaxy s26",
                      "گلکسی s26", "گالاکسی s26", "Galaxy s26 سامسونگ"):
            with self.subTest(query=query):
                ranked = agent.rank([(query, "")], [dict(row) for row in rows])
                self.assertEqual({item["url"] for item in ranked},
                                 {"https://example.com/base", "https://example.com/base-fa",
                                  "https://example.com/fe", "https://example.com/ultra"})

    def test_parent_model_search_keeps_all_discovered_variants(self):
        rows = [
            sources.offer("نمونه", "Samsung Galaxy S26", 70000000, "https://example.com/base"),
            sources.offer("نمونه", "Samsung Galaxy S26 FE", 60000000, "https://example.com/fe"),
            sources.offer("نمونه", "Samsung Galaxy S26 Ultra", 90000000, "https://example.com/ultra"),
            sources.offer("نمونه", "Samsung Galaxy S25 Ultra", 50000000, "https://example.com/older"),
        ]
        ranked = agent.rank([("Samsung Galaxy S26", "")], rows)
        self.assertEqual({item["url"] for item in ranked},
                         {"https://example.com/base", "https://example.com/fe", "https://example.com/ultra"})

    def test_explicit_submodel_search_still_filters_other_variants(self):
        rows = [
            sources.offer("نمونه", "Samsung Galaxy S26 FE", 60000000, "https://example.com/fe"),
            sources.offer("نمونه", "Samsung Galaxy S26 Ultra", 90000000, "https://example.com/ultra"),
            sources.offer("نمونه", "Samsung Galaxy S25 Ultra", 50000000, "https://example.com/older"),
        ]
        ranked = agent.rank([("Samsung Galaxy S26 Ultra", "")], rows)
        self.assertEqual([item["url"] for item in ranked], ["https://example.com/ultra"])

    def test_exact_model_search_does_not_fall_back_to_other_models(self):
        rows = [
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 FE", 60000000, "https://example.com/fe"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S25 Ultra", 50000000, "https://example.com/older"),
        ]
        result = agent.rank([("گوشی سامسونگ Galaxy S26 Ultra", "")], rows)
        self.assertEqual(result, [])

    def test_counterfeit_phone_offers_are_excluded_from_price_comparison(self):
        rows = [
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra فیک", 5000000, "https://example.com/fake"),
            sources.offer("نمونه", "گوشی طرح سامسونگ S26 Ultra", 6000000, "https://example.com/replica"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra ظرفیت 256GB", 90000000, "https://example.com/real"),
        ]
        self.assertTrue(rows[0]["counterfeit"])
        self.assertTrue(rows[1]["counterfeit"])
        self.assertFalse(rows[2]["counterfeit"])
        ranked = agent.rank([("گوشی سامسونگ S26 Ultra", "")], rows)
        self.assertEqual([item["url"] for item in ranked], ["https://example.com/real"])

    def test_counterfeit_markers_in_persian_and_english(self):
        for title in ("Samsung S26 Ultra fake", "سامسونگ S26 کپی", "Galaxy S26 Ultra replica",
                      "گوشی سامسونگ S26 غیر اصل", "گوشی طرح سامسونگ S26"):
            with self.subTest(title=title):
                self.assertIsNotNone(sources.counterfeit_reason(title))
        self.assertIsNone(sources.counterfeit_reason("گوشی سامسونگ Galaxy S26 Ultra اصل"))

    def test_suspicious_price_outlier_is_flagged_but_discount_is_not(self):
        rows = [
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 100000000, "https://example.com/a"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 98000000, "https://example.com/b"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 102000000, "https://example.com/c"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 25000000, "https://example.com/d"),
        ]
        ranked = agent.rank([("گوشی سامسونگ Galaxy S26 Ultra", "")], rows)
        by_url = {item["url"]: item for item in ranked}
        self.assertTrue(by_url["https://example.com/d"]["suspicious"])
        self.assertIn("قیمت", by_url["https://example.com/d"]["suspicious_reason"])
        self.assertFalse(by_url["https://example.com/a"]["suspicious"])

    def test_two_same_model_offers_flag_only_extreme_price_gap(self):
        rows = [
            sources.offer("فروشگاه معتبر", "گوشی سامسونگ Galaxy S26 Ultra ظرفیت 256GB", 100000000, "https://example.com/genuine"),
            sources.offer("فروشنده ناشناس", "گوشی سامسونگ Galaxy S26 Ultra ظرفیت 256GB", 70000000, "https://example.com/discount"),
        ]
        ranked = agent.rank([("گوشی سامسونگ Galaxy S26 Ultra ظرفیت 256GB", "")], rows)
        by_url = {item["url"]: item for item in ranked}
        self.assertFalse(by_url["https://example.com/genuine"]["suspicious"])
        self.assertFalse(by_url["https://example.com/discount"]["suspicious"])

    def test_two_same_model_offers_flag_price_far_below_half_without_calling_it_fake(self):
        rows = [
            sources.offer("فروشگاه معتبر", "گوشی سامسونگ Galaxy S26 Ultra ظرفیت 256GB", 100000000, "https://example.com/genuine"),
            sources.offer("فروشنده ناشناس", "گوشی سامسونگ Galaxy S26 Ultra ظرفیت 256GB", 30000000, "https://example.com/cheap"),
        ]
        ranked = agent.rank([("گوشی سامسونگ Galaxy S26 Ultra ظرفیت 256GB", "")], rows)
        by_url = {item["url"]: item for item in ranked}
        self.assertFalse(by_url["https://example.com/genuine"]["suspicious"])
        self.assertTrue(by_url["https://example.com/cheap"]["suspicious"])
        self.assertIn("ریسک شدید قیمت", by_url["https://example.com/cheap"]["suspicious_reason"])
        self.assertNotIn("فیک", by_url["https://example.com/cheap"]["suspicious_reason"])

    def test_realistic_discount_is_not_flagged_as_counterfeit_or_price_risk(self):
        rows = [
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 100000000, "https://example.com/a"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 98000000, "https://example.com/b"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 102000000, "https://example.com/c"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 65000000, "https://example.com/d"),
        ]
        ranked = agent.rank([("گوشی سامسونگ Galaxy S26 Ultra", "")], rows)
        self.assertFalse(next(item for item in ranked if item["url"].endswith("/d"))["suspicious"])

    def test_incomplete_or_damaged_listing_gets_a_review_flag_not_hard_deleted(self):
        rows = [
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra خراب", 50000000, "https://example.com/damaged"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 90000000, "https://example.com/normal"),
        ]
        ranked = agent.rank([("گوشی سامسونگ Galaxy S26 Ultra", "")], rows)
        damaged = next(item for item in ranked if item["url"].endswith("/damaged"))
        self.assertTrue(damaged["suspicious"])
        self.assertTrue(damaged["suspicious_reason"])

    def test_used_condition_detection_is_explicit(self):
        self.assertEqual(sources.classify_condition("گوشی سامسونگ کارکرده"), "used")
        self.assertEqual(sources.classify_condition("لپ‌تاپ استوک"), "used")
        self.assertEqual(sources.classify_condition("Used iPhone 13"), "used")
        self.assertEqual(sources.classify_condition("گوشی آکبند"), "new")
        self.assertEqual(sources.classify_condition("گوشی سامسونگ"), "unknown")

    def test_offer_carries_used_flag(self):
        used = sources.offer("دیوار", "آیفون 13 کارکرده", 10000000, "https://example.com/1")
        new = sources.offer("شیپور", "آیفون 13 آکبند", 20000000, "https://example.com/2")
        self.assertTrue(used["used"])
        self.assertEqual(used["condition"], "used")
        self.assertFalse(new["used"])
        self.assertEqual(new["condition"], "new")

    def test_mobile_brand_taxonomy_includes_less_common_global_brands(self):
        result = agent.search("گوشی", stage="category", use_ai=False)
        brands = [item["brand"] for item in result["brand_choices"]]
        for brand in ("گوگل", "وان پلاس", "ناتینگ", "اوپو", "ویوو", "تکنو", "اینفینیکس", "بلک ویو"):
            self.assertIn(brand, brands)

    def test_landline_and_voip_phone_brands_are_suggested(self):
        for query, expected in (
            ("تلفن ثابت", ("پاناسونیک", "گیگاست", "وی تک", "یونیدن")),
            ("تلفن ویپ", ("گرنداستریم", "یالینک", "فنیو", "سیسکو")),
        ):
            result = agent.search(query, stage="category", use_ai=False)
            self.assertEqual(result["discovery_type"], "category_brands")
            brands = [item["brand"] for item in result["brand_choices"]]
            for brand in expected:
                self.assertIn(brand, brands)

    def test_unbranded_clothing_and_additional_clothing_brands(self):
        result = agent.search("لباس", stage="category", use_ai=False)
        brands = [item["brand"] for item in result["brand_choices"]]
        for brand in ("متفرقه / بدون برند", "تولیدی / برند متفرقه", "زارا", "یونیکلو", "جین وست"):
            self.assertIn(brand, brands)

    def test_new_category_aliases_are_discovered(self):
        for query, category in (("موبایل", "گوشی"), ("تلفن بی سیم", "تلفن بی‌سیم")):
            result = agent.search(query, stage="category", use_ai=False)
            self.assertEqual(result["discovery_type"], "category_brands")
            self.assertEqual(result["category"], category)


    def test_new_condition_requires_a_standalone_word(self):
        self.assertEqual(sources.classify_condition("گوشی نوکیا"), "unknown")
        self.assertEqual(sources.classify_condition("نوع گوشی نوکیا"), "unknown")
        self.assertEqual(sources.classify_condition("گوشی نو"), "new")
        self.assertEqual(sources.classify_condition("brand new Nokia phone"), "new")
        self.assertEqual(sources.classify_condition("گوشی کارکرده نوکیا"), "used")



    def test_replica_and_grade_markers_cover_more_categories(self):
        for title in ("هدفون Sony WH-1000XM5 های کپی",
                      "پاوربانک Anker A1257 طرح",
                      "ساعت Apple Watch Series 10 grade A",
                      "Samsung S26 Ultra 1:1",
                      "هدفون JBL Tune 770NC کپی برابر اصل"):
            with self.subTest(title=title):
                self.assertIsNotNone(sources.counterfeit_reason(title))

    def test_three_seller_price_outlier_is_demoted(self):
        rows = [
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 100000000, "https://example.com/a"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 98000000, "https://example.com/b"),
            sources.offer("نمونه", "گوشی سامسونگ Galaxy S26 Ultra", 15000000, "https://example.com/c"),
        ]
        ranked = agent.rank([("گوشی سامسونگ Galaxy S26 Ultra", "")], rows)
        by_url = {item["url"]: item for item in ranked}
        self.assertTrue(by_url["https://example.com/c"]["suspicious"])
        self.assertFalse(by_url["https://example.com/a"]["suspicious"])
        self.assertLess(ranked.index(by_url["https://example.com/a"]),
                        ranked.index(by_url["https://example.com/c"]))


    def test_manual_report_can_be_permanently_deleted(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(server, "REPORTS_FILE", Path(temp) / "reports.json"):
                server.save_manual_report({"action":"exact","title":"گوشی فیک","url":"https://example.com/fake"})
                report=server.list_manual_reports()[0]
                self.assertEqual(server.delete_manual_report(report["id"]),0)
                self.assertEqual(server.list_manual_reports(),[])
                with self.assertRaisesRegex(ValueError,"پیدا نشد"):
                    server.delete_manual_report(report["id"])



    def test_provider_credentials_are_encrypted_and_never_returned(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(providers, "DATA", Path(temp) / "providers.enc"), \
                 mock.patch.object(providers, "KEY", Path(temp) / "providers.key"):
                saved=providers.save({"name":"Example","base_url":"https://api.example.com/v1",
                    "model":"example-model","api_key":"secret-token-123","activate":True})
                self.assertTrue(saved["has_key"])
                self.assertNotIn("api_key",saved)
                raw=providers.DATA.read_bytes()
                self.assertNotIn(b"secret-token-123",raw)
                self.assertEqual(providers.active()["api_key"],"secret-token-123")
                self.assertEqual(providers.list_all()["active_id"],saved["id"])
                providers.delete(saved["id"])
                self.assertIsNone(providers.active())


    def test_model_suggestions_merge_spacing_and_missing_brand_variants(self):
        rows = [
            {"title":"گوشی سامسونگ Galaxy S25 FE","brand":"سامسونگ","model":"S25 FE",
             "price":60000000,"url":"https://example.com/a","votes":2},
            {"title":"گوشی Samsung S25FE","brand":"سامسونگ","model":"S25FE",
             "price":59000000,"url":"https://example.com/b","votes":3},
            {"title":"گوشی S25FE","brand":"سایر","model":"S25FE",
             "price":58000000,"url":"https://example.com/c","votes":1},
            {"title":"گوشی S 25 FE","brand":"سایر","model":"S 25 FE",
             "price":57000000,"url":"https://example.com/d","votes":1},
            {"title":"گوشی سامسونگ Galaxy S25 Plus","brand":"سامسونگ","model":"S25 Plus",
             "price":70000000,"url":"https://example.com/plus","votes":1},
        ]
        models = agent.summarize_models(rows, max_models=None)
        fe = [item for item in models if agent._model_signature(item["model"]) == "s25fe"]
        plus = [item for item in models if agent._model_signature(item["model"]) == "s25plus"]
        self.assertEqual(len(fe), 1)
        self.assertEqual(fe[0]["brand"], "سامسونگ")
        self.assertEqual(fe[0]["offer_count"], 4)
        self.assertEqual(fe[0]["cheapest_price"], 57000000)
        self.assertEqual(len(plus), 1)
        self.assertEqual(plus[0]["offer_count"], 1)


if __name__ == "__main__":
    unittest.main()
