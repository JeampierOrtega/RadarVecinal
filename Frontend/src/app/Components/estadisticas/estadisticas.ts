import { Component, computed, input } from '@angular/core';

import { ETIQUETA_TIPO } from '../../Interfaces/constantes';
import { ReportePublico, TipoIncidente } from '../../Interfaces/reporte.interface';
import { PuntoCaliente, ZonaResumen } from '../../Interfaces/zona.interface';

const PALETA_BARRAS = [
  '#0f3d64', // azul marino
  '#10b981', // verde
  '#06b6d4', // celeste / turquesa
  '#f59e0b', // amarillo
  '#f97316', // naranja
  '#2563eb', // azul
  '#6366f1', // índigo
  '#14b8a6', // teal
  '#84cc16', // lima
  '#ec4899', // rosa
];

interface Barra {
  nombre: string;
  valor: number;
  porcentaje: number;
  color: string;
}

interface SegmentoMes {
  nombre: string;
  etiqueta: string;
  valor: number;
  porcentaje: number;
  color: string;
  inicio: number;
  fin: number;
}

/** Estadísticas simples con barras y gráficos nativos (sin librerías externas). */
@Component({
  selector: 'app-estadisticas',
  templateUrl: './estadisticas.html',
})
export class Estadisticas {
  readonly reportes = input.required<ReportePublico[]>();
  readonly zonas = input.required<ZonaResumen[]>();
  readonly puntos = input.required<PuntoCaliente[]>();

  protected readonly porBarrio = computed(() =>
    this.barras(
      this.zonas()
        .map((z) => ({ nombre: z.nombre, valor: z.cantidad }))
        .sort((a, b) => b.valor - a.valor),
    ),
  );

  protected readonly resumen = computed(() => {
    const zonas = this.zonas();
    const masCaliente = [...zonas].sort((a, b) => b.temperatura - a.temperatura)[0];
    return {
      total: this.reportes().length,
      barrios: zonas.length,
      criticos: zonas.filter((z) => z.nivel === 'naranja' || z.nivel === 'rojo').length,
      caliente: masCaliente?.nombre ?? '—',
      temperatura: masCaliente?.temperatura ?? 0,
    };
  });

  protected readonly porTipo = computed(() => {
    const conteo = new Map<TipoIncidente, number>();
    for (const r of this.reportes()) conteo.set(r.tipo, (conteo.get(r.tipo) ?? 0) + 1);
    return this.barras(
      [...conteo]
        .map(([tipo, valor]) => ({ nombre: ETIQUETA_TIPO[tipo], valor }))
        .sort((a, b) => b.valor - a.valor),
    );
  });

  protected readonly porMes = computed(() => {
    const conteo = new Map<string, number>();
    for (const r of this.reportes()) {
      const mes = r.fecha.slice(0, 7); // AAAA-MM
      conteo.set(mes, (conteo.get(mes) ?? 0) + 1);
    }
    return this.barras([...conteo].sort().map(([mes, valor]) => ({ nombre: mes, valor })));
  });

  protected readonly mesesDona = computed<SegmentoMes[]>(() => {
    const conteo = new Map<string, number>();
    for (const r of this.reportes()) {
      const mes = r.fecha.slice(0, 7);
      conteo.set(mes, (conteo.get(mes) ?? 0) + 1);
    }
    const meses = [...conteo].sort().map(([nombre, valor]) => ({ nombre, valor }));
    const total = meses.reduce((acc, m) => acc + m.valor, 0);
    let acumulado = 0;
    return meses.map((m, index) => {
      const pct = total > 0 ? (m.valor / total) * 100 : 0;
      const inicio = acumulado;
      acumulado += pct;
      return {
        nombre: m.nombre,
        etiqueta: this.formatearMes(m.nombre),
        valor: m.valor,
        porcentaje: pct,
        color: PALETA_BARRAS[index % PALETA_BARRAS.length],
        inicio,
        fin: acumulado,
      };
    });
  });

  protected readonly gradienteDona = computed(() => {
    const segmentos = this.mesesDona();
    if (!segmentos.length || segmentos.every((s) => s.valor === 0)) {
      return 'conic-gradient(#e2e8f0 0% 100%)';
    }
    const stops = segmentos
      .map((s) => `${s.color} ${s.inicio.toFixed(2)}% ${s.fin.toFixed(2)}%`)
      .join(', ');
    return `conic-gradient(${stops})`;
  });

  protected formatearMes(mes: string): string {
    const [anio, numMes] = mes.split('-');
    const nombres = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Set', 'Oct', 'Nov', 'Dic'];
    const idx = parseInt(numMes, 10) - 1;
    return idx >= 0 && idx < 12 ? `${nombres[idx]} ${anio}` : mes;
  }

  protected nombreBarrio(id: string): string {
    return this.zonas().find((z) => z.id === id)?.nombre ?? id;
  }

  private barras(datos: { nombre: string; valor: number }[]): Barra[] {
    const maximo = Math.max(1, ...datos.map((d) => d.valor));
    return datos.map((d, index) => ({
      ...d,
      porcentaje: (d.valor / maximo) * 100,
      color: PALETA_BARRAS[index % PALETA_BARRAS.length],
    }));
  }
}
