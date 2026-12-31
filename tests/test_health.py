"""Phase 2A isolated checks. No network, no order execution."""
import concurrent.futures, sqlite3, sys, os, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from cesh import health
class HealthTests(unittest.TestCase):
    def test_contract(self):
        rows=health.registry()
        self.assertEqual(len(rows),16)
        keys=set("module_id name version description project_path entrypoint host port health_check database_paths dependencies status last_success_at last_error enabled deployment_target".split())
        for row in rows:self.assertFalse(keys-set(row))
        self.assertEqual({r["module_id"] for r in rows if not r["enabled"]},{"copy","radar","lab1","whale2"})
    def test_budget(self):
        self.assertTrue(health.fresh(910,90,1000))
        self.assertFalse(health.fresh(909,90,1000))
        self.assertFalse(health.fresh(1100,90,1000))
        self.assertFalse(health.fresh(None,90,1000))
        self.assertIsNone(health.fresh(1,None,1000))
    def test_absent_db(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"market.db"
            with self.assertRaises(sqlite3.OperationalError):health.dbcheck(f,1000)
            self.assertFalse(f.exists())
    def test_units(self):
        for name,table,col,scale in [('whales.sqlite','stamps','t',1000),('tb.sqlite3','bars','received',1000),('paper.db','signals','t',1)]:
            with tempfile.TemporaryDirectory() as d:
                f=Path(d)/name
                c=sqlite3.connect(f)
                c.executescript(f"create table {table}({col} integer);insert into {table} values({scale*1000});create table paper(status text,due integer);")
                c.close()
                self.assertEqual(health.dbcheck(f,1000)['watermark'],health.utc(1000))
if __name__=='__main__':unittest.main()

