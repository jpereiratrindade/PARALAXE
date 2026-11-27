'use strict';
let djiReview = null;
let djiSerial = 0;
function djiInvalidate() {
  djiSerial++;
  djiReview = null;
  $('dji-review').hidden = true;
  $('dji-confirm').checked = false;
  $('dji-start').disabled = true;
}
for (const input of $('dji-extraction').querySelectorAll('input:not([type=checkbox]):not(#dji-destination)')) input.addEventListener('input', djiInvalidate);
$('dji-choose').addEventListener('click', () => {
  folderPurpose = 'dji'; $('folder-dialog').querySelector('h2').textContent = 'Escolha os vídeos DJI originais';
  $('folder-dialog').showModal(); browseFolder($('dji-path').value || undefined);
});
$('dji-confirm').addEventListener('change', () => { $('dji-start').disabled = !djiReview || !$('dji-confirm').checked; });
$('dji-inspect').addEventListener('click', async () => {
  djiInvalidate(); const serial = djiSerial;
  for (const input of $('dji-extraction').querySelectorAll('input')) if (!input.reportValidity()) return;
  $('dji-inspect').disabled = true; $('dji-status').textContent = 'Verificando vídeos, GPS e correspondência temporal…';
  try {
    const report = await api('dji/inspect', {path:$('dji-path').value, options:{
      interval:Number($('dji-interval').value), resolution:Number($('dji-resolution').value), limit:Number($('dji-limit').value),
      min_altitude:Number($('dji-min-altitude').value), max_altitude:Number($('dji-max-altitude').value)
    }});
    if (serial !== djiSerial) return;
    $('dji-files').replaceChildren();
    for (const file of report.files) {
      const item = document.createElement('li'); item.className = file.ready ? '' : 'warning';
      item.textContent = file.ready ? `${file.file}: ${file.width} × ${file.height} px; ${file.frames} quadros com SRT validado. Trechos: ${file.segments.map(s => `${s.start.toFixed(1)}–${s.end.toFixed(1)} s`).join('; ')}.` : `${file.file}: ignorado — ${file.reason}`;
      $('dji-files').append(item);
    }
    djiReview = report.ready ? report.review : null;
    $('dji-review').hidden = false;
    $('dji-confirm').disabled = !report.ready;
    $('dji-status').textContent = report.ready ? 'Pares verificados. Revise os trechos e as exclusões e confirme para extrair. Revisão válida por 10 minutos.' : 'Nenhum trecho disponível. Revise a pasta e a faixa de altitude.';
  } catch (error) { $('dji-status').textContent = error.message; }
  finally { $('dji-inspect').disabled = false; }
});
$('dji-start').addEventListener('click', async () => {
  if (!djiReview || !$('dji-confirm').checked) return;
  if (!$('dji-destination').value || !$('dji-destination').reportValidity()) {
    $('dji-status').textContent = 'Informe um nome para o novo levantamento.'; return;
  }
  $('dji-start').disabled = true;
  try {
    const result = await api('dji/extract', {review:djiReview, confirmed:true, destination:$('dji-destination').value});
    djiInvalidate(); cursor = 0; $('logs').textContent = ''; render(result); await loadProjects();
    location.hash = 'projeto'; notice('Extração DJI iniciada. Acompanhe os quadros nos detalhes; a reconstrução não será iniciada automaticamente.');
  } catch (error) { $('dji-status').textContent = error.message; $('dji-start').disabled = !$('dji-confirm').checked; }
});
