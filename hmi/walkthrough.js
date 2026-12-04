(() => {
  const root=document.getElementById("walkthrough");
  if(!root)return;
  const get=id=>document.getElementById(`walkthrough-${id}`);
  const steps=[
    {phase:"Recepción",title:"1. Transporte de entrada",detail:"IR1 detecta la caja y la banda MB la traslada hacia la estación. IR2 confirma que llegó al punto de centrado.",signals:["IR1 · detección de entrada","MB · banda transportadora","IR2 · confirmación de centrado"],x:80},
    {phase:"Posicionamiento",title:"2. Inspección y centrado",detail:"El sistema clasifica la etiqueta seleccionada. Si la inspección permite continuar, IR2 confirma la posición y la banda se detiene.",signals:["Visión · etiqueta conforme","IR2 · caja centrada","MB · banda detenida"],x:240},
    {phase:"Sujeción",title:"3. Elevación de la caja",detail:"SP debe alcanzar el umbral de presión antes de elevar. El actuador AL mantiene la caja en la estación de emplayado.",signals:["SP · presión igual o superior al umbral","AL · elevador","Interbloqueo · no avanzar sin presión"],x:400},
    {phase:"Aplicación",title:"4. Colocación del film",detail:"ST acerca y retira el brazo portapelícula. S1 abre la pinza para liberar el film antes de iniciar el giro.",signals:["ST · brazo de film","S1 · apertura de pinza","SP · sujeción mantenida"],x:560},
    {phase:"Emplayado y corte",title:"5. Vueltas y corte",detail:"ME gira alrededor de la caja. El controlador cuenta los pulsos de IR7 y, al alcanzar el objetivo, S1 sujeta el film y HN realiza el corte temporizado.",signals:["ME · motor de emplaye","IR7 · conteo de vueltas","S1 · pinza cerrada","HN · hilo de corte"],x:720},
    {phase:"Entrega",title:"6. Descenso y salida",detail:"AL desciende la caja. IR2 confirma el retorno a la banda e IR6 detecta la caja en la salida para cerrar el ciclo.",signals:["AL · descenso","IR2 · confirmación de retorno","MB · transporte de salida","IR6 · salida confirmada"],x:880},
  ];
  let index=0;
  function render(){
    const step=steps[index];
    get("step-count").textContent=`Paso ${index+1} de ${steps.length}`;
    get("progress-value").value=index+1;
    get("phase").textContent=step.phase;
    get("title").textContent=step.title;
    get("detail").textContent=step.detail;
    get("signals").replaceChildren(...step.signals.map(signal=>{const item=document.createElement("li");item.textContent=signal;return item;}));
    get("box").setAttribute("transform",`translate(${step.x} 126)`);
    root.querySelectorAll("[data-walkthrough-marker]").forEach(marker=>{
      const markerIndex=Number(marker.dataset.walkthroughMarker);
      marker.dataset.state=markerIndex===index?"current":markerIndex<index?"done":"upcoming";
    });
    get("previous").disabled=index===0;
    get("next").disabled=index===steps.length-1;
    get("next").textContent=index===steps.length-1?"Recorrido completado":"Siguiente paso";
    get("status").textContent=`${step.title}. ${index+1} de ${steps.length}. Recorrido explicativo, sin órdenes al controlador.`;
  }
  get("previous").addEventListener("click",()=>{index=Math.max(0,index-1);render();});
  get("next").addEventListener("click",()=>{index=Math.min(steps.length-1,index+1);render();});
  get("reset").addEventListener("click",()=>{index=0;render();get("next").focus();});
  root.addEventListener("toggle",()=>{if(root.open)render();});
  render();
})();
