"use strict";
import {pickSurface, regionAt, resizeRegion, validateRegions, boxesOverlap, clipToBox} from "./region-selection.mjs";
const $ = id => document.getElementById(id);
let token = "", current = null, report = null, view = null, timer = null;
let yaw = -.65, pitch = .65, zoom = 1, drag = null, frame = null;
let selectionMode = "rotate", regionUndo = [], projectedView = null, jobBusy = false, regionOverlays = null;
const fmt = (x, digits=2) => x == null ? "—" : Number(x).toLocaleString(undefined, {maximumFractionDigits: digits});
function element(tag, text, cls) { const el = document.createElement(tag); if(text != null) el.textContent = text; if(cls) el.className=cls; return el; }
function notice(message, error=false) { $("notice").textContent=message; $("notice").className=error ? "error" : ""; }
async function api(path, options={}) {
  const response=await fetch(path,{...options,headers:{"X-Engineering-Token":token,...options.headers}});
  if(!response.ok) { let error; try { error=await response.json(); } catch {} throw new Error(error?.error || `Local request failed (${response.status})`); }
  return response;
}
async function json(path, options) { return (await api(path,options)).json(); }
function act(fn) { return async event => { event?.preventDefault(); try { await fn(event); } catch(error) { notice(error.message,true); } }; }
function busy(running) { jobBusy=running; for(const id of ["analyze","select-part","nonplanar"]) $(id).disabled=running || !current; $("upload").querySelector("button").disabled=running; updateSelectionControls(); }
function vec(id) { const value=$(id).value.split(",").map(Number); if(value.length!==3 || !value.every(Number.isFinite)) throw new Error("Force requires three finite comma-separated numbers"); return value; }
function config(action) {
  const fixed=readRegions("fixed"),loaded=readRegions("loaded");
  const changedPart=report && Number($("component").value)!==report.selectedComponent;
  if(action==="analyze" && (!view || view.paths || changedPart)) throw new Error("Inspect the selected part in model coordinates before selecting regions and solving.");
  if(action==="analyze" && (!fixed.length || !loaded.length)) throw new Error("Click the model to add at least one fixed region and one load region.");
  return {sourceJob:current,action,component:Number($("component").value),elasticModulusMPa:Number($("elastic").value),
    poissonRatio:Number($("poisson").value),meshSizeMm:Number($("mesh").value),forceN:vec("force"),
    fixedRegions:changedPart ? [] : fixed,loadRegions:changedPart ? [] : loaded,boundaryReviewed:!changedPart && $("reviewed").checked,
    assumptions:$("assumptions").value,orientation:$("orientation").value,material:$("material").value};
}
async function run(action) {
  if(!current) throw new Error("Upload a model first");
  if(action==="analyze" && !$("reviewed").checked) throw new Error("Review and acknowledge the support/load regions before solving");
  const request=config(action); busy(true);
  try { const result=await json("/api/run",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(request)}); current=result.id; watch(); }
  catch(error) {busy(false);throw error;}
}
$("upload").addEventListener("submit",act(async()=>{
  const file=$("file").files[0]; if(!file) throw new Error("Choose an STL or OBJ file");
  if(file.size>32*1024*1024) throw new Error("Upload limit is 32 MB");
  const ext=file.name.split(".").pop().toLowerCase(); busy(true);
  try { const result=await json(`/api/upload?format=${encodeURIComponent(ext)}&unit=${$("unit").value}`,{method:"POST",body:file});
    current=result.id; report=null; view=null; projectedView=null; regionOverlays=null; $("reviewed").checked=false; requestDraw(); watch();
  } catch(error) {busy(false);throw error;}
}));
for(const [id,action] of [["analyze","analyze"],["nonplanar","nonplanar"],["select-part","inspect"]]) $(id).addEventListener("click",act(()=>run(action)));
$("cancel").addEventListener("click",act(async()=>{await json("/api/cancel",{method:"POST"});notice("Cancellation requested. Saved source files remain available.");await history();}));
$("refresh").addEventListener("click",act(history));
$("shutdown").addEventListener("click",act(async()=>{await json("/api/shutdown",{method:"POST"});clearTimeout(timer);busy(true);$("connection").textContent="WORKBENCH STOPPED";notice("Local workbench stopped. Saved jobs remain on disk. Use start.ps1 to reopen it.");}));
async function watch() {
  clearTimeout(timer);
  try {
    const status=await json(`/api/jobs/${current}/status.json`);
    notice(`${status.state}: ${status.stage || "waiting for worker"}${status.error ? " — "+status.error : ""}`,status.state==="failed");
    if(["queued","running"].includes(status.state)) {busy(true);timer=setTimeout(watch,2500);return;}
    busy(false); await history();
    if(status.state==="complete") await openJob(current);
    else {view=null;report=null;requestDraw();$("empty-view").hidden=false;$("empty-view").textContent="Job did not complete — inspect the log or re-upload the model";
      for(const id of ["analyze","nonplanar"])$(id).disabled=true;
      $("downloads").replaceChildren();downloadButton("Worker log","worker.log");downloadButton("Retained inputs","request.json");}
  } catch(error) {busy(false);notice(error.message,true);}
}
async function openJob(id) {
  clearTimeout(timer); current=id; busy(true); setSelectionMode("rotate");
  try {
  const status=await json(`/api/jobs/${id}/status.json`);
  if(status.state!=="complete") {await watch();return;}
  [report,view]=await Promise.all([json(`/api/jobs/${id}/report.json`),json(`/api/jobs/${id}/view.json`)]);
  const request=await json(`/api/jobs/${id}/request.json`);
  $("component").replaceChildren(...report.afterExactUnion.components.map(c=>{const option=element("option",`Part ${c.index+1} · ${fmt(c.volumeMm3/1000,1)} cm³`);option.value=c.index;return option;}));
  $("component").value=report.selectedComponent;
  $("geometry").replaceChildren(element("div",`${report.original.faces.toLocaleString()} triangles · ${report.original.watertight ? "closed mesh" : "open mesh"}`),
    element("div",`${report.afterExactUnion.components.length} connected parts after exact union`),
    element("div",`Assembly: ${report.original.dimensions.map(v=>fmt(v,1)).join(" × ")} mm`));
  if(request.fixedRegions) {
    for(const [id,key] of [["fixed","fixedRegions"],["loaded","loadRegions"]]) $(id).value=JSON.stringify(request[key]);
    $("force").value=request.forceN.join(", "); $("elastic").value=request.elasticModulusMPa; $("poisson").value=request.poissonRatio;
    $("mesh").value=request.meshSizeMm; $("assumptions").value=request.assumptions; $("orientation").value=request.orientation; $("material").value=request.material;
  } else {
    $("fixed").value="[]"; $("loaded").value="[]";
    notice("Geometry loaded. Choose Fixed or Load above the viewer, then click the model to place a region.");
  }
  regionUndo=[]; regionOverlays=null; projectedView=null;
  $("region-results-note").hidden=true;
  $("reviewed").checked=false; $("empty-view").hidden=true; $("view-title").textContent=`Part ${report.selectedComponent+1} · ${report.analysis ? "finite-element field" : "connected geometry"}`;
  $("results").replaceChildren();
  if(report.analysis) {
    const a=report.analysis;
    for(const [label,value,unit] of [["Maximum displacement",a.maxDisplacementMm,"mm"],["Volume-weighted p95 stress",a.volumeWeightedP95VonMisesMPa,"MPa"],["Peak element stress",a.maxVonMisesMPa,"MPa"]]) {
      const card=element("div",null,"metric");card.append(element("span",label),element("strong",fmt(value,3)),element("span",unit));$("results").append(card);
    }
    const quality=a.meshQuality ? ` ${a.meshQuality.elementsBelowPointOne} elements have mean-ratio quality below 0.1.` : "";
    notice(`Reference solution: ${a.nodes.toLocaleString()} nodes, ${a.tetrahedra.toLocaleString()} tetrahedra. Free-node equilibrium residual ${a.relativeFreeResidual.toExponential(2)}.${quality} Physical strength and mesh convergence remain unverified.`);
    $("display").value="stress";
  } else {$("results").append(element("p","No FEA in this job. Earlier analyses remain in saved history.","hint"));$("display").value="regions";}
  $("orientations").replaceChildren(...report.orientations.map(c=>{const tr=element("tr");for(const value of [c.id,fmt(c.layerTensionP95MPa,3),fmt(c.layerShearP95MPa,3),`${fmt(c.downwardSurfaceMm2,0)} mm²`,c.fitsP1SWith5mmMargin ? "Fits" : "No"]) tr.append(element("td",value));return tr;}));
  $("downloads").replaceChildren();downloadButton("Analysis report","report.json");downloadButton("Selected STL","selected.stl");downloadButton("Inputs & assumptions","request.json");
  if(report.analysis) {downloadButton("Tetrahedral mesh","volume.msh");downloadButton("Stress field data","fields.npz");}
  if(report.nonplanar.pathCount!=null) {
    $("view-title").textContent="XYZ research paths · print coordinates";
    downloadButton("XYZ research paths","paths.json");$("nonplanar-result").textContent=`${report.nonplanar.pathCount} sparse surface paths; ${report.nonplanar.segmentsWithZChange ?? "unknown"} segments with Z change; ${report.nonplanar.rejectedTransitions} broken or missing transitions. Preview only; toolhead clearance and extrusion are unresolved.`;
  } else $("nonplanar-result").textContent="No executable nonplanar G-code is produced.";
  busy(false); renderRegionLists(); zoom=1;draw();
  } catch(error) {
    view=null; report=null; projectedView=null; regionOverlays=null; busy(false); requestDraw();
    for(const id of ["analyze","nonplanar"])$(id).disabled=true;
    throw error;
  }
}

