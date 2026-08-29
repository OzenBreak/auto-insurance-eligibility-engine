"""
web.py — Interfaz de navegador para el asistente de cotización.

FASE 5.

POR QUÉ EXISTE
--------------
Todo lo anterior corre en terminal, y una terminal excluye a la mayoría de
la gente que usaría esto. Un CSR no abre una consola: abre un navegador.

Esto levanta un servidor local y sirve una página. Se abre con doble clic,
sin instalar nada, sin permisos de administrador. Eso importa porque las
máquinas de GI son Windows y no se puede pedir que instalen dependencias.

CERO DEPENDENCIAS, IGUAL
------------------------
`http.server` de la librería estándar. Nada de Flask ni FastAPI.

SOLO LOCAL, A PROPÓSITO
-----------------------
Escucha en 127.0.0.1, así que solo responde a peticiones de la misma
máquina. No es una decisión de comodidad: exponer un servicio de
cotización a la red sin autenticación sería un problema real.

CÓMO SE USA
    python3 web.py          abre el navegador solo
    python3 web.py --puerto 9000
"""

from __future__ import annotations

import json
import sys
import threading
import webbrowser
from dataclasses import replace as _replace
from http.server import BaseHTTPRequestHandler, HTTPServer

from extractor import MODELO_POR_DEFECTO, extraer, precalentar
from motor import evaluar
from perfil_cliente import PerfilCliente
from poliza import evaluar_poliza, redactar_poliza
from preguntas import PREGUNTAS, parsear_valor, siguiente_campo_pendiente
from reglas_carriers import ORDEN_DE_PREGUNTAS
from reglas_editables import (
    EDITABLES,
    cambiar_regla,
    edicion_habilitada,
    listar_reglas,
    ver_historial,
    verificar_pass,
)
from sesion import fusionar
from traducciones import CAMPOS, _t, redactar, resumen

PUERTO_POR_DEFECTO = 8420
HOST = "127.0.0.1"

# Estado en memoria. No se guarda en disco: al cerrar el servidor la sesión
# desaparece, igual que en la versión de terminal.
CASOS: dict[str, PerfilCliente] = {}
MODELO = MODELO_POR_DEFECTO

# Casos que ya usaron su única oportunidad con el LLM. Es el mismo patrón
# de sesion.py: "slot filling" — una vez que un slot puede llenarse con una
# asignación determinista (una opción cerrada, un número validado), el
# modelo queda bloqueado para ese slot. Ver preguntas.py para el porqué.
USADO_LLM: set[str] = set()


def _pregunta_estructurada(campo: str | None, idioma: str) -> dict | None:
    """Empaqueta la siguiente pregunta para que el frontend dibuje botones
    reales — nada de texto libre para responderla.

    Es la pieza que hace visible el slot filling en la interfaz: el
    navegador recibe tipo + opciones exactas, no una frase para interpretar.
    """
    if campo is None or campo not in PREGUNTAS:
        return None
    tipo, es, en, opciones = PREGUNTAS[campo]
    return {
        "campo": campo,
        "tipo": tipo,
        "texto": es if idioma == "es" else en,
        "opciones": (
            [{"clave": o[0], "texto": o[1 if idioma == "es" else 2]} for o in opciones]
            if tipo == "opcion"
            else None
        ),
    }


