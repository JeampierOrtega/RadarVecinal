-- =====================================================================
-- Radar Vecinal · Esquema PostgreSQL v2 (sin ORM)
-- Cambios respecto a la v1:
--   · Tabla roles (el rol deja de ser un texto dentro de usuarios).
--   · Menos relaciones redundantes: el barrio de una iniciativa y de una alerta
--     se obtiene desde su autor; la institución de una acción, desde la autoridad.
--   · Una acción que responde a un reporte queda ligada también a su barrio
--     (clave foránea compuesta), así no pueden contradecirse.
-- =====================================================================

DROP VIEW IF EXISTS v_conteo_tablas, v_resumen_barrios, v_alertas_activas, v_iniciativas, v_acciones, v_reportes, v_usuarios;

DROP TABLE IF EXISTS alertas                  CASCADE;
DROP TABLE IF EXISTS iniciativa_participantes CASCADE;
DROP TABLE IF EXISTS iniciativas              CASCADE;
DROP TABLE IF EXISTS noticias_leidas          CASCADE;
DROP TABLE IF EXISTS acciones                 CASCADE;
DROP TABLE IF EXISTS denuncias_reporte        CASCADE;
DROP TABLE IF EXISTS votos_reporte            CASCADE;
DROP TABLE IF EXISTS reportes                 CASCADE;
DROP TABLE IF EXISTS usuarios                 CASCADE;
DROP TABLE IF EXISTS codigos_barrio           CASCADE;
DROP TABLE IF EXISTS barrios                  CASCADE;
DROP TABLE IF EXISTS roles                    CASCADE;

-- ---------- SECUENCIAS DE IDs ----------
CREATE SEQUENCE IF NOT EXISTS seq_usuarios_vecinos;
CREATE SEQUENCE IF NOT EXISTS seq_usuarios_municipalidad;
CREATE SEQUENCE IF NOT EXISTS seq_reportes;
CREATE SEQUENCE IF NOT EXISTS seq_acciones;
CREATE SEQUENCE IF NOT EXISTS seq_iniciativas;
CREATE SEQUENCE IF NOT EXISTS seq_alertas;

-- ---------- ROLES ----------
CREATE TABLE roles (
    id      SMALLINT PRIMARY KEY,
    nombre  TEXT NOT NULL UNIQUE
);
INSERT INTO roles (id, nombre) VALUES (1, 'vecino'), (2, 'municipalidad');

-- ---------- BARRIOS ----------
CREATE TABLE barrios (
    id        TEXT PRIMARY KEY,
    nombre    TEXT  NOT NULL UNIQUE,
    poligono  JSONB NOT NULL
        CHECK (jsonb_typeof(poligono) = 'array')
);

-- ---------- CÓDIGOS DE ACCESO POR BARRIO ----------
CREATE TABLE codigos_barrio (
    id                TEXT PRIMARY KEY,
    id_barrio         TEXT NOT NULL REFERENCES barrios(id) ON UPDATE CASCADE ON DELETE CASCADE,
    codigo            TEXT NOT NULL UNIQUE,
    activo            BOOLEAN NOT NULL DEFAULT TRUE,
    fecha_expiracion  TIMESTAMPTZ
);
CREATE INDEX idx_codigos_barrio_barrio ON codigos_barrio(id_barrio);

