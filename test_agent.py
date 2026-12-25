"""تست آفلاین با پاسخ‌های ساختگی: python test_agent.py"""
import unittest
from unittest import mock
import agent, sources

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
        self.assertGreaterEqual(agent.relevance(q, "سامسونگ Galaxy S24 FE ظرفیت 256"), 0.55)
        self.assertLess(agent.relevance(q, "گوشی سامسونگ Galaxy S23 FE"), 0.55)
        self.assertLess(agent.relevance(q, "قاب گوشی سامسونگ S24 FE"), 0.55)

    def test_identify(self):
        with mock.patch.object(agent, "setting", lambda n: None):
            self.assertIn("error", agent.identify("data:image/jpeg;base64,AA"))
        with mock.patch.object(agent, "setting", lambda n: "x"), \
             mock.patch.object(agent, "llm", lambda *a: "«هدفون انکر Q20i»"):
            self.assertEqual(agent.identify("data:image/jpeg;base64,AA"), {"query": "هدفون انکر Q20i"})

    def test_query_keeps_model_name(self):
        with mock.patch.object(agent, "setting", lambda n: None):
            self.assertEqual(agent.make_query("هدفون انکر Q20i"), "هدفون انکر Q20i")
            self.assertEqual(agent.make_query("خرید گوشی سامسونگ S24 FE"), "گوشی سامسونگ S24 FE")

    def test_brand_and_image(self):
        self.assertEqual(agent.brand_of("گوشی موبایل Samsung Galaxy S24"), "سامسونگ")
        self.assertEqual(agent.brand_of("کفش ورزشی ملی مدل آرین"), "ملی")
        self.assertIsNone(agent.brand_of("دلستر خانواده"))
        self.assertEqual(sources.image_of({"main": {"url": ["https://a/b.jpg"]}}), "https://a/b.jpg")


if __name__ == "__main__":
    unittest.main()