PAGINA = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Asistente de cotización</title>
<style>
  /* La paleta sale de la materia: el verde de las placas de Massachusetts,
     el crema del papel de una carpeta de expediente, y un ámbar de
     señalización para lo que un humano tiene que mirar. El color codifica
     estado, nunca decora. */
  :root {
    --tinta:      #14261e;
    --tinta-2:    #4a5a52;
    --placa:      #1a5638;
    --placa-alta: #237a4d;
    --placa-luz:  #e8f1ec;
    --papel:      #f5f4ef;
    --carta:      #ffffff;
    --linea:      #e2dfd6;
    --linea-alta: #cfcabc;
    --ambar:      #9a6207;
    --ambar-luz:  #fdf6e8;
    --rojo:       #8f2f1c;
    --rojo-luz:   #fbeeeb;
    --sombra:     0 1px 2px rgba(20,38,30,.05), 0 4px 14px rgba(20,38,30,.05);
  }
  * { box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; }
  body {
    margin: 0; background: var(--papel); color: var(--tinta);
    font: 15px/1.6 ui-sans-serif, system-ui, "Segoe UI", Roboto, sans-serif;
    -webkit-font-smoothing: antialiased;
  }

  /* ── Encabezado ─────────────────────────────────────────────── */
  header {
    background: var(--placa); color: #fff;
    padding: 0 clamp(16px, 4vw, 32px);
    box-shadow: 0 1px 0 rgba(0,0,0,.08);
  }
  .cabecera {
    max-width: 1120px; margin: 0 auto; height: 58px;
    display: flex; align-items: center; gap: 14px;
  }
  .marca { display: flex; align-items: baseline; gap: 10px; min-width: 0; }
  .marca h1 {
    margin: 0; font-size: 16px; font-weight: 620; letter-spacing: -.005em;
    white-space: nowrap;
  }
  .marca span { font-size: 12.5px; opacity: .68; white-space: nowrap; }
  @media (max-width: 620px) { .marca span { display: none; } }
  .der { margin-left: auto; display: flex; gap: 6px; align-items: center; }
  .seg {
    display: flex; background: rgba(255,255,255,.13); border-radius: 8px;
    padding: 2px;
  }
  .seg span {
    padding: 4px 11px; font-size: 12.5px; border-radius: 6px; cursor: pointer;
    color: rgba(255,255,255,.82); transition: .15s; user-select: none;
  }
  .seg span.on { background: #fff; color: var(--placa); font-weight: 620; }
  .txtbtn {
    background: none; border: 1px solid rgba(255,255,255,.28); color: #fff;
    border-radius: 8px; padding: 6px 13px; font-size: 12.5px; cursor: pointer;
  }
  .txtbtn:hover { background: rgba(255,255,255,.12); }

  /* ── Conductores ────────────────────────────────────────────── */
  .barra {
    background: var(--carta); border-bottom: 1px solid var(--linea);
    padding: 0 clamp(16px, 4vw, 32px);
  }
  .barra-in {
    max-width: 1120px; margin: 0 auto; display: flex; gap: 4px;
    align-items: center; overflow-x: auto; scrollbar-width: none;
  }
  .barra-in::-webkit-scrollbar { display: none; }
  .tab {
    padding: 11px 15px 10px; font-size: 13.5px; cursor: pointer;
    border-bottom: 2px solid transparent; color: var(--tinta-2);
    white-space: nowrap; transition: .12s;
  }
  .tab:hover { color: var(--tinta); }
  .tab.activo {
    color: var(--placa); border-bottom-color: var(--placa); font-weight: 600;
  }
  .tab .n {
    display: inline-block; margin-left: 6px; font-size: 11px;
    background: var(--placa-luz); color: var(--placa); border-radius: 99px;
    padding: 1px 6px; font-weight: 600;
  }
  .mas {
    margin-left: 4px; border: none; background: none; color: var(--tinta-2);
    font-size: 19px; line-height: 1; cursor: pointer; padding: 4px 9px;
    border-radius: 6px;
  }
  .mas:hover { background: var(--placa-luz); color: var(--placa); }

  /* ── Cuerpo ─────────────────────────────────────────────────── */
  main {
    max-width: 1120px; margin: 0 auto;
    padding: 22px clamp(16px, 4vw, 32px) 72px;
  }
  .col { display: grid; grid-template-columns: minmax(0,1fr) 296px; gap: 20px;
         align-items: start; }
  @media (max-width: 900px) { .col { grid-template-columns: 1fr; } }

  .carta {
    background: var(--carta); border: 1px solid var(--linea);
    border-radius: 12px; box-shadow: var(--sombra); margin-bottom: 16px;
    overflow: hidden;
  }
  .carta > .cuerpo { padding: 17px 19px; }
  .rotulo {
    font-size: 11px; text-transform: uppercase; letter-spacing: .1em;
    color: var(--tinta-2); font-weight: 650; margin: 0 0 12px;
  }

  textarea {
    width: 100%; min-height: 82px; resize: vertical; padding: 12px 13px;
    border: 1px solid var(--linea-alta); border-radius: 9px; font: inherit;
    background: var(--carta); color: var(--tinta); transition: .12s;
  }
  textarea::placeholder { color: #a8a396; }
  textarea:focus {
    outline: none; border-color: var(--placa-alta);
    box-shadow: 0 0 0 3px rgba(35,122,77,.13);
  }
  .fila-btn { display: flex; gap: 8px; margin-top: 11px; flex-wrap: wrap;
              align-items: center; }
  button {
    font: inherit; font-size: 14px; font-weight: 560; border-radius: 9px;
    padding: 9px 17px; border: 1px solid var(--placa); background: var(--placa);
    color: #fff; cursor: pointer; transition: .12s;
  }
  button:hover:not(:disabled) { background: var(--placa-alta);
                                border-color: var(--placa-alta); }
  button.sec { background: var(--carta); color: var(--tinta-2);
               border-color: var(--linea-alta); }
  button.sec:hover:not(:disabled) { border-color: var(--placa);
                                    color: var(--placa); background: var(--placa-luz); }
  button:disabled { opacity: .45; cursor: default; }
  .pista { font-size: 12.5px; color: var(--tinta-2); margin-top: 9px; }
  kbd {
    font: inherit; font-size: 11.5px; background: var(--papel);
    border: 1px solid var(--linea-alta); border-bottom-width: 2px;
    border-radius: 5px; padding: 1px 5px;
  }

  /* ── Resultado ──────────────────────────────────────────────── */
  .cambio {
    background: var(--ambar-luz); border-left: 3px solid var(--ambar);
    padding: 9px 13px; font-size: 13.5px; color: #6d4405; margin-bottom: 15px;
    border-radius: 0 7px 7px 0;
  }
  .bloque { margin-bottom: 15px; }
  .bloque:last-child { margin-bottom: 0; }
  .cabeza {
    display: flex; align-items: center; gap: 8px; font-size: 12px;
    text-transform: uppercase; letter-spacing: .07em; font-weight: 650;
    margin-bottom: 7px;
  }
  .punto { width: 7px; height: 7px; border-radius: 99px; flex: none; }
  .verde .punto { background: var(--placa); }  .verde .cabeza { color: var(--placa); }
  .roja  .punto { background: var(--rojo); }   .roja  .cabeza { color: var(--rojo); }
  .ambar .punto { background: var(--ambar); }  .ambar .cabeza { color: var(--ambar); }

  .carriers { display: flex; flex-wrap: wrap; gap: 6px; }
  .pill {
    font-size: 13px; padding: 4px 12px; border-radius: 99px; font-weight: 550;
  }
  .verde .pill { background: var(--placa-luz); color: var(--placa); }
  .roja  .pill { background: var(--rojo-luz);  color: var(--rojo); }
  .ambar .pill { background: var(--ambar-luz); color: var(--ambar); }

  .lineas { font-size: 14px; }
  .lineas .li { padding: 3px 0 3px 14px; position: relative; color: var(--tinta-2); }
  .lineas .li::before {
    content: ""; position: absolute; left: 3px; top: 12px;
    width: 4px; height: 1px; background: var(--linea-alta);
  }
  .lineas .li b { color: var(--tinta); font-weight: 600; }

  .siguiente {
    margin-top: 17px; padding: 12px 15px; background: var(--placa-luz);
    border-radius: 9px; font-weight: 600; color: var(--placa); font-size: 14.5px;
    display: flex; align-items: center; gap: 9px;
  }
  .vacio { color: var(--tinta-2); font-size: 14px; }

  /* ── Panel lateral ──────────────────────────────────────────── */
  .datos { width: 100%; border-collapse: collapse; font-size: 13.5px; }
  .datos tr:not(:last-child) td { border-bottom: 1px solid var(--linea); }
  .datos td { padding: 7px 0; vertical-align: top; }
  .datos td:first-child { color: var(--tinta-2); padding-right: 10px; }
  .datos td.v {
    text-align: right; font-variant-numeric: tabular-nums; font-weight: 570;
    white-space: nowrap;
  }

  input, select {
    width: 100%; padding: 8px 10px; border: 1px solid var(--linea-alta);
    border-radius: 8px; font: inherit; font-size: 14px; background: var(--carta);
    color: var(--tinta); margin-bottom: 9px;
  }
  input:focus, select:focus {
    outline: none; border-color: var(--placa-alta);
    box-shadow: 0 0 0 3px rgba(35,122,77,.13);
  }
  .reglas-txt {
    white-space: pre-wrap; font-size: 13px; line-height: 1.55;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    color: var(--tinta-2); max-height: 380px; overflow: auto;
  }
  .oculto { display: none !important; }

  /* Caja de slot filling: visualmente distinta a la de texto libre, para
     que el cambio de modo (LLM -> determinista) se note sin explicarlo.
     El borde punteado sugiere "elige una opción", no "escribe libre". */
  #cajaSlot {
    border: 1.5px dashed var(--placa-alta);
    background: linear-gradient(180deg, var(--placa-luz) 0%, var(--carta) 60%);
  }
  .slot-texto { font-size: 16px; font-weight: 600; margin: 0 0 14px; }
  #slotOpciones {
    display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 6px;
  }
  .opcion-btn {
    padding: 11px 20px; border-radius: 10px; border: 1.5px solid var(--placa);
    background: var(--carta); color: var(--placa); font-weight: 600;
    font-size: 14.5px; cursor: pointer; transition: .12s;
  }
  .opcion-btn:hover { background: var(--placa); color: #fff; }
  .slot-input-fila { display: flex; gap: 8px; align-items: center; }
  .slot-input-fila input { margin-bottom: 0; max-width: 220px; }
  .slot-input-fila button {
    padding: 9px 18px; white-space: nowrap;
  }
  .cargando { color: var(--tinta-2); font-style: italic; }
  .cargando::after {
    content: ""; display: inline-block; width: 4px; height: 4px;
    margin-left: 5px; border-radius: 99px; background: var(--tinta-2);
    animation: late 1s ease-in-out infinite;
  }
  @keyframes late { 0%,100% { opacity: .25; } 50% { opacity: 1; } }
</style>
</head>
<body>
<header>
  <div class="cabecera">
    <div class="marca">
      <h1 id="tTitulo">Asistente de cotización</h1>
      <span>Personal Auto · Massachusetts</span>
    </div>
    <div class="der">
      <div class="seg">
        <span class="on" id="es" onclick="idioma('es')">ES</span>
        <span id="en" onclick="idioma('en')">EN</span>
      </div>
      <button class="txtbtn" onclick="verReglas()" id="tReglas">Reglas</button>
    </div>
  </div>
</header>

<div class="barra"><div class="barra-in" id="tabs"></div></div>

<main>
  <div class="col">
    <div>
      <div class="carta" id="cajaLibre"><div class="cuerpo">
        <p class="rotulo" id="tDescribe">Describe al cliente</p>
        <textarea id="txt" rows="3"
          onkeydown="if(event.key==='Enter'&&(event.ctrlKey||event.metaKey))enviar()"></textarea>
        <div class="fila-btn">
          <button onclick="enviar()" id="tEvaluar">Evaluar</button>
          <button class="sec" onclick="verPoliza()" id="tPoliza">Ver póliza</button>
          <button class="sec" onclick="borrar()" id="tBorrar">Borrar caso</button>
        </div>
        <div class="pista"><kbd>Ctrl</kbd> + <kbd>Enter</kbd> <span id="tPista">para evaluar. Cada mensaje se suma al anterior.</span></div>
      </div></div>

      <div class="carta oculto" id="cajaSlot"><div class="cuerpo">
        <p class="rotulo" id="tSlotRotulo">Siguiente dato</p>
        <p class="slot-texto" id="slotTexto"></p>
        <div id="slotOpciones"></div>
        <p class="pista" id="slotAviso"></p>
        <div class="fila-btn">
          <button class="sec" onclick="volverATexto()" id="tVolverTexto">Escribir en texto libre</button>
          <button class="sec" onclick="verPoliza()" id="tPoliza2">Ver póliza</button>
          <button class="sec" onclick="borrar()" id="tBorrar2">Borrar caso</button>
        </div>
      </div></div>

      <div class="carta"><div class="cuerpo">
        <p class="rotulo" id="tResultado">Resultado</p>
        <div id="salida"><p class="vacio" id="tVacio">Escribe la descripción del cliente para empezar.</p></div>
      </div></div>
    </div>

    <div>
      <div class="carta"><div class="cuerpo">
        <p class="rotulo" id="tPerfil">Lo que se sabe</p>
        <table class="datos"><tbody id="perfil"></tbody></table>
        <p class="vacio" id="tNada">Todavía nada.</p>
      </div></div>
    </div>
  </div>

  <div class="carta oculto" id="cajaReglas"><div class="cuerpo">
    <p class="rotulo" id="tReglasTit">Reglas vigentes</p>
    <div class="reglas-txt" id="salidaReglas"></div>
    <div id="editor" class="oculto" style="margin-top:15px;padding-top:15px;border-top:1px solid var(--linea)">
      <input type="password" id="pass" placeholder="Contraseña">
      <select id="carrier"></select>
      <select id="campo"></select>
      <input id="valor" placeholder="Valor nuevo">
      <button onclick="guardarRegla()" id="tGuardar">Guardar cambio</button>
      <p class="pista" id="msgRegla"></p>
    </div>
    <div class="fila-btn">
      <button class="sec" onclick="toggleEditor()" id="tEditar">Modificar una regla</button>
      <button class="sec" onclick="verHistorial()" id="tHist">Historial</button>
    </div>
  </div></div>
</main>

<script>
let LANG='es', ACTIVO='cliente';

const T = {
 es:{titulo:'Asistente de cotización',describe:'Describe al cliente',resultado:'Resultado',
     perfil:'Lo que se sabe',reglasTit:'Reglas vigentes',reglas:'Reglas',evaluar:'Evaluar',
     poliza:'Ver póliza',borrar:'Borrar caso',editar:'Modificar una regla',hist:'Historial',
     guardar:'Guardar cambio',vacio:'Escribe la descripción del cliente para empezar.',
     nada:'Todavía nada.',pista:'para evaluar. Cada mensaje se suma al anterior.',
     pensando:'Evaluando',nombre:'Nombre del conductor',
     volverTexto:'Escribir en texto libre', noEntendi:'No entendí esa respuesta, intenta de nuevo.',
     ph:'Cliente de 8 years MA, 2 carros, no hacen uber, 1 claim de 5420'},
 en:{titulo:'Quoting assistant',describe:'Describe the customer',resultado:'Result',
     perfil:'What we know',reglasTit:'Current rules',reglas:'Rules',evaluar:'Evaluate',
     poliza:'View policy',borrar:'Clear case',editar:'Modify a rule',hist:'History',
     guardar:'Save change',vacio:'Describe the customer to begin.',
     nada:'Nothing yet.',pista:'to evaluate. Each message adds to the previous one.',
     pensando:'Evaluating',nombre:'Driver name',
     volverTexto:'Switch to free text', noEntendi:"Didn't catch that, try again.",
     ph:'Customer with 8 years MA license, 2 cars, no uber, 1 claim of 5420'}
};

function idioma(l){
  LANG=l; es.classList.toggle('on',l==='es'); en.classList.toggle('on',l==='en');
  const t=T[l];
  tTitulo.textContent=t.titulo; tDescribe.textContent=t.describe;
  tResultado.textContent=t.resultado; tPerfil.textContent=t.perfil;
  tReglasTit.textContent=t.reglasTit; tReglas.textContent=t.reglas;
  tEvaluar.textContent=t.evaluar; tPoliza.textContent=t.poliza;
  tBorrar.textContent=t.borrar; tEditar.textContent=t.editar;
  tHist.textContent=t.hist; tGuardar.textContent=t.guardar;
  tPista.textContent=t.pista; tNada.textContent=t.nada; txt.placeholder=t.ph;
  tVolverTexto.textContent=t.volverTexto; tPoliza2.textContent=t.poliza;
  tBorrar2.textContent=t.borrar;
  document.documentElement.lang=l; refrescar();
}

async function api(ruta,datos){
  const r=await fetch(ruta,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({...datos,idioma:LANG,caso:ACTIVO})});
  return r.json();
}

