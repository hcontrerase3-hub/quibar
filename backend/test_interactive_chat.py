"""Pruebas del recomendador conversacional interactivo y RAG anti-alucinaciones."""

import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app import app
from backend.db import initialize, session
from backend.models import Comercio, Comuna, Rubro, Totem


def _fake_road_route(points, profile):
    coords = [[p["longitude"], p["latitude"]] for p in points]
    # Simula duración proporcional al número de tramos: base 600s, con parada 840s (+4 min)
    duration = 600 + (len(points) - 2) * 240
    return {
        "geometry": {"type": "LineString", "coordinates": coords},
        "distance_m": 2000 + (len(points) - 2) * 500,
        "duration_s": duration,
        "maneuvers": [{"instruction": "Sigue por la ruta", "distance_m": 2000, "duration_s": duration}],
        "boundaries": [len(coords) - 1],
    }


class InteractiveChatAcceptance(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db_var = patch.dict(os.environ, {"QUIBAR_DB_PATH": f"{self.directory.name}/test.sqlite3"})
        self.db_var.start()
        initialize()
        with session() as db:
            comuna = db.scalar(select(Comuna).where(Comuna.nombre == "Santa Bárbara"))
            aloj = db.scalar(select(Rubro).where(Rubro.nombre == "Alojamiento"))
            gastro = db.scalar(select(Rubro).where(Rubro.nombre == "Gastronomía"))
            totem = db.get(Totem, 1) or Totem(id=1)
            totem.name = "Tótem Angostura"
            totem.latitude = -37.7000
            totem.longitude = -71.8000
            totem.source = "Prueba verificada"
            totem.verified = True
            db.add(totem)
            db.add_all([
                Comercio(
                    public_id="camping-huequecura",
                    nombre_fantasia="Camping Huequecura",
                    id_rubro=aloj.id,
                    id_comuna=comuna.id,
                    sector="Huequecura",
                    direccion_texto="Camino a Huequecura km 4",
                    resumen="Sitios de camping junto al embalse en Huequecura.",
                    descripcion="Camping familiar con sitios de carpa y sombra.",
                    ofertas=["Camping", "Sitios de carpa"],
                    horario_atencion="09:00-21:00",
                    keywords="camping acampar carpa huequecura",
                    visual="camp",
                    estado_moderacion="Aprobado",
                    demo=False,
                    latitud=-37.7100,
                    longitud=-71.8100,
                    location_source="Verificado en terreno",
                    location_verified=True,
                ),
                Comercio(
                    public_id="restaurante-del-camino",
                    nombre_fantasia="Restaurante del Camino",
                    id_rubro=gastro.id,
                    id_comuna=comuna.id,
                    sector="Huequecura",
                    direccion_texto="Ruta a Huequecura km 2",
                    resumen="Almuerzos caseros en la ruta hacia Huequecura.",
                    descripcion="Restaurante de cocina chilena tradicional.",
                    ofertas=["Almuerzos", "Cazuela"],
                    horario_atencion="12:00-20:00",
                    keywords="restaurante comida casera almuerzo",
                    visual="food",
                    estado_moderacion="Aprobado",
                    demo=False,
                    latitud=-37.7040,
                    longitud=-71.8040,
                    location_source="Verificado en terreno",
                    location_verified=True,
                ),
                Comercio(
                    public_id="hamburgueseria-angostura",
                    nombre_fantasia="Hamburguesería Angostura",
                    id_rubro=gastro.id,
                    id_comuna=comuna.id,
                    sector="Santa Bárbara",
                    direccion_texto="Desvío Norte km 1",
                    resumen="Hamburguesas artesanales a la parrilla.",
                    descripcion="Hamburguesería local con papas rústicas.",
                    ofertas=["Hamburguesas", "Papas fritas"],
                    horario_atencion="12:30-22:00",
                    keywords="hamburguesas burger hamburgueseria",
                    visual="food",
                    estado_moderacion="Aprobado",
                    demo=False,
                    latitud=-37.7055,
                    longitud=-71.8070,
                    location_source="Verificado en terreno",
                    location_verified=True,
                ),
                Comercio(
                    public_id="hamburgueseria-suspendida",
                    nombre_fantasia="Hamburguesería Oculta",
                    id_rubro=gastro.id,
                    id_comuna=comuna.id,
                    sector="Huequecura",
                    direccion_texto="Sin publicar",
                    resumen="No debe aparecer.",
                    descripcion="No debe aparecer.",
                    ofertas=["Hamburguesas"],
                    horario_atencion="12:00-20:00",
                    keywords="hamburguesas hamburgueseria",
                    visual="food",
                    estado_moderacion="Suspendido",
                    demo=False,
                    latitud=-37.7050,
                    longitud=-71.8050,
                    location_source="Verificado en terreno",
                    location_verified=True,
                ),
            ])
            db.commit()
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.db_var.stop()
        self.directory.cleanup()

    def test_two_turn_camping_and_burger_refinement_flow(self):
        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", new_callable=AsyncMock,
                   side_effect=httpx.ConnectError("Ollama apagado")):
            turn1 = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "quiero acampar por huequecura",
            })
            self.assertEqual(turn1.status_code, 200)
            data1 = turn1.json()
            self.assertEqual(data1["mode"], "basico")
            self.assertEqual(len(data1["steps"]), 1)
            self.assertEqual(data1["steps"][0]["focus_place_key"], "business:camping-huequecura")
            self.assertEqual(data1["steps"][0]["action"], "focus_place")
            self.assertIn("Camping Huequecura", data1["steps"][0]["text"])
            self.assertIsNone(data1["route_preview"])
            self.assertFalse(any(q["kind"] == "confirm_stop" for q in data1["quick_replies"]))
            self.assertEqual(data1["journey"]["destination_key"], "business:camping-huequecura")
            self.assertTrue(data1["narration_id"])

            turn2 = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "prefiero una hamburgueseria",
                "journey": data1["journey"],
            })
            self.assertEqual(turn2.status_code, 200)
            data2 = turn2.json()
            self.assertEqual(data2["steps"][0]["action"], "preview_detour")
            self.assertEqual(data2["steps"][0]["focus_place_key"], "business:hamburgueseria-angostura")
            self.assertIn("Hamburguesería Angostura", data2["steps"][0]["text"])
            self.assertNotIn("Hamburguesería Oculta", data2["reply"])
            self.assertIsNotNone(data2["route_preview"])
            self.assertEqual(data2["route_preview"]["destination_key"], "business:camping-huequecura")
            self.assertEqual(data2["route_preview"]["candidate_stop_key"], "business:hamburgueseria-angostura")
            self.assertTrue(any(q["kind"] == "confirm_stop" for q in data2["quick_replies"]))

    def test_rag_validator_blocks_hallucinated_numbers_and_places(self):
        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", new_callable=AsyncMock,
                   return_value={
                       "action": "recommend_destination",
                       "destination_id": "business:camping-huequecura",
                       "stop_id": None,
                       "reply": "Tienes Camping Huequecura a solo 99 minutos y además Hotel Falso.",
                   }):
            res = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "quiero acampar por huequecura",
            })
            self.assertEqual(res.status_code, 200)
            data = res.json()
            # El validador rechaza el "99" inventado y cae a redacción determinista segura
            self.assertEqual(data["mode"], "basico")
            self.assertNotIn("99", data["reply"])
            self.assertNotIn("Hotel Falso", data["reply"])
            self.assertIn("Camping Huequecura", data["reply"])

    def test_unknown_refinement_never_invents_places(self):
        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", new_callable=AsyncMock,
                   side_effect=httpx.ConnectError("Ollama apagado")):
            res = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "prefiero un sushi",
                "journey": {
                    "destination_key": "business:camping-huequecura",
                    "stops": [],
                    "profile": "walking",
                    "suggested_keys": ["business:restaurante-del-camino"],
                    "rejected_keys": [],
                },
            })
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["matches"], [])
            self.assertIsNone(data["route_preview"])
            self.assertIn("todavía no tengo registrado", data["reply"])

    def test_natural_transcript_sector_fallback_algun_stopword_and_social_chat(self):
        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", new_callable=AsyncMock,
                   side_effect=httpx.ConnectError("Ollama apagado")):
            # 1. Charla social ("como estas") responde cálido como Quíbar
            social = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "como estas"})
            self.assertEqual(social.status_code, 200)
            self.assertNotIn("No cuento con ese registro", social.json()["reply"])
            self.assertIn("orejas atentas", social.json()["reply"])

            # 2. "donde acampar" es recomendación (no solo dirección) y sugiere parada en ruta
            where_camp = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "donde acampar"})
            self.assertEqual(where_camp.status_code, 200)
            wc_data = where_camp.json()
            self.assertTrue(wc_data["matches"])
            self.assertEqual(wc_data["steps"][0]["action"], "focus_place")

            # 3. "algun lugar de comer de camino?" no falla por la palabra "algun"
            on_way = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "algun lugar de comer de camino?",
                "journey": wc_data["journey"],
            })
            self.assertEqual(on_way.status_code, 200)
            self.assertTrue(on_way.json()["matches"])

            # 4. Pedir camping en Ralco (donde no hay camping) relaja el sector con honestidad
            ralco_camp = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "Quiero acampar por Ralco",
            })
            self.assertEqual(ralco_camp.status_code, 200)
            rc_data = ralco_camp.json()
            self.assertTrue(rc_data["matches"])
            self.assertIn("Ralco", rc_data["reply"])
            self.assertIn("Camping", rc_data["reply"])

    def test_llm_conversational_rag_handles_open_chat_and_grounding(self):
        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", new_callable=AsyncMock,
                   return_value={
                       "action": "chat",
                       "destination_id": None,
                       "stop_id": None,
                       "reply": "¡Hola! Aquí Quíbar con la cola feliz y listo para explorar contigo. ¿Buscamos dónde comer o acampar?",
                   }):
            res = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "como estas zorrito?"})
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["mode"], "ia_local")
            self.assertIn("Quíbar", data["reply"])
            self.assertEqual(data["matches"], [])

    def test_proximity_ranking_and_mas_cercano_refinement_without_redundant_lodging(self):
        # Add a second camping right next to the destination and a distant restaurant alphabetically earlier
        with session() as db:
            santa = db.scalar(select(Comuna).where(Comuna.nombre == "Santa Bárbara"))
            aloj = db.scalar(select(Rubro).where(Rubro.nombre == "Alojamiento"))
            gastro = db.scalar(select(Rubro).where(Rubro.nombre == "Gastronomía"))
            db.add_all([
                Comercio(
                    public_id="camping-vecino", id_comuna=santa.id, id_rubro=aloj.id,
                    nombre_fantasia="Camping Vecino", resumen="Otro camping cercano.",
                    descripcion="Otro camping al lado del destino.", direccion_texto="Huequecura",
                    latitud=-37.734, longitud=-71.894, telefono_whatsapp="+56911112222",
                    horario_atencion="09:00-20:00", estado_moderacion="Aprobado", demo=False,
                    sector="Huequecura", location_source="Test", location_verified=True,
                    ofertas=["Camping"], keywords="camping acampar", visual="camp",
                ),
                Comercio(
                    public_id="aaa-restaurante-lejano", id_comuna=santa.id, id_rubro=gastro.id,
                    nombre_fantasia="AAA Restaurante Lejano", resumen="Restaurante muy lejos en Santa Bárbara.",
                    descripcion="Restaurante a más de 20 km.", direccion_texto="Centro Santa Bárbara",
                    latitud=-37.660, longitud=-72.050, telefono_whatsapp="+56933334444",
                    horario_atencion="12:00-22:00", estado_moderacion="Aprobado", demo=False,
                    sector="Santa Bárbara", location_source="Test", location_verified=True,
                    ofertas=["Almuerzos"], keywords="comer restaurante comida", visual="food",
                ),
            ])
            db.commit()

        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", side_effect=httpx.ConnectError("offline")):
            # 1. Camping destination should NOT suggest another camping as a "pausa"
            camp = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "¿Dónde puedo acampar?"})
            self.assertEqual(camp.status_code, 200)
            camp_data = camp.json()
            by_match_id = {m["id"]: m for m in camp_data["matches"]}
            for stop_key in camp_data["journey"]["suggested_keys"]:
                self.assertNotEqual(by_match_id[stop_key]["category"], "Alojamiento")

            # 2. Asking for a place to eat on the way must pick a nearby restaurant, NOT AAA Restaurante Lejano
            eat = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "y algun lugar para parar para comer",
                "journey": camp_data["journey"],
            })
            self.assertEqual(eat.status_code, 200)
            eat_data = eat.json()
            self.assertTrue(eat_data["matches"])
            self.assertNotEqual(eat_data["matches"][0]["name"], "AAA Restaurante Lejano")

            # 3. Follow-up "algo mas cercano?" must inherit Gastronomía and still return a valid place
            closer = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "algo mas cercano?",
                "journey": eat_data["journey"],
                "history": [
                    {"role": "user", "content": "¿Dónde puedo acampar?"},
                    {"role": "user", "content": "y algun lugar para parar para comer"},
                ],
            })
            self.assertEqual(closer.status_code, 200)
            closer_data = closer.json()
            self.assertTrue(closer_data["matches"])
            self.assertEqual(closer_data["matches"][0]["category"], "Gastronomía")

    def test_cabanas_query_prioritizes_cabanas_and_offers_multiple_options(self):
        with session() as db:
            santa = db.scalar(select(Comuna).where(Comuna.nombre == "Santa Bárbara"))
            aloj = db.scalar(select(Rubro).where(Rubro.nombre == "Alojamiento"))
            db.add_all([
                Comercio(
                    public_id="cabanas-uno", id_comuna=santa.id, id_rubro=aloj.id,
                    nombre_fantasia="Cabañas del Valle", resumen="Cabañas equipadas cerca del río.",
                    descripcion="Cabañas familiares en Huequecura.", direccion_texto="Huequecura",
                    latitud=-37.735, longitud=-71.892, telefono_whatsapp="+56911110001",
                    horario_atencion="09:00-20:00", estado_moderacion="Aprobado", demo=False,
                    sector="Huequecura", location_source="Test", location_verified=True,
                    ofertas=["Cabañas"], keywords="cabanas alojamiento", visual="stay",
                ),
                Comercio(
                    public_id="cabanas-dos", id_comuna=santa.id, id_rubro=aloj.id,
                    nombre_fantasia="Cabañas del Bosque", resumen="Cabañas rodeadas de árboles.",
                    descripcion="Cabañas para descansar en Huequecura.", direccion_texto="Huequecura",
                    latitud=-37.737, longitud=-71.895, telefono_whatsapp="+56911110002",
                    horario_atencion="09:00-20:00", estado_moderacion="Aprobado", demo=False,
                    sector="Huequecura", location_source="Test", location_verified=True,
                    ofertas=["Cabañas"], keywords="cabanas alojamiento", visual="stay",
                ),
            ])
            db.commit()

        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", side_effect=httpx.ConnectError("offline")):
            res = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "muestrame cabañas cerca"})
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertIn("Cabañas", data["matches"][0]["name"])
            open_chips = [c for c in data["quick_replies"] if c["kind"] == "open_place"]
            self.assertGreaterEqual(len(open_chips), 2)

    def test_semantic_adventure_relax_and_spa_queries(self):
        with session() as db:
            santa = db.scalar(select(Comuna).where(Comuna.nombre == "Santa Bárbara"))
            turismo = db.scalar(select(Rubro).where(Rubro.nombre == "Turismo"))
            gastro = db.scalar(select(Rubro).where(Rubro.nombre == "Gastronomía"))
            db.add_all([
                Comercio(
                    public_id="domos-biobio-aventura", id_comuna=santa.id, id_rubro=turismo.id,
                    nombre_fantasia="Domos Biobío Aventura",
                    resumen="Si buscas un espacio de turismo aventura en Ralco.",
                    descripcion="Para quienes buscan un espacio al aire libre con rafting y kayak.",
                    direccion_texto="Ralco km 12",
                    latitud=-37.735, longitud=-71.892, telefono_whatsapp="+56911110011",
                    horario_atencion="09:00-19:00", estado_moderacion="Aprobado", demo=False,
                    sector="Ralco", location_source="Test", location_verified=True,
                    ofertas=["Turismo aventura", "Actividades al aire libre"],
                    keywords="domos biobio aventura turismo aventura ralco", visual="outdoors",
                ),
                Comercio(
                    public_id="spa-angostura", id_comuna=santa.id, id_rubro=turismo.id,
                    nombre_fantasia="Spa & Tinajas Angostura",
                    resumen="Centro de spa, tinajas calientes y masajes de relajación.",
                    descripcion="Relajo y bienestar junto al embalse con sauna y terapias.",
                    direccion_texto="Huequecura km 6",
                    latitud=-37.720, longitud=-71.820, telefono_whatsapp="+56911110012",
                    horario_atencion="10:00-21:00", estado_moderacion="Aprobado", demo=False,
                    sector="Huequecura", location_source="Test", location_verified=True,
                    ofertas=["Relajo y bienestar", "Servicios de salud"],
                    keywords="spa tinajas angostura relajo y salud huequecura", visual="outdoors",
                ),
                Comercio(
                    public_id="cabana-del-cordero", id_comuna=santa.id, id_rubro=gastro.id,
                    nombre_fantasia="Cabaña del Cordero",
                    resumen="Si buscas un buen espacio para comer cordero al palo.",
                    descripcion="Asados y cocina tradicional en Santa Bárbara.",
                    direccion_texto="Santa Bárbara centro",
                    latitud=-37.702, longitud=-71.802, telefono_whatsapp="+56911110013",
                    horario_atencion="12:00-22:00", estado_moderacion="Aprobado", demo=False,
                    sector="Santa Bárbara", location_source="Test", location_verified=True,
                    ofertas=["Gastronomía local", "Cordero al palo"],
                    keywords="cabana del cordero restaurantes gastronomia", visual="food",
                ),
            ])
            db.commit()

        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", side_effect=httpx.ConnectError("offline")):
            adv = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "busca un lugar para hacer aventuras"})
            self.assertEqual(adv.status_code, 200)
            adv_data = adv.json()
            self.assertTrue(adv_data["matches"])
            self.assertEqual(adv_data["matches"][0]["name"], "Domos Biobío Aventura")

            relax = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "quiero relajarme"})
            self.assertEqual(relax.status_code, 200)
            relax_data = relax.json()
            self.assertTrue(relax_data["matches"])
            self.assertEqual(relax_data["matches"][0]["name"], "Spa & Tinajas Angostura")

            spa = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "busca un spa"})
            self.assertEqual(spa.status_code, 200)
            spa_data = spa.json()
            self.assertTrue(spa_data["matches"])
            self.assertEqual(spa_data["matches"][0]["name"], "Spa & Tinajas Angostura")
            dest_step = spa_data["steps"][0]
            self.assertIn("Spa & Tinajas Angostura", dest_step["text"])
            self.assertNotIn("Domos Biobío Aventura", dest_step["text"])
            self.assertNotIn("Cabaña del Cordero", dest_step["text"])
            self.assertEqual(dest_step["highlight_keys"], ["business:spa-angostura"])

    def test_rejecting_suggested_lodging_stop_recommends_another_lodging(self):
        with session() as db:
            santa = db.scalar(select(Comuna).where(Comuna.nombre == "Santa Bárbara"))
            aloj = db.scalar(select(Rubro).where(Rubro.nombre == "Alojamiento"))
            db.add(
                Comercio(
                    public_id="complejo-el-maiten", id_comuna=santa.id, id_rubro=aloj.id,
                    nombre_fantasia="Complejo El Maitén",
                    resumen="La mejor y más variada oferta de alojamiento.",
                    descripcion="Complejo turístico con cabañas y camping.",
                    direccion_texto="Ruta Q61 km 4",
                    latitud=-37.703, longitud=-71.803, telefono_whatsapp="+56911110021",
                    horario_atencion="09:00-21:00", estado_moderacion="Aprobado", demo=False,
                    sector="Huequecura", location_source="Test", location_verified=True,
                    ofertas=["Alojamiento", "Cabañas"], keywords="complejo el maiten alojamiento",
                    visual="stay",
                )
            )
            db.commit()

        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", side_effect=httpx.ConnectError("offline")):
            res = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "ya conozco ese lugar, recomiendame otro alojamiento",
                "journey": {
                    "destination_key": "business:restaurante-del-camino",
                    "stops": [],
                    "profile": "walking",
                    "suggested_keys": ["business:complejo-el-maiten"],
                    "rejected_keys": [],
                },
            })
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertTrue(data["matches"])
            self.assertEqual(data["matches"][0]["category"], "Alojamiento")
            self.assertNotEqual(data["matches"][0]["name"], "Complejo El Maitén")
            self.assertEqual(data["journey"]["destination_key"], "business:restaurante-del-camino")
            self.assertIn("business:complejo-el-maiten", data["journey"]["rejected_keys"])

    def test_everyday_needs_map_to_approved_places_with_empathetic_replies(self):
        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", new_callable=AsyncMock,
                   side_effect=httpx.ConnectError("Ollama apagado")):
            sleepy = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "tengo sueño"})
            self.assertEqual(sleepy.status_code, 200)
            sleepy_data = sleepy.json()
            self.assertTrue(sleepy_data["matches"])
            self.assertEqual(sleepy_data["matches"][0]["category"], "Alojamiento")
            self.assertIn("alojarte", sleepy_data["reply"])
            self.assertNotIn("todavía no tengo registrado", sleepy_data["reply"])

            hungry = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "tengo hambre"})
            self.assertEqual(hungry.status_code, 200)
            hungry_data = hungry.json()
            self.assertTrue(hungry_data["matches"])
            self.assertEqual(hungry_data["matches"][0]["category"], "Gastronomía")
            self.assertIn("comer", hungry_data["reply"])

            thirsty = self.client.post("/api/quibar/chat", json={"scope": "circuit", "query": "tengo sed"})
            self.assertEqual(thirsty.status_code, 200)
            thirsty_data = thirsty.json()
            self.assertTrue(thirsty_data["matches"])
            self.assertEqual(thirsty_data["matches"][0]["category"], "Gastronomía")

    def test_off_topic_queries_reply_in_explorer_persona_without_breaking_unknown_places(self):
        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", new_callable=AsyncMock,
                   side_effect=httpx.ConnectError("Ollama apagado")):
            coding = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "dame el codigo para hacer una calculadora simple en python",
            })
            self.assertEqual(coding.status_code, 200)
            coding_data = coding.json()
            self.assertEqual(coding_data["matches"], [])
            self.assertIn("zorro explorador", coding_data["reply"])
            self.assertIn("no sé programar", coding_data["reply"])
            self.assertEqual(coding_data["steps"][0]["mood"], "happy")
            self.assertTrue(coding_data["quick_replies"])

            general = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "resuelve esta ecuacion matematica",
            })
            self.assertEqual(general.status_code, 200)
            general_data = general.json()
            self.assertEqual(general_data["matches"], [])
            self.assertIn("zorro explorador", general_data["reply"])

            # Un lugar/comida legítima que no existe sigue usando el fallback honesto
            unknown_food = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "quiero sushi",
            })
            self.assertEqual(unknown_food.status_code, 200)
            self.assertEqual(unknown_food.json()["matches"], [])
            self.assertIn("todavía no tengo registrado", unknown_food.json()["reply"])

    def test_llm_off_topic_chat_passes_validation_in_ia_local_mode(self):
        with patch("backend.routes.road_route", side_effect=_fake_road_route), \
             patch("backend.app.converse_with_model", new_callable=AsyncMock,
                   return_value={
                       "action": "chat",
                       "destination_id": None,
                       "stop_id": None,
                       "reply": "Soy un zorro explorador, ¡no sé programar! Pero puedo ayudarte a buscar dónde comer, alojarte o algún paseo cercano.",
                   }):
            res = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "dame el codigo para hacer una calculadora simple en python",
            })
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["mode"], "ia_local")
            self.assertEqual(data["matches"], [])
            self.assertIn("no sé programar", data["reply"])

    def test_openrouter_provider_routes_to_gpt_6_luna_and_falls_back_cleanly(self):
        captured = []

        def openrouter_transport(request: httpx.Request) -> httpx.Response:
            captured.append((str(request.url), dict(request.headers), request.content.decode()))
            return httpx.Response(200, json={
                "choices": [{
                    "message": {
                        "content": (
                            '{"action":"chat","destination_id":null,"stop_id":null,'
                            '"reply":"Soy un zorro explorador, ¡no sé programar! Pero puedo ayudarte a explorar el circuito."}'
                        )
                    }
                }]
            })

        real_async_client = httpx.AsyncClient
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-or-test-key"}, clear=False), \
             patch("backend.app.httpx.AsyncClient", side_effect=lambda **kwargs: real_async_client(
                 transport=httpx.MockTransport(openrouter_transport), **kwargs)):
            health = self.client.get("/api/quibar/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json()["model"], "openai/gpt-6-luna")

            res = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "dame el codigo de una calculadora en python",
            })
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["mode"], "ia_local")
            self.assertIn("no sé programar", data["reply"])

        self.assertEqual(len(captured), 1)
        url, headers, body = captured[0]
        payload = __import__("json").loads(body)
        self.assertEqual(url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(headers.get("authorization"), "Bearer sk-or-test-key")
        self.assertEqual(payload["model"], "openai/gpt-6-luna")
        self.assertEqual(payload["response_format"]["type"], "json_schema")

        def openrouter_down(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="upstream down")

        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-or-test-key"}, clear=False), \
             patch("backend.app.httpx.AsyncClient", side_effect=lambda **kwargs: real_async_client(
                 transport=httpx.MockTransport(openrouter_down), **kwargs)):
            fallback = self.client.post("/api/quibar/chat", json={
                "scope": "circuit",
                "query": "tengo sueño",
            })
            self.assertEqual(fallback.status_code, 200)
            self.assertEqual(fallback.json()["mode"], "basico")
            self.assertTrue(fallback.json()["matches"])


if __name__ == "__main__":
    unittest.main()
