import{g as ge,s as pe,q as ve,p as Te,a as xe,b as be,_ as l,c as at,j as kt,d as we,l as it,k as _e,o as De,r as Se,z as Ce}from"./mermaid.core-E__yc_hP.js";import{am as q}from"./index-DLJChIEE.js";import{g as ne}from"./cytoscape-Cd_5Vu13.js";import{d as Ee}from"./customParseFormat-ChE2qMf_.js";import{d as Ie}from"./advancedFormat-CGeTcnIW.js";import{t as Me,m as Ae,a as Fe,l as $e,h as Oe,c as jt,d as Xt,e as Le,g as We,i as Ye,j as Ve,k as Pe,n as Re,p as Ne,q as Ut,r as Gt,s as Kt,u as Jt,v as Qt}from"./d3-scale-4DPf7zan.js";import"./x6-topology-DZaiTNLT.js";import"./vue-vendor-DDJT1dAr.js";import"./element-plus-Cvh3VKD-.js";function ze(t){return t}var gt=1,Ct=2,It=3,yt=4,Zt=1e-6;function Be(t){return"translate("+t+",0)"}function He(t){return"translate(0,"+t+")"}function qe(t){return e=>+t(e)}function je(t,e){return e=Math.max(0,t.bandwidth()-e*2)/2,t.round()&&(e=Math.round(e)),s=>+t(s)+e}function Xe(){return!this.__axis}function ae(t,e){var s=[],i=null,n=null,k=6,v=6,S=3,O=typeof window<"u"&&window.devicePixelRatio>1?0:.5,A=t===gt||t===yt?-1:1,F=t===yt||t===Ct?"x":"y",Y=t===gt||t===It?Be:He;function b(x){var N=i??(e.ticks?e.ticks.apply(e,s):e.domain()),V=n??(e.tickFormat?e.tickFormat.apply(e,s):ze),I=Math.max(k,0)+S,z=e.range(),K=+z[0]+O,B=+z[z.length-1]+O,U=(e.bandwidth?je:qe)(e.copy(),O),j=x.selection?x.selection():x,M=j.selectAll(".domain").data([null]),y=j.selectAll(".tick").data(N,e).order(),m=y.exit(),$=y.enter().append("g").attr("class","tick"),f=y.select("line"),T=y.select("text");M=M.merge(M.enter().insert("path",".tick").attr("class","domain").attr("stroke","currentColor")),y=y.merge($),f=f.merge($.append("line").attr("stroke","currentColor").attr(F+"2",A*k)),T=T.merge($.append("text").attr("fill","currentColor").attr(F,A*I).attr("dy",t===gt?"0em":t===It?"0.71em":"0.32em")),x!==j&&(M=M.transition(x),y=y.transition(x),f=f.transition(x),T=T.transition(x),m=m.transition(x).attr("opacity",Zt).attr("transform",function(g){return isFinite(g=U(g))?Y(g+O):this.getAttribute("transform")}),$.attr("opacity",Zt).attr("transform",function(g){var p=this.parentNode.__axis;return Y((p&&isFinite(p=p(g))?p:U(g))+O)})),m.remove(),M.attr("d",t===yt||t===Ct?v?"M"+A*v+","+K+"H"+O+"V"+B+"H"+A*v:"M"+O+","+K+"V"+B:v?"M"+K+","+A*v+"V"+O+"H"+B+"V"+A*v:"M"+K+","+O+"H"+B),y.attr("opacity",1).attr("transform",function(g){return Y(U(g)+O)}),f.attr(F+"2",A*k),T.attr(F,A*I).text(V),j.filter(Xe).attr("fill","none").attr("font-size",10).attr("font-family","sans-serif").attr("text-anchor",t===Ct?"start":t===yt?"end":"middle"),j.each(function(){this.__axis=U})}return b.scale=function(x){return arguments.length?(e=x,b):e},b.ticks=function(){return s=Array.from(arguments),b},b.tickArguments=function(x){return arguments.length?(s=x==null?[]:Array.from(x),b):s.slice()},b.tickValues=function(x){return arguments.length?(i=x==null?null:Array.from(x),b):i&&i.slice()},b.tickFormat=function(x){return arguments.length?(n=x,b):n},b.tickSize=function(x){return arguments.length?(k=v=+x,b):k},b.tickSizeInner=function(x){return arguments.length?(k=+x,b):k},b.tickSizeOuter=function(x){return arguments.length?(v=+x,b):v},b.tickPadding=function(x){return arguments.length?(S=+x,b):S},b.offset=function(x){return arguments.length?(O=+x,b):O},b}function Ue(t){return ae(gt,t)}function Ge(t){return ae(It,t)}var pt={exports:{}},Ke=pt.exports,te;function Je(){return te||(te=1,(function(t,e){(function(s,i){t.exports=i()})(Ke,(function(){var s="day";return function(i,n,k){var v=function(A){return A.add(4-A.isoWeekday(),s)},S=n.prototype;S.isoWeekYear=function(){return v(this).year()},S.isoWeek=function(A){if(!this.$utils().u(A))return this.add(7*(A-this.isoWeek()),s);var F,Y,b,x,N=v(this),V=(F=this.isoWeekYear(),Y=this.$u,b=(Y?k.utc:k)().year(F).startOf("year"),x=4-b.isoWeekday(),b.isoWeekday()>4&&(x+=7),b.add(x,s));return N.diff(V,"week")+1},S.isoWeekday=function(A){return this.$utils().u(A)?this.day()||7:this.day(this.day()%7?A:A-7)};var O=S.startOf;S.startOf=function(A,F){var Y=this.$utils(),b=!!Y.u(F)||F;return Y.p(A)==="isoweek"?b?this.date(this.date()-(this.isoWeekday()-1)).startOf("day"):this.date(this.date()-1-(this.isoWeekday()-1)+7).endOf("day"):O.bind(this)(A,F)}}}))})(pt)),pt.exports}var Qe=Je();const Ze=ne(Qe);var vt={exports:{}},ti=vt.exports,ee;function ei(){return ee||(ee=1,(function(t,e){(function(s,i){t.exports=i()})(ti,(function(){var s,i,n=1e3,k=6e4,v=36e5,S=864e5,O=31536e6,A=2628e6,F=/^(-|\+)?P(?:([-+]?[0-9,.]*)Y)?(?:([-+]?[0-9,.]*)M)?(?:([-+]?[0-9,.]*)W)?(?:([-+]?[0-9,.]*)D)?(?:T(?:([-+]?[0-9,.]*)H)?(?:([-+]?[0-9,.]*)M)?(?:([-+]?[0-9,.]*)S)?)?$/,Y=/\[([^\]]+)]|YYYY|YY|Y|M{1,2}|D{1,2}|H{1,2}|m{1,2}|s{1,2}|SSS/g,b={years:O,months:A,days:S,hours:v,minutes:k,seconds:n,milliseconds:1,weeks:6048e5},x=function(M){return M instanceof U},N=function(M,y,m){return new U(M,m,y.$l)},V=function(M){return i.p(M)+"s"},I=function(M){return M<0},z=function(M){return I(M)?Math.ceil(M):Math.floor(M)},K=function(M){return Math.abs(M)},B=function(M,y){return M?I(M)?{negative:!0,format:""+K(M)+y}:{negative:!1,format:""+M+y}:{negative:!1,format:""}},U=(function(){function M(m,$,f){var T=this;if(this.$d={},this.$l=f,m===void 0&&(this.$ms=0,this.parseFromMilliseconds()),$)return N(m*b[V($)],this);if(typeof m=="number")return this.$ms=m,this.parseFromMilliseconds(),this;if(typeof m=="object")return Object.keys(m).forEach((function(a){T.$d[V(a)]=m[a]})),this.calMilliseconds(),this;if(typeof m=="string"){var g=m.match(F);if(g){var p=g.slice(2).map((function(a){return a!=null?Number(a):0}));return this.$d.years=p[0],this.$d.months=p[1],this.$d.weeks=p[2],this.$d.days=p[3],this.$d.hours=p[4],this.$d.minutes=p[5],this.$d.seconds=p[6],this.calMilliseconds(),this}}return this}var y=M.prototype;return y.calMilliseconds=function(){var m=this;this.$ms=Object.keys(this.$d).reduce((function($,f){return $+(m.$d[f]||0)*b[f]}),0)},y.parseFromMilliseconds=function(){var m=this.$ms;this.$d.years=z(m/O),m%=O,this.$d.months=z(m/A),m%=A,this.$d.days=z(m/S),m%=S,this.$d.hours=z(m/v),m%=v,this.$d.minutes=z(m/k),m%=k,this.$d.seconds=z(m/n),m%=n,this.$d.milliseconds=m},y.toISOString=function(){var m=B(this.$d.years,"Y"),$=B(this.$d.months,"M"),f=+this.$d.days||0;this.$d.weeks&&(f+=7*this.$d.weeks);var T=B(f,"D"),g=B(this.$d.hours,"H"),p=B(this.$d.minutes,"M"),a=this.$d.seconds||0;this.$d.milliseconds&&(a+=this.$d.milliseconds/1e3,a=Math.round(1e3*a)/1e3);var d=B(a,"S"),h=m.negative||$.negative||T.negative||g.negative||p.negative||d.negative,u=g.format||p.format||d.format?"T":"",C=(h?"-":"")+"P"+m.format+$.format+T.format+u+g.format+p.format+d.format;return C==="P"||C==="-P"?"P0D":C},y.toJSON=function(){return this.toISOString()},y.format=function(m){var $=m||"YYYY-MM-DDTHH:mm:ss",f={Y:this.$d.years,YY:i.s(this.$d.years,2,"0"),YYYY:i.s(this.$d.years,4,"0"),M:this.$d.months,MM:i.s(this.$d.months,2,"0"),D:this.$d.days,DD:i.s(this.$d.days,2,"0"),H:this.$d.hours,HH:i.s(this.$d.hours,2,"0"),m:this.$d.minutes,mm:i.s(this.$d.minutes,2,"0"),s:this.$d.seconds,ss:i.s(this.$d.seconds,2,"0"),SSS:i.s(this.$d.milliseconds,3,"0")};return $.replace(Y,(function(T,g){return g||String(f[T])}))},y.as=function(m){return this.$ms/b[V(m)]},y.get=function(m){var $=this.$ms,f=V(m);return f==="milliseconds"?$%=1e3:$=f==="weeks"?z($/b[f]):this.$d[f],$||0},y.add=function(m,$,f){var T;return T=$?m*b[V($)]:x(m)?m.$ms:N(m,this).$ms,N(this.$ms+T*(f?-1:1),this)},y.subtract=function(m,$){return this.add(m,$,!0)},y.locale=function(m){var $=this.clone();return $.$l=m,$},y.clone=function(){return N(this.$ms,this)},y.humanize=function(m){return s().add(this.$ms,"ms").locale(this.$l).fromNow(!m)},y.valueOf=function(){return this.asMilliseconds()},y.milliseconds=function(){return this.get("milliseconds")},y.asMilliseconds=function(){return this.as("milliseconds")},y.seconds=function(){return this.get("seconds")},y.asSeconds=function(){return this.as("seconds")},y.minutes=function(){return this.get("minutes")},y.asMinutes=function(){return this.as("minutes")},y.hours=function(){return this.get("hours")},y.asHours=function(){return this.as("hours")},y.days=function(){return this.get("days")},y.asDays=function(){return this.as("days")},y.weeks=function(){return this.get("weeks")},y.asWeeks=function(){return this.as("weeks")},y.months=function(){return this.get("months")},y.asMonths=function(){return this.as("months")},y.years=function(){return this.get("years")},y.asYears=function(){return this.as("years")},M})(),j=function(M,y,m){return M.add(y.years()*m,"y").add(y.months()*m,"M").add(y.days()*m,"d").add(y.hours()*m,"h").add(y.minutes()*m,"m").add(y.seconds()*m,"s").add(y.milliseconds()*m,"ms")};return function(M,y,m){s=m,i=m().$utils(),m.duration=function(T,g){var p=m.locale();return N(T,{$l:p},g)},m.isDuration=x;var $=y.prototype.add,f=y.prototype.subtract;y.prototype.add=function(T,g){return x(T)?j(this,T,1):$.bind(this)(T,g)},y.prototype.subtract=function(T,g){return x(T)?j(this,T,-1):f.bind(this)(T,g)}}}))})(vt)),vt.exports}var ii=ei();const si=ne(ii);var Mt=(function(){var t=l(function(p,a,d,h){for(d=d||{},h=p.length;h--;d[p[h]]=a);return d},"o"),e=[6,8,10,12,13,14,15,16,17,18,20,21,22,23,24,25,26,27,28,29,30,31,33,35,36,38,40],s=[1,26],i=[1,27],n=[1,28],k=[1,29],v=[1,30],S=[1,31],O=[1,32],A=[1,33],F=[1,34],Y=[1,9],b=[1,10],x=[1,11],N=[1,12],V=[1,13],I=[1,14],z=[1,15],K=[1,16],B=[1,19],U=[1,20],j=[1,21],M=[1,22],y=[1,23],m=[1,25],$=[1,35],f={trace:l(function(){},"trace"),yy:{},symbols_:{error:2,start:3,gantt:4,document:5,EOF:6,line:7,SPACE:8,statement:9,NL:10,weekday:11,weekday_monday:12,weekday_tuesday:13,weekday_wednesday:14,weekday_thursday:15,weekday_friday:16,weekday_saturday:17,weekday_sunday:18,weekend:19,weekend_friday:20,weekend_saturday:21,dateFormat:22,inclusiveEndDates:23,topAxis:24,axisFormat:25,tickInterval:26,excludes:27,includes:28,todayMarker:29,title:30,acc_title:31,acc_title_value:32,acc_descr:33,acc_descr_value:34,acc_descr_multiline_value:35,section:36,clickStatement:37,taskTxt:38,taskData:39,click:40,callbackname:41,callbackargs:42,href:43,clickStatementDebug:44,$accept:0,$end:1},terminals_:{2:"error",4:"gantt",6:"EOF",8:"SPACE",10:"NL",12:"weekday_monday",13:"weekday_tuesday",14:"weekday_wednesday",15:"weekday_thursday",16:"weekday_friday",17:"weekday_saturday",18:"weekday_sunday",20:"weekend_friday",21:"weekend_saturday",22:"dateFormat",23:"inclusiveEndDates",24:"topAxis",25:"axisFormat",26:"tickInterval",27:"excludes",28:"includes",29:"todayMarker",30:"title",31:"acc_title",32:"acc_title_value",33:"acc_descr",34:"acc_descr_value",35:"acc_descr_multiline_value",36:"section",38:"taskTxt",39:"taskData",40:"click",41:"callbackname",42:"callbackargs",43:"href"},productions_:[0,[3,3],[5,0],[5,2],[7,2],[7,1],[7,1],[7,1],[11,1],[11,1],[11,1],[11,1],[11,1],[11,1],[11,1],[19,1],[19,1],[9,1],[9,1],[9,1],[9,1],[9,1],[9,1],[9,1],[9,1],[9,1],[9,1],[9,1],[9,2],[9,2],[9,1],[9,1],[9,1],[9,2],[37,2],[37,3],[37,3],[37,4],[37,3],[37,4],[37,2],[44,2],[44,3],[44,3],[44,4],[44,3],[44,4],[44,2]],performAction:l(function(a,d,h,u,C,r,E){var c=r.length-1;switch(C){case 1:return r[c-1];case 2:this.$=[];break;case 3:r[c-1].push(r[c]),this.$=r[c-1];break;case 4:case 5:this.$=r[c];break;case 6:case 7:this.$=[];break;case 8:u.setWeekday("monday");break;case 9:u.setWeekday("tuesday");break;case 10:u.setWeekday("wednesday");break;case 11:u.setWeekday("thursday");break;case 12:u.setWeekday("friday");break;case 13:u.setWeekday("saturday");break;case 14:u.setWeekday("sunday");break;case 15:u.setWeekend("friday");break;case 16:u.setWeekend("saturday");break;case 17:u.setDateFormat(r[c].substr(11)),this.$=r[c].substr(11);break;case 18:u.enableInclusiveEndDates(),this.$=r[c].substr(18);break;case 19:u.TopAxis(),this.$=r[c].substr(8);break;case 20:u.setAxisFormat(r[c].substr(11)),this.$=r[c].substr(11);break;case 21:u.setTickInterval(r[c].substr(13)),this.$=r[c].substr(13);break;case 22:u.setExcludes(r[c].substr(9)),this.$=r[c].substr(9);break;case 23:u.setIncludes(r[c].substr(9)),this.$=r[c].substr(9);break;case 24:u.setTodayMarker(r[c].substr(12)),this.$=r[c].substr(12);break;case 27:u.setDiagramTitle(r[c].substr(6)),this.$=r[c].substr(6);break;case 28:this.$=r[c].trim(),u.setAccTitle(this.$);break;case 29:case 30:this.$=r[c].trim(),u.setAccDescription(this.$);break;case 31:u.addSection(r[c].substr(8)),this.$=r[c].substr(8);break;case 33:u.addTask(r[c-1],r[c]),this.$="task";break;case 34:this.$=r[c-1],u.setClickEvent(r[c-1],r[c],null);break;case 35:this.$=r[c-2],u.setClickEvent(r[c-2],r[c-1],r[c]);break;case 36:this.$=r[c-2],u.setClickEvent(r[c-2],r[c-1],null),u.setLink(r[c-2],r[c]);break;case 37:this.$=r[c-3],u.setClickEvent(r[c-3],r[c-2],r[c-1]),u.setLink(r[c-3],r[c]);break;case 38:this.$=r[c-2],u.setClickEvent(r[c-2],r[c],null),u.setLink(r[c-2],r[c-1]);break;case 39:this.$=r[c-3],u.setClickEvent(r[c-3],r[c-1],r[c]),u.setLink(r[c-3],r[c-2]);break;case 40:this.$=r[c-1],u.setLink(r[c-1],r[c]);break;case 41:case 47:this.$=r[c-1]+" "+r[c];break;case 42:case 43:case 45:this.$=r[c-2]+" "+r[c-1]+" "+r[c];break;case 44:case 46:this.$=r[c-3]+" "+r[c-2]+" "+r[c-1]+" "+r[c];break}},"anonymous"),table:[{3:1,4:[1,2]},{1:[3]},t(e,[2,2],{5:3}),{6:[1,4],7:5,8:[1,6],9:7,10:[1,8],11:17,12:s,13:i,14:n,15:k,16:v,17:S,18:O,19:18,20:A,21:F,22:Y,23:b,24:x,25:N,26:V,27:I,28:z,29:K,30:B,31:U,33:j,35:M,36:y,37:24,38:m,40:$},t(e,[2,7],{1:[2,1]}),t(e,[2,3]),{9:36,11:17,12:s,13:i,14:n,15:k,16:v,17:S,18:O,19:18,20:A,21:F,22:Y,23:b,24:x,25:N,26:V,27:I,28:z,29:K,30:B,31:U,33:j,35:M,36:y,37:24,38:m,40:$},t(e,[2,5]),t(e,[2,6]),t(e,[2,17]),t(e,[2,18]),t(e,[2,19]),t(e,[2,20]),t(e,[2,21]),t(e,[2,22]),t(e,[2,23]),t(e,[2,24]),t(e,[2,25]),t(e,[2,26]),t(e,[2,27]),{32:[1,37]},{34:[1,38]},t(e,[2,30]),t(e,[2,31]),t(e,[2,32]),{39:[1,39]},t(e,[2,8]),t(e,[2,9]),t(e,[2,10]),t(e,[2,11]),t(e,[2,12]),t(e,[2,13]),t(e,[2,14]),t(e,[2,15]),t(e,[2,16]),{41:[1,40],43:[1,41]},t(e,[2,4]),t(e,[2,28]),t(e,[2,29]),t(e,[2,33]),t(e,[2,34],{42:[1,42],43:[1,43]}),t(e,[2,40],{41:[1,44]}),t(e,[2,35],{43:[1,45]}),t(e,[2,36]),t(e,[2,38],{42:[1,46]}),t(e,[2,37]),t(e,[2,39])],defaultActions:{},parseError:l(function(a,d){if(d.recoverable)this.trace(a);else{var h=new Error(a);throw h.hash=d,h}},"parseError"),parse:l(function(a){var d=this,h=[0],u=[],C=[null],r=[],E=this.table,c="",H=0,o=0,w=2,_=1,L=r.slice.call(arguments,1),D=Object.create(this.lexer),P={yy:{}};for(var W in this.yy)Object.prototype.hasOwnProperty.call(this.yy,W)&&(P.yy[W]=this.yy[W]);D.setInput(a,P.yy),P.yy.lexer=D,P.yy.parser=this,typeof D.yylloc>"u"&&(D.yylloc={});var dt=D.yylloc;r.push(dt);var _t=D.options&&D.options.ranges;typeof P.yy.parseError=="function"?this.parseError=P.yy.parseError:this.parseError=Object.getPrototypeOf(this).parseError;function ye(G){h.length=h.length-2*G,C.length=C.length-G,r.length=r.length-G}l(ye,"popStack");function Ht(){var G;return G=u.pop()||D.lex()||_,typeof G!="number"&&(G instanceof Array&&(u=G,G=u.pop()),G=d.symbols_[G]||G),G}l(Ht,"lex");for(var X,et,J,Dt,rt={},ht,Z,qt,mt;;){if(et=h[h.length-1],this.defaultActions[et]?J=this.defaultActions[et]:((X===null||typeof X>"u")&&(X=Ht()),J=E[et]&&E[et][X]),typeof J>"u"||!J.length||!J[0]){var St="";mt=[];for(ht in E[et])this.terminals_[ht]&&ht>w&&mt.push("'"+this.terminals_[ht]+"'");D.showPosition?St="Parse error on line "+(H+1)+`:
`+D.showPosition()+`
Expecting `+mt.join(", ")+", got '"+(this.terminals_[X]||X)+"'":St="Parse error on line "+(H+1)+": Unexpected "+(X==_?"end of input":"'"+(this.terminals_[X]||X)+"'"),this.parseError(St,{text:D.match,token:this.terminals_[X]||X,line:D.yylineno,loc:dt,expected:mt})}if(J[0]instanceof Array&&J.length>1)throw new Error("Parse Error: multiple actions possible at state: "+et+", token: "+X);switch(J[0]){case 1:h.push(X),C.push(D.yytext),r.push(D.yylloc),h.push(J[1]),X=null,o=D.yyleng,c=D.yytext,H=D.yylineno,dt=D.yylloc;break;case 2:if(Z=this.productions_[J[1]][1],rt.$=C[C.length-Z],rt._$={first_line:r[r.length-(Z||1)].first_line,last_line:r[r.length-1].last_line,first_column:r[r.length-(Z||1)].first_column,last_column:r[r.length-1].last_column},_t&&(rt._$.range=[r[r.length-(Z||1)].range[0],r[r.length-1].range[1]]),Dt=this.performAction.apply(rt,[c,o,H,P.yy,J[1],C,r].concat(L)),typeof Dt<"u")return Dt;Z&&(h=h.slice(0,-1*Z*2),C=C.slice(0,-1*Z),r=r.slice(0,-1*Z)),h.push(this.productions_[J[1]][0]),C.push(rt.$),r.push(rt._$),qt=E[h[h.length-2]][h[h.length-1]],h.push(qt);break;case 3:return!0}}return!0},"parse")},T=(function(){var p={EOF:1,parseError:l(function(d,h){if(this.yy.parser)this.yy.parser.parseError(d,h);else throw new Error(d)},"parseError"),setInput:l(function(a,d){return this.yy=d||this.yy||{},this._input=a,this._more=this._backtrack=this.done=!1,this.yylineno=this.yyleng=0,this.yytext=this.matched=this.match="",this.conditionStack=["INITIAL"],this.yylloc={first_line:1,first_column:0,last_line:1,last_column:0},this.options.ranges&&(this.yylloc.range=[0,0]),this.offset=0,this},"setInput"),input:l(function(){var a=this._input[0];this.yytext+=a,this.yyleng++,this.offset++,this.match+=a,this.matched+=a;var d=a.match(/(?:\r\n?|\n).*/g);return d?(this.yylineno++,this.yylloc.last_line++):this.yylloc.last_column++,this.options.ranges&&this.yylloc.range[1]++,this._input=this._input.slice(1),a},"input"),unput:l(function(a){var d=a.length,h=a.split(/(?:\r\n?|\n)/g);this._input=a+this._input,this.yytext=this.yytext.substr(0,this.yytext.length-d),this.offset-=d;var u=this.match.split(/(?:\r\n?|\n)/g);this.match=this.match.substr(0,this.match.length-1),this.matched=this.matched.substr(0,this.matched.length-1),h.length-1&&(this.yylineno-=h.length-1);var C=this.yylloc.range;return this.yylloc={first_line:this.yylloc.first_line,last_line:this.yylineno+1,first_column:this.yylloc.first_column,last_column:h?(h.length===u.length?this.yylloc.first_column:0)+u[u.length-h.length].length-h[0].length:this.yylloc.first_column-d},this.options.ranges&&(this.yylloc.range=[C[0],C[0]+this.yyleng-d]),this.yyleng=this.yytext.length,this},"unput"),more:l(function(){return this._more=!0,this},"more"),reject:l(function(){if(this.options.backtrack_lexer)this._backtrack=!0;else return this.parseError("Lexical error on line "+(this.yylineno+1)+`. You can only invoke reject() in the lexer when the lexer is of the backtracking persuasion (options.backtrack_lexer = true).
`+this.showPosition(),{text:"",token:null,line:this.yylineno});return this},"reject"),less:l(function(a){this.unput(this.match.slice(a))},"less"),pastInput:l(function(){var a=this.matched.substr(0,this.matched.length-this.match.length);return(a.length>20?"...":"")+a.substr(-20).replace(/\n/g,"")},"pastInput"),upcomingInput:l(function(){var a=this.match;return a.length<20&&(a+=this._input.substr(0,20-a.length)),(a.substr(0,20)+(a.length>20?"...":"")).replace(/\n/g,"")},"upcomingInput"),showPosition:l(function(){var a=this.pastInput(),d=new Array(a.length+1).join("-");return a+this.upcomingInput()+`
`+d+"^"},"showPosition"),test_match:l(function(a,d){var h,u,C;if(this.options.backtrack_lexer&&(C={yylineno:this.yylineno,yylloc:{first_line:this.yylloc.first_line,last_line:this.last_line,first_column:this.yylloc.first_column,last_column:this.yylloc.last_column},yytext:this.yytext,match:this.match,matches:this.matches,matched:this.matched,yyleng:this.yyleng,offset:this.offset,_more:this._more,_input:this._input,yy:this.yy,conditionStack:this.conditionStack.slice(0),done:this.done},this.options.ranges&&(C.yylloc.range=this.yylloc.range.slice(0))),u=a[0].match(/(?:\r\n?|\n).*/g),u&&(this.yylineno+=u.length),this.yylloc={first_line:this.yylloc.last_line,last_line:this.yylineno+1,first_column:this.yylloc.last_column,last_column:u?u[u.length-1].length-u[u.length-1].match(/\r?\n?/)[0].length:this.yylloc.last_column+a[0].length},this.yytext+=a[0],this.match+=a[0],this.matches=a,this.yyleng=this.yytext.length,this.options.ranges&&(this.yylloc.range=[this.offset,this.offset+=this.yyleng]),this._more=!1,this._backtrack=!1,this._input=this._input.slice(a[0].length),this.matched+=a[0],h=this.performAction.call(this,this.yy,this,d,this.conditionStack[this.conditionStack.length-1]),this.done&&this._input&&(this.done=!1),h)return h;if(this._backtrack){for(var r in C)this[r]=C[r];return!1}return!1},"test_match"),next:l(function(){if(this.done)return this.EOF;this._input||(this.done=!0);var a,d,h,u;this._more||(this.yytext="",this.match="");for(var C=this._currentRules(),r=0;r<C.length;r++)if(h=this._input.match(this.rules[C[r]]),h&&(!d||h[0].length>d[0].length)){if(d=h,u=r,this.options.backtrack_lexer){if(a=this.test_match(h,C[r]),a!==!1)return a;if(this._backtrack){d=!1;continue}else return!1}else if(!this.options.flex)break}return d?(a=this.test_match(d,C[u]),a!==!1?a:!1):this._input===""?this.EOF:this.parseError("Lexical error on line "+(this.yylineno+1)+`. Unrecognized text.
`+this.showPosition(),{text:"",token:null,line:this.yylineno})},"next"),lex:l(function(){var d=this.next();return d||this.lex()},"lex"),begin:l(function(d){this.conditionStack.push(d)},"begin"),popState:l(function(){var d=this.conditionStack.length-1;return d>0?this.conditionStack.pop():this.conditionStack[0]},"popState"),_currentRules:l(function(){return this.conditionStack.length&&this.conditionStack[this.conditionStack.length-1]?this.conditions[this.conditionStack[this.conditionStack.length-1]].rules:this.conditions.INITIAL.rules},"_currentRules"),topState:l(function(d){return d=this.conditionStack.length-1-Math.abs(d||0),d>=0?this.conditionStack[d]:"INITIAL"},"topState"),pushState:l(function(d){this.begin(d)},"pushState"),stateStackSize:l(function(){return this.conditionStack.length},"stateStackSize"),options:{"case-insensitive":!0},performAction:l(function(d,h,u,C){switch(u){case 0:return this.begin("open_directive"),"open_directive";case 1:return this.begin("acc_title"),31;case 2:return this.popState(),"acc_title_value";case 3:return this.begin("acc_descr"),33;case 4:return this.popState(),"acc_descr_value";case 5:this.begin("acc_descr_multiline");break;case 6:this.popState();break;case 7:return"acc_descr_multiline_value";case 8:break;case 9:break;case 10:break;case 11:return 10;case 12:break;case 13:break;case 14:this.begin("href");break;case 15:this.popState();break;case 16:return 43;case 17:this.begin("callbackname");break;case 18:this.popState();break;case 19:this.popState(),this.begin("callbackargs");break;case 20:return 41;case 21:this.popState();break;case 22:return 42;case 23:this.begin("click");break;case 24:this.popState();break;case 25:return 40;case 26:return 4;case 27:return 22;case 28:return 23;case 29:return 24;case 30:return 25;case 31:return 26;case 32:return 28;case 33:return 27;case 34:return 29;case 35:return 12;case 36:return 13;case 37:return 14;case 38:return 15;case 39:return 16;case 40:return 17;case 41:return 18;case 42:return 20;case 43:return 21;case 44:return"date";case 45:return 30;case 46:return"accDescription";case 47:return 36;case 48:return 38;case 49:return 39;case 50:return":";case 51:return 6;case 52:return"INVALID"}},"anonymous"),rules:[/^(?:%%\{)/i,/^(?:accTitle\s*:\s*)/i,/^(?:(?!\n||)*[^\n]*)/i,/^(?:accDescr\s*:\s*)/i,/^(?:(?!\n||)*[^\n]*)/i,/^(?:accDescr\s*\{\s*)/i,/^(?:[\}])/i,/^(?:[^\}]*)/i,/^(?:%%(?!\{)*[^\n]*)/i,/^(?:[^\}]%%*[^\n]*)/i,/^(?:%%*[^\n]*[\n]*)/i,/^(?:[\n]+)/i,/^(?:\s+)/i,/^(?:%[^\n]*)/i,/^(?:href[\s]+["])/i,/^(?:["])/i,/^(?:[^"]*)/i,/^(?:call[\s]+)/i,/^(?:\([\s]*\))/i,/^(?:\()/i,/^(?:[^(]*)/i,/^(?:\))/i,/^(?:[^)]*)/i,/^(?:click[\s]+)/i,/^(?:[\s\n])/i,/^(?:[^\s\n]*)/i,/^(?:gantt\b)/i,/^(?:dateFormat\s[^#\n;]+)/i,/^(?:inclusiveEndDates\b)/i,/^(?:topAxis\b)/i,/^(?:axisFormat\s[^#\n;]+)/i,/^(?:tickInterval\s[^#\n;]+)/i,/^(?:includes\s[^#\n;]+)/i,/^(?:excludes\s[^#\n;]+)/i,/^(?:todayMarker\s[^\n;]+)/i,/^(?:weekday\s+monday\b)/i,/^(?:weekday\s+tuesday\b)/i,/^(?:weekday\s+wednesday\b)/i,/^(?:weekday\s+thursday\b)/i,/^(?:weekday\s+friday\b)/i,/^(?:weekday\s+saturday\b)/i,/^(?:weekday\s+sunday\b)/i,/^(?:weekend\s+friday\b)/i,/^(?:weekend\s+saturday\b)/i,/^(?:\d\d\d\d-\d\d-\d\d\b)/i,/^(?:title\s[^\n]+)/i,/^(?:accDescription\s[^#\n;]+)/i,/^(?:section\s[^\n]+)/i,/^(?:[^:\n]+)/i,/^(?::[^#\n;]+)/i,/^(?::)/i,/^(?:$)/i,/^(?:.)/i],conditions:{acc_descr_multiline:{rules:[6,7],inclusive:!1},acc_descr:{rules:[4],inclusive:!1},acc_title:{rules:[2],inclusive:!1},callbackargs:{rules:[21,22],inclusive:!1},callbackname:{rules:[18,19,20],inclusive:!1},href:{rules:[15,16],inclusive:!1},click:{rules:[24,25],inclusive:!1},INITIAL:{rules:[0,1,3,5,8,9,10,11,12,13,14,17,23,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52],inclusive:!0}}};return p})();f.lexer=T;function g(){this.yy={}}return l(g,"Parser"),g.prototype=f,f.Parser=g,new g})();Mt.parser=Mt;var ri=Mt;q.extend(Ze);q.extend(Ee);q.extend(Ie);var ie={friday:5,saturday:6},Q="",Ot="",Lt=void 0,Wt="",ct=[],lt=[],Yt=new Map,Vt=[],bt=[],ut="",Pt="",oe=["active","done","crit","milestone","vert"],Rt=[],nt="",ft=!1,Nt=!1,zt="sunday",wt="saturday",At=0,ni=l(function(){Vt=[],bt=[],ut="",Rt=[],Tt=0,$t=void 0,xt=void 0,R=[],Q="",Ot="",Pt="",Lt=void 0,Wt="",ct=[],lt=[],ft=!1,Nt=!1,At=0,Yt=new Map,nt="",Se(),zt="sunday",wt="saturday"},"clear"),ai=l(function(t){nt=t},"setDiagramId"),oi=l(function(t){Ot=t},"setAxisFormat"),ci=l(function(){return Ot},"getAxisFormat"),li=l(function(t){Lt=t},"setTickInterval"),ui=l(function(){return Lt},"getTickInterval"),di=l(function(t){Wt=t},"setTodayMarker"),fi=l(function(){return Wt},"getTodayMarker"),hi=l(function(t){Q=t},"setDateFormat"),mi=l(function(){ft=!0},"enableInclusiveEndDates"),ki=l(function(){return ft},"endDatesAreInclusive"),yi=l(function(){Nt=!0},"enableTopAxis"),gi=l(function(){return Nt},"topAxisEnabled"),pi=l(function(t){Pt=t},"setDisplayMode"),vi=l(function(){return Pt},"getDisplayMode"),Ti=l(function(){return Q},"getDateFormat"),ce=l((t,e)=>{const s=e.toLowerCase().split(/[\s,]+/).filter(i=>i!=="");return[...new Set([...t,...s])]},"mergeTokens"),xi=l(function(t){ct=ce(ct,t)},"setIncludes"),bi=l(function(){return ct},"getIncludes"),wi=l(function(t){lt=ce(lt,t)},"setExcludes"),_i=l(function(){return lt},"getExcludes"),Di=l(function(){return Yt},"getLinks"),Si=l(function(t){ut=t,Vt.push(t)},"addSection"),Ci=l(function(){return Vt},"getSections"),Ei=l(function(){let t=se();const e=10;let s=0;for(;!t&&s<e;)t=se(),s++;return bt=R,bt},"getTasks"),le=l(function(t,e,s,i){const n=t.format(e.trim()),k=t.format("YYYY-MM-DD");return i.includes(n)||i.includes(k)?!1:s.includes("weekends")&&(t.isoWeekday()===ie[wt]||t.isoWeekday()===ie[wt]+1)||s.includes(t.format("dddd").toLowerCase())?!0:s.includes(n)||s.includes(k)},"isInvalidDate"),Ii=l(function(t){zt=t},"setWeekday"),Mi=l(function(){return zt},"getWeekday"),Ai=l(function(t){wt=t},"setWeekend"),ue=l(function(t,e,s,i){if(!s.length||t.manualEndTime)return;let n;t.startTime instanceof Date?n=q(t.startTime):n=q(t.startTime,e,!0),n=n.add(1,"d");let k;t.endTime instanceof Date?k=q(t.endTime):k=q(t.endTime,e,!0);const[v,S]=Fi(n,k,e,s,i);t.endTime=v.toDate(),t.renderEndTime=S},"checkTaskDates"),Fi=l(function(t,e,s,i,n){let k=!1,v=null;const S=e.add(1e4,"d");for(;t<=e;){if(k||(v=e.toDate()),k=le(t,s,i,n),k&&(e=e.add(1,"d"),e>S))throw new Error("Failed to find a valid date that was not excluded by `excludes` after 10,000 iterations.");t=t.add(1,"d")}return[e,v]},"fixTaskDates"),Ft=l(function(t,e,s){if(s=s.trim(),l(S=>{const O=S.trim();return O==="x"||O==="X"},"isTimestampFormat")(e)&&/^\d+$/.test(s))return new Date(Number(s));const k=/^after\s+(?<ids>[\d\w- ]+)/.exec(s);if(k!==null){let S=null;for(const A of k.groups.ids.split(" ")){let F=st(A);F!==void 0&&(!S||F.endTime>S.endTime)&&(S=F)}if(S)return S.endTime;const O=new Date;return O.setHours(0,0,0,0),O}let v=q(s,e.trim(),!0);if(v.isValid())return v.toDate();{it.debug("Invalid date:"+s),it.debug("With date format:"+e.trim());const S=new Date(s);if(S===void 0||isNaN(S.getTime())||S.getFullYear()<-1e4||S.getFullYear()>1e4)throw new Error("Invalid date:"+s);return S}},"getStartDate"),de=l(function(t){const e=/^(\d+(?:\.\d+)?)([Mdhmswy]|ms)$/.exec(t.trim());return e!==null?[Number.parseFloat(e[1]),e[2]]:[NaN,"ms"]},"parseDuration"),fe=l(function(t,e,s,i=!1){s=s.trim();const k=/^until\s+(?<ids>[\d\w- ]+)/.exec(s);if(k!==null){let F=null;for(const b of k.groups.ids.split(" ")){let x=st(b);x!==void 0&&(!F||x.startTime<F.startTime)&&(F=x)}if(F)return F.startTime;const Y=new Date;return Y.setHours(0,0,0,0),Y}let v=q(s,e.trim(),!0);if(v.isValid())return i&&(v=v.add(1,"d")),v.toDate();let S=q(t);const[O,A]=de(s);if(!Number.isNaN(O)){const F=S.add(O,A);F.isValid()&&(S=F)}return S.toDate()},"getEndDate"),Tt=0,ot=l(function(t){return t===void 0?(Tt=Tt+1,"task"+Tt):t},"parseId"),$i=l(function(t,e){let s;e.substr(0,1)===":"?s=e.substr(1,e.length):s=e;const i=s.split(","),n={};Bt(i,n,oe);for(let v=0;v<i.length;v++)i[v]=i[v].trim();let k="";switch(i.length){case 1:n.id=ot(),n.startTime=t.endTime,k=i[0];break;case 2:n.id=ot(),n.startTime=Ft(void 0,Q,i[0]),k=i[1];break;case 3:n.id=ot(i[0]),n.startTime=Ft(void 0,Q,i[1]),k=i[2];break}return k&&(n.endTime=fe(n.startTime,Q,k,ft),n.manualEndTime=q(k,"YYYY-MM-DD",!0).isValid(),ue(n,Q,lt,ct)),n},"compileData"),Oi=l(function(t,e){let s;e.substr(0,1)===":"?s=e.substr(1,e.length):s=e;const i=s.split(","),n={};Bt(i,n,oe);for(let k=0;k<i.length;k++)i[k]=i[k].trim();switch(i.length){case 1:n.id=ot(),n.startTime={type:"prevTaskEnd",id:t},n.endTime={data:i[0]};break;case 2:n.id=ot(),n.startTime={type:"getStartDate",startData:i[0]},n.endTime={data:i[1]};break;case 3:n.id=ot(i[0]),n.startTime={type:"getStartDate",startData:i[1]},n.endTime={data:i[2]};break}return n},"parseData"),$t,xt,R=[],he={},Li=l(function(t,e){const s={section:ut,type:ut,processed:!1,manualEndTime:!1,renderEndTime:null,raw:{data:e},task:t,classes:[]},i=Oi(xt,e);s.raw.startTime=i.startTime,s.raw.endTime=i.endTime,s.id=i.id,s.prevTaskId=xt,s.active=i.active,s.done=i.done,s.crit=i.crit,s.milestone=i.milestone,s.vert=i.vert,s.vert?s.order=-1:(s.order=At,At++);const n=R.push(s);xt=s.id,he[s.id]=n-1},"addTask"),st=l(function(t){const e=he[t];return R[e]},"findTaskById"),Wi=l(function(t,e){const s={section:ut,type:ut,description:t,task:t,classes:[]},i=$i($t,e);s.startTime=i.startTime,s.endTime=i.endTime,s.id=i.id,s.active=i.active,s.done=i.done,s.crit=i.crit,s.milestone=i.milestone,s.vert=i.vert,$t=s,bt.push(s)},"addTaskOrg"),se=l(function(){const t=l(function(s){const i=R[s];let n="";switch(R[s].raw.startTime.type){case"prevTaskEnd":{const k=st(i.prevTaskId);i.startTime=k.endTime;break}case"getStartDate":n=Ft(void 0,Q,R[s].raw.startTime.startData),n&&(R[s].startTime=n);break}return R[s].startTime&&(R[s].endTime=fe(R[s].startTime,Q,R[s].raw.endTime.data,ft),R[s].endTime&&(R[s].processed=!0,R[s].manualEndTime=q(R[s].raw.endTime.data,"YYYY-MM-DD",!0).isValid(),ue(R[s],Q,lt,ct))),R[s].processed},"compileTask");let e=!0;for(const[s,i]of R.entries())t(s),e=e&&i.processed;return e},"compileTasks"),Yi=l(function(t,e){let s=e;at().securityLevel!=="loose"&&(s=De.sanitizeUrl(e)),t.split(",").forEach(function(i){st(i)!==void 0&&(ke(i,()=>{window.open(s,"_self")}),Yt.set(i,s))}),me(t,"clickable")},"setLink"),me=l(function(t,e){t.split(",").forEach(function(s){let i=st(s);i!==void 0&&i.classes.push(e)})},"setClass"),Vi=l(function(t,e,s){if(at().securityLevel!=="loose"||e===void 0)return;let i=[];if(typeof s=="string"){i=s.split(/,(?=(?:(?:[^"]*"){2})*[^"]*$)/);for(let k=0;k<i.length;k++){let v=i[k].trim();v.startsWith('"')&&v.endsWith('"')&&(v=v.substr(1,v.length-2)),i[k]=v}}i.length===0&&i.push(t),st(t)!==void 0&&ke(t,()=>{Ce.runFunc(e,...i)})},"setClickFun"),ke=l(function(t,e){Rt.push(function(){const s=nt?`${nt}-${t}`:t,i=document.querySelector(`[id="${s}"]`);i!==null&&i.addEventListener("click",function(){e()})},function(){const s=nt?`${nt}-${t}`:t,i=document.querySelector(`[id="${s}-text"]`);i!==null&&i.addEventListener("click",function(){e()})})},"pushFun"),Pi=l(function(t,e,s){t.split(",").forEach(function(i){Vi(i,e,s)}),me(t,"clickable")},"setClickEvent"),Ri=l(function(t){Rt.forEach(function(e){e(t)})},"bindFunctions"),Ni={getConfig:l(()=>at().gantt,"getConfig"),clear:ni,setDateFormat:hi,getDateFormat:Ti,enableInclusiveEndDates:mi,endDatesAreInclusive:ki,enableTopAxis:yi,topAxisEnabled:gi,setAxisFormat:oi,getAxisFormat:ci,setTickInterval:li,getTickInterval:ui,setTodayMarker:di,getTodayMarker:fi,setAccTitle:be,getAccTitle:xe,setDiagramTitle:Te,getDiagramTitle:ve,setDiagramId:ai,setDisplayMode:pi,getDisplayMode:vi,setAccDescription:pe,getAccDescription:ge,addSection:Si,getSections:Ci,getTasks:Ei,addTask:Li,findTaskById:st,addTaskOrg:Wi,setIncludes:xi,getIncludes:bi,setExcludes:wi,getExcludes:_i,setClickEvent:Pi,setLink:Yi,getLinks:Di,bindFunctions:Ri,parseDuration:de,isInvalidDate:le,setWeekday:Ii,getWeekday:Mi,setWeekend:Ai};function Bt(t,e,s){let i=!0;for(;i;)i=!1,s.forEach(function(n){const k="^\\s*"+n+"\\s*$",v=new RegExp(k);t[0].match(v)&&(e[n]=!0,t.shift(1),i=!0)})}l(Bt,"getTaskTags");q.extend(si);var zi=l(function(){it.debug("Something is calling, setConf, remove the call")},"setConf"),re={monday:Ne,tuesday:Re,wednesday:Pe,thursday:Ve,friday:Ye,saturday:We,sunday:Le},Bi=l((t,e)=>{let s=[...t].map(()=>-1/0),i=[...t].sort((k,v)=>k.startTime-v.startTime||k.order-v.order),n=0;for(const k of i)for(let v=0;v<s.length;v++)if(k.startTime>=s[v]){s[v]=k.endTime,k.order=v+e,v>n&&(n=v);break}return n},"getMaxIntersections"),tt,Et=1e4,Hi=l(function(t,e,s,i){const n=at().gantt;i.db.setDiagramId(e);const k=at().securityLevel;let v;k==="sandbox"&&(v=kt("#i"+e));const S=k==="sandbox"?kt(v.nodes()[0].contentDocument.body):kt("body"),O=k==="sandbox"?v.nodes()[0].contentDocument:document,A=O.getElementById(e);tt=A.parentElement.offsetWidth,tt===void 0&&(tt=1200),n.useWidth!==void 0&&(tt=n.useWidth);const F=i.db.getTasks(),Y=F.filter(f=>!f.vert);let b=[];for(const f of Y)b.push(f.type);b=$(b);const x={};let N=2*n.topPadding;if(i.db.getDisplayMode()==="compact"||n.displayMode==="compact"){const f={};for(const g of Y)f[g.section]===void 0?f[g.section]=[g]:f[g.section].push(g);let T=0;for(const g of Object.keys(f)){const p=Bi(f[g],T)+1;T+=p,N+=p*(n.barHeight+n.barGap),x[g]=p}}else{N+=Y.length*(n.barHeight+n.barGap);for(const f of b)x[f]=Y.filter(T=>T.type===f).length}A.setAttribute("viewBox","0 0 "+tt+" "+N);const V=S.select(`[id="${e}"]`),I=Me().domain([Ae(F,function(f){return f.startTime}),Fe(F,function(f){return f.endTime})]).rangeRound([0,tt-n.leftPadding-n.rightPadding]);function z(f,T){const g=f.startTime,p=T.startTime;let a=0;return g>p?a=1:g<p&&(a=-1),a}l(z,"taskCompare"),F.sort(z),K(F,tt,N),we(V,N,tt,n.useMaxWidth),V.append("text").text(i.db.getDiagramTitle()).attr("x",tt/2).attr("y",n.titleTopMargin).attr("class","titleText");function K(f,T,g){const p=n.barHeight,a=p+n.barGap,d=n.topPadding,h=n.leftPadding,u=$e().domain([0,b.length]).range(["#00B9FA","#F95002"]).interpolate(Oe);U(a,d,h,T,g,f,i.db.getExcludes(),i.db.getIncludes()),M(h,d,T,g),B(f,a,d,h,p,u,T),y(a,d),m(h,d,T,g)}l(K,"makeGantt");function B(f,T,g,p,a,d,h){f.sort((o,w)=>o.vert===w.vert?0:o.vert?1:-1);const u=f.filter(o=>!o.vert),r=[...new Set(u.map(o=>o.order))].map(o=>u.find(w=>w.order===o));V.append("g").selectAll("rect").data(r).enter().append("rect").attr("x",0).attr("y",function(o,w){return w=o.order,w*T+g-2}).attr("width",function(){return h-n.rightPadding/2}).attr("height",T).attr("class",function(o){for(const[w,_]of b.entries())if(o.type===_)return"section section"+w%n.numberSectionStyles;return"section section0"}).enter();const E=V.append("g").selectAll("rect").data(f).enter(),c=i.db.getLinks();if(E.append("rect").attr("id",function(o){return e+"-"+o.id}).attr("rx",3).attr("ry",3).attr("x",function(o){return o.milestone?I(o.startTime)+p+.5*(I(o.endTime)-I(o.startTime))-.5*a:I(o.startTime)+p}).attr("y",function(o,w){return w=o.order,o.vert?n.gridLineStartPadding:w*T+g}).attr("width",function(o){return o.milestone?a:o.vert?.08*a:I(o.renderEndTime||o.endTime)-I(o.startTime)}).attr("height",function(o){return o.vert?u.length*(n.barHeight+n.barGap)+n.barHeight*2:a}).attr("transform-origin",function(o,w){return w=o.order,(I(o.startTime)+p+.5*(I(o.endTime)-I(o.startTime))).toString()+"px "+(w*T+g+.5*a).toString()+"px"}).attr("class",function(o){const w="task";let _="";o.classes.length>0&&(_=o.classes.join(" "));let L=0;for(const[P,W]of b.entries())o.type===W&&(L=P%n.numberSectionStyles);let D="";return o.active?o.crit?D+=" activeCrit":D=" active":o.done?o.crit?D=" doneCrit":D=" done":o.crit&&(D+=" crit"),D.length===0&&(D=" task"),o.milestone&&(D=" milestone "+D),o.vert&&(D=" vert "+D),D+=L,D+=" "+_,w+D}),E.append("text").attr("id",function(o){return e+"-"+o.id+"-text"}).text(function(o){return o.task}).attr("font-size",n.fontSize).attr("x",function(o){let w=I(o.startTime),_=I(o.renderEndTime||o.endTime);if(o.milestone&&(w+=.5*(I(o.endTime)-I(o.startTime))-.5*a,_=w+a),o.vert)return I(o.startTime)+p;const L=this.getBBox().width;return L>_-w?_+L+1.5*n.leftPadding>h?w+p-5:_+p+5:(_-w)/2+w+p}).attr("y",function(o,w){return o.vert?n.gridLineStartPadding+u.length*(n.barHeight+n.barGap)+60:(w=o.order,w*T+n.barHeight/2+(n.fontSize/2-2)+g)}).attr("text-height",a).attr("class",function(o){const w=I(o.startTime);let _=I(o.endTime);o.milestone&&(_=w+a);const L=this.getBBox().width;let D="";o.classes.length>0&&(D=o.classes.join(" "));let P=0;for(const[dt,_t]of b.entries())o.type===_t&&(P=dt%n.numberSectionStyles);let W="";return o.active&&(o.crit?W="activeCritText"+P:W="activeText"+P),o.done?o.crit?W=W+" doneCritText"+P:W=W+" doneText"+P:o.crit&&(W=W+" critText"+P),o.milestone&&(W+=" milestoneText"),o.vert&&(W+=" vertText"),L>_-w?_+L+1.5*n.leftPadding>h?D+" taskTextOutsideLeft taskTextOutside"+P+" "+W:D+" taskTextOutsideRight taskTextOutside"+P+" "+W+" width-"+L:D+" taskText taskText"+P+" "+W+" width-"+L}),at().securityLevel==="sandbox"){let o;o=kt("#i"+e);const w=o.nodes()[0].contentDocument;E.filter(function(_){return c.has(_.id)}).each(function(_){var L=w.querySelector("#"+CSS.escape(e+"-"+_.id)),D=w.querySelector("#"+CSS.escape(e+"-"+_.id+"-text"));const P=L.parentNode;var W=w.createElement("a");W.setAttribute("xlink:href",c.get(_.id)),W.setAttribute("target","_top"),P.appendChild(W),W.appendChild(L),W.appendChild(D)})}}l(B,"drawRects");function U(f,T,g,p,a,d,h,u){if(h.length===0&&u.length===0)return;let C,r;for(const{startTime:_,endTime:L}of d)(C===void 0||_<C)&&(C=_),(r===void 0||L>r)&&(r=L);if(!C||!r)return;if(q(r).diff(q(C),"year")>5){it.warn("The difference between the min and max time is more than 5 years. This will cause performance issues. Skipping drawing exclude days.");return}const E=i.db.getDateFormat(),c=[];let H=null,o=q(C);for(;o.valueOf()<=r;)i.db.isInvalidDate(o,E,h,u)?H?H.end=o:H={start:o,end:o}:H&&(c.push(H),H=null),o=o.add(1,"d");V.append("g").selectAll("rect").data(c).enter().append("rect").attr("id",_=>e+"-exclude-"+_.start.format("YYYY-MM-DD")).attr("x",_=>I(_.start.startOf("day"))+g).attr("y",n.gridLineStartPadding).attr("width",_=>I(_.end.endOf("day"))-I(_.start.startOf("day"))).attr("height",a-T-n.gridLineStartPadding).attr("transform-origin",function(_,L){return(I(_.start)+g+.5*(I(_.end)-I(_.start))).toString()+"px "+(L*f+.5*a).toString()+"px"}).attr("class","exclude-range")}l(U,"drawExcludeDays");function j(f,T,g,p){if(g<=0||f>T)return 1/0;const a=T-f,d=q.duration({[p??"day"]:g}).asMilliseconds();return d<=0?1/0:Math.ceil(a/d)}l(j,"getEstimatedTickCount");function M(f,T,g,p){const a=i.db.getDateFormat(),d=i.db.getAxisFormat();let h;d?h=d:a==="D"?h="%d":h=n.axisFormat??"%Y-%m-%d";let u=Ge(I).tickSize(-p+T+n.gridLineStartPadding).tickFormat(jt(h));const r=/^([1-9]\d*)(millisecond|second|minute|hour|day|week|month)$/.exec(i.db.getTickInterval()||n.tickInterval);if(r!==null){const E=parseInt(r[1],10);if(isNaN(E)||E<=0)it.warn(`Invalid tick interval value: "${r[1]}". Skipping custom tick interval.`);else{const c=r[2],H=i.db.getWeekday()||n.weekday,o=I.domain(),w=o[0],_=o[1],L=j(w,_,E,c);if(L>Et)it.warn(`The tick interval "${E}${c}" would generate ${L} ticks, which exceeds the maximum allowed (${Et}). This may indicate an invalid date or time range. Skipping custom tick interval.`);else switch(c){case"millisecond":u.ticks(Qt.every(E));break;case"second":u.ticks(Jt.every(E));break;case"minute":u.ticks(Kt.every(E));break;case"hour":u.ticks(Gt.every(E));break;case"day":u.ticks(Ut.every(E));break;case"week":u.ticks(re[H].every(E));break;case"month":u.ticks(Xt.every(E));break}}}if(V.append("g").attr("class","grid").attr("transform","translate("+f+", "+(p-50)+")").call(u).selectAll("text").style("text-anchor","middle").attr("fill","#000").attr("stroke","none").attr("font-size",10).attr("dy","1em"),i.db.topAxisEnabled()||n.topAxis){let E=Ue(I).tickSize(-p+T+n.gridLineStartPadding).tickFormat(jt(h));if(r!==null){const c=parseInt(r[1],10);if(isNaN(c)||c<=0)it.warn(`Invalid tick interval value: "${r[1]}". Skipping custom tick interval.`);else{const H=r[2],o=i.db.getWeekday()||n.weekday,w=I.domain(),_=w[0],L=w[1];if(j(_,L,c,H)<=Et)switch(H){case"millisecond":E.ticks(Qt.every(c));break;case"second":E.ticks(Jt.every(c));break;case"minute":E.ticks(Kt.every(c));break;case"hour":E.ticks(Gt.every(c));break;case"day":E.ticks(Ut.every(c));break;case"week":E.ticks(re[o].every(c));break;case"month":E.ticks(Xt.every(c));break}}}V.append("g").attr("class","grid").attr("transform","translate("+f+", "+T+")").call(E).selectAll("text").style("text-anchor","middle").attr("fill","#000").attr("stroke","none").attr("font-size",10)}}l(M,"makeGrid");function y(f,T){let g=0;const p=Object.keys(x).map(a=>[a,x[a]]);V.append("g").selectAll("text").data(p).enter().append(function(a){const d=a[0].split(_e.lineBreakRegex),h=-(d.length-1)/2,u=O.createElementNS("http://www.w3.org/2000/svg","text");u.setAttribute("dy",h+"em");for(const[C,r]of d.entries()){const E=O.createElementNS("http://www.w3.org/2000/svg","tspan");E.setAttribute("alignment-baseline","central"),E.setAttribute("x","10"),C>0&&E.setAttribute("dy","1em"),E.textContent=r,u.appendChild(E)}return u}).attr("x",10).attr("y",function(a,d){if(d>0)for(let h=0;h<d;h++)return g+=p[d-1][1],a[1]*f/2+g*f+T;else return a[1]*f/2+T}).attr("font-size",n.sectionFontSize).attr("class",function(a){for(const[d,h]of b.entries())if(a[0]===h)return"sectionTitle sectionTitle"+d%n.numberSectionStyles;return"sectionTitle"})}l(y,"vertLabels");function m(f,T,g,p){const a=i.db.getTodayMarker();if(a==="off")return;const d=V.append("g").attr("class","today"),h=new Date,u=d.append("line");u.attr("x1",I(h)+f).attr("x2",I(h)+f).attr("y1",n.titleTopMargin).attr("y2",p-n.titleTopMargin).attr("class","today"),a!==""&&u.attr("style",a.replace(/,/g,";"))}l(m,"drawToday");function $(f){const T={},g=[];for(let p=0,a=f.length;p<a;++p)Object.prototype.hasOwnProperty.call(T,f[p])||(T[f[p]]=!0,g.push(f[p]));return g}l($,"checkUnique")},"draw"),qi={setConf:zi,draw:Hi},ji=l(t=>`
  .mermaid-main-font {
        font-family: ${t.fontFamily};
  }

  .exclude-range {
    fill: ${t.excludeBkgColor};
  }

  .section {
    stroke: none;
    opacity: 0.2;
  }

  .section0 {
    fill: ${t.sectionBkgColor};
  }

  .section2 {
    fill: ${t.sectionBkgColor2};
  }

  .section1,
  .section3 {
    fill: ${t.altSectionBkgColor};
    opacity: 0.2;
  }

  .sectionTitle0 {
    fill: ${t.titleColor};
  }

  .sectionTitle1 {
    fill: ${t.titleColor};
  }

  .sectionTitle2 {
    fill: ${t.titleColor};
  }

  .sectionTitle3 {
    fill: ${t.titleColor};
  }

  .sectionTitle {
    text-anchor: start;
    font-family: ${t.fontFamily};
  }


  /* Grid and axis */

  .grid .tick {
    stroke: ${t.gridColor};
    opacity: 0.8;
    shape-rendering: crispEdges;
  }

  .grid .tick text {
    font-family: ${t.fontFamily};
    fill: ${t.textColor};
  }

  .grid path {
    stroke-width: 0;
  }


  /* Today line */

  .today {
    fill: none;
    stroke: ${t.todayLineColor};
    stroke-width: 2px;
  }


  /* Task styling */

  /* Default task */

  .task {
    stroke-width: 2;
  }

  .taskText {
    text-anchor: middle;
    font-family: ${t.fontFamily};
  }

  .taskTextOutsideRight {
    fill: ${t.taskTextDarkColor};
    text-anchor: start;
    font-family: ${t.fontFamily};
  }

  .taskTextOutsideLeft {
    fill: ${t.taskTextDarkColor};
    text-anchor: end;
  }


  /* Special case clickable */

  .task.clickable {
    cursor: pointer;
  }

  .taskText.clickable {
    cursor: pointer;
    fill: ${t.taskTextClickableColor} !important;
    font-weight: bold;
  }

  .taskTextOutsideLeft.clickable {
    cursor: pointer;
    fill: ${t.taskTextClickableColor} !important;
    font-weight: bold;
  }

  .taskTextOutsideRight.clickable {
    cursor: pointer;
    fill: ${t.taskTextClickableColor} !important;
    font-weight: bold;
  }


  /* Specific task settings for the sections*/

  .taskText0,
  .taskText1,
  .taskText2,
  .taskText3 {
    fill: ${t.taskTextColor};
  }

  .task0,
  .task1,
  .task2,
  .task3 {
    fill: ${t.taskBkgColor};
    stroke: ${t.taskBorderColor};
  }

  .taskTextOutside0,
  .taskTextOutside2
  {
    fill: ${t.taskTextOutsideColor};
  }

  .taskTextOutside1,
  .taskTextOutside3 {
    fill: ${t.taskTextOutsideColor};
  }


  /* Active task */

  .active0,
  .active1,
  .active2,
  .active3 {
    fill: ${t.activeTaskBkgColor};
    stroke: ${t.activeTaskBorderColor};
  }

  .activeText0,
  .activeText1,
  .activeText2,
  .activeText3 {
    fill: ${t.taskTextDarkColor} !important;
  }


  /* Completed task */

  .done0,
  .done1,
  .done2,
  .done3 {
    stroke: ${t.doneTaskBorderColor};
    fill: ${t.doneTaskBkgColor};
    stroke-width: 2;
  }

  .doneText0,
  .doneText1,
  .doneText2,
  .doneText3 {
    fill: ${t.taskTextDarkColor} !important;
  }

  /* Done task text displayed outside the bar sits against the diagram background,
     not against the done-task bar, so it must use the outside/contrast color. */
  .doneText0.taskTextOutsideLeft,
  .doneText0.taskTextOutsideRight,
  .doneText1.taskTextOutsideLeft,
  .doneText1.taskTextOutsideRight,
  .doneText2.taskTextOutsideLeft,
  .doneText2.taskTextOutsideRight,
  .doneText3.taskTextOutsideLeft,
  .doneText3.taskTextOutsideRight {
    fill: ${t.taskTextOutsideColor} !important;
  }


  /* Tasks on the critical line */

  .crit0,
  .crit1,
  .crit2,
  .crit3 {
    stroke: ${t.critBorderColor};
    fill: ${t.critBkgColor};
    stroke-width: 2;
  }

  .activeCrit0,
  .activeCrit1,
  .activeCrit2,
  .activeCrit3 {
    stroke: ${t.critBorderColor};
    fill: ${t.activeTaskBkgColor};
    stroke-width: 2;
  }

  .doneCrit0,
  .doneCrit1,
  .doneCrit2,
  .doneCrit3 {
    stroke: ${t.critBorderColor};
    fill: ${t.doneTaskBkgColor};
    stroke-width: 2;
    cursor: pointer;
    shape-rendering: crispEdges;
  }

  .milestone {
    transform: rotate(45deg) scale(0.8,0.8);
  }

  .milestoneText {
    font-style: italic;
  }
  .doneCritText0,
  .doneCritText1,
  .doneCritText2,
  .doneCritText3 {
    fill: ${t.taskTextDarkColor} !important;
  }

  /* Done-crit task text outside the bar — same reasoning as doneText above. */
  .doneCritText0.taskTextOutsideLeft,
  .doneCritText0.taskTextOutsideRight,
  .doneCritText1.taskTextOutsideLeft,
  .doneCritText1.taskTextOutsideRight,
  .doneCritText2.taskTextOutsideLeft,
  .doneCritText2.taskTextOutsideRight,
  .doneCritText3.taskTextOutsideLeft,
  .doneCritText3.taskTextOutsideRight {
    fill: ${t.taskTextOutsideColor} !important;
  }

  .vert {
    stroke: ${t.vertLineColor};
  }

  .vertText {
    font-size: 15px;
    text-anchor: middle;
    fill: ${t.vertLineColor} !important;
  }

  .activeCritText0,
  .activeCritText1,
  .activeCritText2,
  .activeCritText3 {
    fill: ${t.taskTextDarkColor} !important;
  }

  .titleText {
    text-anchor: middle;
    font-size: 18px;
    fill: ${t.titleColor||t.textColor};
    font-family: ${t.fontFamily};
  }
`,"getStyles"),Xi=ji,ss={parser:ri,db:Ni,renderer:qi,styles:Xi};export{ss as diagram};
