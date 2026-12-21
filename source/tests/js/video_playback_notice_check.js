const fs=require('fs');const src=fs.readFileSync(process.argv[2],'utf8');
const listeners={};const inserted=[];
function el(tag,extra){return Object.assign({tagName:tag,dataset:{},setAttribute(){},insertAdjacentElement(p,n){inserted.push([this,n]);},querySelectorAll(){return this.children||[]}},extra);}
const v1=el('VIDEO',{error:{code:4}});const v2=el('VIDEO',{error:null});const v3=el('VIDEO',{error:null});
const s1=el('SOURCE',{parentElement:v3});v3.children=[s1];
global.location={pathname:'/x',hash:'',replace(){}};global.window={innerWidth:1200,addEventListener(){}};
global.document={getElementById(){return null},querySelector(){return null},querySelectorAll(sel){return sel==='video'?[v1,v2,v3]:[]},
 addEventListener(t,f){listeners[t]=f},createElement(t){return el(t.toUpperCase(),{})},body:{classList:{toggle(){}}}};
eval(src);
console.log('initial',inserted.length, inserted[0][0]===v1);
listeners.error({target:v1});console.log('no dup',inserted.length);
v2.error={code:2};listeners.error({target:v2});console.log('network err ignored',inserted.length);
v2.error={code:3};listeners.error({target:v2});console.log('decode',inserted.length);
listeners.error({target:s1});console.log('source',inserted.length, inserted[2][1].textContent.slice(0,30));
