import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "aggregator"))
sys.path.insert(0, str(ROOT / "zero-wazan-kernel"))

import feed_ingest  # noqa: E402
import provenance  # noqa: E402
import store  # noqa: E402


class Phase3SellerSubmitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "agg.db"
        self.conn = store.connect(self.db_path)
        store.init_db(self.conn)
        for source in ("seller_feed", "seller_csv"):  # default-deny gate
            rec = provenance.register_source(
                source=source, lawful_basis="user_consent", retention_days=180,
                permitted_access=True)
            provenance.register_approved_source(
                self.conn, provenance.approve_source(rec, approved_by="ops_lead"))

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_ingest_csv_good_and_unpriced_preserves_nulls(self) -> None:
        csv_data = (
            "title,price_mvr,seller,island,condition\n"
            "Sony A7 IV Body,32500,Male Camera Shop,Male,used\n"
            "DJI Mini 4 Pro,, ,Hulhumale,new\n"
        )
        out = feed_ingest.ingest_csv_text(self.conn, csv_data)
        self.assertEqual(out["ingested"], 2)
        self.assertEqual(out["goods"], 2)
        self.assertEqual(out["errors"], [])

        st = store.stats(self.conn)
        self.assertEqual(st["offers"], 2)
        self.assertEqual(st["priced"], 1)
        self.assertEqual(st["not_listed"], 1)

    def test_ingest_json_service_and_good_and_rejects_missing_title(self) -> None:
        items = [
            {
                "kind": "service",
                "title": "Split AC Deep Clean",
                "scope": "AC & HVAC",
                "price_mvr": 550,
                "seller": "CoolBreeze MV",
                "island": "Hithadhoo",
            },
            {
                "kind": "good",
                "title": "12000 BTU Inverter AC",
                "price_mvr": 6200,
                "seller": "Island Appliances",
                "island": "Hulhumale",
            },
            {"kind": "good", "price_mvr": 100},  # missing title
        ]
        out = feed_ingest.ingest_seller_items(self.conn, items)
        self.assertEqual(out["ingested"], 2)
        self.assertEqual(out["goods"], 1)
        self.assertEqual(out["services"], 1)
        self.assertEqual(len(out["errors"]), 1)
        self.assertEqual(out["errors"][0]["error"], "missing_title")

        unified = store.unified_search(self.conn, "AC")
        self.assertEqual(unified["goods_count"], 1)
        self.assertEqual(unified["service_count"], 1)


if __name__ == "__main__":
    unittest.main()