/* El texto del motor se convierte en bloques con color por estado. El
   color codifica: verde colocable, rojo fuera, ámbar requiere revisión. */
function render(txt){
  const L=txt.split('\n'); let h=''; let b=null;
  const abrir=(cls,tit)=>{ cerrar();
    b='<div class="bloque '+cls+'"><div class="cabeza"><span class="punto"></span>'+tit+'</div>'; };
  const cerrar=()=>{ if(b){h+=b+'</div>'; b=null;} };
  const pills=(s)=>'<div class="carriers">'+s.split(/,| y | and /)
    .map(x=>x.trim()).filter(Boolean).map(x=>'<span class="pill">'+x+'</span>').join('')+'</div>';

  for(let i=0;i<L.length;i++){
    const l=L[i], t=l.trim();
    if(!t) continue;
    let m;
    if(m=t.match(/^(Listo para cotizar|Ready to quote|Entra en|Eligible with):\s*(.+)$/)){
      abrir('verde',m[1]); b+=pills(m[2]); cerrar(); continue; }
    if(m=t.match(/^(Con condiciones|With conditions):\s*(.+)$/)){
      abrir('ambar',m[1]); b+='<div class="lineas"><div class="li">'+m[2]+'</div></div>'; cerrar(); continue; }
    if(m=t.match(/^(No se puede cotizar en|Cannot quote with|Fuera de|Not eligible with)[:\s]/)){
      abrir('roja',m[1]);
      const items=[]; let j=i+1;
      while(j<L.length && L[j].startsWith('  ') && L[j].trim()){ items.push(L[j].trim()); j++; }
      if(items.length){ b+='<div class="lineas">'+items.map(x=>{
        const p=x.split(' — '); return '<div class="li"><b>'+p[0]+'</b>'+(p[1]?' — '+p[1]:'')+'</div>';
      }).join('')+'</div>'; i=j-1; } else { b+=pills(t.replace(/^[^:]+:\s*/,'')); }
      cerrar(); continue; }
    if(m=t.match(/^(Para determinar si califica en|To determine eligibility for)(.+?)(se necesita saber|we need to know):?$/)){
      abrir('ambar',m[3]==='se necesita saber'?'Falta para':'Needed for'); b+=pills(m[2]);
      if(L[i+1]&&L[i+1].trim()){ b+='<div class="lineas" style="margin-top:6px">'+L[++i].trim()+'</div>'; }
      cerrar(); continue; }
    if(m=t.match(/^(Datos básicos que faltan|Basic information still missing|Antes de cotizar hay que confirmar|Before quoting, confirm)[:\s]+(.+)$/)){
      abrir('ambar',m[1]); b+='<div class="lineas">'+m[2]+'</div>'; cerrar(); continue; }
    if(m=t.match(/^(Para revisar|For review)/)){
      abrir('ambar',m[1]);
      let j=i+1; const it=[];
      while(j<L.length&&L[j].trim().startsWith('·')){ it.push(L[j].trim().replace(/^·\s*/,'')); j++; }
      b+='<div class="lineas">'+it.map(x=>'<div class="li">'+x+'</div>').join('')+'</div>';
      i=j-1; cerrar(); continue; }
    if(t.startsWith('→')){ cerrar(); h+='<div class="siguiente">'+t+'</div>'; continue; }
    cerrar(); h+='<div class="bloque"><div class="lineas">'+t+'</div></div>';
  }
  cerrar(); return h||'<p class="vacio">'+T[LANG].vacio+'</p>';
}

