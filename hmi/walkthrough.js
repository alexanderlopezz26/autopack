(() => {
  const root = document.getElementById("walkthrough");
  if (!root) return;
  const $ = id => document.getElementById("walkthrough-" + id);
  const scene = window.AutoPackStationDiagram?.guide ?? root.querySelector("svg");
  const sensors = {IR1:"Entrada",IR2:"Centro",IR7:"Pulso de giro",IR6:"Salida",SP:"Presión",vision:"Visión"};
  const actuators = {MB:"Banda transportadora",AL:"Elevador",ME:"Motor de emplaye",ST:"Brazo portapelícula",S1:"Pinza",HN:"Hilo de corte"};
  const steps = [
    {phase:"Recepción",title:"1. Transporte de entrada",detail:"IR1 confirma la caja y MB la desplaza hacia la estación. IR2 confirma el punto de centrado.",stage:"ESPERA",x:82,s:{IR1:true,IR2:false,IR7:false,IR6:false,SP:false,vision:false},a:{MB:"ENCENDIDO",AL:"DETENIDO",ME:"DETENIDO",ST:"DETENIDO",S1:"RETENIDO",HN:"DETENIDO"}},
    {phase:"Inspección",title:"2. Clasificación y centrado",detail:"La visión comprueba la etiqueta seleccionada. Cuando IR2 confirma el centro, MB se detiene para continuar con seguridad.",stage:"CLASIFICAR",x:360,s:{IR1:false,IR2:true,IR7:false,IR6:false,SP:false,vision:true},a:{MB:"DETENIDO",AL:"DETENIDO",ME:"DETENIDO",ST:"DETENIDO",S1:"RETENIDO",HN:"DETENIDO"}},
    {phase:"Sujeción",title:"3. Elevación de la caja",detail:"SP debe superar el umbral de presión. AL eleva la caja y mantiene la posición antes de aplicar el film.",stage:"PRESION",x:477,s:{IR1:false,IR2:false,IR7:false,IR6:false,SP:true,vision:true},a:{MB:"DETENIDO",AL:"EXTENDIENDO",ME:"DETENIDO",ST:"DETENIDO",S1:"RETENIDO",HN:"DETENIDO"}},
    {phase:"Aplicación",title:"4. Colocación del film",detail:"ST avanza y regresa con el film. S1 abre la pinza para soltarlo; SP mantiene la caja sujeta.",stage:"BRAZO_AVANCE",x:575,s:{IR1:false,IR2:false,IR7:false,IR6:false,SP:true,vision:true},a:{MB:"DETENIDO",AL:"DETENIDO",ME:"DETENIDO",ST:"EXTENDIENDO",S1:"ABIERTO",HN:"DETENIDO"}},
    {phase:"Emplayado",title:"5. Vueltas y corte",detail:"ME gira alrededor de la caja. IR7 cuenta cada vuelta; al alcanzar el objetivo, S1 cierra y HN corta el film.",stage:"GIRO",x:705,s:{IR1:false,IR2:false,IR7:true,IR6:false,SP:true,vision:true},a:{MB:"DETENIDO",AL:"DETENIDO",ME:"ENCENDIDO",ST:"DETENIDO",S1:"CERRADO",HN:"CALENTANDO"}},
    {phase:"Entrega",title:"6. Descenso y salida",detail:"AL baja la caja. IR2 confirma el retorno a la banda; MB la traslada hasta que IR6 confirma la salida.",stage:"SALIDA",x:865,s:{IR1:false,IR2:true,IR7:false,IR6:true,SP:false,vision:true},a:{MB:"ENCENDIDO",AL:"RETRAYENDO",ME:"DETENIDO",ST:"DETENIDO",S1:"CERRADO",HN:"DETENIDO"}}
  ];
  const stageStep = {ESPERA:0,CENTRADO:0,CLASIFICAR:1,PRESION:2,BRAZO_AVANCE:3,ESPERA_FILM:3,SOLTAR:3,BRAZO_RETORNO:3,ESPERA_GIRO:4,GIRO:4,SUJETAR_FILM:4,CORTE:4,ESPERA_BAJADA:5,BAJADA:5,ESPERA_SALIDA:5,SALIDA:5,FINALIZADO:5,REVISION:1,RECHAZADO:1,FALLO:2,EMERGENCIA:2};
  const titles = {APAGADO:"Estación en reposo",ESPERA:"Esperando caja",CENTRADO:"Transportando al centro",CLASIFICAR:"Inspección de etiqueta",PRESION:"Elevación y sujeción",BRAZO_AVANCE:"Aplicación de film",ESPERA_FILM:"Colocación de film",SOLTAR:"Liberación de film",BRAZO_RETORNO:"Retorno del brazo",ESPERA_GIRO:"Preparación del giro",GIRO:"Emplayado",SUJETAR_FILM:"Sujeción del film",CORTE:"Corte",ESPERA_BAJADA:"Preparación de descenso",BAJADA:"Descenso",ESPERA_SALIDA:"Preparación de salida",SALIDA:"Transporte a salida",FINALIZADO:"Ciclo completado",FALLO:"Proceso detenido",REVISION:"Inspección pendiente",RECHAZADO:"Caja rechazada",EMERGENCIA:"Paro de emergencia"};
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let index=0, state=null, timer=null, lastStage="", stageStart=0, previousStage="";
  const active = v => !["DETENIDO","RETENIDO",""].includes(String(v||"").toUpperCase());
  function list(target,names,values,raw,sensor){
    target.replaceChildren(...Object.entries(names).map(([key,label])=>{
      const on=sensor?Boolean(values[key]):active(values[key]);
      const li=document.createElement("li"); li.dataset.state=on?"on":"off"; li.dataset.signal=key;
      const code=document.createElement("strong"); code.textContent=key;
      const name=document.createElement("span"); name.textContent=label;
      const status=document.createElement("small");
      if(sensor){const val=raw&&raw[key];status.textContent=(on?"Activo":"Inactivo")+(val&&val.valor!==undefined?", "+val.valor+" ADC":"");}
      else status.textContent=String(values[key]||"DETENIDO").toLowerCase().replaceAll("_"," ");
      li.append(code,name,status); return li;
    }));
  }
  function render(){
    if(!root.open) return;
    const live=Boolean(state&&state.etapa&&state.etapa!=="APAGADO");
    const stage=live?state.etapa:steps[index].stage;
    const stepIndex=live?(stageStep[stage]===undefined?0:stageStep[stage]):index;
    const step=steps[stepIndex];
    let s=step.s, a=step.a, x=step.x, y=151;
    if(live){
      if(!["FALLO","EMERGENCIA","REVISION","RECHAZADO","FINALIZADO"].includes(stage)) previousStage=stage;
      if(stage!==lastStage){lastStage=stage;stageStart=performance.now();}
      s=Object.fromEntries(Object.entries(state.sensores||{}).map(([k,v])=>[k,Boolean(v.detecta)]));
      s.vision=Boolean(state.inspection||(state.ia&&state.camara&&state.camara.lista)||["CLASIFICAR","PRESION"].includes(stage));
      s.input_link=!state.emergencia&&stage!=="FALLO";
      a=Object.fromEntries(Object.entries(state.actuadores||{}).map(([k,v])=>[k,v.estado]));
      if(["ESPERA","ESPERA_VISION","ESPERA_RETIRO"].includes(stage)) x=s.IR1?110:80;
      else if(stage==="CENTRADO") x=110+250*Math.min(1,(performance.now()-stageStart)/850);
      else if(stage==="CLASIFICAR") x=360;
      else if(["PRESION","BRAZO_AVANCE","ESPERA_FILM","SOLTAR","BRAZO_RETORNO","ESPERA_GIRO","GIRO","SUJETAR_FILM","CORTE","ESPERA_BAJADA","BAJADA","ESPERA_SALIDA"].includes(stage)){x=477;if(["BRAZO_AVANCE","ESPERA_FILM","SOLTAR","BRAZO_RETORNO","GIRO","SUJETAR_FILM","CORTE"].includes(stage)) y=135;if(stage==="BAJADA") y=135+16*Math.min(1,(performance.now()-stageStart)/500);}
      else if(stage==="SALIDA") x=477+388*Math.min(1,(performance.now()-stageStart)/950);
      else if(stage==="FINALIZADO") x=865;
      else if(["FALLO","EMERGENCIA"].includes(stage)) x=steps[stageStep[previousStage]===undefined?2:stageStep[previousStage]].x;
    }
    if(!live) s.input_link=true;
    $("step-count").textContent=live?"Proceso, etapa "+(stepIndex+1)+" de 6":"Paso "+(index+1)+" de 6";
    $("progress-value").value=stepIndex+1; $("phase").textContent=live?"Estado del controlador":step.phase;
    $("title").textContent=live?(titles[stage]||stage):step.title;
    $("detail").textContent=live?"La estación refleja el estado actual del proceso. "+(state.modo==="csv"?"Las entradas proceden de la secuencia CSV.":"Las entradas se reciben desde el panel de sensores."):step.detail;
    $("mode").textContent=live?"Proceso en vivo":"Vista guiada"; $("mode").dataset.live=String(live);
    const box=$("box"); box.setAttribute("transform","translate("+x+" "+y+")"); box.dataset.wrapped=String(live?Number(state.vueltas||0)>0:stepIndex>=4);
    box.dataset.moving=String(live&&["CENTRADO","SALIDA"].includes(stage));
    const etiqueta = live ? (state.etiqueta || state.categoria || "rojo") : "rojo";
    window.AutoPackStationDiagram?.updateLabel(scene, etiqueta);
    window.AutoPackStationDiagram?.updateStage(scene, stepIndex);
    for(const [key,value] of Object.entries(s)){const node=scene.querySelector('[data-machine="'+key+'"]');if(node)node.dataset.state=value?"on":"off";}
    for(const [key,value] of Object.entries(a)){const node=scene.querySelector('[data-machine="'+key+'"]');if(node)node.dataset.state=active(value)?"on":"off";}
    $("lift").setAttribute("visibility", active(a.AL) ? "visible" : "hidden");
    $("turn").setAttribute("visibility", active(a.ME) ? "visible" : "hidden");
    $("travel").setAttribute("visibility", active(a.MB) ? "visible" : "hidden");
    list($("sensors"),sensors,s,live?state.sensores:null,true); list($("actuators"),actuators,a,null,false);
    $("status").textContent=live?"Proceso activo: "+(titles[stage]||stage)+". Sensores y actuadores sincronizados con la HMI.":step.title+". Vista de referencia sin órdenes al controlador.";
    $("previous").disabled=live||index===0; $("next").disabled=live||index===5; $("reset").disabled=live; $("play").disabled=live||reduced;
  }
  function stop(){if(timer!==null)window.clearInterval(timer);timer=null;$("play").textContent="Reproducir secuencia";$("play").setAttribute("aria-pressed","false");}
  $("previous").addEventListener("click",()=>{if(!state||state.etapa==="APAGADO"){index=Math.max(0,index-1);render();}});
  $("next").addEventListener("click",()=>{if(!state||state.etapa==="APAGADO"){index=Math.min(5,index+1);render();}});
  $("reset").addEventListener("click",()=>{if(!state||state.etapa==="APAGADO"){stop();index=0;render();$("next").focus();}});
  $("play").addEventListener("click",()=>{if(timer!==null){stop();render();return;}if(reduced||(state&&state.etapa!=="APAGADO"))return;if(index===5)index=0;$("play").textContent="Pausar secuencia";$("play").setAttribute("aria-pressed","true");timer=window.setInterval(()=>{if(!root.open||(state&&state.etapa!=="APAGADO")){stop();render();return;}index=index===5?0:index+1;render();},1800);});
  root.addEventListener("toggle",()=>{if(root.open)render();else stop();});
  document.addEventListener("autopack:statechange",event=>{state=event.detail||null;if(root.open){if(state&&state.etapa!=="APAGADO")stop();render();}});
  render();
})();
