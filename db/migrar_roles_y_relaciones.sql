-- =====================================================================
-- Radar Vecinal · Migración v1 -> v2 (roles + menos relaciones redundantes)
-- Ejecutar en DBeaver con Alt+X, con el backend DETENIDO. Se puede repetir.
-- Antes: respaldo de la base (pg_dump) y, si quieres, las consultas de diagnóstico.
-- =====================================================================
--
-- DIAGNÓSTICO (opcional, ejecútalas ANTES; no modifican nada):
--   -- Iniciativas cuyo barrio no es el de su creador (cambiarán de barrio o de creador):
--   SELECT i.id, i.id_barrio AS barrio_iniciativa, u.id_barrio AS barrio_creador
--     FROM iniciativas i JOIN usuarios u ON u.id = i.id_creador WHERE i.id_barrio IS DISTINCT FROM u.id_barrio;
--   -- Alertas sin autor o con barrio distinto al del autor (se eliminarán; duran solo 30 min):
--   SELECT a.id FROM alertas a LEFT JOIN usuarios u ON u.id = a.id_usuario
--    WHERE u.id IS NULL OR u.id_barrio IS DISTINCT FROM a.id_barrio;
--   -- Acciones ligadas a un reporte de otro barrio (se corrige el barrio de la acción):
--   SELECT a.id FROM acciones a JOIN reportes r ON r.id = a.id_reporte WHERE r.id_barrio <> a.id_barrio;

BEGIN;

-- 1) Las vistas dependen de columnas que cambian: se recrean al final con Vistas.sql
DROP VIEW IF EXISTS v_conteo_tablas, v_resumen_barrios, v_alertas_activas, v_iniciativas, v_acciones, v_reportes, v_usuarios;

-- 2) Tabla roles y usuarios.id_rol
CREATE TABLE IF NOT EXISTS roles (
    id      SMALLINT PRIMARY KEY,
    nombre  TEXT NOT NULL UNIQUE
);
INSERT INTO roles (id, nombre) VALUES (1, 'vecino'), (2, 'municipalidad') ON CONFLICT (id) DO NOTHING;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns
              WHERE table_schema = 'public' AND table_name = 'usuarios' AND column_name = 'rol') THEN
    ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS id_rol SMALLINT;
    UPDATE usuarios u SET id_rol = r.id FROM roles r WHERE r.nombre = u.rol;
    ALTER TABLE usuarios ALTER COLUMN id_rol SET NOT NULL;
    ALTER TABLE usuarios ADD CONSTRAINT fk_usuarios_rol
        FOREIGN KEY (id_rol) REFERENCES roles(id) ON UPDATE CASCADE ON DELETE RESTRICT;
    CREATE INDEX IF NOT EXISTS idx_usuarios_rol ON usuarios(id_rol);
    ALTER TABLE usuarios DROP COLUMN rol;
  END IF;
END $$;

-- 3) Reportes: clave única (id, id_barrio) para poder ligar acciones a reporte Y barrio
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_reportes_id_barrio') THEN
    ALTER TABLE reportes ADD CONSTRAINT uq_reportes_id_barrio UNIQUE (id, id_barrio);
  END IF;
END $$;

-- 4) Acciones: barrio coherente con el reporte y sin la columna institucion (sale del autor)
UPDATE acciones a SET id_barrio = r.id_barrio
  FROM reportes r WHERE r.id = a.id_reporte AND a.id_barrio <> r.id_barrio;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_acciones_reporte') THEN
    ALTER TABLE acciones DROP CONSTRAINT IF EXISTS acciones_id_reporte_fkey;
    ALTER TABLE acciones ADD CONSTRAINT fk_acciones_reporte
        FOREIGN KEY (id_reporte, id_barrio) REFERENCES reportes (id, id_barrio)
        ON UPDATE CASCADE ON DELETE SET NULL (id_reporte);
  END IF;
END $$;
ALTER TABLE acciones DROP COLUMN IF EXISTS institucion;

-- 5) Iniciativas: el barrio es el de su creador
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns
              WHERE table_schema = 'public' AND table_name = 'iniciativas' AND column_name = 'id_barrio') THEN
    -- Datos de demostración: si el creador vive en otro barrio, se asigna un vecino de ese barrio
    UPDATE iniciativas i
       SET id_creador = (SELECT u.id FROM usuarios u
                          WHERE u.id_barrio = i.id_barrio AND u.id_rol = 1
                          ORDER BY length(u.id), u.id LIMIT 1)
     WHERE EXISTS (SELECT 1 FROM usuarios c WHERE c.id = i.id_creador AND c.id_barrio IS DISTINCT FROM i.id_barrio)
       AND EXISTS (SELECT 1 FROM usuarios u WHERE u.id_barrio = i.id_barrio AND u.id_rol = 1);
    ALTER TABLE iniciativas DROP COLUMN id_barrio;
  END IF;
END $$;

-- 6) Alertas: el barrio es el de su autor; cada activación es una fila (historial)
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns
              WHERE table_schema = 'public' AND table_name = 'alertas' AND column_name = 'id_barrio') THEN
    DELETE FROM alertas a
     WHERE a.id_usuario IS NULL
        OR NOT EXISTS (SELECT 1 FROM usuarios u WHERE u.id = a.id_usuario AND u.id_barrio = a.id_barrio);
    ALTER TABLE alertas DROP COLUMN id_barrio;      -- elimina también su FK y su UNIQUE
    ALTER TABLE alertas ALTER COLUMN id_usuario SET NOT NULL;
    ALTER TABLE alertas DROP CONSTRAINT IF EXISTS alertas_id_usuario_fkey;
    ALTER TABLE alertas ADD CONSTRAINT alertas_id_usuario_fkey
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id) ON UPDATE CASCADE ON DELETE CASCADE;
    CREATE INDEX IF NOT EXISTS idx_alertas_usuario ON alertas(id_usuario, inicio DESC);
    CREATE INDEX IF NOT EXISTS idx_alertas_expira  ON alertas(expira);
  END IF;
END $$;

-- 7) Índices redundantes (el UNIQUE ya crea el suyo)
DROP INDEX IF EXISTS idx_usuarios_dni;
DROP INDEX IF EXISTS idx_codigos_barrio_codigo;

COMMIT;

-- Después: ejecutar Vistas.sql (versión v2) para recrear las vistas.