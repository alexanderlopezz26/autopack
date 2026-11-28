let calibracionUltima = null;
let cargandoCalibracion = false;
let subiendoImagenes = false;
// Mando imágenes y parámetros al servidor; Python hace el entrenamiento.
async function calibracionAPI(accion, datos) {
  const r = await fetch('/api/calibracion' + (accion ? '/' + accion : ''), datos ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(datos)} : {});
  const resultado = await r.json();
  if (!r.ok) throw new Error(resultado.error || 'No se pudo completar la calibración');
  return resultado;
}
async function actualizarCalibracion() {
  if (cargandoCalibracion) return;
  cargandoCalibracion = true;
  try {
    const datos = await calibracionAPI('');
    const categorias = JSON.stringify(datos.categorias);
    if (!calibracionUltima || JSON.stringify(calibracionUltima.categorias) !== categorias) {
      const elegida = $('#cal-categoria').value;
      $('#cal-categoria').replaceChildren(); $('#cal-conteos').replaceChildren();
      for (const c of datos.categorias) {
        const op = document.createElement('option');op.value=c.id;op.textContent=c.nombre;$('#cal-categoria').append(op);
        const li=document.createElement('li');li.textContent=`${c.nombre}: ${c.imagenes} imágenes`;$('#cal-conteos').append(li);
      }
      if (datos.categorias.some(c=>c.id===elegida)) $('#cal-categoria').value=elegida;
    }
    calibracionUltima = datos;
    $('#cal-estado').textContent = datos.mensaje;
    $('#cal-metricas').textContent = datos.metricas ? Object.entries(datos.metricas).map(([k,v])=>`${k}: ${Number(v).toFixed(4)}`).join(' · ') : '';
    const bloqueado = Boolean(ultimo?.activo || datos.fase==='entrenando' || subiendoImagenes || !conectado);
    document.querySelectorAll('#vista-calibracion input, #vista-calibracion select, #vista-calibracion button').forEach(e=>e.disabled=bloqueado);
    $('#cal-aplicar').disabled=bloqueado || datos.fase!=='terminado';
  } catch(e) { $('#cal-error').textContent=e.message; }
  finally {cargandoCalibracion=false;}
}
async function accionCalibracion(fn) {
  $('#cal-error').textContent='';
  try { await fn(); } catch(e) {$('#cal-error').textContent=e.message;}
  await actualizarCalibracion();
}
$('#cal-categoria-guardar').addEventListener('click',()=>accionCalibracion(()=>calibracionAPI('categoria',{id:$('#cal-id').value,nombre:$('#cal-nombre').value})));
$('#cal-subir').addEventListener('click',()=>accionCalibracion(async()=>{
  const archivos=[...$('#cal-imagenes').files];const categoria=$('#cal-categoria').value;
  if (!archivos.length) throw new Error('Selecciona imágenes antes de guardar');
  subiendoImagenes=true;
  try {
    // Subo una imagen a la vez.
    for(let i=0;i<archivos.length;i++) {
      if(archivos[i].size>6*1024*1024)throw new Error('Cada imagen debe pesar como máximo 6 MB');
      $('#cal-estado').textContent=`Guardando imagen ${i+1} de ${archivos.length}…`;
      const imagen=await new Promise((resolve,reject)=>{const lector=new FileReader();lector.onload=()=>resolve(lector.result.split(',')[1]);lector.onerror=()=>reject(new Error('No se pudo leer el archivo'));lector.readAsDataURL(archivos[i]);});
      await calibracionAPI('imagen',{categoria,imagen});
    }
    $('#cal-imagenes').value='';
  } finally {subiendoImagenes=false;}
}));
$('#cal-entrenar').addEventListener('click',()=>accionCalibracion(async()=>{
  if(!confirm('¿Entrenar un candidato con las imágenes guardadas? El modelo activo no se sustituirá.'))return;
  await calibracionAPI('entrenar',{epocas:Number($('#cal-epocas').value),lote:Number($('#cal-lote').value),tasa:Number($('#cal-tasa').value)});
}));
$('#cal-aplicar').addEventListener('click',()=>accionCalibracion(async()=>{
  if(confirm('¿Aplicar el candidato y desactivar la webcam? El modelo original se conserva como respaldo.'))await calibracionAPI('aplicar',{});
}));
setInterval(()=>{if(!$('#vista-calibracion').hidden)actualizarCalibracion();},1000);
$('#pestana-calibracion').addEventListener('click',actualizarCalibracion);
