-- =============================================================================
-- Quíbar · Base de Datos Analítica Relacional (3FN) para Big Data y ML
-- Motor: MariaDB / MySQL (InnoDB, utf8mb4)
-- Esquema: bd_quibar_analytics
-- =============================================================================

CREATE DATABASE IF NOT EXISTS `bd_quibar_analytics`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `bd_quibar_analytics`;

SET FOREIGN_KEY_CHECKS = 0;

DROP TABLE IF EXISTS `tb_ml_segmentacion_sesiones`;
DROP TABLE IF EXISTS `tb_parada_ruta`;
DROP TABLE IF EXISTS `tb_consulta_ruta`;
DROP TABLE IF EXISTS `tb_consulta_asistente`;
DROP TABLE IF EXISTS `tb_evento_interaccion`;
DROP TABLE IF EXISTS `tb_sesion_visitante`;
DROP TABLE IF EXISTS `tb_contexto_climatico`;
DROP TABLE IF EXISTS `tb_lugar`;
DROP TABLE IF EXISTS `tb_totem`;
DROP TABLE IF EXISTS `tb_categoria_lugar`;
DROP TABLE IF EXISTS `tb_sector`;
DROP TABLE IF EXISTS `tb_comuna`;

SET FOREIGN_KEY_CHECKS = 1;

