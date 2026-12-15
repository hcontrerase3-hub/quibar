"""Container data transfer never changes the source or replaces populated state."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from . import container_ops


class ContainerData(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state = self.root / 'state'
        self.state.mkdir()
        self.source = self.root / 'native'
        self.source.mkdir()
        self.env = patch.dict(os.environ, {'QUIBAR_DB_PATH': str(self.state / 'quibar.sqlite3')})
        self.env.start()
        self.state_patch = patch.object(container_ops, 'STATE', self.state)
        self.state_patch.start()

    def tearDown(self):
        self.state_patch.stop()
        self.env.stop()
        self.tmp.cleanup()

    def test_import_snapshots_wal_and_refuses_existing_volume(self):
        path = self.source / 'quibar.sqlite3'
        with closing(sqlite3.connect(path)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE preserved (value TEXT)')
            db.execute("INSERT INTO preserved VALUES ('dato original')")
            db.commit()
            (self.source / 'media').mkdir()
            (self.source / 'media/photo.webp').write_bytes(b'photo')
            container_ops.import_data(self.source)
            with closing(sqlite3.connect(self.state / 'quibar.sqlite3')) as imported:
                self.assertEqual(imported.execute('SELECT value FROM preserved').fetchone()[0], 'dato original')
                self.assertEqual(imported.execute('SELECT version_num FROM alembic_version').fetchone()[0], '0006_analytics_telemetry')
            with closing(sqlite3.connect(self.state / 'pre-migration.sqlite3')) as before:
                self.assertFalse(before.execute("SELECT name FROM sqlite_master WHERE name='alembic_version'").fetchall())
            self.assertEqual((self.state / 'media/photo.webp').read_bytes(), b'photo')
            with self.assertRaises(ValueError):
                container_ops.import_data(self.source)
            # Migration did not write to the original database.
            self.assertFalse(db.execute("SELECT name FROM sqlite_master WHERE name='alembic_version'").fetchall())

    def test_complete_archive_and_no_overwrite(self):
        from .db import initialize
        initialize()
        (self.state / 'media').mkdir()
        (self.state / 'media/photo.webp').write_bytes(b'photo')
        (self.state / 'map.mbtiles').write_bytes(b'map')
        target = self.root / 'backup.tar.gz'
        container_ops.backup(target)
        with tarfile.open(target) as archive:
            self.assertIn('quibar.sqlite3', archive.getnames())
            self.assertEqual(archive.extractfile('media/photo.webp').read(), b'photo')
            self.assertEqual(archive.extractfile('map.mbtiles').read(), b'map')
        with self.assertRaises(FileExistsError):
            container_ops.backup(target)

    def test_invalid_source_leaves_target_empty(self):
        (self.source / 'quibar.sqlite3').write_bytes(b'not sqlite')
        with self.assertRaises(sqlite3.DatabaseError):
            container_ops.import_data(self.source)
        self.assertEqual(list(self.state.iterdir()), [])

    def test_first_admin_setup_is_interactive_and_idempotent(self):
        from .cli import main
        with patch('sys.argv', ['quibar', 'setup-admin']), \
                patch('builtins.input', side_effect=['first@example.test', 'First administrator']), \
                patch('getpass.getpass', return_value='a-long-test-password'):
            main()
        with patch('sys.argv', ['quibar', 'setup-admin']), patch('builtins.input') as prompt:
            main()
            prompt.assert_not_called()

    def test_remote_model_is_never_downloaded(self):
        with patch.dict(os.environ, {'QUIBAR_OLLAMA_MODE': 'remote', 'QUIBAR_MODEL_PULL': '1', 'OLLAMA_URL': 'http://private-server:11434'}), \
                patch('backend.container_ops.httpx.Client') as client, \
                patch('backend.preload.main', return_value=0), self.assertRaises(SystemExit) as result:
            container_ops.model()
        self.assertEqual(result.exception.code, 0)
        client.return_value.__enter__.return_value.stream.assert_not_called()

    def test_import_roads_does_not_initialize_or_replace_catalog(self):
        from .cli import main
        from .roads import install_roads
        source = self.root / 'roads.osm.pbf'
        # Header-only unit fixture; the real Valhalla acceptance uses a complete PBF.
        source.write_bytes(b'OSMHeader unit fixture, never used for routing')
        with patch.dict(os.environ, {'QUIBAR_ROUTING_DIR': str(self.state / 'routing')}):
            with patch('sys.argv', ['quibar', 'import-roads', str(source)]):
                main()
            self.assertFalse((self.state / 'quibar.sqlite3').exists())
            self.assertTrue((self.state / 'routing/region.osm.pbf').is_file())
            with self.assertRaises(ValueError):
                install_roads(source)
            install_roads(source, replace=True)
            self.assertEqual(len(list(self.state.glob('routing.previous-*'))), 1)

    def test_restore_replaces_state_creates_pre_restore_and_clears_wal(self):
        from .db import initialize
        initialize()
        with closing(sqlite3.connect(self.state / 'quibar.sqlite3')) as db:
            db.execute('CREATE TABLE marker (value TEXT)')
            db.execute("INSERT INTO marker VALUES ('estado-respaldado')")
            db.commit()
        (self.state / 'media').mkdir(exist_ok=True)
        (self.state / 'media/photo.webp').write_bytes(b'original-photo')
        (self.state / 'map.mbtiles').write_bytes(b'original-map')
        archive = self.root / 'backup.tar.gz'
        container_ops.backup(archive)

        # Mutate live state and create stale WAL file
        with closing(sqlite3.connect(self.state / 'quibar.sqlite3')) as db:
            db.execute("UPDATE marker SET value='estado-posterior'")
            db.commit()
        (self.state / 'media/photo.webp').write_bytes(b'mutated-photo')
        (self.state / 'quibar.sqlite3-wal').write_bytes(b'stale-wal')

        container_ops.restore_backup(archive)

        with closing(sqlite3.connect(self.state / 'quibar.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT value FROM marker').fetchone()[0], 'estado-respaldado')
            self.assertEqual(db.execute('PRAGMA quick_check').fetchone()[0], 'ok')
        self.assertEqual((self.state / 'media/photo.webp').read_bytes(), b'original-photo')
        self.assertEqual((self.state / 'map.mbtiles').read_bytes(), b'original-map')
        self.assertEqual(len(list(self.state.glob('pre-restore-*.tar.gz'))), 1)

    def test_restore_rejects_unsafe_or_corrupt_archive_without_touching_state(self):
        from .db import initialize
        initialize()
        with closing(sqlite3.connect(self.state / 'quibar.sqlite3')) as db:
            db.execute('CREATE TABLE guard (value TEXT)')
            db.execute("INSERT INTO guard VALUES ('intacto')")
            db.commit()

        # 1) Path traversal member
        traversal = self.root / 'traversal.tar.gz'
        with tarfile.open(traversal, 'w:gz') as tar:
            payload = self.root / 'evil.txt'
            payload.write_bytes(b'evil')
            tar.add(payload, arcname='../evil.txt')
        with self.assertRaises(ValueError):
            container_ops.restore_backup(traversal)

        # 2) Symlink member
        symlink_tar = self.root / 'symlink.tar.gz'
        with tarfile.open(symlink_tar, 'w:gz') as tar:
            info = tarfile.TarInfo('media/link')
            info.type = tarfile.SYMTYPE
            info.linkname = '/etc/passwd'
            tar.addfile(info)
        with self.assertRaises(ValueError):
            container_ops.restore_backup(symlink_tar)

        # 3) Corrupt sqlite inside archive
        corrupt = self.root / 'corrupt.tar.gz'
        bad_db = self.root / 'bad.sqlite3'
        bad_db.write_bytes(b'not-a-valid-sqlite-db')
        with tarfile.open(corrupt, 'w:gz') as tar:
            tar.add(bad_db, arcname='quibar.sqlite3')
        with self.assertRaises((sqlite3.DatabaseError, ValueError)):
            container_ops.restore_backup(corrupt)

        # Live DB remains intact
        with closing(sqlite3.connect(self.state / 'quibar.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT value FROM guard').fetchone()[0], 'intacto')
