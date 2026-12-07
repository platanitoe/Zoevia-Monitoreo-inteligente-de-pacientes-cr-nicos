/* Interacciones: menú móvil, avisos y gráfica de signos vitales (SVG, sin librerías). */
(function () {
  'use strict';
  document.documentElement.classList.add('js');

  /* ---------- Menú móvil ---------- */
  var toggle = document.querySelector('.nav-toggle');
  var nav = document.getElementById('nav-principal');
  if (toggle && nav) {
    toggle.addEventListener('click', function () {
      var abierto = nav.classList.toggle('abierto');
      toggle.setAttribute('aria-expanded', abierto ? 'true' : 'false');
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && nav.classList.contains('abierto')) {
        nav.classList.remove('abierto');
        toggle.setAttribute('aria-expanded', 'false');
        toggle.focus();
      }
    });
  }

  /* ---------- Menú de usuario: se cierra al hacer clic fuera ---------- */
  var usuario = document.querySelector('details.usuario');
  if (usuario) {
    document.addEventListener('click', function (e) {
      if (!usuario.contains(e.target)) usuario.removeAttribute('open');
    });
  }

  /* ---------- Avisos: se pueden cerrar; los de éxito se ocultan solos ---------- */
  document.querySelectorAll('.aviso').forEach(function (a) {
    var cerrar = a.querySelector('button');
    if (cerrar) cerrar.addEventListener('click', function () { a.remove(); });
    if (a.classList.contains('aviso-success')) setTimeout(function () { if (a.isConnected) a.remove(); }, 7000);
  });

  /* ---------- Gráfica ---------- */
  var NS = 'http://www.w3.org/2000/svg';
  var SERIES = {
    fc: { nombre: 'Frecuencia cardiaca', unidad: 'lpm', dec: 0, banda: [60, 100],
          nota: 'Banda sombreada: 60 a 100 lpm, normocardia en reposo.' },
    spo2: { nombre: 'Oxígeno en sangre', unidad: '%', dec: 1, banda: [95, 100], min: 85, max: 100,
            nota: 'Banda sombreada: 95 % o más se considera normal.' },
    pas: { nombre: 'Presión sistólica', unidad: 'mmHg', dec: 0, banda: [90, 130],
           nota: 'Banda sombreada: 90 a 130 mmHg, rango orientativo.' },
    riesgo: { nombre: 'Riesgo clínico', unidad: '/100', dec: 0, min: 0, max: 100,
              zonas: [[0, 35, '#8CC9A6'], [35, 65, '#EBC56E'], [65, 100, '#E79A94']],
              nota: 'Zonas: verde riesgo bajo, ámbar medio y rojo alto.' }
  };

  function el(nombre, attrs, texto) {
    var n = document.createElementNS(NS, nombre);
    for (var k in attrs) if (Object.prototype.hasOwnProperty.call(attrs, k)) n.setAttribute(k, attrs[k]);
    if (texto != null) n.textContent = texto;
    return n;
  }
  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function fmtHora(t) { var d = new Date(t); return pad(d.getHours()) + ':' + pad(d.getMinutes()); }
  function fmtFecha(t) { var d = new Date(t); return pad(d.getDate()) + '/' + pad(d.getMonth() + 1); }
  function fmtCompleta(t) { return fmtFecha(t) + ' ' + fmtHora(t); }
  function num(v, dec) { return Number(v).toLocaleString('es-MX', { minimumFractionDigits: dec, maximumFractionDigits: dec }); }

  function ticksY(min, max) {
    var paso = (max - min) / 4, mag = Math.pow(10, Math.floor(Math.log10(paso || 1)));
    var norm = paso / mag, bonito = norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10;
    paso = bonito * mag;
    var ini = Math.ceil(min / paso) * paso, out = [];
    for (var v = ini; v <= max + 1e-9; v += paso) out.push(v);
    return out;
  }

  function iniciarGrafica(raiz) {
    var fuente = document.getElementById(raiz.getAttribute('data-fuente'));
    if (!fuente) return;
    var datos = JSON.parse(fuente.textContent);
    var lienzo = raiz.querySelector('.grafica-lienzo');
    var nota = raiz.querySelector('.grafica-nota');
    var botones = raiz.querySelectorAll('[data-serie]');
    var serie = 'fc';

    function puntos() {
      var out = [];
      for (var i = 0; i < datos.ts.length; i++) {
        var v = datos[serie][i];
        if (v !== null && v !== undefined) out.push({ t: datos.ts[i], v: v });
      }
      return out;
    }

    function dibujar() {
      var cfg = SERIES[serie], pts = puntos();
      lienzo.innerHTML = '';
      if (nota) nota.textContent = cfg.nota;
      if (!pts.length) {
        var vacio = document.createElement('p');
        vacio.className = 'vacio-simple';
        vacio.style.padding = '5rem 1rem';
        vacio.style.textAlign = 'center';
        vacio.textContent = 'No hay lecturas en este periodo.';
        lienzo.appendChild(vacio);
        return;
      }
      var W = lienzo.clientWidth || 600, H = lienzo.clientHeight || 300;
      var m = { l: 46, r: 18, t: 18, b: 32 };
      var vals = pts.map(function (p) { return p.v; });
      var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
      if (cfg.banda) { lo = Math.min(lo, cfg.banda[0]); hi = Math.max(hi, cfg.banda[1]); }
      if (cfg.min !== undefined) lo = cfg.min; else lo = lo - (hi - lo) * 0.12 - 2;
      if (cfg.max !== undefined) hi = cfg.max; else hi = hi + (hi - lo) * 0.12 + 2;
      var t0 = pts[0].t, t1 = pts[pts.length - 1].t;
      if (t1 === t0) { t0 -= 36e5; t1 += 36e5; }
      var X = function (t) { return m.l + (t - t0) / (t1 - t0) * (W - m.l - m.r); };
      var Y = function (v) { return m.t + (1 - (v - lo) / (hi - lo)) * (H - m.t - m.b); };

      var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img',
        'aria-label': cfg.nombre + ': último valor ' + num(vals[vals.length - 1], cfg.dec) + ' ' + cfg.unidad +
          ', mínimo ' + num(Math.min.apply(null, vals), cfg.dec) +
          ', máximo ' + num(Math.max.apply(null, vals), cfg.dec) + '.' });

      if (cfg.banda) {
        svg.appendChild(el('rect', { x: m.l, y: Y(cfg.banda[1]), width: W - m.l - m.r, height: Math.max(0, Y(cfg.banda[0]) - Y(cfg.banda[1])),
          fill: '#8CC9A6', 'fill-opacity': '.28' }));
        [cfg.banda[0], cfg.banda[1]].forEach(function (b) {
          if (b >= lo && b <= hi) svg.appendChild(el('line', { x1: m.l, x2: W - m.r, y1: Y(b), y2: Y(b), stroke: '#2E8B57', 'stroke-width': 1, 'stroke-dasharray': '5 4', 'stroke-opacity': '.8' }));
        });
      }
      if (cfg.zonas) {
        cfg.zonas.forEach(function (z) {
          svg.appendChild(el('rect', { x: m.l, y: Y(z[1]), width: W - m.l - m.r, height: Y(z[0]) - Y(z[1]), fill: z[2], 'fill-opacity': '.22' }));
        });
      }
      ticksY(lo, hi).forEach(function (v) {
        svg.appendChild(el('text', { x: m.l - 8, y: Y(v) + 4, 'text-anchor': 'end' }, num(v, 0)));
      });
      var largo = t1 - t0, enHoras = largo <= 36 * 36e5;
      for (var i = 0; i < 5; i++) {
        var t = t0 + largo * i / 4;
        svg.appendChild(el('text', { x: X(t), y: H - 10, 'text-anchor': i === 0 ? 'start' : i === 4 ? 'end' : 'middle' },
          enHoras ? fmtHora(t) : fmtFecha(t)));
      }
      var d = pts.map(function (p, i) { return (i ? 'L' : 'M') + X(p.t).toFixed(1) + ',' + Y(p.v).toFixed(1); }).join(' ');
      svg.appendChild(el('path', { d: d, fill: 'none', stroke: '#14232F', 'stroke-width': 2.2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));

      function fuera(v) {
        if (cfg.banda) return v < cfg.banda[0] || v > cfg.banda[1];
        if (cfg.zonas) return v >= 65;
        return false;
      }
      if (pts.length <= 80) {
        pts.forEach(function (p) {
          if (fuera(p.v)) svg.appendChild(el('circle', { cx: X(p.t), cy: Y(p.v), r: 4.5, fill: '#B3261E', stroke: '#fff', 'stroke-width': 1.5 }));
        });
      }
      var ult = pts[pts.length - 1];
      svg.appendChild(el('circle', { cx: X(ult.t), cy: Y(ult.v), r: 6, fill: '#14232F', stroke: '#fff', 'stroke-width': 2 }));

      var guia = el('line', { y1: m.t, y2: H - m.b, stroke: '#14232F', 'stroke-width': 1, 'stroke-opacity': '.45', visibility: 'hidden' });
      var foco = el('circle', { r: 6, fill: '#fff', stroke: '#14232F', 'stroke-width': 2.5, visibility: 'hidden' });
      svg.appendChild(guia); svg.appendChild(foco);
      lienzo.appendChild(svg);

      var tip = document.createElement('div');
      tip.className = 'grafica-tip'; tip.hidden = true;
      lienzo.appendChild(tip);

      function mover(e) {
        var r = svg.getBoundingClientRect();
        var x = (e.clientX - r.left) * (W / r.width);
        var mejor = pts[0], dist = Infinity;
        pts.forEach(function (p) { var dd = Math.abs(X(p.t) - x); if (dd < dist) { dist = dd; mejor = p; } });
        var px = X(mejor.t), py = Y(mejor.v);
        guia.setAttribute('x1', px); guia.setAttribute('x2', px); guia.setAttribute('visibility', 'visible');
        foco.setAttribute('cx', px); foco.setAttribute('cy', py); foco.setAttribute('visibility', 'visible');
        tip.innerHTML = '<b>' + num(mejor.v, cfg.dec) + '</b> ' + cfg.unidad + '<br>' + fmtCompleta(mejor.t);
        tip.hidden = false;
        var ancho = lienzo.clientWidth;
        var izq = Math.min(Math.max(px * (r.width / W), 50), ancho - 50);
        tip.style.left = izq + 'px';
        tip.style.top = (py * (r.height / H)) + 'px';
      }
      function ocultar() { guia.setAttribute('visibility', 'hidden'); foco.setAttribute('visibility', 'hidden'); tip.hidden = true; }
      svg.addEventListener('pointermove', mover);
      svg.addEventListener('pointerdown', mover);
      svg.addEventListener('pointerleave', ocultar);
    }

    botones.forEach(function (b) {
      b.addEventListener('click', function () {
        serie = b.getAttribute('data-serie');
        botones.forEach(function (o) { o.setAttribute('aria-selected', o === b ? 'true' : 'false'); });
        dibujar();
      });
    });
    var pendiente;
    function redibujar() { clearTimeout(pendiente); pendiente = setTimeout(dibujar, 80); }
    if (window.ResizeObserver) new ResizeObserver(redibujar).observe(lienzo); else window.addEventListener('resize', redibujar);
    dibujar();
  }

  document.querySelectorAll('.grafica[data-fuente]').forEach(iniciarGrafica);
})();