-- ---------- USUARIOS ----------
CREATE TABLE usuarios (
    id               TEXT PRIMARY KEY,
    nombre           VARCHAR(100) NOT NULL CHECK (char_length(nombre) >= 3),
    dni              CHAR(8)      NOT NULL UNIQUE
        CHECK (dni ~ '^[0-9]{8}$'),
    correo           TEXT         NOT NULL UNIQUE
        CHECK (correo ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    clave_hash       TEXT         NOT NULL,
    id_rol           SMALLINT     NOT NULL REFERENCES roles(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    id_barrio        TEXT REFERENCES barrios(id) ON UPDATE CASCADE ON DELETE SET NULL,
    estado           TEXT         NOT NULL DEFAULT 'Pendiente'
        CHECK (estado IN ('Pendiente', 'Verificado', 'Rechazado', 'Suspendido', 'Baneado')),
    strikes          SMALLINT     NOT NULL DEFAULT 0 CHECK (strikes >= 0),
    suspendido_hasta TIMESTAMPTZ,
    motivo_sancion   TEXT,
    fecha_registro   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    institucion      TEXT
);
CREATE INDEX idx_usuarios_rol    ON usuarios(id_rol);
CREATE INDEX idx_usuarios_barrio ON usuarios(id_barrio);
CREATE INDEX idx_usuarios_estado ON usuarios(estado);

-- ---------- REPORTES ----------
-- id_barrio es el barrio donde OCURRE el incidente (se calcula con las coordenadas);
-- no es el barrio donde vive el autor.
CREATE TABLE reportes (
    id           TEXT PRIMARY KEY,
    id_usuario   TEXT NOT NULL REFERENCES usuarios(id) ON UPDATE CASCADE ON DELETE CASCADE,
    id_barrio    TEXT NOT NULL REFERENCES barrios(id)  ON UPDATE CASCADE,
    lat          DOUBLE PRECISION NOT NULL CHECK (lat BETWEEN -90  AND 90),
    lng          DOUBLE PRECISION NOT NULL CHECK (lng BETWEEN -180 AND 180),
    tipo         TEXT NOT NULL CHECK (tipo IN (
                    'asalto_robo', 'pandillaje', 'alcohol_drogas',
                    'falta_alumbrado', 'actividad_sospechosa', 'otro')),
    gravedad     SMALLINT NOT NULL CHECK (gravedad >= 0),
    descripcion  VARCHAR(280) NOT NULL CHECK (char_length(btrim(descripcion)) >= 1),
    fecha        TIMESTAMPTZ NOT NULL DEFAULT now(),
    estado       TEXT NOT NULL DEFAULT 'activo'
        CHECK (estado IN ('activo', 'confirmado', 'falso', 'archivado')),
    CONSTRAINT uq_reportes_id_barrio UNIQUE (id, id_barrio)
);
CREATE INDEX idx_reportes_barrio  ON reportes(id_barrio);
CREATE INDEX idx_reportes_usuario ON reportes(id_usuario);
CREATE INDEX idx_reportes_estado  ON reportes(estado);
CREATE INDEX idx_reportes_fecha   ON reportes(fecha DESC);

-- Votos de vecinos sobre un reporte (1 voto por vecino y reporte)
CREATE TABLE votos_reporte (
    id_reporte  TEXT NOT NULL REFERENCES reportes(id) ON DELETE CASCADE,
    id_usuario  TEXT NOT NULL REFERENCES usuarios(id) ON UPDATE CASCADE ON DELETE CASCADE,
    voto        TEXT NOT NULL CHECK (voto IN ('confirmo', 'incorrecto')),
    fecha       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id_reporte, id_usuario)
);

-- Denuncias para revisión (1 por vecino y reporte)
CREATE TABLE denuncias_reporte (
    id_reporte  TEXT NOT NULL REFERENCES reportes(id) ON DELETE CASCADE,
    id_usuario  TEXT NOT NULL REFERENCES usuarios(id) ON UPDATE CASCADE ON DELETE CASCADE,
    fecha       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id_reporte, id_usuario)
);

