function s(e){return`"${String(e??"").replace(/"/g,'""')}"`}function u(e,t){return"\uFEFF"+[e,...t].map(n=>n.map(s).join(",")).join(`
`)}function l(e,t,n){const r=u(t,n),a=new Blob([r],{type:"text/csv;charset=utf-8"}),o=URL.createObjectURL(a),c=document.createElement("a");c.href=o,c.download=e,c.click(),URL.revokeObjectURL(o)}export{l as d};
