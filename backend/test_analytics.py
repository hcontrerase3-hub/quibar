"""Pruebas de telemetría anónima, sesiones efímeras y preparación analítica (migración 0006)."""
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from .analytics import hash_session_key
from .db import session
from .models import Metrica, SesionVisitante
from .security import create_user


class AnalyticsTelemetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            os.environ,
            {
                "QUIBAR_DB_PATH": f"{self.tmp.name}/quibar.sqlite3",
                "QUIBAR_ADMIN_NETWORKS": "127.0.0.0/8,::1/128,100.64.0.0/10",
                "QUIBAR_MEDIA_DIR": f"{self.tmp.name}/media",
                "QUIBAR_TILES_PATH": f"{self.tmp.name}/map.mbtiles",
                "QUIBAR_ANALYTICS_MYSQL_ENABLED": "0",
            },
        )
        self.env.start()
        from .app import app

        self.client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
        create_user("admin@example.test", "Admin", "contraseña-segura-1234", "Administrador")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def login_headers(self):
        res = self.client.post(
            "/api/quibar/admin/session",
            json={"email": "admin@example.test", "password": "contraseña-segura-1234"},
            headers={"Origin": "http://127.0.0.1:8000"},
        )
        self.assertEqual(res.status_code, 200, res.text)
        return {"Origin": "http://127.0.0.1:8000", "X-CSRF-Token": res.json()["csrf"]}

    def test_session_key_hashing_is_anonymous_and_deterministic(self):
        raw = "kiosk-visitor-raw-token-999"
        hashed = hash_session_key(raw)
        self.assertIsNotNone(hashed)
        self.assertEqual(len(hashed), 32)
        self.assertNotIn("visitor", hashed)
        self.assertEqual(hashed, hash_session_key(raw))
        self.assertIsNone(hash_session_key(""))
        self.assertIsNone(hash_session_key(None))

    def test_enriched_metrics_group_anonymous_sessions_and_support_interests(self):
        headers = self.login_headers()
        poi = self.client.post(
            "/api/quibar/admin/interests",
            json={
                "name": "Mirador Angostura",
                "category": "Mirador",
                "commune": "Santa Bárbara",
                "sector": "Huequecura",
                "description": "Vista panorámica verificada del embalse.",
                "latitude": -37.72,
                "longitude": -71.82,
                "access": "Ruta Q-45 pavimentada",
                "hours": "Todo el día",
                "source": "Verificación municipal",
                "access_verified": True,
                "status": "Aprobado",
                "demo": False,
            },
            headers=headers,
        ).json()

        raw_session = "ephemeral-session-abc"
        r1 = self.client.post(
            "/api/quibar/metrics",
            json={"event": "FILTRO_SECTOR", "session_key": raw_session, "panel": "map_hud"},
        )
        self.assertEqual(r1.status_code, 202)

        r2 = self.client.post(
            "/api/quibar/metrics",
            json={
                "event": "CLICK_FICHA",
                "place_key": f"interest:{poi['id']}",
                "session_key": raw_session,
                "panel": "places",
            },
        )
        self.assertEqual(r2.status_code, 202)

        r3 = self.client.post(
            "/api/quibar/metrics",
            json={
                "event": "QR_MOSTRADO",
                "business_id": "fogones",
                "session_key": raw_session,
                "panel": "route",
                "profile": "driving",
            },
        )
        self.assertEqual(r3.status_code, 202)

        # Reject nonexistent or unapproved place_key
        bad = self.client.post(
            "/api/quibar/metrics",
            json={"event": "CLICK_FICHA", "place_key": "interest:inexistente"},
        )
        self.assertEqual(bad.status_code, 404)

        with session() as db:
            visits = list(db.scalars(select(SesionVisitante)))
            self.assertEqual(len(visits), 1)
            self.assertEqual(visits[0].cantidad_interacciones, 3)
            self.assertEqual(visits[0].motivo_cierre, "COMPLETADA_QR")
            self.assertEqual(visits[0].session_hash, hash_session_key(raw_session))

            events = list(db.scalars(select(Metrica).order_by(Metrica.id)))
            self.assertEqual([e.tipo_evento for e in events], ["FILTRO_SECTOR", "CLICK_FICHA", "QR_MOSTRADO"])
            self.assertEqual(events[1].place_key, f"interest:{poi['id']}")
            self.assertEqual(events[2].place_key, "business:fogones")
            self.assertEqual(events[2].perfil_ruta, "driving")

    def test_chat_telemetry_stores_operational_metadata_without_user_query_text(self):
        secret_text = "busco pizza napolitana secreta 987654"
        res = self.client.post(
            "/api/quibar/chat",
            json={"query": secret_text, "scope": "legacy", "session_key": "chat-sess-1"},
        )
        self.assertEqual(res.status_code, 200)
        with session() as db:
            evt = db.scalar(select(Metrica).where(Metrica.tipo_evento == "CHAT_QUIBAR"))
            self.assertIsNotNone(evt)
            self.assertEqual(evt.modo_ia, "basico")
            self.assertEqual(evt.detalle_operativo.get("fallback_reason"), "SIN_COINCIDENCIAS")
            self.assertNotIn("secreta", str(evt.detalle_operativo))
