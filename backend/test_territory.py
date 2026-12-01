"""Circuito geográfico, aprobación y ubicación del tótem con datos sintéticos."""
import io
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from .app import app
from .db import initialize, session
from .models import Comercio
from .security import create_user, _attempts


class TerritoryAcceptance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            'QUIBAR_DB_PATH': f'{self.tmp.name}/test.sqlite3',
            'QUIBAR_MEDIA_DIR': f'{self.tmp.name}/media',
            'QUIBAR_ADMIN_NETWORKS': '127.0.0.0/8',
        })
        self.env.start(); initialize(); _attempts.clear()
        create_user('admin@test.local', 'Admin', 'temporary-long-password')
        create_user('operator@test.local', 'Operator', 'temporary-long-password', 'Operador Territorial')
        self.client = TestClient(app, client=('127.0.0.1', 1))
        self.login()
        self.place = dict(name='Punto sintético de prueba', category='Mirador', commune='Alto Biobío', sector='Ralco',
                          description='Datos sintéticos exclusivos para pruebas', latitude=-37.88, longitude=-71.62,
                          access='Acceso sintético verificado en test', source='Fixture sintético', access_verified=True, status='Aprobado')

    def login(self, email='admin@test.local'):
        response = self.client.post('/api/quibar/admin/session', json={'email': email, 'password': 'temporary-long-password'})
        self.headers = {'x-csrf-token': response.json()['csrf']}

    def tearDown(self):
        self.client.close(); self.env.stop(); self.tmp.cleanup()

    def test_migration_preserves_catalog_without_inventing_coordinates(self):
        result = self.client.get('/api/quibar/places').json()
        self.assertFalse(any(p['located'] for p in result['places']))
        self.assertFalse(result['station']['configured'])
        self.assertEqual(len(self.client.get('/api/quibar/catalog').json()), 8)
        self.assertIn('Alto Biobío', self.client.get('/api/quibar/admin/lookups').json()['communes'])

    def test_interest_approval_suspension_and_csrf(self):
        self.assertEqual(self.client.post('/api/quibar/admin/interests', json=self.place).status_code, 403)
        result = self.client.post('/api/quibar/admin/interests', json=self.place, headers=self.headers)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(sum(p['kind']=='interest' for p in self.client.get('/api/quibar/places').json()['places']), 1)
        data = result.json(); data['status'] = 'Suspendido'
        self.client.put('/api/quibar/admin/interests/'+data['id'], json=data, headers=self.headers).raise_for_status()
        self.assertFalse(any(p['kind']=='interest' for p in self.client.get('/api/quibar/places').json()['places']))
        self.login('operator@test.local')
        self.assertEqual(self.client.post('/api/quibar/admin/interests', json=self.place, headers=self.headers).status_code, 403)
        pending = {**self.place, 'status': 'Pendiente'}
        self.assertEqual(self.client.post('/api/quibar/admin/interests', json=pending, headers=self.headers).status_code, 201)

    def test_station_and_business_require_verification(self):
        station = dict(name='Tótem sintético', latitude=-37.67, longitude=-72.02, source='Fixture sintético', verified=True)
        self.client.put('/api/quibar/admin/station', json=station, headers=self.headers).raise_for_status()
        self.assertTrue(self.client.get('/api/quibar/places').json()['station']['configured'])
        self.login('operator@test.local')
        self.assertEqual(self.client.put('/api/quibar/admin/station', json=station, headers=self.headers).status_code, 403)
        with session() as db:
            row = db.scalar(select(Comercio).where(Comercio.comuna.has(nombre='Santa Bárbara')))
            row.sector='Huequecura'; row.latitud=-37.74; row.longitud=-71.89; row.demo=False
            db.commit()
        place = next(p for p in self.client.get('/api/quibar/places').json()['places'] if p['sector']=='Huequecura')
        self.assertFalse(place['located']); self.assertIsNone(place['latitude'])
        with session() as db:
            row = db.scalar(select(Comercio).where(Comercio.sector=='Huequecura'))
            row.location_verified=True; row.location_source='Fixture sintético'; db.commit()
        self.assertTrue(next(p for p in self.client.get('/api/quibar/places').json()['places'] if p['sector']=='Huequecura')['located'])

    def test_unverified_access_and_outside_area_cannot_be_approved(self):
        for changes in [{'access_verified': False}, {'latitude': 20}, {'sector':'Santiago'}]:
            response = self.client.post('/api/quibar/admin/interests', json={**self.place, **changes}, headers=self.headers)
            self.assertEqual(response.status_code, 422, response.text)

    def test_quilaco_business_is_published_in_places(self):
        places = self.client.get('/api/quibar/places').json()['places']
        self.assertTrue(any(p['commune'] == 'Quilaco' for p in places))

    def test_interest_demo_flag_survives_admin_edits_and_is_public(self):
        response = self.client.post('/api/quibar/admin/interests', json={**self.place, 'demo': True}, headers=self.headers)
        self.assertEqual(response.status_code, 201, response.text)
        data = response.json()
        self.assertTrue(data['demo'])
        data['name'] = 'Atractivo ficticio editado'
        self.client.put('/api/quibar/admin/interests/' + data['id'], json=data, headers=self.headers).raise_for_status()
        public = next(p for p in self.client.get('/api/quibar/places').json()['places'] if p['id'] == data['id'])
        self.assertTrue(public['demo'])
        self.assertTrue(public['located'])

    def test_demo_business_uses_saved_coordinates_and_keeps_publication_filters(self):
        cases = [
            ({}, True, True),
            ({'location_verified': False}, True, False),
            ({'location_source': ''}, True, False),
            ({'latitud': None, 'longitud': None}, True, False),
            ({'latitud': 20}, True, False),
            ({'estado_moderacion': 'Pendiente'}, False, False),
            ({'estado_moderacion': 'Suspendido'}, False, False),
            ({'category_active': False}, False, False),
        ]
        for changes, visible, located in cases:
            with self.subTest(changes=changes):
                with session() as db:
                    row = db.scalar(select(Comercio).where(Comercio.public_id == 'bosque-sereno'))
                    values = dict(demo=True, estado_moderacion='Aprobado', sector='Santa Bárbara',
                                  latitud=-37.74, longitud=-71.89, location_verified=True,
                                  location_source='Punto sintético elegido para la prueba')
                    values.update({k: v for k, v in changes.items() if k != 'category_active'})
                    for key, value in values.items():
                        setattr(row, key, value)
                    row.rubro.activo = changes.get('category_active', True)
                    db.commit()
                place = next((p for p in self.client.get('/api/quibar/places').json()['places'] if p['id'] == 'bosque-sereno'), None)
                self.assertEqual(place is not None, visible)
                if place:
                    self.assertTrue(place['demo'])
                    self.assertEqual(place['located'], located)
                    self.assertEqual((place['latitude'], place['longitude']), (-37.74, -71.89) if located else (None, None))

    def test_business_logo_upload_moderation_and_delete(self):
        buf = io.BytesIO()
        Image.new('RGBA', (64, 64), (23, 109, 96, 255)).save(buf, format='PNG')
        buf.seek(0)
        with session() as db:
            row = db.scalar(select(Comercio).where(Comercio.public_id == 'fogones'))
            row.sector = 'Santa Bárbara'; row.latitud = -37.67; row.longitud = -72.02
            row.location_verified = True; row.location_source = 'Fixture sintético'
            db.commit()
        res = self.client.post('/api/quibar/admin/businesses/fogones/logo',
                               files={'file': ('logo.png', buf.getvalue(), 'image/png')},
                               headers=self.headers)
        self.assertEqual(res.status_code, 201, res.text)
        logo_url = res.json()['logo_url']
        self.assertTrue(logo_url.startswith('/media/logos/'))
        place = next(p for p in self.client.get('/api/quibar/places').json()['places'] if p['id'] == 'fogones')
        self.assertEqual(place['logo_url'], logo_url)
        img_res = self.client.get(logo_url)
        self.assertEqual(img_res.status_code, 200)
        self.assertEqual(img_res.headers['content-type'], 'image/webp')
        del_res = self.client.delete('/api/quibar/admin/businesses/fogones/logo', headers=self.headers)
        self.assertEqual(del_res.status_code, 200)
        self.assertIsNone(del_res.json()['logo_url'])
        self.assertEqual(self.client.get(logo_url).status_code, 404)