async function enviar(){
  const texto=txt.value.trim(); if(!texto) return;
  salida.innerHTML='<span class="cargando">'+T[LANG].pensando+'</span>';
  tEvaluar.disabled=true;
  const r=await api('/api/mensaje',{texto});
  tEvaluar.disabled=false;
  if(r.error){ salida.innerHTML='<div class="cambio">'+r.error+'</div>'; return; }
  txt.value='';
  salida.innerHTML=(r.cambios?'<div class="cambio">'+r.cambios+'</div>':'')+render(r.resumen);
  pintaPerfil(r.perfil); pintaTabs(r.casos,r.conteos);
  pintaSlot(r.pregunta);
}

async function verPoliza(){ const r=await api('/api/poliza',{}); salida.innerHTML=render(r.texto); }
async function borrar(){ const r=await api('/api/borrar',{});
  pintaPerfil({}); pintaTabs(r.casos,r.conteos);
  salida.innerHTML='<p class="vacio">'+T[LANG].vacio+'</p>';
  pintaSlot(null); }
async function nuevoCaso(){ const n=prompt(T[LANG].nombre); if(!n) return;
  const r=await api('/api/nuevo',{nombre:n}); ACTIVO=n;
  pintaTabs(r.casos,r.conteos); pintaPerfil({});
  salida.innerHTML='<p class="vacio">'+T[LANG].vacio+'</p>';
  pintaSlot(null); }
