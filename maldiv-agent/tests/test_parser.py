import unittest
from scraper.sources.ibay import parse_cards, parse_detail

CARD = '''<div class="latest-list-item"><div class="col m3"><a href="sony-camera-o123.html"><img data-src="https://img1.ibay.com.mv/is1/small/x.jpg"></a></div>
<div class="col m7"><h5><a href="sony-camera-o123.html">Sony Camera New</a></h5></div>
<div><div> Male City/Male</div><div>Item Condition:&nbsp;New</div></div>
<div class="iw-prod-by"><span class="iw-by-seller"><a href="index.php?page=profile&amp;id=42">ShopA</a></span></div>
<div class="price">MVR 12,500</div></div>'''

DETAIL = '<td>Item Condition</td><td>New</td><td>Location</td><td>Malé</td><h5>Description</h5><p>Nice camera</p>'


class TestParser(unittest.TestCase):
    def test_card(self):
        rows = parse_cards(CARD, "https://ibay.com.mv/")
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["id"], "123")
        self.assertEqual(r["title"], "Sony Camera New")
        self.assertEqual(r["price_mvr"], 12500.0)
        self.assertEqual(r["condition"], "New")
        self.assertEqual(r["seller_id"], "42")
        self.assertEqual(r["seller_name"], "ShopA")
        self.assertTrue(r["image_url"].startswith("https://img1.ibay.com.mv/"))

    def test_detail(self):
        d = parse_detail(DETAIL)
        self.assertEqual(d["condition"], "New")
        self.assertEqual(d["description"], "Nice camera")


if __name__ == "__main__":
    unittest.main()