-- -----------------------------------------------------------------------------
-- 1. Dimensión Comuna (3FN)
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_comuna` (
  `id_comuna` TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nombre_comuna` VARCHAR(60) NOT NULL,
  `provincia` VARCHAR(60) NOT NULL DEFAULT 'Biobío',
  `region` VARCHAR(80) NOT NULL DEFAULT 'Región del Biobío',
  PRIMARY KEY (`id_comuna`),
  UNIQUE KEY `uk_comuna_nombre` (`nombre_comuna`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 2. Dimensión Sector Territorial del Circuito (3FN)
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_sector` (
  `id_sector` TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_comuna` TINYINT UNSIGNED NOT NULL,
  `nombre_sector` VARCHAR(60) NOT NULL,
  `latitud_centro` DECIMAL(9,6) NOT NULL,
  `longitud_centro` DECIMAL(9,6) NOT NULL,
  `es_circuito_principal` TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id_sector`),
  UNIQUE KEY `uk_sector_nombre` (`nombre_sector`),
  KEY `idx_sector_comuna` (`id_comuna`),
  CONSTRAINT `fk_sector_comuna`
    FOREIGN KEY (`id_comuna`) REFERENCES `tb_comuna` (`id_comuna`)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 3. Dimensión Categoría / Rubro de Lugar (Comercio o Atractivo) (3FN)
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_categoria_lugar` (
  `id_categoria` SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nombre_categoria` VARCHAR(60) NOT NULL,
  `tipo_entidad` ENUM('COMERCIO','ATRACTIVO') NOT NULL,
  `icono` VARCHAR(40) NOT NULL DEFAULT 'shop',
  `activo` TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id_categoria`),
  UNIQUE KEY `uk_categoria_nombre` (`nombre_categoria`),
  KEY `idx_categoria_tipo` (`tipo_entidad`, `activo`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 4. Estación Única del Tótem Quíbar (Centro de Visitantes Angostura) (3FN)
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_totem` (
  `id_totem` SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_sector` TINYINT UNSIGNED NOT NULL,
  `codigo_totem` VARCHAR(40) NOT NULL,
  `nombre_totem` VARCHAR(150) NOT NULL,
  `ubicacion_referencia` VARCHAR(200) NOT NULL DEFAULT '',
  `latitud` DECIMAL(9,6) NOT NULL,
  `longitud` DECIMAL(9,6) NOT NULL,
  `timeout_inactividad_seg` SMALLINT UNSIGNED NOT NULL DEFAULT 60,
  `capacidad_rutas_concurrentes` TINYINT UNSIGNED NOT NULL DEFAULT 3,
  `verificado` TINYINT(1) NOT NULL DEFAULT 1,
  `activo` TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id_totem`),
  UNIQUE KEY `uk_totem_codigo` (`codigo_totem`),
  KEY `idx_totem_sector` (`id_sector`),
  CONSTRAINT `fk_totem_sector`
    FOREIGN KEY (`id_sector`) REFERENCES `tb_sector` (`id_sector`)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 5. Dimensión Lugar del Catálogo (Unifica Comercio y Punto de Interés) (3FN)
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_lugar` (
  `id_lugar` INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `public_key` VARCHAR(100) NOT NULL,
  `id_comuna` TINYINT UNSIGNED NOT NULL,
  `id_sector` TINYINT UNSIGNED NOT NULL,
  `id_categoria` SMALLINT UNSIGNED NOT NULL,
  `tipo_lugar` ENUM('COMERCIO','ATRACTIVO') NOT NULL,
  `nombre_lugar` VARCHAR(160) NOT NULL,
  `latitud` DECIMAL(9,6) DEFAULT NULL,
  `longitud` DECIMAL(9,6) DEFAULT NULL,
  `ubicacion_verificada` TINYINT(1) NOT NULL DEFAULT 0,
  `tiene_whatsapp` TINYINT(1) NOT NULL DEFAULT 0,
  `tiene_fotos` TINYINT(1) NOT NULL DEFAULT 0,
  `destacado` TINYINT(1) NOT NULL DEFAULT 0,
  `es_demo` TINYINT(1) NOT NULL DEFAULT 0,
  `estado_moderacion` ENUM('Pendiente','Aprobado','Suspendido') NOT NULL DEFAULT 'Aprobado',
  PRIMARY KEY (`id_lugar`),
  UNIQUE KEY `uk_lugar_public_key` (`public_key`),
  KEY `idx_lugar_sector_cat` (`id_sector`, `id_categoria`),
  KEY `idx_lugar_comuna` (`id_comuna`),
  KEY `idx_lugar_categoria` (`id_categoria`),
  KEY `idx_lugar_moderacion` (`estado_moderacion`, `ubicacion_verificada`),
  CONSTRAINT `fk_lugar_comuna`
    FOREIGN KEY (`id_comuna`) REFERENCES `tb_comuna` (`id_comuna`)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_lugar_sector`
    FOREIGN KEY (`id_sector`) REFERENCES `tb_sector` (`id_sector`)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_lugar_categoria`
    FOREIGN KEY (`id_categoria`) REFERENCES `tb_categoria_lugar` (`id_categoria`)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 6. Contexto Climático Horario por Sector (Esquema WMO Open-Meteo) (3FN)
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_contexto_climatico` (
  `id_clima` INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_sector` TINYINT UNSIGNED NOT NULL,
  `fecha_hora_hora` DATETIME NOT NULL,
  `condicion_wmo` ENUM('Despejado','Parcialmente nublado','Nublado','Niebla','Llovizna','Lluvia','Nieve','Tormenta') NOT NULL,
  `temperatura_c` DECIMAL(4,1) NOT NULL,
  `humedad_pct` TINYINT UNSIGNED NOT NULL,
  `es_favorable_exterior` TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id_clima`),
  UNIQUE KEY `uk_clima_sector_hora` (`id_sector`, `fecha_hora_hora`),
  KEY `idx_clima_condicion` (`condicion_wmo`, `es_favorable_exterior`),
  CONSTRAINT `fk_clima_sector`
    FOREIGN KEY (`id_sector`) REFERENCES `tb_sector` (`id_sector`)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 7. Sesión Anónima de Visitante en Tótem (Unidad Base de Usuario / ML)
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_sesion_visitante` (
  `id_sesion` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `uuid_sesion_hash` CHAR(32) NOT NULL,
  `id_totem` SMALLINT UNSIGNED NOT NULL,
  `id_clima` INT UNSIGNED DEFAULT NULL,
  `fecha_inicio` DATETIME NOT NULL,
  `fecha_fin` DATETIME NOT NULL,
  `duracion_total_seg` SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  `cantidad_interacciones` SMALLINT UNSIGNED NOT NULL DEFAULT 1,
  `uso_busqueda` TINYINT(1) NOT NULL DEFAULT 0,
  `uso_asistente_ia` TINYINT(1) NOT NULL DEFAULT 0,
  `calculo_ruta` TINYINT(1) NOT NULL DEFAULT 0,
  `confirmo_parada` TINYINT(1) NOT NULL DEFAULT 0,
  `reprodujo_voz` TINYINT(1) NOT NULL DEFAULT 0,
  `genero_qr` TINYINT(1) NOT NULL DEFAULT 0,
  `motivo_cierre` ENUM('RESET_MANUAL','TIMEOUT_60S','COMPLETADA_QR','ABANDONO_TEMPRANO') NOT NULL DEFAULT 'TIMEOUT_60S',
  PRIMARY KEY (`id_sesion`),
  UNIQUE KEY `uk_sesion_hash` (`uuid_sesion_hash`),
  KEY `idx_sesion_fecha_totem` (`fecha_inicio`, `id_totem`),
  KEY `idx_sesion_totem` (`id_totem`),
  KEY `idx_sesion_clima` (`id_clima`),
  KEY `idx_sesion_conversion` (`genero_qr`, `confirmo_parada`, `motivo_cierre`),
  CONSTRAINT `fk_sesion_totem`
    FOREIGN KEY (`id_totem`) REFERENCES `tb_totem` (`id_totem`)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_sesion_clima`
    FOREIGN KEY (`id_clima`) REFERENCES `tb_contexto_climatico` (`id_clima`)
    ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 8. Hechos Atómicos de Interacción UI / API en el Tótem Único (> 3.250.000 filas)
-- Nota 3FN: El tótem pertenece a la sesión (tb_sesion_visitante.id_totem), sin redundancia aquí.
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_evento_interaccion` (
  `id_evento` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_sesion` BIGINT UNSIGNED NOT NULL,
  `id_lugar` INT UNSIGNED DEFAULT NULL,
  `orden_en_sesion` SMALLINT UNSIGNED NOT NULL DEFAULT 1,
  `tipo_evento` ENUM(
    'INICIO_SESION',
    'FILTRO',
    'FILTRO_SECTOR',
    'FILTRO_TIPO',
    'BUSQUEDA_MAPA',
    'CLICK_FICHA',
    'CALCULO_RUTA',
    'SUGERENCIA_MOSTRADA',
    'PARADA_CONFIRMADA',
    'PARADA_REMOVIDA',
    'CHAT_QUIBAR',
    'AUDIO_REPRODUCIDO',
    'QR_MOSTRADO',
    'QR_WHATSAPP',
    'TIMEOUT_INACTIVIDAD',
    'RESET_MANUAL'
  ) NOT NULL,
  `panel_activo` ENUM('places','route','chat','map_hud') NOT NULL DEFAULT 'places',
  `latencia_ms` INT UNSIGNED DEFAULT NULL,
  `exito_operacion` TINYINT(1) NOT NULL DEFAULT 1,
  `fecha_hora` DATETIME NOT NULL,
  PRIMARY KEY (`id_evento`),
  KEY `idx_evento_sesion_orden` (`id_sesion`, `orden_en_sesion`),
  KEY `idx_evento_fecha_tipo` (`fecha_hora`, `tipo_evento`),
  KEY `idx_evento_lugar_tipo` (`id_lugar`, `tipo_evento`),
  CONSTRAINT `fk_evento_sesion`
    FOREIGN KEY (`id_sesion`) REFERENCES `tb_sesion_visitante` (`id_sesion`)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT `fk_evento_lugar`
    FOREIGN KEY (`id_lugar`) REFERENCES `tb_lugar` (`id_lugar`)
    ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 9. Consultas de Ruta Vial Valhalla y Síntesis de Voz Piper TTS
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_consulta_ruta` (
  `id_consulta_ruta` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_sesion` BIGINT UNSIGNED NOT NULL,
  `id_lugar_destino` INT UNSIGNED NOT NULL,
  `perfil_transporte` ENUM('walking','driving') NOT NULL DEFAULT 'walking',
  `distancia_metros` INT UNSIGNED NOT NULL DEFAULT 0,
  `duracion_estimada_seg` INT UNSIGNED NOT NULL DEFAULT 0,
  `paradas_sugeridas` TINYINT UNSIGNED NOT NULL DEFAULT 0,
  `paradas_confirmadas` TINYINT UNSIGNED NOT NULL DEFAULT 0,
  `desvio_extra_seg` SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  `latencia_valhalla_ms` INT UNSIGNED NOT NULL DEFAULT 0,
  `modo_narracion` ENUM('ia_local','basico','sin_narracion') NOT NULL DEFAULT 'basico',
  `reprodujo_audio_piper` TINYINT(1) NOT NULL DEFAULT 0,
  `latencia_piper_ms` INT UNSIGNED DEFAULT NULL,
  `genero_qr_ruta` TINYINT(1) NOT NULL DEFAULT 0,
  `estado_calculo` ENUM('OK','SIN_CAMINO_171','TIMEOUT_VALHALLA') NOT NULL DEFAULT 'OK',
  `fecha_hora` DATETIME NOT NULL,
  PRIMARY KEY (`id_consulta_ruta`),
  KEY `idx_ruta_sesion` (`id_sesion`),
  KEY `idx_ruta_destino_perfil` (`id_lugar_destino`, `perfil_transporte`),
  KEY `idx_ruta_estado_fecha` (`estado_calculo`, `fecha_hora`),
  CONSTRAINT `fk_ruta_sesion`
    FOREIGN KEY (`id_sesion`) REFERENCES `tb_sesion_visitante` (`id_sesion`)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT `fk_ruta_destino`
    FOREIGN KEY (`id_lugar_destino`) REFERENCES `tb_lugar` (`id_lugar`)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 10. Paradas Intermedias Sugeridas / Confirmadas por Ruta (Puente N:M)
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_parada_ruta` (
  `id_parada_ruta` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_consulta_ruta` BIGINT UNSIGNED NOT NULL,
  `id_lugar_parada` INT UNSIGNED NOT NULL,
  `orden_sugerencia` TINYINT UNSIGNED NOT NULL DEFAULT 1,
  `desvio_segundos` SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  `fue_confirmada` TINYINT(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (`id_parada_ruta`),
  UNIQUE KEY `uk_ruta_lugar_parada` (`id_consulta_ruta`, `id_lugar_parada`),
  KEY `idx_parada_lugar_confirmada` (`id_lugar_parada`, `fue_confirmada`),
  CONSTRAINT `fk_parada_consulta_ruta`
    FOREIGN KEY (`id_consulta_ruta`) REFERENCES `tb_consulta_ruta` (`id_consulta_ruta`)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT `fk_parada_lugar`
    FOREIGN KEY (`id_lugar_parada`) REFERENCES `tb_lugar` (`id_lugar`)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 11. Consultas al Asistente Conversacional Quíbar (FTS5 + Ollama)
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_consulta_asistente` (
  `id_consulta_ia` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_sesion` BIGINT UNSIGNED NOT NULL,
  `id_categoria_detectada` SMALLINT UNSIGNED DEFAULT NULL,
  `id_sector_consulta` TINYINT UNSIGNED DEFAULT NULL,
  `ambito` ENUM('circuit','legacy') NOT NULL DEFAULT 'circuit',
  `modo_ollama` ENUM('docker','native','remote') NOT NULL DEFAULT 'remote',
  `intencion_detectada` ENUM('recommend','hours','location','offerings','greeting') NOT NULL DEFAULT 'recommend',
  `largo_consulta_chars` SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  `candidatos_fts5` TINYINT UNSIGNED NOT NULL DEFAULT 0,
  `modo_respuesta` ENUM('ia_local','basico') NOT NULL DEFAULT 'basico',
  `causa_fallback` ENUM('NINGUNA','TIMEOUT_MODELO','SIN_COINCIDENCIAS','VALIDACION_RECHAZADA','ERROR_CONEXION') NOT NULL DEFAULT 'NINGUNA',
  `latencia_total_ms` INT UNSIGNED NOT NULL DEFAULT 0,
  `selecciono_ficha_sugerida` TINYINT(1) NOT NULL DEFAULT 0,
  `fecha_hora` DATETIME NOT NULL,
  PRIMARY KEY (`id_consulta_ia`),
  KEY `idx_ia_sesion` (`id_sesion`),
  KEY `idx_ia_modo_fallback` (`modo_ollama`, `modo_respuesta`, `causa_fallback`),
  KEY `idx_ia_categoria_sector` (`id_categoria_detectada`, `id_sector_consulta`),
  KEY `idx_ia_fecha` (`fecha_hora`),
  CONSTRAINT `fk_ia_sesion`
    FOREIGN KEY (`id_sesion`) REFERENCES `tb_sesion_visitante` (`id_sesion`)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT `fk_ia_categoria`
    FOREIGN KEY (`id_categoria_detectada`) REFERENCES `tb_categoria_lugar` (`id_categoria`)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT `fk_ia_sector`
    FOREIGN KEY (`id_sector_consulta`) REFERENCES `tb_sector` (`id_sector`)
    ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 12. Tabla Destino para Persistencia de Modelos PySpark MLlib (Fase 4)
-- -----------------------------------------------------------------------------
CREATE TABLE `tb_ml_segmentacion_sesiones` (
  `id_sesion` BIGINT UNSIGNED NOT NULL,
  `cluster_id` TINYINT UNSIGNED NOT NULL,
  `nombre_arquetipo` VARCHAR(60) NOT NULL,
  `probabilidad_conversion_qr` DECIMAL(6,4) DEFAULT NULL,
  `riesgo_abandono` DECIMAL(6,4) DEFAULT NULL,
  `fecha_modelo` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_sesion`),
  KEY `idx_ml_cluster` (`cluster_id`, `nombre_arquetipo`),
  CONSTRAINT `fk_ml_sesion`
    FOREIGN KEY (`id_sesion`) REFERENCES `tb_sesion_visitante` (`id_sesion`)
    ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