async function refrescar(){ const r=await api('/api/estado',{});
  pintaPerfil(r.perfil); pintaTabs(r.casos,r.conteos);
  salida.innerHTML=r.resumen?render(r.resumen):'<p class="vacio">'+T[LANG].vacio+'</p>';
  pintaSlot(r.pregunta||null); }

/* ── SLOT FILLING ──────────────────────────────────────────────────
   Tras el primer mensaje, el modelo queda bloqueado para este caso.
   Todo lo que falte se pregunta con botones, sí/no o un numero validado
   -- cero texto libre, cero riesgo de que el modelo confunda un campo
   con otro. Es el mismo patron que usan los frameworks de dialogo
   orientado a tareas (slot filling): un LLM solo interviene donde no
   hay una asignacion determinista disponible. */
function pintaSlot(pregunta){
  if(!pregunta){ cajaSlot.classList.add('oculto'); cajaLibre.classList.remove('oculto'); return; }
  cajaLibre.classList.add('oculto');
  cajaSlot.classList.remove('oculto');
  slotTexto.textContent=pregunta.texto;
  slotAviso.textContent='';
  const campo=pregunta.campo;

  // Template literals (backticks) en vez de concatenacion con comillas
  // anidadas: con onclick="responderSlot('x','y')" dentro de un string
  // JS que a su vez esta dentro de otro string, era muy facil que un
  // backslash de escape quedara mal puesto. Los backticks lo evitan.
  if(pregunta.tipo==='opcion'){
    slotOpciones.innerHTML=pregunta.opciones.map(o=>
      `<button class="opcion-btn" onclick="responderSlot('${campo}','${o.clave}')">${o.texto}</button>`
    ).join('');
    return;
  }
  if(pregunta.tipo==='sino'){
    const si=LANG==='es'?'Sí':'Yes', no='No';
    slotOpciones.innerHTML=
      `<button class="opcion-btn" onclick="responderSlot('${campo}','si')">${si}</button>`+
      `<button class="opcion-btn" onclick="responderSlot('${campo}','no')">${no}</button>`;
    return;
  }
  // entero / numero / duracion_meses / duracion_dias: un input + boton.
  const ph = pregunta.tipo.startsWith('duracion')
    ? (LANG==='es' ? "24, '2 años', '18 meses'" : "24, '2 years', '18 months'")
    : (LANG==='es' ? 'Número' : 'Number');
  slotOpciones.innerHTML=
    `<div class="slot-input-fila">
       <input id="slotValor" placeholder="${ph}"
         onkeydown="if(event.key==='Enter')responderSlotInput('${campo}')">
       <button onclick="responderSlotInput('${campo}')">${T[LANG].evaluar}</button>
     </div>`;
  setTimeout(()=>{ const el=document.getElementById('slotValor'); if(el) el.focus(); }, 30);
}

