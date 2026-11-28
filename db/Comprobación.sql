WITH v AS (
  SELECT b.id AS id_barrio, (e.ord - 1)::int AS i,
         (e.val->>0)::float8 AS lat, (e.val->>1)::float8 AS lng,
         jsonb_array_length(b.poligono) AS n
  FROM barrios b, jsonb_array_elements(b.poligono) WITH ORDINALITY AS e(val, ord)
),
aristas AS (
  SELECT a.id_barrio, a.lat AS y1, a.lng AS x1, c.lat AS y2, c.lng AS x2
  FROM v a JOIN v c ON c.id_barrio = a.id_barrio AND c.i = (a.i + 1) % a.n
),
cruces AS (
  SELECT r.id, count(*) FILTER (
           WHERE (e.y1 > r.lat) <> (e.y2 > r.lat)
             AND r.lng < (e.x2 - e.x1) * (r.lat - e.y1) / NULLIF(e.y2 - e.y1, 0) + e.x1
         ) AS c
  FROM reportes r JOIN aristas e ON e.id_barrio = r.id_barrio
  GROUP BY r.id
),
estructura AS (
  SELECT concat_ws('; ',
    CASE WHEN EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='usuarios' AND column_name='rol') THEN 'sobra usuarios.rol' END,
    CASE WHEN NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='usuarios' AND column_name='id_rol') THEN 'falta usuarios.id_rol' END,
    CASE WHEN EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='iniciativas' AND column_name='id_barrio') THEN 'sobra iniciativas.id_barrio' END,
    CASE WHEN EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='alertas' AND column_name='id_barrio') THEN 'sobra alertas.id_barrio' END,
    CASE WHEN EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='acciones' AND column_name='institucion') THEN 'sobra acciones.institucion' END,
    CASE WHEN NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='fk_acciones_reporte') THEN 'falta fk_acciones_reporte' END,
    CASE WHEN NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='uq_reportes_id_barrio') THEN 'falta uq_reportes_id_barrio' END
  ) AS problemas
)
SELECT 1 AS n, 'Roles (esperado: vecino, municipalidad)' AS chequeo,
       coalesce((SELECT string_agg(nombre, ', ' ORDER BY id) FROM roles), 'vacía') AS valor
UNION ALL SELECT 2, 'Barrios (esperado 9)', (SELECT count(*)::text FROM barrios)
UNION ALL SELECT 3, 'Códigos de barrio (esperado 9)',
       CASE WHEN to_regclass('public.codigos_barrio') IS NULL THEN 'NO EXISTE' ELSE (SELECT count(*)::text FROM codigos_barrio) END
UNION ALL SELECT 4, 'Usuarios por rol',
       coalesce((SELECT string_agg(r.nombre || ': ' || t.c, ', ' ORDER BY r.id)
                 FROM roles r JOIN (SELECT id_rol, count(*) AS c FROM usuarios GROUP BY id_rol) t ON t.id_rol = r.id), 'sin usuarios')
UNION ALL SELECT 5, 'Vecinos sin barrio (esperado 0)',
       (SELECT count(*)::text FROM usuarios u JOIN roles r ON r.id = u.id_rol WHERE r.nombre = 'vecino' AND u.id_barrio IS NULL)
UNION ALL SELECT 6, 'Estructura v2 (esperado: correcta)',
       coalesce(nullif((SELECT problemas FROM estructura), ''), 'correcta')
UNION ALL SELECT 7, 'Reportes / votos / denuncias',
       (SELECT count(*) FROM reportes) || ' / ' || (SELECT count(*) FROM votos_reporte) || ' / ' || (SELECT count(*) FROM denuncias_reporte)
UNION ALL SELECT 8, 'Reportes FUERA de su barrio (esperado 0)',
       (SELECT count(*) FILTER (WHERE c % 2 = 0)::text FROM cruces)
UNION ALL SELECT 9, 'Acciones / iniciativas / alertas activas',
       (SELECT count(*) FROM acciones) || ' / ' || (SELECT count(*) FROM iniciativas) || ' / ' || (SELECT count(*) FROM alertas WHERE expira > now())
UNION ALL SELECT 10, 'Iniciativas cuyo creador no tiene barrio (esperado 0)',
       (SELECT count(*)::text FROM iniciativas i JOIN usuarios u ON u.id = i.id_creador WHERE u.id_barrio IS NULL)
UNION ALL SELECT 11, 'Secuencias de IDs (esperado 6)',
       (SELECT count(*)::text FROM pg_class WHERE relkind = 'S' AND relnamespace = 'public'::regnamespace AND relname LIKE 'seq\_%')
UNION ALL SELECT 12, 'Vistas (esperado 7)',
       (SELECT count(*)::text FROM information_schema.views WHERE table_schema = 'public')
UNION ALL SELECT 13, 'Claves con Argon2 / total',
       (SELECT count(*) FILTER (WHERE clave_hash LIKE '$argon2%') || ' / ' || count(*) FROM usuarios)
UNION ALL SELECT 14, 'Versión de PostgreSQL', (SELECT split_part(version(), ' on ', 1))
ORDER BY 1;