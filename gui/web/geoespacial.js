/* Integração PARALAXE -> GIS-K (API REST) */
(() => {
  const el = (id) => document.getElementById(id);
  let initialized = false;
  let activeJobId = null;
  let lastOrthoPath = null;
  let lastMaskPath = null;
  let lastGpkgPath = null;
  let lastChmPath = null;
  let lastGeoJsonData = null;
  let orthoPreview = null;
  let maskPreview = null;

  async function giskFetch(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (typeof token !== 'undefined' && token) headers['X-ODM-Token'] = token;
    if (opts.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    const data = await res.json();
    if (!res.ok) throw new Error(data.message || data.error || ('HTTP ' + res.status));
    return data;
  }

  function setStatus(msg, isErr = false) {
    const box = el('gisk-status');
    if (!box) return;
    box.textContent = msg;
    box.style.color = isErr ? 'var(--danger, #b91c1c)' : '';
  }

  let orthoImg = null;
  let maskImg = null;
  let collectedSamples = [];
  let view = { scale: 1, x: 0, y: 0, dragging: false, moved: false, lastX: 0, lastY: 0 };

  function fitView() {
    const canvas = el('gisk-canvas');
    const stage = el('gisk-stage');
    if (!canvas || !stage || !orthoImg) return;
    const cw = stage.clientWidth || 960;
    const ch = stage.clientHeight || 560;
    canvas.width = cw;
    canvas.height = ch;
    const s = Math.min(cw / orthoImg.width, ch / orthoImg.height) * 0.96;
    view.scale = s;
    view.x = (cw - orthoImg.width * s) / 2;
    view.y = (ch - orthoImg.height * s) / 2;
    renderCanvas();
  }

  function renderCanvas() {
    const canvas = el('gisk-canvas');
    if (!canvas || !orthoImg) return;
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.save();
    ctx.translate(view.x, view.y);
    ctx.scale(view.scale, view.scale);
    ctx.drawImage(orthoImg, 0, 0);

    if (maskImg && el('gisk-show-mask')?.checked) {
      ctx.drawImage(maskImg, 0, 0, orthoImg.width, orthoImg.height);
    }

    if (lastGeoJsonData && orthoPreview?.extent) {
      const ext = orthoPreview.extent;
      const w = ext.max_x - ext.min_x;
      const h = ext.max_y - ext.min_y;
      if (w > 0 && h > 0) {
        const toPx = (x, y) => [
          ((x - ext.min_x) / w) * orthoImg.width,
          ((ext.max_y - y) / h) * orthoImg.height,
        ];
        ctx.strokeStyle = '#facc15';
        ctx.fillStyle = 'rgba(250, 204, 21, 0.22)';
        ctx.lineWidth = Math.max(0.5, 1.5 / view.scale);
        const drawRing = (ring) => {
          if (!ring || ring.length < 2) return;
          ctx.beginPath();
          const [x0, y0] = toPx(ring[0][0], ring[0][1]);
          ctx.moveTo(x0, y0);
          for (let i = 1; i < ring.length; i++) {
            const [xi, yi] = toPx(ring[i][0], ring[i][1]);
            ctx.lineTo(xi, yi);
          }
          ctx.closePath();
          ctx.fill();
          ctx.stroke();
        };
        for (const feat of (lastGeoJsonData.features || [])) {
          const g = feat.geometry;
          if (!g) continue;
          if (g.type === 'Polygon') {
            for (const ring of g.coordinates) drawRing(ring);
          } else if (g.type === 'MultiPolygon') {
            for (const poly of g.coordinates) {
              for (const ring of poly) drawRing(ring);
            }
          }
        }
      }
    }

    if (collectedSamples.length && orthoPreview?.source_width && orthoPreview?.source_height) {
      const sx = orthoImg.width / orthoPreview.source_width;
      const sy = orthoImg.height / orthoPreview.source_height;
      const r = Math.max(3, 6 / view.scale);
      for (const s of collectedSamples) {
        const px = s.col * sx;
        const py = s.row * sy;
        ctx.beginPath();
        ctx.arc(px, py, r, 0, Math.PI * 2);
        ctx.fillStyle = s.class_id === 1 ? 'rgba(34, 197, 94, 0.85)' : 'rgba(239, 68, 68, 0.85)';
        ctx.fill();
        ctx.lineWidth = Math.max(1, 2 / view.scale);
        ctx.strokeStyle = '#ffffff';
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  function zoomAt(factor, cx, cy) {
    const canvas = el('gisk-canvas');
    if (!canvas || !orthoImg) return;
    const x = cx ?? canvas.width / 2;
    const y = cy ?? canvas.height / 2;
    const next = Math.min(20, Math.max(0.05, view.scale * factor));
    const ratio = next / view.scale;
    view.x = x - (x - view.x) * ratio;
    view.y = y - (y - view.y) * ratio;
    view.scale = next;
    renderCanvas();
  }

  function drawOverlayCanvas(resetFit = false) {
    if (!orthoPreview) return;
    const img = new Image();
    img.onload = () => {
      orthoImg = img;
      if (maskPreview) {
        const mimg = new Image();
        mimg.onload = () => {
          maskImg = mimg;
          if (resetFit) fitView(); else renderCanvas();
        };
        mimg.src = 'data:image/png;base64,' + maskPreview.image_base64;
      } else {
        maskImg = null;
        if (resetFit) fitView(); else renderCanvas();
      }
    };
    img.src = 'data:image/png;base64,' + orthoPreview.image_base64;
  }

  let classifyCapSchema = null;

  const METHOD_PARAM_GROUPS = {
    arboreal_exg: ['exg_threshold', 'ngrdi_threshold', 'morph_radius'],
    spectral_index: ['spectral_index', 'index_threshold', 'nir_band', 'morph_radius'],
    unsupervised_kmeans: ['clusters', 'seed'],
    supervised_knn: ['knn_k', 'use_glcm', 'nir_band', 'training_samples', 'model_in_path', 'model_out_path'],
  };

  const METHOD_LABELS = {
    arboreal_exg: 'Cobertura verde / ExG + morfologia',
    spectral_index: 'Índice espectral genérico (ExG / NGRDI / VARI / NDVI / NDWI)',
    unsupervised_kmeans: 'Agrupamento não supervisionado (k-means)',
    supervised_knn: 'Classificação supervisionada (k-NN + GLCM opcional)',
  };

  const PARAM_LABELS = {
    exg_threshold: 'Limiar ExG',
    ngrdi_threshold: 'Limiar NGRDI',
    morph_radius: 'Raio morfológico (px)',
    spectral_index: 'Índice espectral',
    index_threshold: 'Limiar do índice',
    nir_band: 'Banda NIR (0 = nenhuma)',
    clusters: 'Nº de clusters',
    seed: 'Semente PRNG',
    knn_k: 'Vizinhos (k)',
    use_glcm: 'Textura GLCM (2ª ordem)',
    training_samples: 'Amostras rotuladas (JSON)',
    model_in_path: 'Modelo salvo (entrada)',
    model_out_path: 'Salvar modelo em',
  };

  function syncSamplesToUi() {
    const cnt = el('gisk-sample-count');
    if (cnt) cnt.textContent = `${collectedSamples.length} amostra(s)`;
    const ta = el('gisk-param-training_samples');
    if (ta) {
      ta.value = collectedSamples.length ? JSON.stringify(collectedSamples) : '';
    }
  }

  function renderDynamicParams() {
    const container = el('gisk-dynamic-params');
    const methodSel = el('gisk-method');
    if (!container || !classifyCapSchema || !methodSel) return;
    const props = classifyCapSchema.input_schema?.properties || {};
    const method = methodSel.value;
    const guidance = el('gisk-method-guidance');
    if (guidance) {
      const mg = classifyCapSchema.method_guidance?.[method];
      guidance.textContent = mg ? `Indicação de uso: ${mg}` : (classifyCapSchema.usage_guidance || '');
    }
    const sampleBar = el('gisk-sample-bar');
    if (sampleBar) sampleBar.hidden = (method !== 'supervised_knn');
    const allowed = METHOD_PARAM_GROUPS[method] ||
      Object.keys(props).filter(k => !['input_raster', 'output_mask', 'method'].includes(k));

    container.innerHTML = '';
    for (const key of allowed) {
      const schema = props[key];
      if (!schema) continue;
      const label = document.createElement('label');
      label.style.margin = '0';
      if (key === 'training_samples') {
        label.style.gridColumn = '1 / -1';
      }

      let input;
      if (Array.isArray(schema.enum)) {
        label.textContent = PARAM_LABELS[key] || key;
        input = document.createElement('select');
        for (const optVal of schema.enum) {
          const opt = document.createElement('option');
          opt.value = optVal;
          opt.textContent = optVal.toUpperCase();
          input.appendChild(opt);
        }
        if (schema.default !== undefined) input.value = String(schema.default);
        label.appendChild(input);
      } else if (schema.type === 'boolean') {
        label.style.display = 'flex';
        label.style.alignItems = 'center';
        label.style.gap = '8px';
        label.style.paddingBottom = '8px';
        input = document.createElement('input');
        input.type = 'checkbox';
        input.style.width = 'auto';
        input.checked = Boolean(schema.default);
        label.appendChild(input);
        label.appendChild(document.createTextNode(PARAM_LABELS[key] || key));
      } else if (schema.type === 'number' || schema.type === 'integer') {
        label.textContent = PARAM_LABELS[key] || key;
        input = document.createElement('input');
        input.type = 'number';
        input.step = schema.type === 'number' ? '0.01' : '1';
        if (schema.default !== undefined) input.value = String(schema.default);
        label.appendChild(input);
      } else if (schema.type === 'array') {
        label.textContent = PARAM_LABELS[key] || key;
        input = document.createElement('textarea');
        input.rows = 2;
        input.placeholder = 'Clique na ortofoto acima ou informe JSON: [{"class_id":1,"col":100,"row":100}]';
        if (collectedSamples.length) input.value = JSON.stringify(collectedSamples);
        label.appendChild(input);
      } else {
        label.textContent = PARAM_LABELS[key] || key;
        input = document.createElement('input');
        input.type = 'text';
        if (schema.default !== undefined) input.value = String(schema.default);
        label.appendChild(input);
      }
      input.id = 'gisk-param-' + key;
      input.dataset.paramKey = key;
      input.dataset.paramType = schema.type || 'string';
      container.appendChild(label);
    }
  }

  function collectDynamicParams() {
    const params = { method: el('gisk-method')?.value || 'arboreal_exg' };
    const container = el('gisk-dynamic-params');
    if (!container) return params;
    for (const input of container.querySelectorAll('[data-param-key]')) {
      const key = input.dataset.paramKey;
      const typ = input.dataset.paramType;
      if (typ === 'boolean') {
        params[key] = input.checked;
      } else if (typ === 'number') {
        const v = parseFloat(input.value);
        if (!Number.isNaN(v)) params[key] = v;
      } else if (typ === 'integer') {
        const v = parseInt(input.value, 10);
        if (!Number.isNaN(v)) params[key] = v;
      } else if (typ === 'array') {
        const txt = input.value.trim();
        if (txt) params[key] = JSON.parse(txt);
      } else if (input.value.trim()) {
        params[key] = input.value.trim();
      }
    }
    return params;
  }

  async function refreshHealthAndCatalog() {
    try {
      const h = await giskFetch('/api/gisk/health');
      el('gisk-health-badge').textContent = `● GIS-K ${h.version} (GDAL ${h.gdal_version})`;
      const cat = await giskFetch('/api/gisk/catalog');
      const list = el('gisk-catalog-list');
      list.innerHTML = '';
      for (const cap of (cat.capabilities || [])) {
        const li = document.createElement('li');
        const guide = cap.usage_guidance ? `<br><small class="muted">Indicação de uso: ${cap.usage_guidance}</small>` : '';
        li.innerHTML = `<strong>${cap.name}</strong> (<code>${cap.id}</code> · ${cap.development_status}) — ${cap.description}${guide}`;
        list.appendChild(li);
        if (cap.id === 'gisk.classify_raster') {
          classifyCapSchema = cap;
          const sel = el('gisk-method');
          if (sel) {
            const prev = sel.value;
            const methods = cap.input_schema?.properties?.method?.enum || [];
            sel.innerHTML = '';
            for (const m of methods) {
              const opt = document.createElement('option');
              opt.value = m;
              opt.textContent = METHOD_LABELS[m] || m;
              sel.appendChild(opt);
            }
            if (prev && methods.includes(prev)) sel.value = prev;
            renderDynamicParams();
          }
        }
      }
      setStatus('GIS-K conectado e catálogo carregado.');
    } catch (err) {
      el('gisk-health-badge').textContent = '○ GIS-K indisponível';
      setStatus('GIS-K indisponível: ' + err.message, true);
    }
  }

  function populateDropdown(list) {
    const sel = el('gisk-project');
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML = '';
    for (const p of (list || [])) {
      if (Array.isArray(p.outputs) && p.outputs.includes('odm_orthophoto/odm_orthophoto.tif')) {
        const opt = document.createElement('option');
        opt.value = p.name;
        opt.textContent = p.name;
        sel.appendChild(opt);
      }
    }
    if (prev && [...sel.options].some(o => o.value === prev)) sel.value = prev;
  }

  async function syncProjectsDropdown() {
    let list = typeof toolProjects === 'function'
      ? toolProjects('geospatial')
      : (typeof projects !== 'undefined' ? projects : []);
    if (!list || !list.length) {
      try {
        const inv = await giskFetch('/api/projects');
        list = inv.projects || [];
      } catch (_) {}
    }
    populateDropdown(list);
  }
  window.syncGiskProjects = syncProjectsDropdown;

  async function pollJob(jobId, onSuccess) {
    activeJobId = jobId;
    el('gisk-cancel').disabled = false;
    while (activeJobId === jobId) {
      await new Promise(r => setTimeout(r, 800));
      const job = await giskFetch('/api/gisk/jobs/' + encodeURIComponent(jobId));
      setStatus(`Execução ${job.id}: ${job.state}...`);
      if (job.state === 'SUCCEEDED') {
        el('gisk-cancel').disabled = true;
        activeJobId = null;
        await onSuccess(job.result);
        return;
      }
      if (job.state === 'FAILED' || job.state === 'CANCELLED') {
        el('gisk-cancel').disabled = true;
        activeJobId = null;
        throw new Error(job.error_message || ('Job ' + job.state));
      }
    }
  }

  window.initGiskSection = () => {
    refreshHealthAndCatalog();
    syncProjectsDropdown();
    if (initialized) return;
    initialized = true;

    el('gisk-refresh')?.addEventListener('click', () => {
      refreshHealthAndCatalog();
      syncProjectsDropdown();
    });

    el('gisk-method')?.addEventListener('change', renderDynamicParams);
    el('gisk-clear-samples')?.addEventListener('click', () => {
      collectedSamples = [];
      syncSamplesToUi();
      renderCanvas();
    });
    el('gisk-project')?.addEventListener('change', () => {
      orthoPreview = null;
      maskPreview = null;
      orthoImg = null;
      maskImg = null;
      lastGeoJsonData = null;
      collectedSamples = [];
      syncSamplesToUi();
      const m = el('gisk-metrics');
      if (m) m.hidden = true;
      el('gisk-polygonize').disabled = true;
      el('gisk-dl-gpkg').hidden = true;
      el('gisk-dl-shp').hidden = true;
      const canvas = el('gisk-canvas');
      if (canvas) canvas.getContext('2d').clearRect(0, 0, canvas.width, canvas.height);
    });
    el('gisk-show-mask')?.addEventListener('change', () => renderCanvas());
    el('gisk-zoom-in')?.addEventListener('click', () => zoomAt(1.25));
    el('gisk-zoom-out')?.addEventListener('click', () => zoomAt(0.8));
    el('gisk-zoom-fit')?.addEventListener('click', () => fitView());

    const canvas = el('gisk-canvas');
    if (canvas) {
      canvas.addEventListener('wheel', (e) => {
        if (!orthoImg) return;
        e.preventDefault();
        const rect = canvas.getBoundingClientRect();
        zoomAt(e.deltaY < 0 ? 1.15 : 0.87, e.clientX - rect.left, e.clientY - rect.top);
      }, { passive: false });
      canvas.addEventListener('pointerdown', (e) => {
        if (!orthoImg) return;
        view.dragging = true;
        view.moved = false;
        view.lastX = e.clientX;
        view.lastY = e.clientY;
        canvas.style.cursor = 'grabbing';
        canvas.setPointerCapture(e.pointerId);
      });
      canvas.addEventListener('pointermove', (e) => {
        if (!view.dragging) return;
        const dx = e.clientX - view.lastX;
        const dy = e.clientY - view.lastY;
        if (Math.abs(dx) > 2 || Math.abs(dy) > 2) view.moved = true;
        view.x += dx;
        view.y += dy;
        view.lastX = e.clientX;
        view.lastY = e.clientY;
        renderCanvas();
      });
      const stopDrag = (e) => {
        const wasMoved = view.moved;
        view.dragging = false;
        canvas.style.cursor = 'grab';
        if (!wasMoved && orthoImg && orthoPreview?.source_width &&
            el('gisk-method')?.value === 'supervised_knn' && el('gisk-pick-mode')?.checked && e) {
          const rect = canvas.getBoundingClientRect();
          const imgX = (e.clientX - rect.left - view.x) / view.scale;
          const imgY = (e.clientY - rect.top - view.y) / view.scale;
          if (imgX >= 0 && imgY >= 0 && imgX < orthoImg.width && imgY < orthoImg.height) {
            const col = Math.floor((imgX / orthoImg.width) * orthoPreview.source_width);
            const row = Math.floor((imgY / orthoImg.height) * orthoPreview.source_height);
            const cls = parseInt(el('gisk-sample-class')?.value || '1', 10);
            collectedSamples.push({ class_id: cls, col, row });
            syncSamplesToUi();
            renderCanvas();
          }
        }
      };
      canvas.addEventListener('pointerup', stopDrag);
      canvas.addEventListener('pointercancel', () => { view.dragging = false; canvas.style.cursor = 'grab'; });
    }

    el('gisk-inspect')?.addEventListener('click', async () => {
      const project = el('gisk-project')?.value;
      if (!project) return setStatus('Selecione um levantamento com ortofoto.', true);
      try {
        setStatus('Inspecionando ortofoto via GIS-K...');
        const payload = typeof toolArguments === 'function' ? toolArguments('geospatial', { project }) : { project };
        const data = await giskFetch('/api/gisk/inspect', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        lastOrthoPath = data.metadata.path;
        el('gisk-manifest').textContent = JSON.stringify(data.metadata, null, 2);
        orthoPreview = await giskFetch('/api/gisk/preview?path=' + encodeURIComponent(lastOrthoPath));
        maskPreview = null;
        lastGeoJsonData = null;
        drawOverlayCanvas(true);
        setStatus(`Ortofoto inspecionada: ${data.metadata.width}×${data.metadata.height} px (${data.metadata.srs?.authority || 'sem EPSG'}).`);
      } catch (err) {
        setStatus(err.message, true);
      }
    });

    el('gisk-classify')?.addEventListener('click', async () => {
      const project = el('gisk-project')?.value;
      if (!project) return setStatus('Selecione um levantamento com ortofoto.', true);
      try {
        setStatus('Enviando classificação experimental ao GIS-K...');
        const params = collectDynamicParams();
        const raw = { project, params, async: true };
        const payload = typeof toolArguments === 'function' ? toolArguments('geospatial', raw) : raw;
        const submitted = await giskFetch('/api/gisk/classify', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        lastOrthoPath = submitted.input_raster;
        const needFit = !orthoPreview;
        if (!orthoPreview) {
          orthoPreview = await giskFetch('/api/gisk/preview?path=' + encodeURIComponent(lastOrthoPath));
        }
        await pollJob(submitted.job_id, async (res) => {
          lastMaskPath = res.output_mask_path;
          el('gisk-manifest').textContent = JSON.stringify(res.manifest, null, 2);
          maskPreview = await giskFetch('/api/gisk/preview?path=' + encodeURIComponent(lastMaskPath));
          drawOverlayCanvas(needFit);
          el('gisk-polygonize').disabled = false;
          setStatus(`Classificação concluída: ${res.positive_pixels} pixels candidatos (${(res.positive_fraction * 100).toFixed(2)}%).`);
        });
      } catch (err) {
        setStatus(err.message, true);
      }
    });

    el('gisk-polygonize')?.addEventListener('click', async () => {
      const project = el('gisk-project')?.value;
      if (!project || !lastMaskPath) return setStatus('Execute a classificação primeiro.', true);
      try {
        setStatus('Enviando polygonização assíncrona ao GIS-K...');
        const minArea = parseFloat(el('gisk-min-area')?.value || '0') || 0;
        const raw = { project, mask_path: lastMaskPath, min_area_m2: minArea };
        const payload = typeof toolArguments === 'function' ? toolArguments('geospatial', raw) : raw;
        const submitted = await giskFetch('/api/gisk/polygonize', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        await pollJob(submitted.job_id, async (polyRes) => {
          lastGpkgPath = polyRes.output_path;
          el('gisk-manifest').textContent = JSON.stringify(polyRes.manifest, null, 2);
          const mbox = el('gisk-metrics');
          if (mbox) {
            mbox.hidden = false;
            mbox.innerHTML =
              `<article><span>POLÍGONOS GERADOS</span><strong>${polyRes.polygon_count}</strong><small>${polyRes.srs_authority || 'CRS preservado'}</small></article>` +
              `<article><span>ÁREA TOTAL (CLASSE 1)</span><strong>${polyRes.total_area_m2.toFixed(2)} m²</strong><small>${(polyRes.total_area_m2 / 10000).toFixed(4)} ha</small></article>` +
              `<article><span>PERÍMETRO TOTAL</span><strong>${polyRes.total_perimeter_m.toFixed(2)} m</strong><small>${polyRes.measurement_method}</small></article>`;
          }

          const gpkgId = polyRes.output_artifact?.id;
          const dlGpkg = el('gisk-dl-gpkg');
          if (gpkgId) {
            dlGpkg.href = '/api/gisk/download?id=' + encodeURIComponent(gpkgId);
            dlGpkg.hidden = false;
          }

          if (polyRes.polygon_count <= 25000) {
            try {
              const gjExp = await giskFetch('/api/gisk/export', {
                method: 'POST',
                body: JSON.stringify(typeof toolArguments === 'function'
                  ? toolArguments('geospatial', { project, output_driver: 'GeoJSON' })
                  : { project, output_driver: 'GeoJSON' }),
              });
              if (gjExp.artifact_id) {
                lastGeoJsonData = await giskFetch('/api/gisk/geojson?id=' + encodeURIComponent(gjExp.artifact_id));
                drawOverlayCanvas();
              }
            } catch (_) {}
          }

          if (lastChmPath) el('gisk-zonal').disabled = false;
          setStatus(`Polygonização concluída (${polyRes.polygon_count} polígonos). GeoPackage pronto para download.`);
        });
      } catch (err) {
        setStatus(err.message, true);
      }
    });

    el('gisk-chm')?.addEventListener('click', async () => {
      const project = el('gisk-project')?.value;
      if (!project) return setStatus('Selecione um levantamento.', true);
      try {
        setStatus('Calculando CHM (DSM − DTM) via gisk.raster_diff...');
        const raw = { project };
        const payload = typeof toolArguments === 'function' ? toolArguments('geospatial', raw) : raw;
        const submitted = await giskFetch('/api/gisk/chm', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        await pollJob(submitted.job_id, async (res) => {
          lastChmPath = res.output_path;
          el('gisk-manifest').textContent = JSON.stringify(res.manifest, null, 2);
          if (lastGpkgPath) el('gisk-zonal').disabled = false;
          setStatus(`CHM calculado: altura mín ${res.min_value.toFixed(2)} m, máx ${res.max_value.toFixed(2)} m, média ${res.mean_value.toFixed(2)} m.`);
        });
      } catch (err) {
        setStatus(err.message, true);
      }
    });

    el('gisk-zonal')?.addEventListener('click', async () => {
      const project = el('gisk-project')?.value;
      if (!project || !lastGpkgPath || !lastChmPath) {
        return setStatus('Execute a polygonização e o CHM (DSM − DTM) primeiro.', true);
      }
      try {
        setStatus('Enriquecendo polígonos com altura CHM e índice de forma (gisk.zonal_stats)...');
        const raw = { project, vector_path: lastGpkgPath, chm_path: lastChmPath };
        const payload = typeof toolArguments === 'function' ? toolArguments('geospatial', raw) : raw;
        const submitted = await giskFetch('/api/gisk/zonal-stats', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        await pollJob(submitted.job_id, async (res) => {
          el('gisk-manifest').textContent = JSON.stringify(res.manifest, null, 2);
          const outId = res.output_artifact?.id;
          const dlGpkg = el('gisk-dl-gpkg');
          if (outId && dlGpkg) {
            dlGpkg.href = '/api/gisk/download?id=' + encodeURIComponent(outId);
            dlGpkg.textContent = 'Baixar GeoPackage com CHM (.gpkg) ↓';
            dlGpkg.hidden = false;
          }
          setStatus(`Enriquecimento concluído: ${res.enriched_count}/${res.feature_count} manchas com chm_mean, chm_stddev e shape_index.`);
        });
      } catch (err) {
        setStatus(err.message, true);
      }
    });

    el('gisk-cancel')?.addEventListener('click', async () => {
      if (!activeJobId) return;
      try {
        await giskFetch('/api/gisk/jobs/' + encodeURIComponent(activeJobId) + '/cancel', { method: 'POST', body: '{}' });
        setStatus('Cancelamento solicitado...');
      } catch (err) {
        setStatus(err.message, true);
      }
    });
  };
})();