async function responderSlot(campo, valor){
  const r=await api('/api/slot',{campo, valor});
  await _tras_slot(r);
}
async function responderSlotInput(campo){
  const el=document.getElementById('slotValor');
  const valor=el?el.value.trim():'';
  if(!valor) return;
  const r=await api('/api/slot',{campo, valor});
  await _tras_slot(r);
}
async function _tras_slot(r){
  if(r.no_entendido){
    slotAviso.textContent=T[LANG].noEntendi;
    pintaSlot(r.pregunta);
    return;
  }
  salida.innerHTML=render(r.resumen);
  pintaPerfil(r.perfil); pintaTabs(r.casos,r.conteos);
  pintaSlot(r.pregunta||null);
}
function volverATexto(){ cajaSlot.classList.add('oculto'); cajaLibre.classList.remove('oculto'); }

function pintaTabs(casos,conteos){
  tabs.innerHTML=casos.map(c=>'<div class="tab'+(c===ACTIVO?' activo':'')+
    '" onclick="irA(\''+c+'\')">'+c+
    ((conteos&&conteos[c])?'<span class="n">'+conteos[c]+'</span>':'')+'</div>').join('')+
    '<button class="mas" onclick="nuevoCaso()" title="'+T[LANG].nombre+'">+</button>';
}
function irA(c){ ACTIVO=c; refrescar(); }