function readRegions(kind) {
  try { return validateRegions(JSON.parse($(kind).value)); }
  catch(error) { throw new Error(`${kind==="fixed" ? "Fixed" : "Load"} regions: ${error instanceof SyntaxError ? "invalid JSON in Advanced coordinates." : error.message}`); }
}
function selectionAvailable() {
  return !!view && !view.paths && !jobBusy && report && Number($("component").value)===report.selectedComponent;
}
function updateSelectionControls() {
  const available=selectionAvailable();
  for(const button of document.querySelectorAll("[data-select]")) {
    button.disabled=button.dataset.select!=="rotate" && !available;
    button.setAttribute("aria-pressed",String(button.dataset.select===selectionMode));
  }
  $("region-size").disabled=!available;
  $("undo-region").disabled=!available || !regionUndo.length;
  for(const kind of ["fixed","loaded"]) {
    $(kind).disabled=jobBusy || !!view?.paths;
    $("clear-"+kind).disabled=!available || $(kind).value.trim()==="[]";
    for(const input of $(kind+"-list").querySelectorAll("input,button")) input.disabled=!available;
  }
  $("canvas").dataset.selection=available ? selectionMode : "rotate";
  $("selection-help").textContent=view?.paths ? "XYZ previews use print coordinates. Open an inspect or analyze job to select regions on the original model." :
    !available ? "Inspect a model to enable region selection." : selectionMode==="rotate" ?
    "Choose Fixed or Load, then click a visible surface. Drag to rotate in any mode." :
    `${selectionMode==="fixed" ? "Fixed" : "Load"} mode: click to add a region. Drag to rotate. Enter selects at the centre crosshair; Escape returns to Rotate.`;
}
function setSelectionMode(mode) {
  selectionMode=mode; if(mode!=="rotate") $("display").value="regions";
  updateSelectionControls(); requestDraw();
}
function regionChanged(message) {
  regionOverlays=null; $("reviewed").checked=false; $("display").value="regions";
  $("region-results-note").hidden=!report?.analysis;
  renderRegionLists(message); requestDraw();
}
function editRegions(change,message) {
  if(!selectionAvailable()) throw new Error("Open an inspected model before editing regions.");
  const snapshot={fixed:$("fixed").value,loaded:$("loaded").value};
  change(); regionUndo.push(snapshot); if(regionUndo.length>32) regionUndo.shift();
  regionChanged(message);
}
function renderRegionLists(message="") {
  let groups;
  try { groups={fixed:readRegions("fixed"),loaded:readRegions("loaded")}; }
  catch(error) { $("region-status").textContent=error.message; $("region-status").className="selection-error"; updateSelectionControls(); return; }
  for(const kind of ["fixed","loaded"]) {
    const list=$(kind+"-list"); list.replaceChildren();
    if(!groups[kind].length) list.append(element("p",`No ${kind==="fixed" ? "fixed" : "load"} regions yet.`,"hint"));
    groups[kind].forEach((box,index)=>{
      const name=`${kind==="fixed" ? "Fixed" : "Load"} ${index+1}`;
      const item=element("div",null,`region-item ${kind}`), row=element("div",null,"region-heading");
      const remove=element("button","Remove","quiet");remove.setAttribute("aria-label",`Remove ${name}`);
      remove.addEventListener("click",act(()=>editRegions(()=>{const regions=readRegions(kind);regions.splice(index,1);$(kind).value=JSON.stringify(regions);},`${name} removed.`)));
      row.append(element("strong",name),remove);
      const sizes=box.max.map((n,i)=>n-box.min[i]);
      const label=element("label",`${name} span · mm`),input=element("input");input.type="number";input.min="0.5";input.max="500";input.step="0.5";input.value=String(Number(Math.max(...sizes).toFixed(3)));
      input.addEventListener("change",act(()=>editRegions(()=>{const regions=readRegions(kind);regions[index]=resizeRegion(regions[index],Number(input.value));$(kind).value=JSON.stringify(regions);},`${name} resized. Review its highlighted area.`)));
      label.append(input);item.append(row,element("p",`${sizes.map(n=>fmt(n,1)).join(" × ")} mm`,"hint"),label);list.append(item);
    });
  }
  const overlap=groups.fixed.some(a=>groups.loaded.some(b=>boxesOverlap(a,b)));
  $("region-status").className=overlap ? "selection-error" : "";
  $("region-status").textContent=`${message ? message+" " : ""}${groups.fixed.length} fixed · ${groups.loaded.length} load regions.${overlap ? " Fixed and load boxes overlap; separate them before solving." : ""}`;
  updateSelectionControls();
}
function selectAt(x,y) {
  if(selectionMode==="rotate" || !selectionAvailable()) return;
  try {
    if(!projectedView) draw();
    const hit=pickSurface(view.vertices,view.faces,projectedView.points,x,y);
    if(!hit) {$("region-status").textContent="No surface under that point. Click the model, or rotate to expose the surface you need.";return;}
    const kind=selectionMode,regions=readRegions(kind);
    if(regions.length>=12) throw new Error("The solver supports up to 12 regions per type. Remove a region before adding another.");
    const box=regionAt(hit.point,Number($("region-size").value));
    editRegions(()=>{$(kind).value=JSON.stringify([...regions,box]);},`${kind==="fixed" ? "Fixed" : "Load"} region added. Resize it below if needed.`);
  } catch(error) {$("region-status").textContent=error.message;$("region-status").className="selection-error";}
}
for(const button of document.querySelectorAll("[data-select]")) button.addEventListener("click",()=>setSelectionMode(button.dataset.select));
for(const kind of ["fixed","loaded"]) $("clear-"+kind).addEventListener("click",act(()=>editRegions(()=>{$(kind).value="[]";},`${kind==="fixed" ? "Fixed" : "Load"} regions cleared. Undo restores them.`)));
$("undo-region").addEventListener("click",()=>{if(!selectionAvailable() || !regionUndo.length)return;const before=regionUndo.pop();$("fixed").value=before.fixed;$("loaded").value=before.loaded;regionChanged("Region edit undone.");});
function downloadButton(label,artifact) {
  const job=current,button=element("button",label,"quiet");
  button.addEventListener("click",act(async()=>{const response=await api(`/api/jobs/${job}/${artifact}`);const blob=await response.blob();const url=URL.createObjectURL(blob);const a=element("a");a.href=url;a.download=`${job.slice(0,8)}-${artifact}`;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);}));
  $("downloads").append(button);
}
async function history() {
  const jobs=await json("/api/jobs");
  $("history").replaceChildren(...jobs.map(job=>{const row=element("div",null,"history-row");const date=new Date((job.startedAt || job.createdAt || job.completedAt || 0)*1000);
    row.append(element("span",date.toLocaleString()),element("span",job.studyLabel || job.action || "Model"),element("span",job.state,job.state),element("code",job.id.slice(0,12)));
    const button=element("button","Open","quiet");button.addEventListener("click",act(()=>openJob(job.id)));row.append(button);return row;}));
  if(!jobs.length) $("history").append(element("p","No saved jobs yet.","hint"));
}
function scenarios() {
  const mass=Number($("mass").value),share=Number($("share").value)/100,g=Number($("acceleration").value),lever=Number($("lever").value),cable=Number($("cable").value);
  const values=[["Steady device weight",mass*9.80665*share],["Handling / shock envelope",mass*9.80665*share*g],["One bracket carries the device",mass*9.80665],["Cable snag",cable],["Accidental hand pressure",50]];
  $("scenarios").replaceChildren(...values.map(([name,force])=>{const button=element("button",null,"scenario");const label=element("span",name);label.append(element("small",`${fmt(force*lever/1000)} N·m at assumed lever`));button.append(label,element("b",`${fmt(force)} N`));
    button.addEventListener("click",()=>{const vector=[0,0,0];vector[Number($("force-axis").value)]=-force;$("force").value=vector.map(v=>Number(v.toFixed(5))).join(", ");$("reviewed").checked=false;notice(`${name} selected. The FEA moment comes from your actual load and support regions; the lever above is only a scenario estimate.`);});return button;}));
}
for(const id of ["mass","share","acceleration","lever","cable","force-axis"]) $(id).addEventListener("input",scenarios);
function requestDraw(){cancelAnimationFrame(frame);frame=requestAnimationFrame(draw);}
function draw() {
  const canvas=$("canvas"),ctx=canvas.getContext("2d"),ratio=window.devicePixelRatio || 1;
  const width=canvas.clientWidth,height=canvas.clientHeight;canvas.width=width*ratio;canvas.height=height*ratio;ctx.scale(ratio,ratio);ctx.clearRect(0,0,width,height);
  if(!view) {projectedView=null;return;}
  const v=view.vertices;const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];for(const p of v) for(let j=0;j<3;j++){lo[j]=Math.min(lo[j],p[j]);hi[j]=Math.max(hi[j],p[j]);}
  const center=lo.map((x,i)=>(x+hi[i])/2),scale=Math.min(width,height)*.72/Math.max(...hi.map((x,i)=>x-lo[i]))*zoom;
  const cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch);
  const project=p=>{const [x,y,z]=p.map((x,i)=>x-center[i]);const xx=cy*x-sy*y,yy=sy*x+cy*y;return [width/2+xx*scale,height/2-(cp*yy-sp*z)*scale,sp*yy+cp*z];};
  const points=v.map(project);const ordered=view.faces.map(f=>[f,(points[f[0]][2]+points[f[1]][2]+points[f[2]][2])/3]).sort((a,b)=>a[1]-b[1]);
  projectedView={points,width,height};
  let fixed=[],loaded=[];try{fixed=readRegions("fixed");loaded=readRegions("loaded");}catch{}
  const mode=$("display").value;let values=null;
  if(mode==="stress")values=view.stressMPa;
  if(mode==="displacement" && view.displacements)values=view.displacements.map(p=>Math.hypot(...p));
  let max=0;if(values)for(const x of values)max=Math.max(max,x);
  $("scale-label").textContent=values ? `Blue → orange: 0–${fmt(max,3)} ${mode==="stress" ? "MPa" : "mm"}` : "Teal = fixed region · orange = load region";
  if(mode==="regions" && !view.paths && !regionOverlays) {
    regionOverlays=new Map();
    for(const f of view.faces) {
      const triangle=f.map(i=>v[i]),patches=[];
      const low=[0,1,2].map(i=>Math.min(...triangle.map(p=>p[i]))),high=[0,1,2].map(i=>Math.max(...triangle.map(p=>p[i])));
      for(const [boxes,color] of [[fixed,"#83e0bf"],[loaded,"#f2af69"]]) for(const box of boxes) {
        if(box.min.some((n,i)=>n>high[i] || box.max[i]<low[i])) continue;
        const polygon=clipToBox(triangle,box);if(polygon.length>=3)patches.push({polygon,color});
      }
      if(patches.length)regionOverlays.set(f,patches);
    }
  }
  for(const [f] of ordered){const a=points[f[0]],b=points[f[1]],c=points[f[2]];ctx.beginPath();ctx.moveTo(a[0],a[1]);ctx.lineTo(b[0],b[1]);ctx.lineTo(c[0],c[1]);ctx.closePath();
    if(values){const t=(values[f[0]]+values[f[1]]+values[f[2]])/(3*max || 1);ctx.fillStyle=`hsl(${210-185*Math.sqrt(t)} 65% ${42+10*t}%)`;}
    else{const signed=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);ctx.fillStyle=signed>0 ? "#668aa3" : "#3c596e";}
    ctx.fill();
    if(mode==="regions" && !view.paths) for(const patch of regionOverlays?.get(f) || []) {
      ctx.beginPath();patch.polygon.map(project).forEach((p,i)=>i ? ctx.lineTo(p[0],p[1]) : ctx.moveTo(p[0],p[1]));ctx.closePath();ctx.fillStyle=patch.color;ctx.fill();
    }
  }
  if(mode==="regions" && !view.paths) {
    ctx.save();ctx.setLineDash([3,4]);ctx.globalAlpha=.65;
    for(const [boxes,color] of [[fixed,"#83e0bf"],[loaded,"#f2af69"]]) for(const box of boxes) {
      const corners=Array.from({length:8},(_,i)=>project([0,1,2].map(axis=>(i & (1<<axis)) ? box.max[axis] : box.min[axis])));
      ctx.strokeStyle=color;ctx.beginPath();for(let i=0;i<8;i++)for(let axis=0;axis<3;axis++)if(!(i & (1<<axis))){const other=i | (1<<axis);ctx.moveTo(corners[i][0],corners[i][1]);ctx.lineTo(corners[other][0],corners[other][1]);}ctx.stroke();
    }
    ctx.restore();
  }
  if(view.paths){ctx.strokeStyle="#f2af69";ctx.lineWidth=1.3;for(const path of view.paths){ctx.beginPath();path.map(project).forEach((p,i)=>i ? ctx.lineTo(p[0],p[1]) : ctx.moveTo(p[0],p[1]));ctx.stroke();}$("scale-label").textContent="Sparse XYZ research paths · collision / deposition unverified";}
  ctx.font="11px system-ui";ctx.fillStyle="#9aabba";ctx.fillText(`X ${fmt(hi[0]-lo[0],1)}  /  Y ${fmt(hi[1]-lo[1],1)}  /  Z ${fmt(hi[2]-lo[2],1)} mm`,20,25);
  if(selectionMode!=="rotate" && selectionAvailable()) {ctx.strokeStyle=selectionMode==="fixed" ? "#83e0bf" : "#f2af69";ctx.lineWidth=1.5;ctx.beginPath();ctx.moveTo(width/2-9,height/2);ctx.lineTo(width/2+9,height/2);ctx.moveTo(width/2,height/2-9);ctx.lineTo(width/2,height/2+9);ctx.stroke();}
}
$("canvas").addEventListener("pointerdown",e=>{if(!e.isPrimary || e.button!==0 || drag)return;drag={id:e.pointerId,start:[e.clientX,e.clientY],last:[e.clientX,e.clientY],moved:false};e.currentTarget.setPointerCapture(e.pointerId);});
$("canvas").addEventListener("pointermove",e=>{if(!drag || drag.id!==e.pointerId)return;if(Math.hypot(e.clientX-drag.start[0],e.clientY-drag.start[1])>5)drag.moved=true;if(!drag.moved)return;yaw+=(e.clientX-drag.last[0])*.008;pitch+=(e.clientY-drag.last[1])*.008;drag.last=[e.clientX,e.clientY];requestDraw();});
$("canvas").addEventListener("pointerup",e=>{if(!drag || drag.id!==e.pointerId)return;const moved=drag.moved;drag=null;if(!moved){const rect=e.currentTarget.getBoundingClientRect();draw();selectAt((e.clientX-rect.left)*e.currentTarget.clientWidth/rect.width,(e.clientY-rect.top)*e.currentTarget.clientHeight/rect.height);}});
$("canvas").addEventListener("pointercancel",()=>drag=null);$("canvas").addEventListener("lostpointercapture",()=>drag=null);
$("canvas").addEventListener("wheel",e=>{e.preventDefault();zoom=Math.max(.3,Math.min(4,zoom*Math.exp(-e.deltaY*.001)));requestDraw();},{passive:false});
$("canvas").addEventListener("keydown",e=>{if(e.key==="Escape"){setSelectionMode("rotate");return;}if(e.key==="Enter" && selectionMode!=="rotate"){e.preventDefault();draw();selectAt($("canvas").clientWidth/2,$("canvas").clientHeight/2);return;}if(!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(e.key))return;e.preventDefault();yaw+=e.key==="ArrowLeft" ? -.15 : e.key==="ArrowRight" ? .15 : 0;pitch+=e.key==="ArrowUp" ? -.15 : e.key==="ArrowDown" ? .15 : 0;requestDraw();});
for(const button of document.querySelectorAll("[data-view]"))button.addEventListener("click",()=>{[yaw,pitch]=({iso:[-.65,.65],xy:[0,0],xz:[0,Math.PI/2],yz:[Math.PI/2,Math.PI/2]})[button.dataset.view];requestDraw();});
for(const id of ["fixed","loaded"]) {
  $(id).addEventListener("focus",()=>{$(id).dataset.beforeEdit=$(id).value;});
  $(id).addEventListener("input",()=>regionChanged());
  $(id).addEventListener("change",()=>{if($(id).dataset.beforeEdit!==$(id).value){const before={fixed:$("fixed").value,loaded:$("loaded").value};before[id]=$(id).dataset.beforeEdit ?? "[]";regionUndo.push(before);if(regionUndo.length>32)regionUndo.shift();updateSelectionControls();}});
}
for(const id of ["force","elastic","poisson","mesh","component"])$(id).addEventListener("input",()=>$("reviewed").checked=false);
$("component").addEventListener("change",()=>{setSelectionMode("rotate");if(report && Number($("component").value)!==report.selectedComponent)notice("Click Inspect selected part to load its geometry. Selections are not transferred between parts.");});
$("display").addEventListener("change",requestDraw);window.addEventListener("resize",requestDraw);
window.addEventListener("pagehide",()=>{clearTimeout(timer);cancelAnimationFrame(frame);});
(async()=>{try{const session=await(await fetch("/api/session")).json();token=session.token;$("connection").textContent="LOCAL WORKER CONNECTED";scenarios();await history();}catch(error){notice(error.message,true);$("connection").textContent="WORKER UNAVAILABLE";}})();
