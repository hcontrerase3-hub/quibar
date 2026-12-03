"""Rutas, desvíos y voz: grafo simulado, nunca datos reales de visitantes."""
import copy
import unittest
import os
from unittest.mock import patch
import httpx
from . import test_territory as fixtures
from . import routes


class RouteAcceptance(unittest.TestCase):
    login = fixtures.TerritoryAcceptance.login
    tearDown = fixtures.TerritoryAcceptance.tearDown
    def setUp(self):
        fixtures.TerritoryAcceptance.setUp(self)
        self.client.put('/api/quibar/admin/station', json=dict(name='Origen sintético', latitude=-37.67, longitude=-72.02,
                         source='Fixture de prueba', verified=True), headers=self.headers).raise_for_status()
        self.dest = self.client.post('/api/quibar/admin/interests', json={**self.place, 'name':'Destino sintético'}, headers=self.headers).json()
        self.near = self.client.post('/api/quibar/admin/interests', json={**self.place, 'name':'Parada sintética', 'category':'Cultura',
                         'latitude':-37.775, 'longitude':-71.82}, headers=self.headers).json()
        self.data = {'destination':'interest:'+self.dest['id'], 'profile':'walking', 'stops':[]}
        routes._cache.clear()

    def engine(self, points, profile):
        coords = [[p['longitude'], p['latitude']] for p in points]
        return {'geometry':{'type':'LineString','coordinates':coords},'duration_s':1000+max(0,len(points)-2)*120,
                'distance_m':3000,'boundaries':list(range(1,len(points))), 'maneuvers':[{'instruction':'Sigue el camino de prueba','distance_m':3000,'duration_s':1000}]}

    def test_migration_preserves_catalog_without_inventing_coordinates(self):
        # The parent test covers an unconfigured station; this fixture configures one.
        self.assertTrue(self.client.get('/api/quibar/places').json()['station']['configured'])

    def test_base_route_never_adds_suggested_stops(self):
        with patch('backend.routes.road_route', side_effect=self.engine):
            result=self.client.post('/api/quibar/routes', json=self.data)
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()['stops'],[])
            options=self.client.post('/api/quibar/routes/suggestions',json=self.data).json()['suggestions']
            self.assertEqual(len(options),1)
            self.assertEqual(options[0]['extra_duration_s'],120)
            result=self.client.post('/api/quibar/routes',json={**self.data,'stops':options[0]['stop_order']})
            self.assertEqual(result.json()['stops'][0]['id'],self.near['id'])
            self.assertEqual(len(result.json()['geometry']['coordinates']),3)

    def test_graph_detour_and_mode_limits_are_enforced(self):
        def costly(points,profile):
            result=self.engine(points,profile)
            if len(points)>2: result['duration_s']+=400
            return result
        with patch('backend.routes.road_route',side_effect=costly):
            self.assertEqual(self.client.post('/api/quibar/routes/suggestions',json=self.data).json()['suggestions'],[])
            options=self.client.post('/api/quibar/routes/suggestions',json={**self.data,'profile':'driving'}).json()['suggestions']
            self.assertEqual(len(options),1)

    def test_revocation_invalidates_route_and_speech(self):
        with patch('backend.routes.road_route',side_effect=self.engine):
            trip=self.client.post('/api/quibar/routes',json=self.data).json()
        self.client.put('/api/quibar/admin/interests/'+self.dest['id'],json={**self.dest,'status':'Suspendido'},headers=self.headers)
        self.assertEqual(self.client.post('/api/quibar/routes',json=self.data).status_code,404)
        self.assertEqual(self.client.post('/api/quibar/routes/speech',json={'narration_id':trip['narration_id']}).status_code,410)

    def test_no_route_and_unavailable_voice_have_explicit_errors(self):
        from fastapi import HTTPException
        with patch('backend.routes.road_route',side_effect=HTTPException(422,'No hay camino')):
            self.assertEqual(self.client.post('/api/quibar/routes',json=self.data).status_code,422)
        with patch('backend.routes.road_route',side_effect=self.engine):
            trip=self.client.post('/api/quibar/routes',json=self.data).json()
        with patch('backend.routes.httpx.Client') as transport:
            transport.return_value.__enter__.return_value.post.side_effect=httpx.ConnectError('Voz ausente')
            self.assertEqual(self.client.post('/api/quibar/routes/speech',json={'narration_id':trip['narration_id']}).status_code,503)
        self.assertEqual(self.client.post('/api/quibar/routes',json={**self.data,'stops':[self.data['destination']]}).status_code,422)

    def test_fallback_narration_and_origin_required(self):
        with patch('backend.routes.road_route',side_effect=self.engine),patch('backend.routes.httpx.Client') as transport:
            transport.return_value.__enter__.return_value.post.side_effect=httpx.ConnectError('Datacenter ausente')
            result=self.client.post('/api/quibar/routes/narration',json={**self.data,'suggestions':['interest:'+self.near['id']]})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()['mode'],'basico')
            self.assertIn(self.near['name'],result.json()['text'])
        self.client.put('/api/quibar/admin/station',json=dict(name='Tótem',latitude=-37.67,longitude=-72.02,source='Fixture prueba',verified=False),headers=self.headers)
        self.assertEqual(self.client.post('/api/quibar/routes',json=self.data).status_code,409)

    def test_valhalla_transport_decodes_roads_and_profiles(self):
        # Encoded polyline6 for two points, generated here rather than a fabricated engine response in production.
        def encode(points):
            out=''; previous=[0,0]
            for point in points:
                for i,number in enumerate(point):
                    value=round(number*1e6)-previous[i];previous[i]=round(number*1e6)
                    value=~(value<<1) if value<0 else value<<1
                    while value>=32:out+=chr((32|(value&31))+63);value>>=5
                    out+=chr(value+63)
            return out
        shape=encode([[-37.67,-72.02],[-37.88,-71.62]])
        payload={'trip':{'status':0,'summary':{'time':1234,'length':5.5},'legs':[{'shape':shape,'maneuvers':[{'instruction':'Sigue el camino','length':5.5,'time':1234}]}]}}
        response=httpx.Response(200,json=payload,request=httpx.Request('POST','http://routing/route'))
        with patch('backend.routes.httpx.Client') as client:
            client.return_value.__enter__.return_value.post.return_value=response
            result=routes.road_route([dict(latitude=-37.67,longitude=-72.02),dict(latitude=-37.88,longitude=-71.62)],'walking')
            self.assertEqual(result['distance_m'],5500)
            self.assertEqual(result['geometry']['coordinates'][1],[-71.62,-37.88])
            self.assertEqual(client.return_value.__enter__.return_value.post.call_args.kwargs['json']['costing'],'pedestrian')
            self.assertTrue(all(p['search_cutoff'] == 100 and p['radius'] == 50
                                for p in client.return_value.__enter__.return_value.post.call_args.kwargs['json']['locations']))

    def test_routing_failures_distinguish_missing_nearby_roads_and_service_errors(self):
        from fastapi import HTTPException
        points = [dict(latitude=-37.67, longitude=-72.02), dict(latitude=-37.88, longitude=-71.62)]
        cases = [(400, {'error_code': 171}, 422, '100 metros'),
                 (400, {'error_code': 442}, 422, 'camino transitable'),
                 (404, {}, 422, 'camino transitable'),
                 (503, {}, 503, 'rutas locales no están disponibles')]
        for status, payload, expected, message in cases:
            with self.subTest(status=status, payload=payload), patch('backend.routes.httpx.Client') as client:
                client.return_value.__enter__.return_value.post.return_value = httpx.Response(
                    status, json=payload, request=httpx.Request('POST', 'http://routing/route'))
                with self.assertRaises(HTTPException) as error:
                    routes.road_route(points, 'walking')
                self.assertEqual(error.exception.status_code, expected)
                self.assertIn(message, error.exception.detail)

    def test_editing_place_invalidates_previous_audio(self):
        with patch('backend.routes.road_route',side_effect=self.engine):
            trip=self.client.post('/api/quibar/routes',json=self.data).json()
        self.client.put('/api/quibar/admin/interests/'+self.dest['id'],json={**self.dest,'name':'Nombre sintético actualizado'},headers=self.headers).raise_for_status()
        self.assertEqual(self.client.post('/api/quibar/routes/speech',json={'narration_id':trip['narration_id']}).status_code,410)

    def demo_business(self):
        business = next(p for p in self.client.get('/api/quibar/admin/businesses').json() if p['id'] == 'bosque-sereno')
        business.update(sector='Huequecura', latitude=-37.775, longitude=-71.82,
                        location_verified=True, location_source='Fixture sintético', demo=True)
        self.client.put('/api/quibar/admin/businesses/bosque-sereno', json=business, headers=self.headers).raise_for_status()
        return 'business:bosque-sereno'

    def test_demo_destinations_and_stops_have_routes_and_labelled_narration(self):
        key = self.demo_business()
        for profile in ['walking', 'driving']:
            for data in [{**self.data, 'destination': key, 'profile': profile},
                         {**self.data, 'stops': [key], 'profile': profile}]:
                with self.subTest(data=data), patch('backend.routes.road_route', side_effect=self.engine), patch('backend.routes.httpx.Client') as transport:
                    transport.return_value.__enter__.return_value.post.side_effect = httpx.ConnectError('IA ausente')
                    response = self.client.post('/api/quibar/routes', json=data)
                    self.assertEqual(response.status_code, 200, response.text)
                    trip = response.json()
                    self.assertIn('Recorrido de demostración: incluye lugares ficticios.', trip['text'])
                    target = trip['stops'][0] if data['stops'] else trip['destination']
                    self.assertTrue(target['demo'])
                    self.assertEqual((target['latitude'], target['longitude']), (-37.775, -71.82))
                    narration = self.client.post('/api/quibar/routes/narration', json={**data, 'suggestions': []})
                    self.assertEqual(narration.status_code, 200, narration.text)
                    self.assertIn('Recorrido de demostración: incluye lugares ficticios.', narration.json()['text'])

    def test_demo_suggestions_are_labelled_and_never_automatically_added(self):
        key = self.demo_business()
        with patch('backend.routes.road_route', side_effect=self.engine):
            trip = self.client.post('/api/quibar/routes', json=self.data).json()
            self.assertEqual(trip['stops'], [])
            self.assertNotIn('Recorrido de demostración', trip['text'])
            response = self.client.post('/api/quibar/routes/suggestions', json=self.data)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(any(p['place']['key'] == key and p['place']['demo'] for p in response.json()['suggestions']))
            self.assertIn('Las sugerencias marcadas como ejemplo son lugares ficticios.', response.json()['text'])

    def test_model_narration_preserves_demo_notice(self):
        key = self.demo_business()
        with patch('backend.routes.road_route', side_effect=self.engine), patch('backend.routes.httpx.Client') as transport, patch('backend.app.valid_reply', return_value=True):
            transport.return_value.__enter__.return_value.post.return_value = httpx.Response(200,
                json={'message': {'content': '{"reply": "Puedes conocer Parada sintética."}'}},
                request=httpx.Request('POST', 'http://model/api/chat'))
            response = self.client.post('/api/quibar/routes/narration', json={
                **self.data, 'destination': key, 'suggestions': ['interest:' + self.near['id']]})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['mode'], 'ia_local')
            self.assertIn('Recorrido de demostración: incluye lugares ficticios.', response.json()['text'])

    def test_suggestions_progressively_prioritize_missing_categories(self):
        # Crea un destino de Alojamiento y varias paradas a lo largo del camino en distintas categorías.
        from .db import session
        from .models import Comercio, Comuna, Rubro
        from sqlalchemy import select
        with session() as db:
            comuna = db.scalar(select(Comuna).where(Comuna.nombre == 'Santa Bárbara'))
            rubros = {r.nombre: r.id for r in db.scalars(select(Rubro))}
            db.add_all([
                Comercio(
                    public_id='prog-aloj', nombre_fantasia='Cabaña Destino', id_rubro=rubros['Alojamiento'],
                    id_comuna=comuna.id, sector='Huequecura', direccion_texto='Ruta Q61', resumen='Alojamiento',
                    descripcion='Alojamiento', ofertas=['Cabañas'], horario_atencion='09:00-20:00',
                    keywords='alojamiento', visual='stay', estado_moderacion='Aprobado', demo=False,
                    latitud=-37.88, longitud=-71.62, location_source='Test', location_verified=True,
                ),
                Comercio(
                    public_id='prog-gastro-1', nombre_fantasia='Restaurante Uno', id_rubro=rubros['Gastronomía'],
                    id_comuna=comuna.id, sector='Huequecura', direccion_texto='Ruta Q61', resumen='Comida 1',
                    descripcion='Comida 1', ofertas=['Almuerzos'], horario_atencion='12:00-20:00',
                    keywords='comida', visual='food', estado_moderacion='Aprobado', demo=False,
                    latitud=-37.775, longitud=-71.820, location_source='Test', location_verified=True,
                ),
                Comercio(
                    public_id='prog-gastro-2', nombre_fantasia='Restaurante Dos', id_rubro=rubros['Gastronomía'],
                    id_comuna=comuna.id, sector='Huequecura', direccion_texto='Ruta Q61', resumen='Comida 2',
                    descripcion='Comida 2', ofertas=['Almuerzos'], horario_atencion='12:00-20:00',
                    keywords='comida', visual='food', estado_moderacion='Aprobado', demo=False,
                    latitud=-37.776, longitud=-71.819, location_source='Test', location_verified=True,
                ),
                Comercio(
                    public_id='prog-art', nombre_fantasia='Taller Artesanal', id_rubro=rubros['Artesanía'],
                    id_comuna=comuna.id, sector='Huequecura', direccion_texto='Ruta Q61', resumen='Artesanía',
                    descripcion='Artesanía', ofertas=['Artesanía'], horario_atencion='10:00-18:00',
                    keywords='artesania', visual='craft', estado_moderacion='Aprobado', demo=False,
                    latitud=-37.777, longitud=-71.818, location_source='Test', location_verified=True,
                ),
                Comercio(
                    public_id='prog-com', nombre_fantasia='Emporio Local', id_rubro=rubros['Comercio'],
                    id_comuna=comuna.id, sector='Huequecura', direccion_texto='Ruta Q61', resumen='Comercio',
                    descripcion='Comercio', ofertas=['Tienda'], horario_atencion='09:00-19:00',
                    keywords='comercio', visual='shop', estado_moderacion='Aprobado', demo=False,
                    latitud=-37.778, longitud=-71.817, location_source='Test', location_verified=True,
                ),
                Comercio(
                    public_id='prog-tur', nombre_fantasia='Paseo Aventura', id_rubro=rubros['Turismo'],
                    id_comuna=comuna.id, sector='Huequecura', direccion_texto='Ruta Q61', resumen='Turismo',
                    descripcion='Turismo', ofertas=['Turismo'], horario_atencion='09:00-18:00',
                    keywords='turismo', visual='outdoors', estado_moderacion='Aprobado', demo=False,
                    latitud=-37.779, longitud=-71.816, location_source='Test', location_verified=True,
                ),
            ])
            db.commit()

        with patch('backend.routes.road_route', side_effect=self.engine):
            # Con Alojamiento + Gastronomía ya en la ruta, debe priorizar las categorías faltantes (Artesanía, Comercio, Turismo/Cultura) y no otro Restaurante.
            resp = self.client.post('/api/quibar/routes/suggestions', json={
                'destination': 'business:prog-aloj',
                'profile': 'walking',
                'stops': ['business:prog-gastro-1'],
            })
            self.assertEqual(resp.status_code, 200, resp.text)
            cats = [item['place']['category'] for item in resp.json()['suggestions']]
            self.assertEqual(len(cats), 3)
            self.assertNotIn('Alojamiento', cats)
            self.assertNotIn('Gastronomía', cats)
            self.assertEqual(len(set(cats)), 3)