function pintaPerfil(p){
  const f=Object.entries(p);
  tNada.style.display=f.length?'none':'block';
  perfil.innerHTML=f.map(([k,v])=>'<tr><td>'+k+'</td><td class="v">'+v+'</td></tr>').join('');
}

async function verReglas(){
  const c=cajaReglas; c.classList.toggle('oculto');
  if(!c.classList.contains('oculto')){
    const r=await api('/api/reglas',{});
    salidaReglas.textContent=r.texto;
    carrier.innerHTML=r.carriers.map(x=>'<option>'+x+'</option>').join('');
    campo.innerHTML=r.campos.map(x=>'<option value="'+x[0]+'">'+x[1]+'</option>').join('');
    tEditar.disabled=!r.editable;
    c.scrollIntoView({behavior:'smooth',block:'nearest'});
  }
}
function toggleEditor(){ editor.classList.toggle('oculto'); }
async function guardarRegla(){
  const r=await api('/api/cambiar',{pass:pass.value,carrier:carrier.value,
    campo:campo.value,valor:valor.value});
  msgRegla.textContent=r.mensaje;
  if(r.ok){ const q=await api('/api/reglas',{}); salidaReglas.textContent=q.texto; valor.value=''; }
}
async function verHistorial(){ const r=await api('/api/historial',{}); salidaReglas.textContent=r.texto; }