-- ---------- ACCIONES MUNICIPALES ----------
-- La institución se obtiene del usuario autoridad (usuarios.institucion).
-- Si la acción responde a un reporte, el barrio de la acción debe ser el del reporte
-- (clave compuesta). Si el reporte se elimina, la acción se conserva sin reporte.
CREATE TABLE acciones (
    id                        TEXT PRIMARY KEY,
    id_barrio                 TEXT NOT NULL REFERENCES barrios(id)  ON UPDATE CASCADE,
    id_autoridad              TEXT NOT NULL REFERENCES usuarios(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    tipo                      TEXT NOT NULL CHECK (tipo IN (
                                 'Patrullaje de serenazgo', 'Operativo con la policía',
                                 'Alumbrado', 'Campaña de prevención', 'Otro')),
    titulo                    VARCHAR(100) NOT NULL CHECK (char_length(btrim(titulo)) >= 1),
    descripcion               VARCHAR(400) NOT NULL CHECK (char_length(btrim(descripcion)) >= 1),
    fecha                     TIMESTAMPTZ  NOT NULL,
    estado                    TEXT NOT NULL CHECK (estado IN ('Planificada', 'En ejecución', 'Completada')),
    fotos                     TEXT[] NOT NULL DEFAULT '{}'
        CHECK (cardinality(fotos) <= 4),
    id_reporte                TEXT,
    fecha_registro            TIMESTAMPTZ NOT NULL DEFAULT now(),
    temperatura_al_completar  DOUBLE PRECISION,
    CONSTRAINT fk_acciones_reporte FOREIGN KEY (id_reporte, id_barrio)
        REFERENCES reportes (id, id_barrio)
        ON UPDATE CASCADE ON DELETE SET NULL (id_reporte)
);
CREATE INDEX idx_acciones_barrio  ON acciones(id_barrio);
CREATE INDEX idx_acciones_reporte ON acciones(id_reporte);
CREATE INDEX idx_acciones_estado  ON acciones(estado);

-- Noticias (acciones) ya leídas por cada vecino
CREATE TABLE noticias_leidas (
    id_usuario  TEXT NOT NULL REFERENCES usuarios(id) ON UPDATE CASCADE ON DELETE CASCADE,
    id_accion   TEXT NOT NULL REFERENCES acciones(id) ON DELETE CASCADE,
    fecha       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id_usuario, id_accion)
);

-- ---------- INICIATIVAS VECINALES ----------
-- El barrio de una iniciativa es el barrio de su creador (usuarios.id_barrio).
CREATE TABLE iniciativas (
    id                      TEXT PRIMARY KEY,
    id_creador              TEXT NOT NULL REFERENCES usuarios(id) ON UPDATE CASCADE ON DELETE CASCADE,
    titulo                  VARCHAR(100) NOT NULL CHECK (char_length(btrim(titulo)) >= 1),
    descripcion             VARCHAR(400) NOT NULL CHECK (char_length(btrim(descripcion)) >= 1),
    meta                    VARCHAR(200) NOT NULL CHECK (char_length(btrim(meta)) >= 1),
    estado                  TEXT NOT NULL CHECK (estado IN ('Propuesta', 'En curso', 'Cumplida', 'Cancelada')),
    temperatura_al_cumplir  DOUBLE PRECISION,
    fecha_creacion          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_iniciativas_creador ON iniciativas(id_creador);

-- Vecinos que se "sumaron". El campo participantes de la API = COUNT(*) de esta tabla.
CREATE TABLE iniciativa_participantes (
    id_iniciativa  TEXT NOT NULL REFERENCES iniciativas(id) ON DELETE CASCADE,
    id_usuario     TEXT NOT NULL REFERENCES usuarios(id)    ON UPDATE CASCADE ON DELETE CASCADE,
    fecha          TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id_iniciativa, id_usuario)
);

-- ---------- ALERTAS DE BARRIO (dura 30 min; la activa es la que aún no expiró) ----------
-- El barrio de la alerta es el barrio de quien la activó (usuarios.id_barrio).
-- Cada activación es una fila, así queda historial. La regla "una alerta activa por
-- barrio" la garantiza el servicio dentro de una transacción.
CREATE TABLE alertas (
    id          TEXT PRIMARY KEY,
    id_usuario  TEXT NOT NULL REFERENCES usuarios(id) ON UPDATE CASCADE ON DELETE CASCADE,
    inicio      TIMESTAMPTZ NOT NULL,
    expira      TIMESTAMPTZ NOT NULL,
    CHECK (expira > inicio)
);
CREATE INDEX idx_alertas_usuario ON alertas(id_usuario, inicio DESC);
CREATE INDEX idx_alertas_expira  ON alertas(expira);