"""Pruebas unitarias para la importación de emprendedores desde angosturadelbiobio.cl."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from .angostura_import import apply_manifest
from .app import app
from .db import initialize, session, text_ranking
from .models import Auditoria, Comercio, Metrica, PuntoInteres, Usuario
from .security import _attempts, create_user


class AngosturaImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env = patch.dict(os.environ, {
            "QUIBAR_DB_PATH": str(self.root / "test.sqlite3"),
            "QUIBAR_MEDIA_DIR": str(self.root / "media"),
            "QUIBAR_ADMIN_NETWORKS": "127.0.0.0/8",
        })
        self.env.start()
        initialize()
        _attempts.clear()
        create_user("admin@test.local", "Admin", "temporary-long-password")
        with session() as db:
            self.admin_id = db.scalar(select(Usuario.id).where(Usuario.correo_institucional == "admin@test.local"))
        self.client = TestClient(app, client=("127.0.0.1", 1))

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.tmp.cleanup()

    def test_replace_catalog_handles_audit_metrics_photos_and_unlocated(self):
        # Seed a demo PuntoInteres, an audit reference to bosque-sereno, and a metric reference to fogones
        with session() as db:
            bosque = db.scalar(select(Comercio).where(Comercio.public_id == "bosque-sereno"))
            fogones = db.scalar(select(Comercio).where(Comercio.public_id == "fogones"))
            db.add(PuntoInteres(
                id="demo-poi-1", name="Mirador Demo", category="Mirador", commune="Santa Bárbara",
                sector="Santa Bárbara", description="Demo POI", latitude=-37.67, longitude=-72.01,
                access="Acceso demo", hours="09:00-18:00", source="Demo", access_verified=True,
                status="Aprobado", demo=True,
            ))
            db.add(Auditoria(
                id_usuario=self.admin_id, id_comercio=bosque.id, tipo_operacion="EDITAR",
                detalle_json={"note": "test"}, ip_origen="127.0.0.1",
            ))
            db.add(Metrica(id_comercio=fogones.id, tipo_evento="CLICK_FICHA", panel="places"))
            db.commit()

        images_dir = self.root / "import_images"
        images_dir.mkdir()
        photo_name = "angostura-1-belamiel.webp"
        Image.new("RGB", (64, 64), (20, 120, 80)).save(images_dir / photo_name, "WEBP")

        manifest = {
            "source": "https://angosturadelbiobio.cl/?page_id=652",
            "entries": [
                {
                    "id": "angostura-1-belamiel",
                    "name": "Belamiel",
                    "category": "Artesanía",
                    "commune": "Santa Bárbara",
                    "sector": "Santa Bárbara",
                    "area": "Arturo Prat 1150, Santa Bárbara",
                    "summary": "Miel natural con variedad de floraciones.",
                    "description": "Belamiel ofrece variedad en mieles naturales.",
                    "offerings": ["Productos artesanales", "Miel"],
                    "hours": "Consultar horario de atención",
                    "whatsapp": "+56945276145",
                    "keywords": "belamiel miel artesania santa barbara",
                    "visual": "craft",
                    "latitude": -37.6702533,
                    "longitude": -72.018708,
                    "location_source": "angosturadelbiobio.cl · Google Maps",
                    "location_verified": True,
                    "photo_filename": photo_name,
                },
                {
                    "id": "angostura-2-el-rosal",
                    "name": "Centro Turístico Cabañas El Rosal",
                    "category": "Alojamiento",
                    "commune": "Quilaco",
                    "sector": "Quilaco",
                    "area": "Sector Loncopangue, Quilaco",
                    "summary": "Cabañas familiares en Loncopangue, Quilaco.",
                    "description": "Emprendimiento familiar en la comuna de Quilaco.",
                    "offerings": ["Alojamiento", "Cabañas"],
                    "hours": "Consultar horario de atención",
                    "whatsapp": "+56972157789",
                    "keywords": "cabanas el rosal quilaco loncopangue",
                    "visual": "stay",
                    "latitude": None,
                    "longitude": None,
                    "location_source": "",
                    "location_verified": False,
                    "photo_filename": "",
                },
            ],
        }
        manifest_path = self.root / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

        result = apply_manifest(manifest_path, images_dir, self.admin_id)
        self.assertEqual(result["inserted"], 2)
        self.assertEqual(result["photos"], 1)
        self.assertEqual(result["deleted_interests"], 1)
        self.assertEqual(result["suspended_audited_businesses"], 1)
        self.assertEqual(result["deleted_businesses"], 7)

        # Public API returns only the 2 new real entries (including Quilaco and unlocated)
        places = self.client.get("/api/quibar/places").json()["places"]
        self.assertEqual(len(places), 2)
        self.assertFalse(any(p["demo"] for p in places))
        by_id = {p["id"]: p for p in places}
        self.assertTrue(by_id["angostura-1-belamiel"]["located"])
        self.assertEqual(len(by_id["angostura-1-belamiel"]["photos"]), 1)
        self.assertFalse(by_id["angostura-2-el-rosal"]["located"])
        self.assertEqual(by_id["angostura-2-el-rosal"]["commune"], "Quilaco")

        # Photo is served with Cache-Control: no-store
        photo_url = by_id["angostura-1-belamiel"]["photos"][0]["url"]
        res = self.client.get(photo_url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("cache-control"), "no-store")

        # FTS5 finds the new business and not the old suspended/deleted ones
        ranks = text_ranking("belamiel miel")
        self.assertIn("angostura-1-belamiel", ranks)
        self.assertNotIn("bosque-sereno", ranks)
        self.assertNotIn("fogones", ranks)

        # Metrics row was preserved with id_comercio=None and audit log recorded the import
        with session() as db:
            metrics = db.scalars(select(Metrica)).all()
            self.assertEqual(len(metrics), 1)
            self.assertIsNone(metrics[0].id_comercio)
            self.assertIsNotNone(db.scalar(select(Auditoria).where(Auditoria.tipo_operacion == "IMPORTAR_ANGOSTURA")))