idioma('es');
</script>
</body>
</html>
"""


def _perfil_visible(p: PerfilCliente, idioma: str) -> dict[str, str]:
    """Solo los campos que ya se conocen, con etiqueta legible."""
    from dataclasses import fields

    out: dict[str, str] = {}
    for f in fields(PerfilCliente):
        if f.name == "id_caso":
            continue
        v = getattr(p, f.name)
        if v is None:
            continue
        texto = v.value if hasattr(v, "value") else v
        if isinstance(v, bool):
            texto = ("sí" if v else "no") if idioma == "es" else ("yes" if v else "no")
        out[_t(CAMPOS, f.name, idioma)] = str(texto)
    return out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        """Silencio. El log por petición no aporta y ensucia la terminal."""

    def _json(self, datos: dict) -> None:
        cuerpo = json.dumps(datos, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self) -> None:
        cuerpo = PAGINA.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_POST(self) -> None:
        largo = int(self.headers.get("Content-Length", 0))
        try:
            datos = json.loads(self.rfile.read(largo) or b"{}")
        except json.JSONDecodeError:
            datos = {}

        idioma = datos.get("idioma", "es")
        caso = datos.get("caso", "cliente")
        CASOS.setdefault(caso, PerfilCliente(id_caso=caso))
        ruta = self.path

        if ruta == "/api/estado":
            perfil = CASOS[caso]
            # El resumen solo se muestra si ya se sabe algo. Con un perfil
            # vacío, listar los 8 carriers como "falta información" no dice
            # nada y llena la pantalla antes de que el usuario escriba.
            conocido = bool(_perfil_visible(perfil, idioma))
            self._json({
                "perfil": _perfil_visible(perfil, idioma),
                "casos": list(CASOS),
                "conteos": {
                    n: len(_perfil_visible(c, idioma)) for n, c in CASOS.items()
                },
                "resumen": resumen(evaluar(perfil), idioma) if conocido else "",
            })
            return

        if ruta == "/api/mensaje":
            # SLOT FILLING: si este caso ya usó el LLM, el texto libre ya
            # no aplica — el frontend debería estar mostrando botones, no
            # este cuadro. Se responde igual por si acaso, mandando a la
            # pregunta estructurada en vez de tocar el modelo de nuevo.
            if caso in USADO_LLM:
                pendiente = siguiente_campo_pendiente(CASOS[caso], ORDEN_DE_PREGUNTAS)
                self._json({
                    "resumen": resumen(evaluar(CASOS[caso]), idioma),
                    "perfil": _perfil_visible(CASOS[caso], idioma),
                    "casos": list(CASOS),
                    "conteos": {
                        n: len(_perfil_visible(c, idioma)) for n, c in CASOS.items()
                    },
                    "pregunta": _pregunta_estructurada(pendiente, idioma),
                    "modo_slot": True,
                })
                return

            res = extraer(datos.get("texto", ""), MODELO, id_caso=caso)
            if res.hubo_error:
                self._json({"error": res.error})
                return
            fusionado, agregados, actualizados = fusionar(CASOS[caso], res.perfil)
            CASOS[caso] = fusionado
            USADO_LLM.add(caso)
            partes = []
            if agregados:
                etiqueta = "Agregado" if idioma == "es" else "Added"
                campos = ", ".join(_t(CAMPOS, c, idioma) for c in agregados)
                partes.append(f"{etiqueta}: {campos}")
            for cambio in actualizados:
                campo, valores = cambio.split(":", 1)
                etiqueta = "Actualicé" if idioma == "es" else "Updated"
                partes.append(f"{etiqueta} {_t(CAMPOS, campo, idioma)}:{valores}")
            pendiente = siguiente_campo_pendiente(fusionado, ORDEN_DE_PREGUNTAS)
            self._json({
                "resumen": resumen(evaluar(fusionado), idioma),
                "detalle": redactar(evaluar(fusionado), idioma),
                "perfil": _perfil_visible(fusionado, idioma),
                "casos": list(CASOS),
                "conteos": {
                    n: len(_perfil_visible(c, idioma)) for n, c in CASOS.items()
                },
                "cambios": " · ".join(partes),
                "pregunta": _pregunta_estructurada(pendiente, idioma),
                "modo_slot": True,
            })
            return

        if ruta == "/api/slot":
            # Responde la pregunta estructurada. CERO llamada al modelo:
            # se parsea con preguntas.parsear_valor, que solo acepta el
            # tipo exacto que el campo espera.
            campo = datos.get("campo", "")
            valor_txt = datos.get("valor", "")
            if campo not in PREGUNTAS:
                self._json({"error": "campo desconocido"})
                return
            valor = parsear_valor(campo, valor_txt)
            if valor is None:
                pendiente = campo
                self._json({
                    "error": None,
                    "no_entendido": True,
                    "pregunta": _pregunta_estructurada(pendiente, idioma),
                })
                return
            CASOS[caso] = _replace(CASOS[caso], **{campo: valor})  # type: ignore[arg-type]
            siguiente = siguiente_campo_pendiente(CASOS[caso], ORDEN_DE_PREGUNTAS)
            self._json({
                "resumen": resumen(evaluar(CASOS[caso]), idioma),
                "detalle": redactar(evaluar(CASOS[caso]), idioma),
                "perfil": _perfil_visible(CASOS[caso], idioma),
                "casos": list(CASOS),
                "conteos": {
                    n: len(_perfil_visible(c, idioma)) for n, c in CASOS.items()
                },
                "pregunta": _pregunta_estructurada(siguiente, idioma),
            })
            return

        if ruta == "/api/poliza":
            self._json({"texto": redactar_poliza(evaluar_poliza(CASOS), idioma)})
            return

        if ruta == "/api/nuevo":
            nombre = (datos.get("nombre") or "").strip() or "cliente"
            CASOS[nombre] = PerfilCliente(id_caso=nombre)
            USADO_LLM.discard(nombre)
            self._json({
                "casos": list(CASOS),
                "conteos": {
                    n: len(_perfil_visible(c, idioma)) for n, c in CASOS.items()
                },
            })
            return

        if ruta == "/api/borrar":
            CASOS[caso] = PerfilCliente(id_caso=caso)
            USADO_LLM.discard(caso)
            self._json({
                "casos": list(CASOS),
                "conteos": {
                    n: len(_perfil_visible(c, idioma)) for n, c in CASOS.items()
                },
            })
            return

        if ruta == "/api/reglas":
            from reglas_carriers import CARRIERS

            self._json({
                "texto": listar_reglas(None, idioma),
                "carriers": [c.nombre for c in CARRIERS],
                "campos": [[k, v[idioma]] for k, v in EDITABLES.items()],
                "editable": edicion_habilitada(),
            })
            return

        if ruta == "/api/cambiar":
            if not verificar_pass(datos.get("pass", "")):
                msg = "Contraseña incorrecta" if idioma == "es" else "Wrong password"
                self._json({"ok": False, "mensaje": msg})
                return
            r = cambiar_regla(
                datos.get("carrier", ""),
                datos.get("campo", ""),
                datos.get("valor", ""),
                idioma,
            )
            self._json({"ok": r.ok, "mensaje": r.mensaje})
            return

        if ruta == "/api/historial":
            self._json({"texto": ver_historial(idioma)})
            return

        self._json({"error": "ruta desconocida"})


def main() -> int:
    global MODELO

    puerto = PUERTO_POR_DEFECTO
    for i, a in enumerate(sys.argv):
        if a == "--puerto" and i + 1 < len(sys.argv):
            puerto = int(sys.argv[i + 1])
        if a.startswith("--modelo="):
            MODELO = a.split("=", 1)[1]

    CASOS["cliente"] = PerfilCliente(id_caso="cliente")

    print(f"\n  Cargando el modelo ({MODELO})...", flush=True)
    print("  Modelo listo." if precalentar(MODELO) else "  Ollama no responde.")

    url = f"http://{HOST}:{puerto}"
    print(f"\n  Abriendo {url}")
    print("  Ctrl+C para cerrar.\n")

    servidor = HTTPServer((HOST, puerto), Handler)
    threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\n  Listo.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
