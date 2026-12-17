from __future__ import annotations
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from backend import server


class ProjectStorageMigrationTests(unittest.TestCase):
    def test_legacy_workspace_is_migrated_without_deleting_source_row(self):
        legacy_payload=server.default_workspace()
        original_raw=json.dumps(legacy_payload,ensure_ascii=False,allow_nan=False)
        original_db_path=server.DB_PATH
        with tempfile.TemporaryDirectory() as directory:
            db_path=Path(directory)/'legacy.sqlite'
            conn=sqlite3.connect(db_path)
            conn.execute('CREATE TABLE workspace (id INTEGER PRIMARY KEY CHECK (id=1), payload TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
            conn.execute('INSERT INTO workspace(id,payload) VALUES(1,?)',(original_raw,))
            conn.commit();conn.close()
            server.DB_PATH=db_path
            try:
                migrated=server.read_workspace('venio-c')
                self.assertEqual(migrated['model']['settings']['transport_batch'],1)
                self.assertEqual(migrated['baseline']['settings']['transport_batch'],2)
                self.assertEqual(migrated['project_id'],'venio-c')
                self.assertEqual([p['id'] for p in server.list_projects()],['venio-c'])
                conn=sqlite3.connect(db_path)
                preserved=conn.execute('SELECT payload FROM workspace WHERE id=1').fetchone()[0]
                conn.close()
                self.assertEqual(preserved,original_raw)
            finally:
                server.DB_PATH=original_db_path


if __name__=='__main__':
    unittest.main()
